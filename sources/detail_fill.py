# -*- coding: utf-8 -*-
"""
Completa m2 y habitaciones leyendo la ficha de cada piso, para las fuentes cuya tarjeta del
listado no los trae (Selekta, Loca Barcelona). Solo se piden las fichas de los pisos que ya
pasaron el filtro de zona y a los que les falta el dato, y el resultado se guarda en memoria
durante la corrida para no repetir pedidos.
"""
import re
import requests
from bs4 import BeautifulSoup

from config import REQUEST_HEADERS

MAX_FETCHES = 20
_cache = {}  # url -> (m2, beds, rented)


def _num(s):
    return float(s.replace(",", "."))


def parse_selekta(text):
    """Ficha de Selekta: '... Construidos 60 m 2 Tipo Piso Habitaciones 2 ...' y, si ya no esta
    disponible, la etiqueta 'Alquilado' pegada al precio ('Precio Alquiler 1.214€ Alquilado Descripción')."""
    m = re.search(r"Construidos\s+(\d+(?:[.,]\d+)?)\s*m\s*2", text) or \
        re.search(r"Superficie\s+útil\s+(\d+(?:[.,]\d+)?)\s*m\s*2", text, re.I)
    b = re.search(r"Habitaciones\s+(\d+)", text)
    rented = bool(re.search(r"€\s*Alquilado\s+Descripci", text))
    return (_num(m.group(1)) if m else None, int(b.group(1)) if b else None, rented)


def parse_loca(text):
    """Ficha de Loca: '... Add to favorites 70 m2 2 Bedrooms 2 Bathrooms ...'."""
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*m2\s+(\d+)\s+Bedrooms?", text, re.I)
    if m:
        return _num(m.group(1)), int(m.group(2)), False
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*m2", text, re.I)
    return (_num(m.group(1)) if m else None), None, False


def _page_text(url):
    r = requests.get(url, headers=REQUEST_HEADERS, timeout=20)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    return re.sub(r"\s+", " ", soup.get_text(" ", strip=True))


def fill_from_detail(listings, parser, label):
    """Completa m2/beds de los pisos que no los tienen. Devuelve la lista sin los que la ficha
    marca como alquilados. Si una ficha falla, el piso queda como estaba."""
    out, fetched, filled, rented_n = [], 0, 0, 0
    for l in listings:
        if l.get("m2") is None or l.get("beds") is None:
            url = l["url"]
            if url not in _cache and fetched < MAX_FETCHES:
                fetched += 1
                try:
                    _cache[url] = parser(_page_text(url))
                except Exception as e:
                    print(f"[{label}] no pude leer la ficha {url}: {type(e).__name__}")
            if url in _cache:
                m2, beds, rented = _cache[url]
                if rented:
                    rented_n += 1
                    continue
                if l.get("m2") is None and m2 is not None:
                    l["m2"] = m2
                    filled += 1
                if l.get("beds") is None and beds is not None:
                    l["beds"] = beds
        out.append(l)
    if fetched or rented_n:
        print(f"[{label}] fichas leidas: {fetched}, con m2 completado: {filled}, alquiladas descartadas: {rented_n}")
    return out
