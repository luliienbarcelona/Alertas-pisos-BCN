# -*- coding: utf-8 -*-
"""
Control semanal: quien publica alquileres de larga estancia en Barcelona en Fotocasa y que parte de eso
NO estamos leyendo en su web (descartadas o fuera de la lista). Le avisa a la admin por Telegram.
"""
import collections
import html
import json
import os
import re
import time
import unicodedata

import requests

from config import REQUEST_HEADERS, TELEGRAM_BOT_TOKEN
from sources.fotocasa import URL, _page_items
from tg import Telegram

PAGES = 30
IGNORAR = ("housinganywhere", "particular")


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)


def estado(alias, registro):
    n = norm(alias)
    for a in registro:
        nm, dm = norm(a["name"]), norm(a["domain"].split(".")[0])
        if n and (n in nm or nm in n or n in dm or (len(dm) > 4 and dm in n)):
            return "activa" if a.get("active") else "descartada"
    return "no_esta"


def leer_anunciantes(pages=PAGES):
    cnt, total = collections.Counter(), 0
    for page in range(1, pages + 1):
        try:
            r = requests.get(URL + (f"/{page}" if page > 1 else "") + "?sortType=publicationDate", headers=REQUEST_HEADERS, timeout=30)
            items = _page_items(r.text)
        except Exception as e:
            print("pagina", page, type(e).__name__)
            break
        if not items:
            break
        for it in items:
            if it.get("isTemporaryRental") or "IS_TEMPORARY" in (it.get("dynamicFeatures") or []):
                continue
            if it.get("clientType") == "particular":
                continue
            total += 1
            cnt[it.get("clientAlias") or "?"] += 1
        time.sleep(1.2)
    return cnt, total


def build(cnt, total, registro):
    grupos = {"activa": [], "descartada": [], "no_esta": []}
    for alias, n in cnt.most_common():
        if any(x in norm(alias) for x in IGNORAR):
            continue
        grupos[estado(alias, registro)].append((alias, n))
    cubiertos = sum(n for a, n in grupos["activa"])
    lines = ["🏢 <b>Control semanal de inmobiliarias</b>",
             f"Fotocasa, {total} anuncios de larga estancia recientes ({sum(len(g) for g in grupos.values())} inmobiliarias, sin HousingAnywhere ni particulares).", ""]
    def bloque(titulo, lst, minimo):
        sel = [(a, n) for a, n in lst if n >= minimo][:8]
        if sel:
            lines.append(titulo)
            lines.extend(f"• {html.escape(a)}: {n}" for a, n in sel)
            lines.append("")
    bloque("⚠️ <b>Descartadas que sí publican</b> (candidatas a un lector propio):", grupos["descartada"], 2)
    bloque("🆕 <b>Fuera de la lista y con más anuncios</b>:", grupos["no_esta"], 3)
    lines.append(f"✅ Ya leemos su web: {len(grupos['activa'])} inmobiliarias, {cubiertos} anuncios.")
    return "\n".join(lines)


def main():
    registro = json.load(open("agencies.json"))
    cnt, total = leer_anunciantes()
    if total == 0:
        print("Fotocasa no devolvio anuncios: no mando nada.")
        return
    text = build(cnt, total, registro)
    print(text)
    Telegram(TELEGRAM_BOT_TOKEN).send(os.environ["TELEGRAM_CHAT_ID"], text)


if __name__ == "__main__":
    main()
