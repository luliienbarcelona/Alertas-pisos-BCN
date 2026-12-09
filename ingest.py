# -*- coding: utf-8 -*-
"""
Recibe los anuncios que trajo un scraper (sin ningun filtro de usuario),
les hace el control de calidad, y registra en la base los nuevos y las
bajas de precio como "eventos" para que notify_users.py los reparta.

Carga silenciosa: si una fuente es nueva (todavia no tiene ningun anuncio
en la base), sus anuncios se guardan pero sus eventos se marcan "silent":
nadie recibe aviso de los pisos que ya estaban publicados cuando sumamos esa
inmobiliaria. Asi nadie se entera de que se agrego una agencia.
"""
from dedupe import listing_key
from quality import classify
from store import LISTING_COLUMNS, EVENT_COLUMNS


def _row(listing, key, prev_price=None):
    row = {
        "key": key,
        "source": listing.get("source"),
        "url": listing.get("url"),
        "zone": listing.get("zone"),
        "district": listing.get("district"),
        "barrio": listing.get("barrio"),
        "title": (listing.get("title") or "")[:300],
        "price": listing.get("price"),
        "prev_price": prev_price,
        "m2": listing.get("m2"),
        "beds": listing.get("beds"),
        "rental_type": listing.get("rental_type"),
        "pets_status": listing.get("pets_status"),
        "needs_review": bool(listing.get("needs_review")),
        "hidden_reason": listing.get("hidden_reason"),
    }
    assert set(row) == set(LISTING_COLUMNS)
    return row


def _event(key, kind, price, prev_price, silent):
    ev = {"listing_key": key, "kind": kind, "price": price,
          "prev_price": prev_price, "silent": silent}
    assert set(ev) == set(EVENT_COLUMNS)
    return ev


def _fingerprint(barrio, price, m2, beds):
    """Mismo piso publicado por dos fuentes: igual barrio, precio y m2 (y habitaciones si ambas las traen)."""
    if not barrio or price is None or m2 is None:
        return None
    return (str(barrio), round(float(price)), round(float(m2)))


def ingest(listings, store):
    """Devuelve un resumen {nuevos, bajas, ocultos, silenciosos, new_keys}."""
    known = store.fetch_known()
    known_sources = {v["source"] for v in known.values()}
    new_sources = {l.get("source") for l in listings} - known_sources

    # piso -> fuente que ya lo mostro (solo visibles), para no avisar dos veces el mismo piso de dos fuentes
    shown_by = {}
    for v in known.values():
        if not v.get("hidden_reason"):
            fp = _fingerprint(v.get("barrio"), v.get("price"), v.get("m2"), v.get("beds"))
            if fp:
                shown_by.setdefault(fp, (v.get("source"), v.get("beds")))

    rows, events = {}, []
    summary = {"nuevos": 0, "bajas": 0, "ocultos": 0, "silenciosos": 0}
    new_keys = set()
    seen = {}  # key -> source de todo lo que el scraper vio publicado ahora
    hidden_info = {}  # motivo -> [ejemplos], solo para el log

    for listing in listings:
        classify(listing)
        key = listing_key(listing)
        hidden = listing["hidden_reason"] is not None
        price = listing.get("price")

        if key in rows:
            continue  # repetido dentro de la misma corrida
        if key in known:
            seen[key] = listing.get("source")
        if hidden:  # solo para el log: por que se oculta (se cuenta aunque ya estuviera guardado)
            hidden_info.setdefault(listing["hidden_reason"], []).append(
                f"{listing.get('source')} | {price} € | {(listing.get('title') or '').strip()[:50]} | {listing.get('url')}")

        if key not in known and not hidden:
            fp = _fingerprint(listing.get("barrio"), price, listing.get("m2"), listing.get("beds"))
            prev_src = shown_by.get(fp) if fp else None
            if prev_src and prev_src[0] != listing.get("source") and (
                    prev_src[1] is None or listing.get("beds") is None or prev_src[1] == listing.get("beds")):
                listing["hidden_reason"] = "duplicate"
                hidden = True
            elif fp:
                shown_by[fp] = (listing.get("source"), listing.get("beds"))

        if key not in known:
            rows[key] = _row(listing, key)
            if hidden:
                summary["ocultos"] += 1
                continue
            silent = listing.get("source") in new_sources or bool(listing.get("silent_new"))
            events.append(_event(key, "new", price, None, silent))
            new_keys.add(key)
            summary["silenciosos" if silent else "nuevos"] += 1
            continue

        prev = known[key]["price"]
        if (not hidden and price is not None and prev is not None and price < prev):
            rows[key] = _row(listing, key, prev_price=prev)
            events.append(_event(key, "price_drop", price, prev, False))
            summary["bajas"] += 1
        else:
            k = known[key]
            filled = (k.get("m2") is None and listing.get("m2") is not None) or \
                     (k.get("beds") is None and listing.get("beds") is not None)
            newly_hidden = hidden and not k.get("hidden_reason")
            if filled or newly_hidden:   # datos que antes no se pudieron leer, o ya no esta disponible
                rows[key] = _row(listing, key)

    if rows or events:
        store.write(list(rows.values()), events)
    # los anuncios nuevos ya entran con last_seen_at = ahora; los conocidos se marcan aparte
    # (el error no frena el scraper: por ejemplo si todavia falta la columna en la base)
    to_touch = dict(seen)  # incluye los que bajaron de precio: su fila nueva no trae last_seen_at
    if to_touch:
        try:
            store.touch(to_touch)
        except Exception as e:
            print(f"[ingest] no pude marcar anuncios vistos: {e}")
    for reason, examples in hidden_info.items():
        print(f"[ingest] ocultos por {reason}: {len(examples)} (ej: {' || '.join(' '.join(e.split()) for e in examples[:4])})")
    summary["new_keys"] = new_keys
    return summary
