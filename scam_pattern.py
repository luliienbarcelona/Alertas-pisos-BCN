# -*- coding: utf-8 -*-
"""
Patron tipico de anuncio falso: la misma ficha (misma fuente, mismo precio, m2 y habitaciones) publicada una y otra
vez en barrios distintos, con las mismas fotos. Un edificio real repite medidas, pero en el mismo barrio. Si una ficha
aparece 3 o mas veces en 2 o mas barrios, todas se ocultan como "suspicious_pattern".
"""
from collections import defaultdict

MIN_REPETIDOS = 3
MIN_BARRIOS = 2


def firma(l):
    if l.get("price") is None or l.get("m2") is None or l.get("beds") is None:
        return None
    return (l.get("source"), float(l["price"]), float(l["m2"]), l["beds"])


def firmas_sospechosas(items):
    """items: dicts con key/source/price/m2/beds/barrio (o zone). Devuelve el conjunto de firmas sospechosas."""
    grupos = defaultdict(dict)
    for l in items:
        f = firma(l)
        if f:
            grupos[f][l.get("key") or l.get("url")] = l.get("barrio") or l.get("zone")
    return {f for f, g in grupos.items() if len(g) >= MIN_REPETIDOS and len({b for b in g.values() if b}) >= MIN_BARRIOS}


# Segunda huella: los falsos de Fotocasa rotan de anunciante (Inmo Online, Costa Dorada Estates...) pero repiten la
# lista de servicios en el link ("se-aceptan-mascotas", "amueblado") y un precio muy bajo para los m2.
import re

MAX_EUR_M2_SLUG = 13.0


def slug(url):
    m = re.search(r"/barcelona-capital/([^/]+)/\d+", url or "")
    return m.group(1) if m else ""


def slug_sospechoso(l, slugs_falsos=frozenset()):
    s = slug(l.get("url"))
    if not s:
        return False
    if s in slugs_falsos:
        p, m2 = l.get("price"), l.get("m2")
        return not (p and m2) or p / m2 < 18
    p, m2 = l.get("price"), l.get("m2")
    if "se-aceptan-mascotas" in s and "amueblado" in s and p and m2 and m2 >= 25:
        return p / m2 < MAX_EUR_M2_SLUG
    return False
