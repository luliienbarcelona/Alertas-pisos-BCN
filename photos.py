# -*- coding: utf-8 -*-
"""
Foto principal de un anuncio, para las inmobiliarias cuya pagina no declara og:image
(Telegram entonces muestra el titulo generico de la web en vez de una foto).
Solo se busca para PHOTO_SOURCES; el resto usa la vista previa normal de Telegram.
"""
import re

import requests
from bs4 import BeautifulSoup

from config import REQUEST_HEADERS

PHOTO_SOURCES = {"ShBarcelona"}
_cache = {}
_GOOD = re.compile(r"/inmuebles/imagenes/[^\"']+\.(?:jpe?g|webp|png)", re.I)


def extract_photo(html):
    s = BeautifulSoup(html, "html.parser")
    for p in ("og:image", "twitter:image"):
        t = s.find("meta", attrs={"property": p}) or s.find("meta", attrs={"name": p})
        if t and t.get("content"):
            return t["content"]
    for i in s.find_all("img"):
        src = i.get("src") or i.get("data-src") or ""
        if _GOOD.search(src):
            return src
    return None


def photo_for(listing):
    """URL de la foto o None. Una sola descarga por anuncio (se guarda en cache)."""
    if listing.get("source") not in PHOTO_SOURCES or not listing.get("url"):
        return None
    url = listing["url"]
    if url not in _cache:
        try:
            r = requests.get(url, headers=REQUEST_HEADERS, timeout=12)
            r.raise_for_status()
            _cache[url] = extract_photo(r.text)
        except Exception as e:
            print(f"[photos] {type(e).__name__} en {url[:80]}")
            _cache[url] = None
    return _cache[url]
