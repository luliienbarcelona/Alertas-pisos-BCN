# -*- coding: utf-8 -*-
"""Resumen diario para la admin, por Telegram: gente, lista de espera, feedback nuevo,
pisos nuevos, avisos enviados, visitas y cosas que merecen atencion. Solo cuenta ultimas 24 h."""
import html
import os
from collections import Counter
from datetime import datetime, timedelta, timezone

from db import SupabaseDB
from tg import Telegram

MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def _ts(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def _top(counter, n=4):
    return ", ".join(f"{html.escape(str(k or 'directo'))} {v}" for k, v in counter.most_common(n))


def collect(db, now):
    since = (now - timedelta(hours=24)).isoformat()
    g = lambda table, **p: db._req("GET", table, p)
    return {
        "now": now,
        "users": g("users", select="id,name,status,is_test,telegram_chat_id,linked_at,created_at,alerts_sent,backlog_sent"),
        "waitlist": g("waitlist", select="id,source_tag,created_at,invited"),
        "feedback": g("feedback", select="id,user_id,kind,message,created_at", created_at=f"gte.{since}", order="id.asc"),
        "events": g("events", select="id,kind,listing_key,silent", created_at=f"gte.{since}", silent="eq.false"),
        "new_listings": g("listings", select="key,source,hidden_reason", first_seen_at=f"gte.{since}"),
        "visits": g("visits", select="event,source_tag", created_at=f"gte.{since}", limit="5000"),
        "active": db.active_listings(),
        "heartbeat": db.kv_get("heartbeat"),
        "prev_sent": db.kv_get("daily_sent_total"),
    }


def build(d):
    now = d["now"]
    day = f"{DIAS[now.weekday()]} {now.day} {MESES[now.month - 1]}"
    users = [u for u in d["users"] if not u.get("is_test")]
    since = now - timedelta(hours=24)
    by_id = {u["id"]: u for u in d["users"]}
    linked = [u for u in users if u.get("telegram_chat_id") is not None]
    new_linked = [u for u in linked if u.get("linked_at") and _ts(u["linked_at"]) >= since]
    stuck = [u for u in users if u.get("telegram_chat_id") is None and u.get("created_at")
             and now - _ts(u["created_at"]) > timedelta(hours=48)]
    lines = [f"☀️ <b>Resumen del día</b> ({day})", ""]

    lines.append(f"👥 <b>Personas:</b> {len(users)} en la beta, {len(linked)} con Telegram conectado "
                 f"({sum(1 for u in users if u.get('status') == 'active')} activas, "
                 f"{sum(1 for u in users if u.get('status') == 'paused')} pausadas)")
    if new_linked:
        lines.append(f"   +{len(new_linked)} conectaron Telegram en las últimas 24 h")
    if stuck:
        lines.append(f"   ⚠️ {len(stuck)} sin conectar Telegram hace más de 48 h")

    wl = [w for w in d["waitlist"] if not w.get("invited")]
    wl_new = [w for w in wl if w.get("created_at") and _ts(w["created_at"]) >= since]
    lines.append(f"⏳ <b>Lista de espera:</b> {len(wl)}" + (f" (+{len(wl_new)} nuevas: {_top(Counter(w.get('source_tag') for w in wl_new))})" if wl_new else " (sin nuevas)"))

    fb = [f for f in d["feedback"] if not by_id.get(f["user_id"], {}).get("is_test")]
    up = sum(1 for f in fb if f["kind"] == "vote_up")
    down = sum(1 for f in fb if f["kind"] == "vote_down")
    texts = [f for f in fb if f["kind"] == "text"]
    lines.append(f"💬 <b>Feedback nuevo:</b> 👍 {up}  👎 {down}  ✍️ {len(texts)} comentario{'s' if len(texts) != 1 else ''}")
    if down:
        who = Counter(by_id.get(f["user_id"], {}).get("name") or f"#{f['user_id']}" for f in fb if f["kind"] == "vote_down")
        lines.append(f"   👎 de: {_top(who)}")
        from telegram_link import REASONS
        rs = Counter(REASONS.get((f.get("message") or "").split("|")[0], ("", "?"))[1] for f in fb if f["kind"] == "vote_reason")
        if rs:
            lines.append(f"   Motivos: {_top(rs, 6)}")
        for f in fb:
            parts = (f.get("message") or "").split("|", 2)
            if f["kind"] == "vote_reason" and parts[0] == "o" and len(parts) == 3 and parts[2].strip():
                n = by_id.get(f["user_id"], {}).get("name") or f"#{f['user_id']}"
                lines.append(f"   «{html.escape(parts[2][:200])}» ({html.escape(n)}, otro motivo)")
    for f in texts[:5]:
        n = by_id.get(f["user_id"], {}).get("name") or f"#{f['user_id']}"
        lines.append(f"   «{html.escape((f.get('message') or '')[:200])}» ({html.escape(n)})")
    if len(texts) > 5:
        lines.append(f"   y {len(texts) - 5} más")

    vis_new = [l for l in d["new_listings"] if not l.get("hidden_reason")]
    drops = sum(1 for e in d["events"] if e["kind"] == "price_drop")
    lines.append(f"🏠 <b>Pisos:</b> {len(vis_new)} nuevos en 24 h" + (f" ({_top(Counter(l['source'] for l in vis_new))})" if vis_new else "")
                 + f", {drops} bajada{'s' if drops != 1 else ''} de precio, {len(d['active'])} activos ahora")

    total_sent = sum(int(u.get("alerts_sent") or 0) + int(u.get("backlog_sent") or 0) for u in users)
    if d.get("prev_sent") is not None:
        lines.append(f"📨 <b>Avisos enviados:</b> {max(0, total_sent - int(d['prev_sent']))} en 24 h ({total_sent} en total)")
    else:
        lines.append(f"📨 <b>Avisos enviados:</b> {total_sent} en total")

    ev = Counter(v["event"] for v in d["visits"])
    jo = Counter(v.get("source_tag") for v in d["visits"] if v["event"] == "waitlist_join")
    lines.append(f"📈 <b>Visitas:</b> {ev.get('landing_view', 0)} a la página, {ev.get('waitlist_join', 0)} anotadas"
                 + (f" ({_top(jo)})" if jo else ""))

    avisos = []
    if d["heartbeat"]:
        mins = int((now - _ts(d["heartbeat"])).total_seconds() // 60)
        if mins > 25:
            avisos.append(f"el scraper rápido no da señales hace {mins} min")
    else:
        avisos.append("no hay latido del scraper")
    if not d["active"]:
        avisos.append("no hay ningún piso activo")
    if stuck:
        avisos.append("decidir qué hacer con las cuentas sin Telegram (pausar o borrar) y sumar gente de la lista de espera")
    lines.append("")
    lines.append("✅ Todo en orden." if not avisos else "⚠️ <b>Para mirar:</b>\n" + "\n".join(f"• {html.escape(a)}" for a in avisos))
    return "\n".join(lines), total_sent


HORA_ENVIO = (8, 30)   # hora de Barcelona


def _hoy_bcn(now):
    from zoneinfo import ZoneInfo
    return now.astimezone(ZoneInfo("Europe/Madrid"))


def send_daily(db, tg, admin_chat, now=None, force=False):
    """Manda el resumen una sola vez por dia (marca en kv). Devuelve True si lo mando.
    Lo usan el workflow programado y el bot, que corre todo el dia: el que llegue primero lo manda."""
    now = now or datetime.now(timezone.utc)
    local = _hoy_bcn(now)
    day = local.date().isoformat()
    if not force:
        if (local.hour, local.minute) < HORA_ENVIO or db.kv_get("daily_summary_date") == day:
            return False
    text, total = build(collect(db, now))
    print(text)
    res = tg.send(admin_chat, text)
    if res != "ok":
        raise RuntimeError(f"no se pudo enviar el resumen: {res}")
    db.kv_set("daily_sent_total", total)
    db.kv_set("daily_summary_date", day)
    return True


def main():
    from config import TELEGRAM_BOT_TOKEN
    db = SupabaseDB(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    force = os.environ.get("DAILY_FORCE") == "1"
    if not send_daily(db, Telegram(TELEGRAM_BOT_TOKEN), os.environ["TELEGRAM_CHAT_ID"], force=force):
        print("El resumen de hoy ya salio (o todavia no es la hora).")


if __name__ == "__main__":
    main()
