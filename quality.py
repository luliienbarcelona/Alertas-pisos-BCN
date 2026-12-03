# -*- coding: utf-8 -*-
"""
Control de calidad de los anuncios, igual para todos los usuarios.

Antes este modulo (filters.py) tambien aplicaba los filtros de busqueda de
Luli (precio, m2, zonas). Ahora esos son de cada usuario y se aplican en
matching.py. Aca solo se decide si un anuncio es una vivienda en alquiler de
larga estancia razonable, y se anotan datos utiles (mascotas, tipo de
alquiler, distrito y barrio).

Un anuncio "oculto" se guarda igual en la base (para poder revisarlo) pero
nunca se notifica a nadie.

Filosofia (heredada): un dato faltante (precio, m2, tipo de alquiler) NUNCA es
motivo para ocultar. Solo se oculta con una señal explicita.
"""
import re
from urllib.parse import urlparse

from barrios import locate
from config import (
    EXCLUDE_KEYWORDS, PETS_REJECT_KEYWORDS, PETS_OK_KEYWORDS,
    LONG_TERM_HINTS, NON_HOUSING_KEYWORDS,
)


# Tipos de inmueble que NO son vivienda. Se buscan en la URL porque varios
# sitios ponen el tipo ahi y no en el texto de la tarjeta (ej. Finques
# Teixidor: ".../eixample-dret-diputacio-despacho.htm"). Cuidado con los
# falsos positivos: un piso "con garaje" o "con parking" SI es vivienda, asi
# que el tipo solo cuenta si es un directorio entero de la URL, si es lo
# PRIMERO del slug ("garaje-en-alquiler-en-...") o lo ULTIMO ("...-local").
_NON_HOUSING_TYPES = (
    "oficina", "oficinas", "despacho", "despachos", "local", "locales",
    "local-comercial", "locales-comerciales", "garaje", "garajes", "garatge",
    "garatges", "parking", "parkings", "aparcamiento", "aparcamientos",
    "trastero", "trasteros", "traster", "trasters", "nave", "naves",
    "nave-industrial", "almacen", "almacenes", "coworking",
    "boxplaza-de-garaje", "plaza-de-garaje", "plaza-de-parking",
    # catalan
    "locals", "oficines", "despatx", "despatxos", "aparcament", "aparcaments",
    "parquing", "magatzem", "magatzems", "nau-industrial", "plaça-de-garatge",
    "placa-de-garatge",
)

# Prefijos genericos que algunos sitios le ponen a TODAS las fichas antes del
# tipo real ("pis-Local-en-lloguer-..." = ficha de un local). Se sacan para ver
# el tipo verdadero.
_GENERIC_SLUG_PREFIXES = ("pis-", "piso-", "inmueble-", "immoble-", "ficha-", "anuncio-", "propiedad-")


def _url_is_non_housing(url) -> bool:
    if not url:
        return False
    path = urlparse(str(url)).path.lower()
    segments = [seg for seg in path.split("/") if seg]
    if not segments:
        return False
    *dirs, last = segments
    if any(seg in _NON_HOUSING_TYPES for seg in dirs):
        return True
    slug = re.sub(r"\.(html?|php|cfm|aspx?)$", "", last)
    for prefix in _GENERIC_SLUG_PREFIXES:
        if slug.startswith(prefix):
            slug = slug[len(prefix):]
            break
    for t in _NON_HOUSING_TYPES:
        if slug == t or slug.startswith(t + "-") or slug.endswith("-" + t):
            return True
    return False


_NON_HOUSING_TITLE_STARTS = (
    "oficina", "despacho", "local ", "local-", "locales", "garaje", "garatge",
    "parking", "trastero", "traster", "nave ", "nave-", "almacen", "almacén",
    "coworking", "plaza de garaje", "plaza de parking", "plaza de aparcamiento",
    # catalan
    "despatx", "pàrquing", "parquing", "aparcament", "nau ", "magatzem",
    "locals", "plaça de garatge", "plaça de pàrquing",
)


def _title_starts_non_housing(title) -> bool:
    """El tipo de inmueble suele ir PRIMERO en el titulo ("Oficina en ...").
    Solo cuenta al principio: "Piso con despacho" o "Piso con garaje" son
    viviendas y no deben rechazarse."""
    t = re.sub(r"^[^a-zA-ZÀ-ÿ]+", "", str(title or "")).lower()
    return t.startswith(_NON_HOUSING_TITLE_STARTS)


def _text_of(listing: dict) -> str:
    text = " ".join(str(listing.get(k, "")) for k in ("title", "snippet")).lower()
    # Apostrofos tipograficos (’ ´ `) -> ', asi "no s’admeten mascotes" matchea
    # igual que con apostrofo recto (el catalan los usa mucho).
    return text.replace("’", "'").replace("´", "'").replace("`", "'")


def enrich_listing(listing: dict) -> dict:
    """Agrega flags al listing para el mensaje de Telegram. No filtra nada,
    solo anota lo que se pudo inferir del texto disponible."""
    text = _text_of(listing)

    listing["is_non_housing"] = (
        any(kw in text for kw in NON_HOUSING_KEYWORDS)
        or _url_is_non_housing(listing.get("url"))
        or _title_starts_non_housing(listing.get("title"))
    )

    listing["pets_rejected"] = any(kw in text for kw in PETS_REJECT_KEYWORDS)
    if listing["pets_rejected"]:
        listing["pets_status"] = "rejected"
    elif any(kw in text for kw in PETS_OK_KEYWORDS):
        listing["pets_status"] = "allowed"
    else:
        listing["pets_status"] = "unspecified"

    if listing.get("is_short_term"):
        listing["rental_type"] = "short_term"
    elif any(kw in text for kw in LONG_TERM_HINTS):
        listing["rental_type"] = "long_term"
    else:
        listing["rental_type"] = "unknown"

    return listing


# Sin tope de precio por usuario, los anuncios de VENTA (precios de 6 cifras)
# que se cuelan en las webs de las inmobiliarias llegarian a todos. Un alquiler
# de vivienda en Barcelona fuera de este rango es casi seguro un error de
# lectura (venta, precio por noche o por m2).
SANITY_MAX_PRICE = 10000
SANITY_MIN_PRICE = 150


def classify(listing: dict) -> dict:
    """Completa el anuncio con flags y, si corresponde, hidden_reason."""
    enrich_listing(listing)

    district, barrio = locate(listing.get("zone"))
    listing["district"] = district
    listing["barrio"] = barrio

    reason = None
    price = listing.get("price")
    if listing.get("is_short_term"):
        reason = "short_term"
    elif listing["is_non_housing"]:
        reason = "non_housing"
    elif price is not None and price > SANITY_MAX_PRICE:
        reason = "price_looks_like_sale"
    elif price is not None and price < SANITY_MIN_PRICE:
        reason = "price_too_low"
    listing["hidden_reason"] = reason
    return listing
