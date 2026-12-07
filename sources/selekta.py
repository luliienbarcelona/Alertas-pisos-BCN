# -*- coding: utf-8 -*-
"""
Scraper para selektaproperties.com

3 páginas en total para todo el alquiler de Barcelona. Cada card dice algo
como "Portal de l'Àngel/ Gòtic 2.154,96 € Ciutat Vella · Barcelona
4 hab · 268m2". Filtramos por zona con sources/zone_match.py.
"""
import re
import requests
from bs4 import BeautifulSoup

from config import REQUEST_HEADERS, EXCLUDE_KEYWORDS
from sources.zone_match import match_zone, ancestor_texts
from sources.card_guard import is_rented_text
from sources.detail_fill import fill_from_detail, parse_selekta

BASE_URL = "https://selektaproperties.com/inmuebles-en-alquiler/"
MAX_PAGES = 5

CARD_HREF_RE = re.compile(r"/inmuebles/[^\"']+/?$")
PRICE_RE = re.compile(r'(?<!\d)(\d{1,3}(?:[.,]\d{3})+|\d{2,6})(?:[.,]\d{1,2})?\s?€')
M2_RE = re.compile(r'(\d+(?:[.,]\d+)?)\s?m2', re.IGNORECASE)
ROOMS_RE = re.compile(r'(\d+)\s?hab', re.IGNORECASE)


def _looks_like_short_term(text: str) -> bool:
    lower = text.lower()
    return any(kw in lower for kw in EXCLUDE_KEYWORDS)


def _scrape_page(url: str):
    listings = []
    try:
        resp = requests.get(url, headers=REQUEST_HEADERS, timeout=20)
        resp.raise_for_status()
    except requests.RequestException as e:
        print(f"[selekta] Error al pedir {url}: {e}")
        return listings, 0

    soup = BeautifulSoup(resp.text, "html.parser")
    anchors = soup.find_all("a", href=CARD_HREF_RE)
    print(f"[selekta] http {resp.status_code}, {len(resp.text)} bytes, {len(anchors)} links de fichas")

    for a in anchors:
        href = a.get("href")
        if not href:
            continue
        if href.startswith("/"):
            href = "https://selektaproperties.com" + href

        # El titulo y el precio estan en bloques hermanos: se sube hasta el primer contenedor
        # que tenga precio (el mas cercano, para no mezclar fichas). Los m2 no vienen en la
        # tarjeta, solo en la ficha: quedan vacios.
        text = None
        for candidate in ancestor_texts(a, levels=7):
            if PRICE_RE.search(candidate):
                text = candidate
                break
        if text is None:
            continue

        if is_rented_text(text):
            continue  # etiqueta "Alquilado" sobre la foto

        zone = match_zone(text)
        if zone is None:
            continue

        price_match = PRICE_RE.search(text)
        m2_match = M2_RE.search(text)
        rooms_match = ROOMS_RE.search(text)

        price = float(price_match.group(1).replace(".", "").replace(",", "."))
        m2 = float(m2_match.group(1).replace(",", ".")) if m2_match else None

        listings.append({
            "zone": zone,
            "title": text[:200],
            "price": price,
            "m2": m2,
            "beds": int(rooms_match.group(1)) if rooms_match else None,
            "url": href,
            "source": "Selekta Properties",
            "is_short_term": _looks_like_short_term(text),
        })

    return listings, len(anchors)


def scrape_all_zones():
    all_listings = []
    seen_urls = set()

    for page in range(1, MAX_PAGES + 1):
        url = BASE_URL if page == 1 else f"{BASE_URL}{page}/"
        page_listings, anchor_count = _scrape_page(url)
        if anchor_count == 0:
            break
        for listing in page_listings:
            if listing["url"] in seen_urls:
                continue
            seen_urls.add(listing["url"])
            all_listings.append(listing)

    return fill_from_detail(all_listings, parse_selekta, "selekta")
