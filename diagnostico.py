"""Temporal: describe qué contesta YouTube a tres consultas, sin intentar saltarse nada."""
import re, time, urllib.request, urllib.error
for u in ("https://www.youtube.com/channel/UCT4Jg8h03dD0iN3Pb5L0PMA/live", "https://www.youtube.com/watch?v=zY-ep8L9KGQ", "https://www.youtube.com/channel/UCNye-wNBqNL5ZzHSJj3l8Bg/live"):
    req = urllib.request.Request(u, headers={"User-Agent": "la-tele-del-mundo (guia personal de canales)", "Accept-Language": "es-MX"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            h, url, st = r.read().decode("utf8", "ignore"), r.geturl(), r.status
    except urllib.error.HTTPError as e:
        h, url, st = e.read().decode("utf8", "ignore"), e.geturl(), e.code
    print(st, url[:90], len(h))
    print("  titulo:", (re.findall(r"<title>([^<]*)", h) or ["-"])[0][:80])
    print("  canonical:", (re.findall(r'rel="canonical" href="([^"]*)', h) or ["-"])[0][:80])
    print("  estado:", re.findall(r'"playabilityStatus":\{"status":"([A-Z_]+)"(?:,"reason":"([^"]{0,120}))?', h)[:1])
    print("  marcas:", {k: k in h for k in ('"isLiveNow":true', '"playableInEmbed":true', "not a bot", "no eres un bot", "consent.youtube", "unsupported_browser", "og:video:url", "ytInitialPlayerResponse")})
    time.sleep(3)
