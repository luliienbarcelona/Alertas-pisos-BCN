# -*- coding: utf-8 -*-
"""Manda a TELEGRAM_CHAT_ID (la admin) un aviso de prueba con el ultimo piso real de la base,
con el mismo formato y los botones 👍/👎 que reciben las personas. No toca a nadie mas."""
import os

from db import SupabaseDB
from notify import format_listing_message
from tg import Telegram


def main():
    from config import TELEGRAM_BOT_TOKEN
    db = SupabaseDB(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    tg = Telegram(TELEGRAM_BOT_TOKEN)
    # Un aviso de prueba por cada inmobiliaria distinta (hasta 5, de las que tienen pisos activos):
    # la foto de la vista previa depende de cada sitio, asi se ve cuales la traen.
    rows = [l for l in db.active_listings() if l.get("url")]
    elegidos, vistos = [], set()
    for l in rows:
        if l.get("source") not in vistos:
            vistos.add(l.get("source"))
            elegidos.append(l)
        if len(elegidos) >= 5:
            break
    if not elegidos:
        print("[prueba] todavia no hay pisos activos en la base")
        return 1
    for l in elegidos:
        text = "🧪 AVISO DE PRUEBA (asi le llega a la gente)\n\n" + format_listing_message(l, "new")
        buttons = [[("👍 Útil", "v:up:0"), ("👎 No me sirve", "v:dn:0")]]
        res = tg.send(os.environ["TELEGRAM_CHAT_ID"], text, buttons=buttons, preview_url=l["url"])
        print(f"[prueba] {l.get('source')}: {res} {l['url']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
