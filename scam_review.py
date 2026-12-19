"""Revisa los avisos marcados como estafa y busca lo que tienen en comun (anunciante, barrio, precio por m2, tipo de URL)."""
import os, re, statistics
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from db import SupabaseDB

db = SupabaseDB(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
desde = (datetime.now(timezone.utc) - timedelta(days=12)).isoformat()
cols = "key,source,url,title,price,m2,beds,barrio,zone,hidden_reason,first_seen_at,advertiser"
try:
    db._req("GET", "listings", {"select": "advertiser", "limit": "1"})
except Exception:
    cols = cols.replace(",advertiser", "")
    print("(la columna advertiser todavia no existe en la base)")
rows, off = [], 0
while True:
    page = db._req("GET", "listings", {"select": cols, "first_seen_at": f"gte.{desde}", "source": "in.(Fotocasa,pisos.com)",
                                       "order": "key.asc", "limit": "1000", "offset": str(off)})
    rows += page
    if len(page) < 1000:
        break
    off += 1000
print(f"{len(rows)} avisos de Fotocasa/pisos.com de los ultimos 12 dias")
por_url = {r["url"]: r for r in rows}

fb = db._req("GET", "feedback", {"select": "user_id,kind,message,created_at", "or": "(kind.eq.vote_reason,kind.eq.vote_up)",
                                 "created_at": f"gte.{desde}", "limit": "1000"})
marc = defaultdict(set)
for f in fb:
    m = f.get("message") or ""
    if f["kind"] == "vote_reason" and m.startswith("e|"):
        marc[m[2:]].add(f["user_id"])
print("\n== MARCADOS COMO ESTAFA")
for u, quienes in marc.items():
    r = por_url.get(u)
    print(f"- {len(quienes)} persona(s) | {u}")
    if r:
        print(f"    {r.get('price')}€ {r.get('m2')}m2 {r.get('beds')}hab | {r.get('barrio') or r.get('zone')} | anuncia: {r.get('advertiser')} | oculto: {r.get('hidden_reason')} | visto: {r.get('first_seen_at')}")

print("\n== POR ANUNCIANTE (visibles)")
g = defaultdict(list)
for r in rows:
    if not r.get("hidden_reason"):
        g[r.get("advertiser") or "(sin dato)"].append(r)
for a, ls in sorted(g.items(), key=lambda kv: -len(kv[1]))[:25]:
    pm = [r["price"] / r["m2"] for r in ls if r.get("price") and r.get("m2")]
    print(f"  {a[:40]:40} {len(ls):3} avisos | €/m2 mediana {statistics.median(pm):.1f}" if pm else f"  {a[:40]:40} {len(ls):3} avisos")

print("\n== PATRON DE URL (visibles)")
def slug(u):
    m = re.search(r"/barcelona-capital/([^/]+)/\d+", u or "")
    return m.group(1) if m else ""
gs = defaultdict(list)
for r in rows:
    if not r.get("hidden_reason"):
        gs[slug(r["url"])].append(r)
for s, ls in sorted(gs.items(), key=lambda kv: -len(kv[1]))[:12]:
    pm = [r["price"] / r["m2"] for r in ls if r.get("price") and r.get("m2")]
    print(f"  {len(ls):3} | {s[:80]} | €/m2 mediana {statistics.median(pm):.1f}" if pm else f"  {len(ls):3} | {s[:80]}")
