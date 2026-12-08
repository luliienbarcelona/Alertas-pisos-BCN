"""Muestra ejemplos de pisos ocultos por fuente y motivo, para revisar si las reglas de calidad se pasan."""
import os
from collections import defaultdict
from db import SupabaseDB


def main():
    db = SupabaseDB(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    rows, off = [], 0
    while True:
        page = db._req("GET", "listings", {"select": "source,hidden_reason,title,price,m2,beds,url,first_seen_at",
                                           "hidden_reason": "not.is.null", "order": "key.asc", "limit": "1000", "offset": str(off)})
        rows += page
        if len(page) < 1000:
            break
        off += 1000
    por = defaultdict(list)
    for r in rows:
        por[(r["source"], r["hidden_reason"])].append(r)
    for (src, why), ls in sorted(por.items(), key=lambda kv: (kv[0][0] or "", -len(kv[1]))):
        if why in ("unavailable", "short_term", "not_a_listing", "outside_barcelona", "room"):
            continue
        print(f"\n== {src} | {why} | {len(ls)}")
        for r in ls[:4]:
            print(f"  {r.get('price')}€ {r.get('m2')}m2 {r.get('beds')}hab | {str(r.get('title'))[:90]}\n    {r.get('url')}")


if __name__ == "__main__":
    main()
