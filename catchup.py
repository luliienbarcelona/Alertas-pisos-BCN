# -*- coding: utf-8 -*-
"""
Pisos "de rezago": publicados hace mas de 24 h, siguen en la web de origen (el scraper los vio en su ultima
pasada), encajan con TODOS los filtros de una persona y nunca se los mandamos. Pasa con lo que entro en silencio
(fuente nueva, portales) o con lo que no entro en los 20 del primer resumen.

Se registra por persona lo que ya recibio (kv "vistos_<id>": hashes cortos de links). La primera vez se arma con
lo que se sabe: lo que voto, lo que le llego como aviso desde que conecto Telegram y todo lo que ya estaba publicado
al conectar y le encajaba (el primer resumen mostro 20: por las dudas no se repite ninguno). Se manda de a poco: maximo 5 por vuelta y 10 por dia, entre las 9 y las 21 h de Barcelona.
"""
import hashlib
from datetime import datetime, timedelta, timezone

import photos
from matching import matches
from notify import format_listing_message

MAX_POR_VUELTA = 5
MAX_POR_DIA = 10
HORAS = range(9, 21)
MIN_EDAD = timedelta(hours=24)
TOPE_REGISTRO = 4000


def _h(url):
    return hashlib.sha1((url or "").encode()).hexdigest()[:8]


def vistos(db, user_id):
    raw = db.kv_get(f"vistos_{user_id}")
    return None if raw is None else set(str(raw).split())


def marcar(db, user_id, urls):
    cur = vistos(db, user_id) or set()
    new = [_h(u) for u in urls if u]
    if not new:
        return
    lst = list(dict.fromkeys(list(cur) + new))[-TOPE_REGISTRO:]
    db.kv_set(f"vistos_{user_id}", " ".join(lst) or "-")


def _ts(s):
    if isinstance(s, datetime):
        return s
    return datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def sembrar(db, user, activos):
    """Primera vez: que ya vio esta persona (aproximado, a favor de NO repetir)."""
    urls = [u for u, _ in db.votes_of(user["id"])]
    linked = user.get("linked_at")
    if linked:
        urls += db.delivered_urls_since(linked)
        mine = [l for l in activos if l.get("first_seen_at") and _ts(l["first_seen_at"]) <= _ts(linked)
                and matches(user.get("filters"), l, "new")]
        urls += [l["url"] for l in mine]     # todo lo que ya estaba al conectar: pudo llegar en el primer resumen
    marcar(db, user["id"], urls)
    if db.kv_get(f"vistos_{user['id']}") is None:
        db.kv_set(f"vistos_{user['id']}", "-")


def _cupo_dia(db, uid, now_local):
    raw = db.kv_get(f"rezago_dia_{uid}") or ""
    day, _, n = raw.partition(":")
    return int(n or 0) if day == now_local.strftime("%Y-%m-%d") else 0


def enviar_rezago(db, tg, users, now=None, activos=None, sleep=lambda s: None):
    """Manda a cada persona activa algunos pisos viejos que encajan y nunca vio. Devuelve cuantos mando."""
    from zoneinfo import ZoneInfo
    now = now or datetime.now(timezone.utc)
    local = now.astimezone(ZoneInfo("Europe/Madrid"))
    if local.hour not in HORAS:
        return 0
    total = 0
    for u in users:
        if u.get("is_test") or u.get("status") != "active" or u.get("telegram_chat_id") is None:
            continue
        if activos is None:
            activos = db.active_listings()
        if vistos(db, u["id"]) is None:
            sembrar(db, u, activos)
        seen = vistos(db, u["id"]) or set()
        hoy = _cupo_dia(db, u["id"], local)
        libres = min(MAX_POR_VUELTA, MAX_POR_DIA - hoy)
        if libres <= 0:
            continue
        cand = [l for l in activos
                if l.get("first_seen_at") and now - _ts(l["first_seen_at"]) > MIN_EDAD
                and _h(l.get("url")) not in seen and matches(u.get("filters"), l, "new")][:libres]
        enviados = []
        for l in cand:
            kw = {"photo_url": p} if (p := photos.photo_for(l)) else {}
            res = tg.send(u["telegram_chat_id"], format_listing_message(l, "available"), preview_url=l.get("url"),
                          buttons=[[("👍 Útil", "v:up:0"), ("👎 No me sirve", "v:dn:0")]], **kw)
            if res == "blocked":
                db.set_status(u["id"], "paused")
                break
            if res != "ok":
                break
            enviados.append(l["url"])
            sleep(0.1)
        if enviados:
            marcar(db, u["id"], enviados)
            db.kv_set(f"rezago_dia_{u['id']}", f"{local.strftime('%Y-%m-%d')}:{hoy + len(enviados)}")
            db.bump_sent(u["id"], "alerts_sent", len(enviados))
            total += len(enviados)
    return total
