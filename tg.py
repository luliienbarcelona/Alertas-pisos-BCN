# -*- coding: utf-8 -*-
"""Cliente minimo de la API de Telegram (solo lo que usamos)."""
import time

import requests


class Telegram:
    def __init__(self, token, session=None, sleep=time.sleep):
        self.token = token
        self.http = session or requests.Session()
        self.sleep = sleep

    def _url(self, method):
        return f"https://api.telegram.org/bot{self.token}/{method}"

    def send(self, chat_id, text, preview=False, buttons=None, preview_url=None, photo_url=None):
        """Devuelve "ok", "blocked" (la persona bloqueo el bot o borro el
        chat: hay que pausarla) o "retry" (error transitorio)."""
        if photo_url and len(text) <= 1000:  # foto con el aviso de pie; si falla, cae al mensaje normal
            pp = {"chat_id": chat_id, "photo": photo_url, "caption": text, "parse_mode": "HTML"}
            if buttons:
                pp["reply_markup"] = {"inline_keyboard": [
                    [{"text": a, "callback_data": b} for a, b in row] for row in buttons]}
            try:
                resp = self.http.post(self._url("sendPhoto"), json=pp, timeout=20)
                if resp.status_code == 200:
                    return "ok"
                if resp.status_code == 403:
                    return "blocked"
                print(f"[tg] sendPhoto {resp.status_code}: {resp.text[:150]}")
            except requests.RequestException as e:
                print(f"[tg] sendPhoto error de red: {e}")
        payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                   "disable_web_page_preview": not preview}
        if preview_url:  # vista previa (con la foto del anuncio) de ESTE link, no del primero que aparezca
            payload.pop("disable_web_page_preview")
            payload["link_preview_options"] = {"url": preview_url, "prefer_large_media": True,
                                               "show_above_text": True}
        if buttons:  # [[(texto, callback_data), ...], ...]
            payload["reply_markup"] = {"inline_keyboard": [
                [{"text": a, "callback_data": b} for a, b in row] for row in buttons]}
        for attempt in range(2):
            try:
                resp = self.http.post(self._url("sendMessage"), json=payload, timeout=15)
            except requests.RequestException as e:
                print(f"[tg] error de red: {e}")
                return "retry"
            if resp.status_code == 200:
                return "ok"
            if resp.status_code == 403:
                return "blocked"
            if resp.status_code == 400 and "chat not found" in resp.text.lower():
                return "blocked"
            if resp.status_code == 429 and attempt == 0:
                try:
                    wait = int(resp.json().get("parameters", {}).get("retry_after", 2))
                except Exception:
                    wait = 2
                self.sleep(min(wait, 30))
                continue
            print(f"[tg] sendMessage {resp.status_code}: {resp.text[:200]}")
            return "retry"
        return "retry"

    def get_updates(self, offset=0, poll=0):
        """poll > 0: espera hasta `poll` segundos a que llegue algo (long polling): la respuesta es inmediata
        apenas alguien toca un boton o escribe."""
        resp = self.http.get(self._url("getUpdates"),
                             params={"offset": offset, "timeout": poll, "allowed_updates": '["message", "callback_query"]'},
                             timeout=20 + poll)
        resp.raise_for_status()
        return resp.json().get("result", [])

    def edit_buttons(self, chat_id, message_id, buttons):
        """Cambia los botones de un mensaje ya enviado (para marcar el voto elegido)."""
        try:
            self.http.post(self._url("editMessageReplyMarkup"), json={
                "chat_id": chat_id, "message_id": message_id,
                "reply_markup": {"inline_keyboard": [
                    [{"text": a, "callback_data": b} for a, b in row] for row in buttons]}}, timeout=15)
        except requests.RequestException as e:
            print(f"[tg] editMessageReplyMarkup: {e}")

    def answer_callback(self, callback_id, text=""):
        """Cierra el "cargando" del boton y muestra un aviso chico."""
        try:
            self.http.post(self._url("answerCallbackQuery"),
                           json={"callback_query_id": callback_id, "text": text}, timeout=15)
        except requests.RequestException as e:
            print(f"[tg] answerCallbackQuery: {e}")
