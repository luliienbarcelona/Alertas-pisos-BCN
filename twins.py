# -*- coding: utf-8 -*-
"""Mismo piso publicado por dos fuentes (por ejemplo una inmobiliaria y Fotocasa).
Dos anuncios de fuentes distintas son gemelos si coinciden en lugar, precio, m2 y habitaciones (con una
tolerancia chica, porque cada portal redondea o escribe el barrio distinto)."""
from barrios import locate


def _place(l):
    d, b = locate(l.get("barrio") or l.get("zone") or "")
    return d, b


def is_twin(a, b):
    if not a.get("source") or a.get("source") == b.get("source"):
        return False
    pa, pb = a.get("price"), b.get("price")
    ma, mb = a.get("m2"), b.get("m2")
    if pa is None or pb is None or ma is None or mb is None:
        return False
    if abs(float(pa) - float(pb)) > max(10.0, 0.01 * max(float(pa), float(pb))):
        return False
    if abs(float(ma) - float(mb)) > 1.0:
        return False
    if a.get("beds") is not None and b.get("beds") is not None and a["beds"] != b["beds"]:
        return False
    (da, ba), (db_, bb) = _place(a), _place(b)
    if da is None or db_ is None or da != db_:
        return False
    return ba is None or bb is None or ba == bb     # si uno solo dice el distrito, alcanza con el mismo distrito
