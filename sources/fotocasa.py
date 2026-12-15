# -*- coding: utf-8 -*-
"""
Fotocasa (portal). Desde GitHub Actions la pagina de resultados se puede leer: los anuncios vienen
como JSON dentro de un <script> (initialSearch.result.realEstates), 31 por pagina.

Se pide la lista de TODA Barcelona ordenada por fecha de publicacion (?sortType=publicationDate),
asi las primeras paginas son lo recien publicado. Cada anuncio trae el momento real de publicacion
(date.diff + unit), que se usa para no avisar de pisos viejos que entran por primera vez
(silent_new): solo se avisa de lo publicado en las ultimas 24 h.

Ojo: Fotocasa puede cambiar este formato o bloquear la IP de GitHub. La salud por fuente avisa
si empieza a dar 0 o error.
"""
import json
import os
import re
import time

import requests
from bs4 import BeautifulSoup

from config import REQUEST_HEADERS, EXCLUDE_KEYWORDS
from barrios import BARRIOS, normalize
from sources.zone_match import match_zone

_OFFICIAL = {normalize(b["name"]): b["name"] for b in BARRIOS}


def barrio_in_text(text):
    """Barrio oficial (el mas largo) que aparece como palabra en el texto, o None. Sirve para portales que
    escriben 'Sants-Montjuic Hostafrancs' y el matcher de texto se queda con el distrito."""
    t = " " + re.sub(r"[^a-z0-9]+", " ", __import__("unicodedata").normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()) + " "
    best = None
    for b in BARRIOS:
        n = " " + re.sub(r"[^a-z0-9]+", " ", __import__("unicodedata").normalize("NFKD", b["name"]).encode("ascii", "ignore").decode().lower()) + " "
        if n in t and (best is None or len(n) > len(best[0])):
            best = (n, b["name"])
    return best[1] if best else None


def _zone_of(neighborhood, district):
    """Fotocasa trae el barrio como campo propio: primero nombre exacto (sirve para barrios con nombre comun como Porta), despues el matcher de texto."""
    exact = _OFFICIAL.get(normalize(neighborhood))
    return exact or match_zone(neighborhood) or match_zone(district or "") or neighborhood or "Barcelona"

BASE = "https://www.fotocasa.es"
URL = BASE + "/es/alquiler/viviendas/barcelona-capital/todas-las-zonas/l"
PAGES = int(os.environ.get("FOTOCASA_PAGES", "10"))
PAGE_PAUSE = 1.5


def _feature(item, key):
    for f in item.get("features") or []:
        if f.get("key") == key:
            return f.get("value")
    return None


def _age_days(item):
    d = item.get("date") or {}
    unit, diff = str(d.get("unit") or "").upper(), d.get("diff") or 0
    if unit in ("NOW", "SECONDS", "MINUTES", "HOURS"):
        return 0
    if unit == "DAYS":
        return diff
    return 9999  # semanas, meses...


def _page_items(html):
    soup = BeautifulSoup(html, "html.parser")
    for s in soup.find_all("script"):
        t = s.string or ""
        if len(t) > 100000 and '"realEstates"' in t:
            return json.loads(t)["initialSearch"]["result"]["realEstates"]
    return []


def parse_item(item):
    """Un anuncio del JSON de Fotocasa -> el formato comun de los scrapers. None si no sirve."""
    price = item.get("rawPrice")
    detail = (item.get("detail") or {}).get("es-ES")
    if not price or not detail:
        return None
    addr = item.get("address") or {}
    neighborhood = addr.get("neighborhood") or addr.get("upperLevel") or ""
    zone = _zone_of(neighborhood, addr.get("district"))
    m2, rooms = _feature(item, "surface"), _feature(item, "rooms")
    desc = re.sub(r"\s+", " ", item.get("description") or "").strip()
    kind = "Piso" if str(item.get("buildingType")) == "Flat" else str(item.get("buildingType") or "Vivienda")
    midterm = "housinganywhere" in str(item.get("clientAlias") or "").lower().replace(" ", "")
    temporal = midterm or bool(item.get("isTemporaryRental")) or "IS_TEMPORARY" in (item.get("dynamicFeatures") or [])
    title = f"{kind} en {neighborhood or 'Barcelona'}" + (f" {int(m2)} m²" if m2 else "") + (f" {rooms} hab." if rooms else "")
    if temporal:
        title += " (alquiler de temporada)"
    text = f"{title}. {desc}"
    age = _age_days(item)
    return {
        "zone": zone,
        "advertiser": str(item.get("clientAlias") or "").strip()[:80] or None,
        "title": text[:300],
        "snippet": desc[:600],
        "price": float(price),
        "m2": float(m2) if m2 else None,
        "beds": int(rooms) if rooms is not None else None,
        "url": BASE + detail.split("?")[0],
        "source": "Fotocasa",
        "is_short_term": temporal or any(kw in text.lower() for kw in EXCLUDE_KEYWORDS),
        "silent_new": age > 1,   # solo suena lo publicado en las ultimas 24 h
    }


def scrape_all_zones(pages=None):
    """Las `pages` primeras paginas (31 anuncios cada una) de lo mas recien publicado en Barcelona."""
    listings, seen, ok = [], set(), 0
    for page in range(1, (pages or PAGES) + 1):
        url = URL + (f"/{page}" if page > 1 else "") + "?sortType=publicationDate"
        try:
            resp = requests.get(url, headers=REQUEST_HEADERS, timeout=30)
            resp.raise_for_status()
            items = _page_items(resp.text)
        except Exception as e:
            print(f"[fotocasa] pagina {page}: {type(e).__name__}: {str(e)[:100]}")
            if page == 1:
                raise  # sin la primera pagina no hay nada que contar: que la salud lo registre como error
            break
        ok += 1
        if not items:
            break
        for it in items:
            l = parse_item(it)
            if l and l["url"] not in seen:
                seen.add(l["url"])
                listings.append(l)
        time.sleep(PAGE_PAUSE)
    print(f"[fotocasa] {ok} paginas leidas, {len(listings)} anuncios")
    return listings
