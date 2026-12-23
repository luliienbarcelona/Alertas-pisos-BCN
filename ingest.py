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
from twins import is_twin
from quality import classify
from scam_pattern import firma, firmas_sospechosas, slug, slug_sospechoso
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
        "advertiser": (listing.get("advertiser") or None),
    }
    assert set(row) == set(LISTING_COLUMNS)
    return row


def _event(key, kind, price, prev_price, silent):
    ev = {"listing_key": key, "kind": kind, "price": price,
          "prev_price": prev_price, "silent": silent}
    assert set(ev) == set(EVENT_COLUMNS)
    return ev


def ingest(listings, store):
    """Devuelve un resumen {nuevos, bajas, ocultos, silenciosos, new_keys}."""
    known = store.fetch_known()
    known_sources = {v["source"] for v in known.values()}
    new_sources = {l.get("source") for l in listings} - known_sources

    # pisos visibles ya conocidos: para no avisar dos veces el mismo piso de dos fuentes
    shown = [dict(v) for v in known.values() if not v.get("hidden_reason")]

    # fichas calcadas repetidas en barrios distintos (tipico de anuncios falsos): se cuentan las de esta corrida
    # y las ya guardadas
    for l in listings:
        classify(l)
    sospechosas = firmas_sospechosas(
        [dict(v, key=k) for k, v in known.items() if not v.get("hidden_reason")]
        + [dict(l, key=listing_key(l)) for l in listings if not l.get("hidden_reason")])

    slugs_falsos = {slug(v.get("url")) for v in known.values()
                    if v.get("hidden_reason") in ("scam", "suspicious_pattern") and slug(v.get("url"))}
    slugs_falsos = {x for x in slugs_falsos if x.count("-") >= 5}

    rows, events = {}, []
    summary = {"nuevos": 0, "bajas": 0, "ocultos": 0, "silenciosos": 0}
    new_keys = set()
    seen = {}  # key -> source de todo lo que el scraper vio publicado ahora
    hidden_info = {}  # motivo -> [ejemplos], solo para el log

    for listing in listings:
        classify(listing)
        if not listing.get("hidden_reason") and (firma(listing) in sospechosas or slug_sospechoso(listing, slugs_falsos)):
            listing["hidden_reason"] = "suspicious_pattern"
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
            cand = dict(listing, price=price)
            if any(is_twin(cand, v) for v in shown):
                listing["hidden_reason"] = "duplicate"
                hidden = True
            else:
                shown.append(cand)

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
