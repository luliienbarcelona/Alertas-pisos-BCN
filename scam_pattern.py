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
