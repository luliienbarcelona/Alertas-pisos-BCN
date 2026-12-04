# -*- coding: utf-8 -*-
"""Resumen de la base: cuantas inmobiliarias aportan pisos y cuantos hay (visibles, activos, ocultos)."""
import collections
import os

from db import SupabaseDB, _only_active


def main():
    db = SupabaseDB(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    rows, start = [], 0
    while True:
        page = db._req("GET", "listings", {"select": "key,source,hidden_reason,last_seen_at,price,barrio,district",
                                           "order": "key", "limit": "1000", "offset": str(start)})
        rows += page
        if len(page) < 1000:
            break
        start += 1000
    visibles = [r for r in rows if not r.get("hidden_reason")]
    activos = _only_active([dict(r) for r in visibles])
    ak = {r["key"] for r in activos}
    print(f"\n[resumen] anuncios guardados: {len(rows)} | visibles: {len(visibles)} | activos ahora: {len(activos)}")
    print("[resumen] ocultos por motivo:", dict(collections.Counter(r["hidden_reason"] for r in rows if r.get("hidden_reason"))))
    por = collections.defaultdict(lambda: [0, 0, 0])
    for r in rows:
        c = por[r["source"]]
        c[0] += 1
        if not r.get("hidden_reason"):
            c[1] += 1
        if r["key"] in ak:
            c[2] += 1
    print(f"[resumen] inmobiliarias con algun anuncio: {len(por)}; con algun anuncio activo: {sum(1 for c in por.values() if c[2])}")
    print("[resumen] por inmobiliaria (guardados / visibles / activos):")
    for s, c in sorted(por.items(), key=lambda kv: -kv[1][2]):
        print(f"   {s}: {c[0]} / {c[1]} / {c[2]}")
    print("[resumen] activos por distrito:", dict(collections.Counter(r.get("district") for r in activos).most_common(12)))


if __name__ == "__main__":
    main()
