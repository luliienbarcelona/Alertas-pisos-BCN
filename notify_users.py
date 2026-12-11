# -*- coding: utf-8 -*-
"""
Reparte los eventos (piso nuevo / bajo de precio) a cada usuario activo cuyo
filtro coincida, por Telegram.

Cada usuario tiene un cursor (users.cursor_event_id): el ultimo evento que ya
se le proceso. Para que dos jobs corriendo a la vez (Tier 1, Tier 2...) no le
manden lo mismo dos veces, el cursor se "reclama" ANTES de enviar con un
UPDATE condicional (solo uno gana). Si un envio falla por un error
transitorio, el cursor se devuelve justo antes de ese evento y el proximo
job lo reintenta. Si la persona bloqueo el bot, se la pausa.
"""
import time

import catchup
import photos
from matching import matches
from notify import format_listing_message


def deliver_pending(db, tg, sleep=time.sleep, batch=500):
    stats = {"usuarios": 0, "enviados": 0, "pausados": 0, "reintentos": 0}
    users = db.active_users()
    stats["usuarios"] = len(users)
    if not users:
        return stats

    events = db.events_after(min(u["cursor_event_id"] for u in users), batch)
    if not events:
        return stats

    for u in users:
        mine = [e for e in events if e["id"] > u["cursor_event_id"]]
        if not mine:
            continue
        sent_here = 0
        claimed = mine[-1]["id"]
        if not db.claim(u["id"], u["cursor_event_id"], claimed):
            continue  # otro job ya se encargo de este usuario
        for e in mine:
            if not matches(u["filters"], e["listing"], e["kind"]):
                continue
            text = format_listing_message(e["listing"], e["kind"], e.get("prev_price"))
            buttons = [[("👍 Útil", f"v:up:{e['id']}"), ("👎 No me sirve", f"v:dn:{e['id']}")]]
            kw = {"photo_url": photo} if (photo := photos.photo_for(e["listing"])) else {}
            res = tg.send(u["telegram_chat_id"], text, buttons=buttons,
                          preview_url=e["listing"].get("url"), **kw)
            if res == "ok":
                try:
                    if catchup.vistos(db, u["id"]) is not None:
                        catchup.marcar(db, u["id"], [e["listing"].get("url")])
                except Exception as ex:
                    print(f"[notify] no pude registrar el aviso: {type(ex).__name__}")
                stats["enviados"] += 1
                sent_here += 1
                sleep(0.05)
            elif res == "blocked":
                db.set_status(u["id"], "paused")
                stats["pausados"] += 1
                break
            else:
                db.release(u["id"], claimed, e["id"] - 1)
                stats["reintentos"] += 1
                break
        db.bump_sent(u["id"], "alerts_sent", sent_here)
    return stats
