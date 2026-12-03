# -*- coding: utf-8 -*-
"""
Tramo final comun de todos los scrapers: guardar lo que trajeron en la base
y repartir los avisos a los usuarios.

Si no hay SUPABASE_URL / SUPABASE_SERVICE_KEY (desarrollo local) solo se
guarda en local_store.json y no se manda nada.
"""
import os

from config import TELEGRAM_BOT_TOKEN
from db import SupabaseDB
from ingest import ingest
from notify_users import deliver_pending
from store import get_store
from tg import Telegram


def process(listings):
    """Guarda los anuncios y reparte avisos. Devuelve el resumen de ingest."""
    store = get_store()
    summary = ingest(listings, store)
    shown = {k: v for k, v in summary.items() if k != "new_keys"}
    print(f"[ingest] {shown}")

    url, key = os.environ.get("SUPABASE_URL", ""), os.environ.get("SUPABASE_SERVICE_KEY", "")
    if url and key and TELEGRAM_BOT_TOKEN:
        try:
            stats = deliver_pending(SupabaseDB(url, key), Telegram(TELEGRAM_BOT_TOKEN))
            print(f"[notify] {stats}")
        except Exception as e:  # el reparto nunca debe tumbar el scraping
            print(f"[notify] ERROR: {e}")
    return summary
