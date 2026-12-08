"""Salud por fuente desde la base: cuantos pisos vio cada una, cuantos son visibles y activos hoy,
cuando fue la ultima vez que vio algo y por que se ocultan los demas."""
import os
from collections import Counter, defaultdict
from datetime import datetime, timezone

from db import SupabaseDB


def main():
    db = SupabaseDB(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    rows = []
    off = 0
    while True:
        page = db._req("GET", "listings", {"select": "source,hidden_reason,first_seen_at,last_seen_at,m2,beds,price",
                                           "order": "key.asc", "limit": "1000", "offset": str(off)})
        rows += page
        if len(page) < 1000:
            break
        off += 1000
    active = Counter(l.get("source") for l in db.active_listings())
    now = datetime.now(timezone.utc)
    by = defaultdict(list)
    for r in rows:
        by[r["source"]].append(r)
    ago = lambda s: "nunca" if not s else f"hace {int((now - datetime.fromisoformat(s.replace('Z', '+00:00'))).total_seconds() // 3600)} h"
    print(f"Filas en la base: {len(rows)}")
    print(f"{'fuente':28} {'total':>5} {'visib':>5} {'activos':>7}  {'ultimo nuevo':>14} {'ultimo visto':>14}  ocultos por")
    for src, ls in sorted(by.items(), key=lambda kv: -len(kv[1])):
        vis = [l for l in ls if not l.get("hidden_reason")]
        hid = Counter(l["hidden_reason"] for l in ls if l.get("hidden_reason"))
        last_new = max((l["first_seen_at"] for l in ls if l.get("first_seen_at")), default=None)
        last_seen = max((l["last_seen_at"] for l in ls if l.get("last_seen_at")), default=None)
        nom2 = sum(1 for l in vis if l.get("m2") is None)
        print(f"{str(src)[:28]:28} {len(ls):>5} {len(vis):>5} {active.get(src, 0):>7}  {ago(last_new):>14} {ago(last_seen):>14}  "
              f"{dict(hid) or ''}{' | sin m2: ' + str(nom2) if nom2 else ''}")


if __name__ == "__main__":
    main()
