# -*- coding: utf-8 -*-
"""
Decide si un anuncio le sirve a una persona segun SUS filtros.

Filtros (JSON guardado en users.filters, lo completa la persona en la landing):
    districts   lista de distritos (ver barrios.DISTRICTS). Vacio + barrios vacio = toda Barcelona
    barrios     lista de nombres de barrio (ver barrios.BARRIOS)
    max_price   euros/mes o null
    min_price   euros/mes o null
    min_m2      metros cuadrados o null
    min_beds    habitaciones minimas o null
    has_pets    true si tiene mascotas: se descartan los anuncios que dicen "no mascotas"
    price_drops true (default) para recibir tambien las bajas de precio

Filosofia heredada del scraper: UNKNOWN != REJECT. Si el anuncio no dice el
precio, los m2, las habitaciones o el barrio exacto, pasa. Solo se descarta
con un dato explicito que no encaja.
"""
from barrios import DISTRICTS, DISTRICT_OF, BARRIOS_BY_DISTRICT, locate


def _num(v, lo=0, hi=1_000_000):
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    if n != n or n < lo or n > hi:  # NaN o fuera de rango
        return None
    return n


def normalize_filters(raw) -> dict:
    """Limpia lo que viene de la landing (entrada no confiable)."""
    raw = raw if isinstance(raw, dict) else {}
    districts = [d for d in (raw.get("districts") or []) if d in DISTRICTS]
    barrios = [b for b in (raw.get("barrios") or []) if b in DISTRICT_OF]
    return {
        "districts": districts,
        "barrios": barrios,
        "max_price": _num(raw.get("max_price"), 0, 100000),
        "min_price": _num(raw.get("min_price"), 0, 100000),
        "min_m2": _num(raw.get("min_m2"), 0, 2000),
        "min_beds": _num(raw.get("min_beds"), 0, 20),
        "has_pets": bool(raw.get("has_pets")),
        "price_drops": raw.get("price_drops", True) is not False,
    }


def _zone_ok(f, listing) -> bool:
    if not f["districts"] and not f["barrios"]:
        return True
    district, barrio = locate(listing.get("zone"))
    if district is None:
        return False  # sin ubicacion no deberia llegar aca, pero por las dudas
    if district in f["districts"]:
        return True
    if barrio is not None:
        return barrio in f["barrios"]
    # Solo sabemos el distrito: pasa si eligio algun barrio de ese distrito.
    return any(b in f["barrios"] for b in BARRIOS_BY_DISTRICT.get(district, []))


def matches(filters, listing: dict, kind: str = "new") -> bool:
    f = normalize_filters(filters)
    if listing.get("hidden_reason"):
        return False
    if kind == "price_drop" and not f["price_drops"]:
        return False
    if not _zone_ok(f, listing):
        return False

    price = listing.get("price")
    if price is not None:
        if f["max_price"] is not None and price > f["max_price"]:
            return False
        if f["min_price"] is not None and price < f["min_price"]:
            return False
    m2 = listing.get("m2")
    if f["min_m2"] is not None and (m2 is None or m2 < f["min_m2"]):
        return False  # si pidio un minimo de m2, sin dato no se manda
    beds = listing.get("beds")
    if f["min_beds"] is not None and f["min_beds"] >= 2 and beds is None:
        return False  # pidio 2+ habitaciones: un anuncio sin ese dato (loft, estudio) no se manda
    if beds is not None and f["min_beds"] is not None and beds < f["min_beds"]:
        return False
    if f["has_pets"] and listing.get("pets_status") == "rejected":
        return False
    return True
