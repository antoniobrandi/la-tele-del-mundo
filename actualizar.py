#!/usr/bin/env python3
"""Busca el video en vivo actual de cada canal de YouTube de index.html y lo guarda en vivos.json.

Usa la API oficial de YouTube (Data API v3) con la clave del secreto YT_CLAVE.
Si no hay clave o la API falla, vivos.json queda como estaba.
"""
import datetime
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
API = "https://www.googleapis.com/youtube/v3/"
ID = re.compile(r"^[\w-]{11}$")
FILA = re.compile(r"\['(?:[^'\\]|\\.)*','([^']+)',[A-Z]{2},'[^']*','([^']*)'\]")
MAX_BUSQUEDAS = 20  # YouTube da 100 búsquedas al día; con 4 corridas se usan 80


class Falla(Exception):
    pass


def canales(html):
    """[(clave, [videos fijos], canal o None)] de las filas con YouTube."""
    sal = []
    for clave, fuentes in FILA.findall(html):
        f = fuentes.split()
        fijos = [x[2:] for x in f if x.startswith("v:")]
        uc = next((x for x in f if x.startswith("UC")), None)
        if fijos or uc:
            sal.append((clave, fijos, uc))
    return sal


def pedir(recurso, **p):
    req = urllib.request.Request(
        API + recurso + "?" + urllib.parse.urlencode(p),
        headers={"X-Goog-Api-Key": os.environ["YT_CLAVE"].strip()},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            motivo = json.load(e)["error"]["errors"][0]["reason"]
        except Exception:
            motivo = "desconocido"
        if e.code == 404:  # p. ej. un canal sin lista de videos
            return {"items": []}
        raise Falla(f"HTTP {e.code}, {motivo}")
    except (OSError, ValueError) as e:
        raise Falla(type(e).__name__)


def sirve(v):
    """En vivo ahora, público, se puede insertar y no está bloqueado en México."""
    s, r = v.get("status", {}), v.get("contentDetails", {}).get("regionRestriction", {})
    return (
        v["snippet"].get("liveBroadcastContent") == "live"
        and s.get("embeddable") is True
        and s.get("privacyStatus") == "public"
        and "MX" not in r.get("blocked", [])
        and ("allowed" not in r or "MX" in r["allowed"])
    )


def ver_videos(ids, pedir):
    ids, sal = list(dict.fromkeys(i for i in ids if ID.match(i))), {}
    for i in range(0, len(ids), 50):
        d = pedir("videos", part="snippet,status,contentDetails,liveStreamingDetails", id=",".join(ids[i : i + 50]), maxResults=50)
        sal.update({v["id"]: v for v in d.get("items", [])})
    return sal


def mejor(videos):
    """De varias señales en vivo del mismo canal, la que más gente ve."""
    return max(videos, key=lambda v: int(v.get("liveStreamingDetails", {}).get("concurrentViewers", 0)))["id"]


def revisar(lista, antes, turno, pedir=pedir):
    previo = antes["v"]
    conocidos = ver_videos([x for c, fijos, _ in lista for x in [previo.get(c, ""), *fijos]], pedir)
    v, caidos, faltan = {}, set(), []
    for clave, fijos, uc in lista:
        opciones = [x for x in [previo.get(clave), *fijos] if x in conocidos]
        vivo = next((x for x in opciones if sirve(conocidos[x])), None)
        canal = uc or next((conocidos[x]["snippet"]["channelId"] for x in opciones), None)
        if vivo:
            v[clave] = vivo
        elif canal:
            faltan.append((clave, canal))
        else:
            caidos.add(clave)

    # Primero, entre los videos recientes de cada canal (barato)
    recientes = {}
    for canal in {c for _, c in faltan}:
        d = pedir("playlistItems", part="contentDetails", playlistId="UU" + canal[2:], maxResults=50)
        recientes[canal] = [i["contentDetails"]["videoId"] for i in d.get("items", [])]
    info = ver_videos([x for r in recientes.values() for x in r], pedir)
    sin = []
    for clave, canal in faltan:
        vivos = [info[x] for x in recientes[canal] if x in info and sirve(info[x])]
        if vivos:
            v[clave] = mejor(vivos)
        else:
            sin.append((clave, canal))

    # Luego, la búsqueda, que es limitada: se turnan para que a todos les toque
    if sin:
        k = turno * MAX_BUSQUEDAS % len(sin)
        sin = sin[k:] + sin[:k]
    hallados = {}
    for clave, canal in sin[:MAX_BUSQUEDAS]:
        d = pedir("search", part="id", channelId=canal, eventType="live", type="video", videoEmbeddable="true", maxResults=10)
        hallados[clave] = [i["id"]["videoId"] for i in d.get("items", []) if i.get("id", {}).get("videoId")]
    info = ver_videos([x for r in hallados.values() for x in r], pedir)
    for clave, _ in sin:
        vivos = [info[x] for x in hallados.get(clave, []) if x in info and sirve(info[x])]
        if vivos:
            v[clave] = mejor(vivos)
        elif clave in hallados or clave in antes["caidos"]:
            caidos.add(clave)
        # si no alcanzó su turno y antes no estaba caído, no se afirma nada
    return {"v": dict(sorted(v.items())), "caidos": sorted(caidos)}


def main(pedir=pedir, ruta=os.path.join(AQUI, "vivos.json"), ahora=None):
    if not os.environ.get("YT_CLAVE", "").strip():
        print("::notice::Falta el secreto YT_CLAVE. No se hizo nada.")
        return "sin clave"
    ahora = ahora or datetime.datetime.now(datetime.timezone.utc)
    with open(os.path.join(AQUI, "index.html"), encoding="utf8") as f:
        lista = canales(f.read())
    with open(ruta, encoding="utf8") as f:
        antes = json.load(f)
    try:
        nuevo = revisar(lista, antes, int(ahora.timestamp() // 21600), pedir)
    except Falla as e:
        print(f"::error::La API de YouTube falló ({e}). No se cambió nada.")
        return "falla"
    if len(nuevo["v"]) < len(lista) / 4:
        print(f"::error::Solo {len(nuevo['v'])} de {len(lista)} canales en vivo; no parece real. No se cambió nada.")
        return "raro"
    print(f"{len(lista)} canales: {len(nuevo['v'])} en vivo, {len(nuevo['caidos'])} fuera del aire")
    print("Fuera del aire:", ", ".join(nuevo["caidos"]) or "ninguno")
    if nuevo == {"v": antes["v"], "caidos": antes["caidos"]}:
        return "igual"
    with open(ruta, "w", encoding="utf8") as f:
        json.dump({"actualizado": ahora.strftime("%Y-%m-%dT%H:%MZ"), **nuevo}, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return "cambio"


if __name__ == "__main__":
    sys.exit(1 if main() in ("falla", "raro") else 0)
