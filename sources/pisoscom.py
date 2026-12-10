# -*- coding: utf-8 -*-
"""
pisos.com (portal). La lista de Barcelona ordenada por fecha reciente se lee desde GitHub Actions.
Cada anuncio es un <div class="ad-preview" data-lnk-href="/alquilar/...">. No trae la fecha de
publicacion, asi que se leen pocas paginas (las mas recientes) y la primera vez entra en silencio
(fuente nueva). Los duplicados con Fotocasa o las inmobiliarias los resuelve ingest.
"""
import os
import re
import time

import requests
from bs4 import BeautifulSoup

from config import REQUEST_HEADERS, EXCLUDE_KEYWORDS
from sources.fotocasa import _zone_of, barrio_in_text
from sources.zone_match import match_zone

BASE = "https://www.pisos.com"
URL = BASE + "/alquiler/pisos-barcelona_capital/fecharecientedesde-desc/"
PAGES = int(os.environ.get("PISOSCOM_PAGES", "3"))
PAGE_PAUSE = 1.5

_PRICE = re.compile(r"(\d{1,3}(?:\.\d{3})+|\d{3,6})\s*€")
_M2 = re.compile(r"(\d{1,4})\s*m\s*[²2]")
_ROOMS = re.compile(r"(\d{1,2})\s*hab")


def parse_card(card):
    """Una tarjeta ad-preview -> formato comun. None si no se puede leer precio o enlace."""
    href = card.get("data-lnk-href")
    if not href:
        return None
    for t in card.find_all(["script", "style", "picture", "noscript"]):
        t.decompose()
    text = re.sub(r"\s+", " ", card.get_text(" ", strip=True))
    title_el = card.select_one("a.ad-preview__title")
    title = (title_el.get_text(" ", strip=True) if title_el else "") or "Piso"
    pm = _PRICE.search(text)
    if not pm:
        return None
    price = float(pm.group(1).replace(".", ""))
    mm, rm = _M2.search(text), _ROOMS.search(text)
    tail = re.split(r"\ben\b", title, maxsplit=1, flags=re.I)[-1].strip()
    zone = barrio_in_text(tail)
    if not zone:
        zone = _zone_of(tail, "") if tail else (match_zone(text) or "Barcelona")
        if zone == tail and not match_zone(tail):
            zone = match_zone(text) or zone
    return {
        "zone": zone,
        "title": text[:300],
        "snippet": text[:600],
        "price": price,
        "m2": float(mm.group(1)) if mm else None,
        "beds": int(rm.group(1)) if rm else None,
        "url": BASE + href.split("?")[0],
        "source": "pisos.com",
        "is_short_term": any(kw in text.lower() for kw in EXCLUDE_KEYWORDS),
    }


def scrape_all_zones(pages=None):
    listings, seen, ok = [], set(), 0
    for page in range(1, (pages or PAGES) + 1):
        url = URL + (f"{page}/" if page > 1 else "")
        try:
            resp = requests.get(url, headers=REQUEST_HEADERS, timeout=30)
            resp.raise_for_status()
        except Exception as e:
            print(f"[pisos.com] pagina {page}: {type(e).__name__}: {str(e)[:100]}")
            if page == 1:
                raise
            break
        ok += 1
        cards = BeautifulSoup(resp.text, "html.parser").select("div.ad-preview")
        if not cards:
            break
        for c in cards:
            l = parse_card(c)
            if l and l["url"] not in seen:
                seen.add(l["url"])
                listings.append(l)
        time.sleep(PAGE_PAUSE)
    print(f"[pisos.com] {ok} paginas leidas, {len(listings)} anuncios")
    return listings
