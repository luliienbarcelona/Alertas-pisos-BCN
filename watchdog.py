# -*- coding: utf-8 -*-
"""Vigilante: avisa a la admin por Telegram si el scraper rapido dejo de dar señales de vida
(el job anota un latido en la base en cada vuelta, cada ~2.5 min) y cuando vuelve.
Avisa una sola vez por caida."""
import os
from datetime import datetime, timedelta, timezone

from db import SupabaseDB
from tg import Telegram

MAX_SILENCE = timedelta(minutes=25)


def check(db, tg, admin_chat, now=None):
    now = now or datetime.now(timezone.utc)
    beat = db.kv_get("heartbeat")
    alerted = db.kv_get("watchdog_alerted")
    if not beat:
        return "sin latido todavia"
    age = now - datetime.fromisoformat(beat)
    mins = int(age.total_seconds() // 60)
    if age > MAX_SILENCE:
        if not alerted:
            tg.send(admin_chat, f"🚨 El scraper rápido lleva {mins} min sin dar señales. "
                                "Entrá a GitHub > Actions y mirá si hay una corrida en curso de "
                                "'Scraper rapido (Tier 1...)'. Si no la hay, tocá Run workflow.")
            db.kv_set("watchdog_alerted", now.isoformat())
            return f"caido {mins} min: avisada"
        return f"caido {mins} min: ya estaba avisada"
    if alerted:
        tg.send(admin_chat, "✅ El scraper rápido volvió a funcionar.")
        db.kv_set("watchdog_alerted", "")
        return "recuperado: avisada"
    return f"ok, ultimo latido hace {mins} min"


def main():
    from config import TELEGRAM_BOT_TOKEN
    db = SupabaseDB(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    print("[watchdog]", check(db, Telegram(TELEGRAM_BOT_TOKEN), os.environ["TELEGRAM_CHAT_ID"]))


if __name__ == "__main__":
    main()
