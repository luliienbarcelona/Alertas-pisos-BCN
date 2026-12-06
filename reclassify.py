# -*- coding: utf-8 -*-
"""Vuelve a aplicar el control de calidad a TODOS los anuncios ya guardados (por ejemplo despues de
mejorar las reglas) y actualiza hidden_reason donde cambia. No borra nada: solo oculta o vuelve a mostrar."""
import collections
import os

from db import SupabaseDB
from quality import classify


def main():
    db = SupabaseDB(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    rows, start = [], 0
    while True:
        page = db._req("GET", "listings", {"select": "key,source,url,title,zone,price,m2,beds,hidden_reason",
                                           "order": "key", "limit": "1000", "offset": str(start)})
        rows += page
        if len(page) < 1000:
            break
        start += 1000
    changes = collections.Counter()
    for r in rows:
        old = r.get("hidden_reason")
        new = classify(dict(r)).get("hidden_reason")
        if new != old:
            db._req("PATCH", "listings", {"key": f"eq.{r['key']}"}, {"hidden_reason": new}, prefer="return=minimal")
            changes[f"{old} -> {new}"] += 1
            print(f"  {old} -> {new} | {r.get('source')} | {(r.get('title') or '')[:60]} | {r.get('url')}")
    print(f"\n[reclasificar] revisados: {len(rows)} | cambiados: {sum(changes.values())} | detalle: {dict(changes)}")


if __name__ == "__main__":
    main()
