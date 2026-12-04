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
    events = [e for e in db.events_after(0, 500) if e.get("listing")]
    if events:
        e = events[-1]
    else:
        # la primera pasada solo "memoriza" lo que ya estaba publicado (no genera avisos),
        # asi que puede no haber eventos todavia: se usa el ultimo anuncio guardado
        rows = db._req("GET", "listings", {"select": "*", "hidden_reason": "is.null",
                                           "order": "first_seen_at.desc", "limit": "1"})
        if not rows:
            print("[prueba] todavia no hay pisos en la base")
            return 1
        e = {"id": 0, "kind": "new", "prev_price": None, "listing": rows[0]}
    text = "🧪 AVISO DE PRUEBA (asi le llega a la gente)\n\n" + format_listing_message(
        e["listing"], e["kind"], e.get("prev_price"))
    buttons = [[("👍 Útil", f"v:up:{e['id']}"), ("👎 No me sirve", f"v:dn:{e['id']}")]]
    print("[prueba] envio:", tg.send(os.environ["TELEGRAM_CHAT_ID"], text, buttons=buttons,
                                    preview_url=e["listing"].get("url")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
