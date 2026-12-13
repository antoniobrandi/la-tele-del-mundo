#!/usr/bin/env python3
"""Busca el video en vivo actual de cada canal de YouTube de index.html y lo guarda en vivos.json.

Corre en GitHub Actions, sin cuenta ni cookies de nadie. Si YouTube bloquea las consultas,
deja vivos.json como estaba. No intenta saltarse el bloqueo.
"""
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
# Claves de index.html que no son un usuario de YouTube
SIN_USUARIO = {"popo", "colima", "teo", "zocalo", "shibuya", "haneda", "banei"}
ID = re.compile(r"^[\w-]{11}$")
FILA = re.compile(r"\['(?:[^'\\]|\\.)*','([^']+)',[A-Z]{2},'[^']*','([^']*)'\]")


class Bloqueado(Exception):
    pass


def canales(html):
    """Devuelve [(clave, [videos fijos], canal o None)] de las filas con YouTube."""
    sal = []
    for clave, fuentes in FILA.findall(html):
        f = fuentes.split()
        fijos = [x[2:] for x in f if x.startswith("v:")]
        uc = next((x for x in f if x.startswith("UC")), None)
        if fijos or uc:
            sal.append((clave, fijos, uc))
    return sal


def bajar(url):
    req = urllib.request.Request(url, headers={"User-Agent": "la-tele-del-mundo (guia personal de canales)", "Accept-Language": "es-MX"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            if "/sorry/" in r.geturl() or "consent." in r.geturl():
                raise Bloqueado(r.geturl()[:60])
            return r.read().decode("utf8", "ignore")
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise Bloqueado(f"HTTP {e.code}")
        return ""
    except OSError:
        return None


def leer(html):
    """(video, en vivo y se puede insertar). (None, None) si la página no dice nada útil."""
    if not html:
        return None, None
    m = re.search(r'<link rel="canonical" href="https://www\.youtube\.com/(watch\?v=([\w-]{11})|[^"]*)"', html)
    if not m:
        return None, None
    if not m.group(2):
        return None, False  # el canal existe, pero no tiene nada en vivo
    vivo = '"isLiveNow":true' in html and '"playabilityStatus":{"status":"OK"' in html
    return m.group(2), vivo and '"playableInEmbed":true' in html


def buscar(clave, fijos, uc, bajar=bajar, pausa=time.sleep):
    """(id o None, se pudo revisar)"""
    seguro = False
    # Con video fijo y sin canal, se revisa primero ese video: el canal puede tener varias señales.
    urls = [] if uc else ["https://www.youtube.com/watch?v=" + v for v in fijos]
    if uc:
        urls.append(f"https://www.youtube.com/channel/{uc}/live")
    elif clave not in SIN_USUARIO:
        urls.append(f"https://www.youtube.com/@{clave}/live")
    for u in urls:
        video, ok = leer(bajar(u))
        pausa(2)
        if ok is None:
            continue
        seguro = True
        if ok and ID.match(video):
            return video, True
    return None, seguro


def main(bajar=bajar, pausa=time.sleep, ruta=os.path.join(AQUI, "vivos.json")):
    with open(os.path.join(AQUI, "index.html"), encoding="utf8") as f:
        lista = canales(f.read())
    try:
        with open(ruta, encoding="utf8") as f:
            antes = json.load(f)
    except (OSError, ValueError):
        antes = {"v": {}, "caidos": []}
    v, caidos, dudas = dict(antes["v"]), set(antes["caidos"]), 0
    vigentes = {c for c, _, _ in lista}
    try:
        for clave, fijos, uc in lista:
            video, seguro = buscar(clave, fijos, uc, bajar, pausa)
            if video:
                v[clave] = video
                caidos.discard(clave)
            elif seguro:
                v.pop(clave, None)
                caidos.add(clave)
            else:
                dudas += 1
    except Bloqueado as e:
        print(f"::warning::YouTube bloqueó la consulta ({e}). No se cambió nada.")
        return "bloqueado"
    if not lista or dudas > len(lista) / 2:
        print(f"::warning::{dudas} de {len(lista)} canales sin respuesta clara. No se cambió nada.")
        return "dudas"
    nuevo = {"v": {k: v[k] for k in sorted(v) if k in vigentes}, "caidos": sorted(caidos & vigentes)}
    print(f"{len(lista)} canales: {len(nuevo['v'])} en vivo, {len(nuevo['caidos'])} fuera del aire, {dudas} sin respuesta clara")
    if nuevo == {"v": antes["v"], "caidos": antes["caidos"]}:
        return "igual"
    nuevo = {"actualizado": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), **nuevo}
    with open(ruta, "w", encoding="utf8") as f:
        json.dump(nuevo, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return "cambio"


if __name__ == "__main__":
    main()
    sys.exit(0)
