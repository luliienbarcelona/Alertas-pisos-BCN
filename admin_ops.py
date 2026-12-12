# -*- coding: utf-8 -*-
"""Operaciones de admin a pedido de Luli. MODO=ver (solo muestra) o MODO=aplicar (pausa sin Telegram >48 h e invita
a la lista de espera mientras haya cupo)."""
import os
from datetime import datetime, timedelta, timezone

import mailer
from db import SupabaseDB
from telegram_link import cupo_estado, do_invite, _utc

db = SupabaseDB(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
now = datetime.now(timezone.utc)
cap, ocupados, users = cupo_estado(db)
print(f"cupo {ocupados}/{cap}")
sin = [u for u in users if u.get("telegram_chat_id") is None and u["status"] in ("invited", "active")
       and u.get("created_at") and now - _utc(u["created_at"]) > timedelta(hours=48)]
for u in users:
    if u.get("telegram_chat_id") is None:
        print(f"  sin Telegram: #{u['id']} {u.get('name')} status={u['status']} creada={u.get('created_at')}")
espera = db.waitlist_pending(limit=50)
for w in espera:
    print(f"  espera #{w['id']} {w['name']} <{w['email']}> {w.get('source_tag')} busca: {(w.get('looking_for') or '')[:80]}")
if os.environ.get("MODO") == "aplicar":
    for u in []:
        db.set_status(u["id"], "paused")
        print(f"PAUSADA #{u['id']} {u.get('name')}")
    ocupados -= len(sin)
    if cap < ocupados + len(espera):
        cap = ocupados + len(espera)
        db.kv_set('cupo_max', cap)
        print(f'cupo subido a {cap}')
    libres = cap - ocupados
    land = os.environ.get("LANDING_URL", "")
    for w in espera[:max(libres, 0)]:
        print("INVITADA:", do_invite(db, w, None, land, mailer.send_invite if mailer.configured() else None).split("\n")[0])
    print(f"cupo libre despues: {libres - min(libres, len(espera))}, sin invitar por cupo: {max(len(espera) - max(libres, 0), 0)}")
