# -*- coding: utf-8 -*-
"""Reporte de votos: para cada 👎 (y 👍), el piso, quien voto, sus filtros y datos para entender por que no sirvio."""
import os
from db import SupabaseDB


def fmt(l):
    if not l:
        return "(piso no encontrado en la base)"
    return (f"{l.get('source')} | {l.get('barrio') or l.get('zone') or '?'} ({l.get('district') or '?'}) | "
            f"{l.get('price')}€ | {l.get('m2')} m2 | {l.get('beds')} hab | tipo={l.get('rental_type')} | "
            f"mascotas={l.get('pets_status')} | oculto={l.get('hidden_reason')} | {(l.get('title') or '')[:90]}")


def main():
    db = SupabaseDB(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    users = {u["id"]: u for u in db._req("GET", "users", {"select": "id,name,source_tag,filters,is_test"})}
    votes = db._req("GET", "feedback", {"select": "user_id,kind,message,event_id,created_at", "order": "created_at"})
    urls = {v["message"] for v in votes if v["kind"] in ("vote_up", "vote_down") and v.get("message")}
    listings = {}
    rows, start = [], 0
    while True:
        page = db._req("GET", "listings", {"select": "url,source,barrio,zone,district,price,m2,beds,rental_type,"
                                           "pets_status,hidden_reason,title,last_seen_at", "order": "key",
                                           "limit": "1000", "offset": str(start)})
        rows += page
        if len(page) < 1000:
            break
        start += 1000
    for r in rows:
        if r.get("url") in urls:
            listings[r["url"]] = r
    for kind, label in (("vote_down", "👎 NO ME SIRVE"), ("vote_up", "👍 UTIL"), ("text", "💬 COMENTARIOS")):
        sel = [v for v in votes if v["kind"] == kind]
        print(f"\n===== {label}: {len(sel)} =====")
        for v in sel:
            u = users.get(v["user_id"], {})
            who = f"{u.get('name')} [{u.get('source_tag')}]" + (" (prueba)" if u.get("is_test") else "")
            if kind == "text":
                print(f"- {who}: {v.get('message')}")
                continue
            print(f"- {str(v.get('created_at'))[:16]} {who} | filtros: {u.get('filters')}\n    {v.get('message')}\n    {fmt(listings.get(v.get('message')))}")


def motivos(db):
    from telegram_link import REASONS
    rows = db._req("GET", "feedback", {"select": "user_id,message,created_at", "kind": "eq.vote_reason", "order": "id.asc"})
    users = {u["id"]: u for u in db._req("GET", "users", {"select": "id,name"})}
    print(f"\n===== MOTIVOS DE 👎 ({len(rows)}) =====")
    from collections import Counter
    print(dict(Counter(REASONS.get((r.get("message") or "").split("|")[0], ("", "?"))[1] for r in rows)))
    for r in rows:
        p = (r.get("message") or "").split("|", 2)
        print(f"- {str(r.get('created_at'))[:16]} {users.get(r['user_id'], {}).get('name')} | {REASONS.get(p[0], ('', p[0]))[1]} | {p[1] if len(p) > 1 else ''} | {p[2] if len(p) > 2 else ''}")


def filtros_por_persona(db):
    """Para cada cuenta: sus filtros y cuantos pisos activos encajan hoy (explica backlogs vacios)."""
    from matching import matches
    activos = db.active_listings()
    print(f"\n===== FILTROS POR PERSONA (pisos activos hoy: {len(activos)}) =====")
    for u in db._req("GET", "users", {"select": "id,name,filters,is_test,telegram_chat_id", "order": "id"}):
        f = u.get("filters") or {}
        n = sum(1 for l in activos if matches(f, l, "new"))
        print(f"- #{u['id']} {u.get('name')}{' (prueba)' if u.get('is_test') else ''} | vinculada={u.get('telegram_chat_id') is not None} "
              f"| encajan hoy: {n} | {f}")


if __name__ == "__main__":
    main()
    _db = SupabaseDB(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    motivos(_db)
    filtros_por_persona(_db)
