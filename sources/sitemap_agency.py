# -*- coding: utf-8 -*-
"""
Scraper para inmobiliarias que cargan el LISTADO con JavaScript pero
publican un sitemap.xml con la URL de cada ficha individual. La ficha
individual de estos sitios suele ser HTML server-side incluso cuando el
listado no lo es (caso confirmado: Tecnocasa), así que en vez de scrapear
el listado, recorremos el sitemap y leemos cada ficha nueva directo.

Para no tener que golpear cientos de fichas en cada corrida (algunas
inmobiliarias grandes tienen cientos de propiedades en toda España), se
guarda en un archivo separado (sitemap_seen.json, por dominio) qué URLs
de sitemap ya se evaluaron al menos una vez -se haya aceptado el piso o
no-, y en cada corrida solo se procesan las URLs que aparecen en el
sitemap y todavía no se evaluaron. La primera corrida de una inmobiliaria
nueva puede tardar más (o recortar con max_new_per_run) hasta que el
"seen" se pone al día; de ahí en adelante solo mira lo nuevo.

Entry en agencies.json necesita:
- "scraper_type": "sitemap"
- "sitemap_urls": lista de URLs (sitemap índice o ya de fichas; si es un
  índice de sitemaps .xml/.xml.gz, este módulo entra un nivel solo)
- "url_filter_pattern": regex opcional para quedarse solo con fichas de
  alquiler (ej. Tecnocasa: fichas en /alquiler/... vs /venta/...). Si no
  se da, se procesan todas las URLs del sitemap (más caro y con riesgo de
  mezclar venta).
- "max_new_per_run": tope de fichas nuevas a evaluar por corrida (default
  40), para no disparar cientos de requests en la primera corrida.
"""
import gzip
import json
import os
import re
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from config import REQUEST_HEADERS, EXCLUDE_KEYWORDS
from sources.zone_match import match_zone

PRICE_RE = re.compile(r'(?<!\d)(\d{1,3}(?:[.,]\d{3})+|\d{2,6})(?:[.,]\d{1,2})?\s?€')
M2_RE = re.compile(r'(\d+(?:[.,]\d+)?)\s?m[²2]', re.IGNORECASE)
ROOMS_RE = re.compile(r'(\d+)\s?(?:hab|dormitor|habitaci)', re.IGNORECASE)

SITEMAP_SEEN_FILE = "sitemap_seen.json"


def _looks_like_short_term(text: str) -> bool:
    lower = text.lower()
    return any(kw in lower for kw in EXCLUDE_KEYWORDS)


def load_sitemap_seen() -> dict:
    if not os.path.exists(SITEMAP_SEEN_FILE):
        return {}
    with open(SITEMAP_SEEN_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_sitemap_seen(data: dict):
    with open(SITEMAP_SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _fetch_sitemap_locs(url: str):
    """Descarga un sitemap (.xml o .xml.gz, con o sin Content-Encoding
    correcto) y devuelve la lista de URLs en sus tags <loc>."""
    resp = requests.get(url, headers=REQUEST_HEADERS, timeout=30)
    resp.raise_for_status()
    content = resp.content
    if url.endswith(".gz"):
        try:
            content = gzip.decompress(content)
        except OSError:
            pass  # por si requests ya lo descomprimió solo vía Content-Encoding
    # Regex en vez de BeautifulSoup(content, "xml"): ese modo necesita el
    # paquete "lxml" instalado aparte (no está en requirements.txt), y un
    # sitemap es XML simple, sacar los <loc>...</loc> con regex alcanza.
    text = content.decode("utf-8", errors="ignore")
    return re.findall(r"<loc>\s*(.*?)\s*</loc>", text, re.IGNORECASE)


_LANG_PREFIX_RE = re.compile(r"https?://[^/]+/(?:ru|fr|ca|en|de|it|zh|pt|nl|sv|pl|cs|ar|es)/", re.I)


def _collect_property_urls(entry: dict):
    """Recorre el/los sitemap hasta juntar todas las URLs de ficha que
    matcheen url_filter_pattern (si hay). Entra un nivel si lo que
    encuentra son más sitemaps (índice), no fichas."""
    pattern = re.compile(entry["url_filter_pattern"]) if entry.get("url_filter_pattern") else None
    to_visit = list(entry["sitemap_urls"])
    property_urls = []
    visited = set()

    while to_visit:
        sm_url = to_visit.pop()
        if sm_url in visited:
            continue
        visited.add(sm_url)
        try:
            locs = _fetch_sitemap_locs(sm_url)
        except requests.RequestException as e:
            print(f"    [ERROR] sitemap {sm_url}: {e}")
            continue

        # Si casi todo lo que hay son otros .xml/.xml.gz, es un índice:
        # hay que entrar un nivel más en vez de tratarlos como fichas.
        looks_like_index = locs and sum(
            1 for l in locs if l.endswith((".xml", ".xml.gz"))
        ) > len(locs) * 0.8
        if looks_like_index:
            to_visit.extend(locs)
            continue

        must = (entry.get("url_must_contain") or "").lower()
        skip_langs = bool(entry.get("skip_lang_variants"))
        for loc in locs:
            if pattern and not pattern.search(loc):
                continue
            if must and must not in loc.lower():
                continue  # p. ej. premiumhouses vende toda la costa: solo interesan las de Barcelona
            if skip_langs and _LANG_PREFIX_RE.match(loc):
                continue  # misma ficha traducida (/ru/, /fr/, /ca/...): se queda solo la version sin prefijo
            property_urls.append(loc)

    return property_urls


# Municipios del area que NO son Barcelona ciudad: si la ficha es de uno de ellos se descarta,
# aunque en algun lugar de la pagina aparezca el nombre de un barrio de Barcelona.
OTHER_TOWNS = (
    "gava", "gavà", "castelldefels", "viladecans", "badalona", "hospitalet", "l-hospitalet",
    "cornella", "cornellà", "esplugues", "sant-cugat", "sant cugat", "sitges", "sant-joan-despi",
    "sant joan despí", "santa-coloma", "santa coloma", "montgat", "el-masnou", "masnou", "premia",
    "mataro", "mataró", "sabadell", "terrassa", "rubi", "rubí", "molins-de-rei", "sant-adria",
    "sant adrià", "el-prat", "prat-de-llobregat", "sant-feliu", "sant feliu", "pallejà", "cabrils",
    "vilassar", "teia", "alella", "tiana", "sant-just", "sant just", "begues", "begues",
    "sant-vicenc", "sant vicenc", "sant vicenç", "montalt",
)


def parse_property_page(html: str, url: str):
    """Devuelve (texto, zona, precio, m2, habitaciones) o None.

    La zona se busca en lo que describe a ESTA ficha (URL, titulo, h1, og:title/description),
    no en toda la pagina: los menus, "propiedades relacionadas" y buscadores traen nombres de
    barrios y precios de OTROS anuncios (asi un apartamento de Gava aparecia como "Gracia")."""
    soup = BeautifulSoup(html, "html.parser")

    def meta(name):
        tag = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
        return (tag.get("content") or "") if tag else ""

    h1 = soup.find("h1")
    head = " ".join([
        urlparse(url).path.replace("-", " ").replace("/", " "),
        soup.title.get_text(" ", strip=True) if soup.title else "",
        h1.get_text(" ", strip=True) if h1 else "",
        meta("og:title"), meta("og:description"), meta("description"),
    ])
    head_l = head.lower().replace("-", " ")
    if any(t.replace("-", " ") in head_l for t in OTHER_TOWNS):
        return None

    main = soup.find("main") or soup.find("article")
    body_text = (main or soup).get_text(" ", strip=True)

    zone = match_zone(head)
    if zone is None and "barcelona" in head_l and main is not None:
        zone = match_zone(body_text)  # el titulo dice Barcelona pero no el barrio: se mira el contenido principal
    if zone is None:
        return None

    text = (head + " " + body_text)
    price_match = PRICE_RE.search(head) or PRICE_RE.search(body_text)
    m2_match = M2_RE.search(head) or M2_RE.search(body_text)
    if not (price_match and m2_match):
        return None
    rooms_match = ROOMS_RE.search(head) or ROOMS_RE.search(body_text)
    return text, zone, price_match, m2_match, rooms_match


def scrape_agency(entry: dict):
    """Devuelve (listings, ok). Nunca debería levantar excepción hacia
    afuera: un fallo en el sitemap o en una ficha puntual no tiene que
    tirar abajo el resto de la corrida de Tier 2."""
    try:
        property_urls = _collect_property_urls(entry)
    except Exception as e:
        print(f"    [ERROR] no se pudo leer el sitemap de {entry['domain']}: {e}")
        return [], False

    seen_map = load_sitemap_seen()
    domain_seen = set(seen_map.get(entry["domain"], []))

    new_urls = [u for u in property_urls if u not in domain_seen]
    max_new = entry.get("max_new_per_run", 40)
    to_process = new_urls[:max_new]

    print(
        f"    sitemap: {len(property_urls)} fichas totales, "
        f"{len(new_urls)} nuevas, evaluando {len(to_process)} esta corrida"
    )

    listings = []
    for url in to_process:
        try:
            resp = requests.get(url, headers=REQUEST_HEADERS, timeout=20)
            resp.raise_for_status()
        except requests.RequestException as e:
            print(f"    [ERROR] ficha {url}: {e}")
            continue

        domain_seen.add(url)  # se marca como evaluada aunque no pase ningún filtro

        listing = parse_property_page(resp.text, url)
        if listing is None:
            continue
        text, zone, price_match, m2_match, rooms_match = listing

        listings.append({
            "zone": zone,
            "title": " ".join(text.split())[:200],
            "price": float(price_match.group(1).replace(".", "").replace(",", ".")),
            "m2": float(m2_match.group(1).replace(",", ".")),
            "beds": int(rooms_match.group(1)) if rooms_match else None,
            "url": url,
            "source": entry["name"],
            "is_short_term": _looks_like_short_term(text),
        })

    seen_map[entry["domain"]] = list(domain_seen)
    save_sitemap_seen(seen_map)

    return listings, True
