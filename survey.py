# -*- coding: utf-8 -*-
"""Encuesta corta: a los N dias de haber conectado Telegram, el bot le pide opinion a cada persona."""

SURVEY_DAYS = 7

SURVEY_TEXT = (
    "Hola {first}! 👋 Hace una semana que usás Alerta de pisos BCN. Como es gratis a cambio de "
    "tu opinión, me ayudás muchísimo si me contestás acá mismo, en un solo mensaje:\n\n"
    "1. ¿Te sirvió? ¿Llegaste a escribirle a alguna inmobiliaria por un aviso?\n"
    "2. ¿Qué te falta o qué cambiarías?\n"
    "3. Del 0 al 10, ¿cuánto lo recomendarías a una amiga?\n\n"
    "Escribí tu respuesta como mensaje común (no hace falta ningún comando). Gracias!"
)


def send_surveys(db, tg, days=SURVEY_DAYS):
    """Manda la encuesta a quien ya cumplio `days` dias. Devuelve cuantas mando."""
    n = 0
    for u in db.users_due_survey(days):
        first = (u.get("name") or "").strip().split(" ")[0] or "hola"
        res = tg.send(u["telegram_chat_id"], SURVEY_TEXT.format(first=first))
        if res == "ok":
            db.mark_survey_sent(u["id"])
            n += 1
        elif res == "blocked":
            db.mark_survey_sent(u["id"])  # no insistir
    return n
