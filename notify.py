# -*- coding: utf-8 -*-
import html
from datetime import datetime, timezone

import requests

from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID


def send_telegram_message(text: str):
    """Mensaje al ADMIN (TELEGRAM_CHAT_ID): alertas de salud de las fuentes.
    Los avisos de pisos a cada usuario salen por notify_users.py."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("[notify] Falta TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID, no se puede notificar.")
        print(text)
        return

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }
    try:
        resp = requests.post(url, json=payload, timeout=15)
        resp.raise_for_status()
    except requests.RequestException as e:
        print(f"[notify] Error enviando a Telegram: {e}")


_RENTAL_TYPE_TXT = {
    "long_term": "Larga estancia",
    "short_term": "Corto plazo",
    "unknown": "⚠️ Desconocido",
}

_PETS_TXT = {
    "allowed": "Sí se aceptan",
    "unspecified": "No especificado",
    "rejected": "No se aceptan",
}


def _detected_txt(listing, kind, now=None):
    """'Detectado hace 3 min' (aviso nuevo) o 'Visto por primera vez hace 2 días' (disponible ahora).
    first_seen_at es cuando lo vio nuestro scraper por primera vez, no cuando lo publicaron."""
    if kind not in ("new", "available") or not listing.get("first_seen_at"):
        return None
    try:
        seen = datetime.fromisoformat(str(listing["first_seen_at"]).replace("Z", "+00:00"))
    except ValueError:
        return None
    mins = max(1, int(((now or datetime.now(timezone.utc)) - seen).total_seconds() // 60))
    if mins < 60:
        ago = f"{mins} min"
    elif mins < 60 * 24:
        ago = f"{mins // 60} h"
    else:
        d = mins // (60 * 24)
        ago = f"{d} día" + ("s" if d != 1 else "")
    return f"⏱ Detectado hace {ago}" if kind == "new" else f"⏱ Lo vi por primera vez hace {ago}"


def format_listing_message(listing: dict, kind: str = "new", prev_price=None, now=None) -> str:
    """Mensaje para un usuario. listing viene de la tabla listings.
    kind: "new" (piso nuevo) o "price_drop" (bajó de precio)."""
    zone = listing.get("barrio") or listing.get("zone") or "?"
    district = listing.get("district")
    place = f"{zone} ({district})" if district and district != zone else zone
    price = listing.get("price")
    price_txt = f"{price:.0f}€/mes" if price is not None else "⚠️ Desconocido"
    if kind == "price_drop" and prev_price:
        price_txt = f"{price:.0f}€/mes (antes {prev_price:.0f}€)"
    m2 = listing.get("m2")
    m2_txt = f"{m2:.0f}m²" if m2 is not None else "⚠️ Desconocido"
    beds = listing.get("beds")
    rental_type = _RENTAL_TYPE_TXT.get(listing.get("rental_type", "unknown"), "⚠️ Desconocido")
    source = html.escape(str(listing.get("source") or "?"))
    url = html.escape(str(listing.get("url") or ""), quote=True)

    header = {"new": "🚨 <b>NUEVO PISO</b>", "available": "🏠 <b>DISPONIBLE AHORA</b>"}.get(
        kind, "💸 <b>BAJÓ DE PRECIO</b>")

    age = _detected_txt(listing, kind, now)
    lines = [header] + ([age] if age else []) + ["", f"📍 {html.escape(place)}", f"💰 {price_txt}", f"📐 {m2_txt}"]
    if beds:
        lines.append(f"🛏 {beds} hab.")
    if listing.get("rental_type") in ("long_term", "short_term"):   # si no se sabe, no se muestra una linea vacia
        lines.append(f"🏠 {rental_type}")
    pets = listing.get("pets_status", "unspecified")
    if pets in ("allowed", "rejected"):
        lines.append(f"🐶 Mascotas: {_PETS_TXT[pets]}")
    adv = (listing.get("advertiser") or "").strip()
    if adv and adv.lower() != str(listing.get("source") or "").lower():
        lines.append(f"🏢 {source} · anuncia: {html.escape(adv)}")
    else:
        lines.append(f"🏢 {source}")
    lines.append("")
    lines.append(f"🔗 {url}")

    if listing.get("needs_review"):
        lines.append("\n⚠️ Revisar a mano (no se pudo confirmar precio o m²)")

    return "\n".join(lines)


def alert_buttons(event_id, voted=None):
    """Botones de un aviso: 👍/👎 y, abajo, 🚩 para marcar un posible fraude. `voted` = "up", "dn" o "sc" marca el elegido."""
    return [[("✅ 👍 Útil" if voted == "up" else "👍 Útil", f"v:up:{event_id}"),
             ("✅ 👎 No me sirve" if voted == "dn" else "👎 No me sirve", f"v:dn:{event_id}")],
            [("✉️ Escribirle", f"w:{event_id}"),
             ("✅ 🚩 Marcado" if voted == "sc" else "🚩 Parece estafa", f"v:sc:{event_id}")]]
