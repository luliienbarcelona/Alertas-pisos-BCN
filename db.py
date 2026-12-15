# -*- coding: utf-8 -*-
"""
Acceso a la base para usuarios, eventos y estado del bot.

SupabaseDB habla con la API REST de Supabase (PostgREST) con la service key.
MemoryDB es una version en memoria con la misma interfaz, para los tests.
"""
import copy
from datetime import datetime, timedelta, timezone
import secrets

import requests


def project_url(url):
    """Deja solo https://xxxx.supabase.co aunque se haya pegado con /rest/v1, con barra final o con espacios."""
    from urllib.parse import urlsplit
    parts = urlsplit((url or "").strip())
    if not parts.scheme or not parts.netloc:
        raise ValueError("SUPABASE_URL no es una dirección válida (tiene que ser como https://xxxx.supabase.co)")
    return f"{parts.scheme}://{parts.netloc}"


def auth_headers(key):
    """Las claves nuevas de Supabase (sb_secret_..., sb_publishable_...) viajan
    solo en el header apikey; las viejas (JWT) tambien en Authorization."""
    if key.startswith("sb_"):
        return {"apikey": key}
    return {"apikey": key, "Authorization": f"Bearer {key}"}


def new_code():
    # Codigo de invitacion corto y facil de tipear (sin 0/O/1/l/I).
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return "".join(secrets.choice(alphabet) for _ in range(8))


def new_token():
    return secrets.token_urlsafe(12)  # 16 caracteres, valido como payload de /start


class SupabaseDB:
    def __init__(self, url, service_key, session=None):
        self.base = project_url(url) + "/rest/v1"
        self.http = session or requests.Session()
        self.headers = {**auth_headers(service_key), "Content-Type": "application/json"}

    def _req(self, method, table, params=None, body=None, prefer=None):
        headers = dict(self.headers)
        if prefer:
            headers["Prefer"] = prefer
        resp = self.http.request(method, f"{self.base}/{table}", params=params,
                                 json=body, headers=headers, timeout=30)
        if resp.status_code >= 300:
            raise RuntimeError(f"Supabase {method} {table}: {resp.status_code} {resp.text[:300]}")
        return resp.json() if resp.text else []

    # --- reparto de avisos ---
    def active_users(self):
        return self._req("GET", "users", {
            "select": "id,name,filters,telegram_chat_id,cursor_event_id",
            "status": "eq.active", "telegram_chat_id": "not.is.null"})

    def events_after(self, min_id, limit=500):
        rows = self._req("GET", "events", {
            "select": "id,kind,price,prev_price,listing:listings(*)",
            "id": f"gt.{min_id}", "silent": "eq.false",
            "order": "id.asc", "limit": str(limit)})
        return [r for r in rows if r.get("listing")]

    def claim(self, user_id, old_cursor, new_cursor):
        rows = self._req("PATCH", "users",
                         {"id": f"eq.{user_id}", "cursor_event_id": f"eq.{old_cursor}"},
                         {"cursor_event_id": new_cursor}, prefer="return=representation")
        return len(rows) == 1

    def release(self, user_id, claimed_cursor, back_to):
        self._req("PATCH", "users",
                  {"id": f"eq.{user_id}", "cursor_event_id": f"eq.{claimed_cursor}"},
                  {"cursor_event_id": back_to})

    def users_basic(self):
        return self._req("GET", "users", {"select": "id,name,status,is_test,telegram_chat_id,created_at,filters,linked_at"})

    def set_status(self, user_id, status):
        self._req("PATCH", "users", {"id": f"eq.{user_id}"}, {"status": status})

    def max_event_id(self):
        rows = self._req("GET", "events", {"select": "id", "order": "id.desc", "limit": "1"})
        return rows[0]["id"] if rows else 0

    def active_listings(self):
        """Anuncios visibles que siguen publicados: los que el scraper vio en su ultima pasada
        por esa inmobiliaria (no se pierde ninguno por una fuente que falla: se compara contra
        lo ultimo que vio de esa misma fuente) y en las ultimas 48 h. Mas nuevos primero."""
        rows = self._req("GET", "listings", {"select": "*", "hidden_reason": "is.null",
                                             "order": "first_seen_at.desc", "limit": "3000"})
        return _only_active(rows)

    def delivered_urls_since(self, since):
        """Links de los avisos reales (no silenciosos) generados desde `since`: lo que pudo llegarle a alguien conectada."""
        rows = self._req("GET", "events", {"select": "listing_key", "silent": "eq.false",
                                           "created_at": f"gte.{since}", "limit": "5000"})
        return [r["listing_key"] for r in rows if r.get("listing_key")]

    # --- vinculo con Telegram ---
    def user_by_link_token(self, token):
        rows = self._req("GET", "users", {"select": "*", "link_token": f"eq.{token}"})
        return rows[0] if rows else None

    def user_by_chat(self, chat_id):
        rows = self._req("GET", "users", {"select": "*", "telegram_chat_id": f"eq.{chat_id}"})
        return rows[0] if rows else None

    def link_user(self, user_id, chat_id, cursor, first=False):
        # un chat solo puede estar en una cuenta: si ya estaba en otra, se la suelta
        self._req("PATCH", "users", {"telegram_chat_id": f"eq.{chat_id}", "id": f"neq.{user_id}"},
                  {"telegram_chat_id": None})
        body = {"telegram_chat_id": chat_id, "cursor_event_id": cursor, "status": "active"}
        if first:
            body["linked_at"] = datetime.now(timezone.utc).isoformat()
        self._req("PATCH", "users", {"id": f"eq.{user_id}"}, body)

    # --- feedback ---
    def add_feedback(self, user_id, kind, message=None, event_id=None):
        self._req("POST", "feedback", None, {"user_id": user_id, "kind": kind, "message": message,
                                             "event_id": event_id}, prefer="return=minimal")

    def votes_of(self, user_id):
        """Votos de una persona: lista de (kind, url del piso), el ultimo voto por piso."""
        rows = self._req("GET", "feedback", {"select": "kind,message,id", "user_id": f"eq.{user_id}",
                                             "kind": "in.(vote_up,vote_down)", "order": "id.asc"})
        last = {}
        for r in rows:
            if r.get("message"):
                last[r["message"]] = r["kind"]
        return list(last.items())[::-1]   # [(url, kind)] los mas recientes primero

    def reason_count(self, user_id, code):
        """Cuantas veces esta persona marco ese motivo en un 👎."""
        rows = self._req("GET", "feedback", {"select": "id", "user_id": f"eq.{user_id}", "kind": "eq.vote_reason",
                                             "message": f"like.{code}|*"})
        return len(rows)

    def scam_reporters(self, url):
        """Ids de las personas que marcaron ese piso como estafa."""
        rows = self._req("GET", "feedback", {"select": "user_id", "kind": "eq.vote_reason", "message": f"eq.e|{url}"})
        return {r["user_id"] for r in rows}

    def hide_by_url(self, url, reason):
        self._req("PATCH", "listings", {"url": f"eq.{url}"}, {"hidden_reason": reason})
        return True

    def clear_vote(self, user_id, event_id, message):
        """Borra el voto previo de esa persona sobre ese piso (para que cambiar de opinion no cuente doble)."""
        params = {"user_id": f"eq.{user_id}", "kind": "in.(vote_up,vote_down)", "event_id": f"eq.{event_id}",
                  "message": f"eq.{message}" if message else "is.null"}
        self._req("DELETE", "feedback", params)

    def bump_sent(self, user_id, field, n):
        """Suma n al contador de pisos enviados (alerts_sent / backlog_sent). Nunca frena el envio."""
        if field not in ("alerts_sent", "backlog_sent") or n <= 0:
            return
        try:
            rows = self._req("GET", "users", {"select": field, "id": f"eq.{user_id}"})
            if rows:
                self._req("PATCH", "users", {"id": f"eq.{user_id}"}, {field: int(rows[0].get(field) or 0) + n})
        except Exception as e:
            print(f"[db] no pude contar los pisos enviados ({field}): {e}")

    def users_report(self):
        users = self._req("GET", "users", {"select": "id,name,email,source_tag,status,telegram_chat_id,"
                                                      "alerts_sent,backlog_sent,filters_saved_at,is_test", "order": "id"})
        votes = self._req("GET", "feedback", {"select": "user_id,kind"})
        return _report(users, votes)

    def reset_beta(self):
        """Borra lista de espera, cuentas (y su feedback, en cascada) y visitas. No toca pisos ni eventos."""
        self._req("DELETE", "waitlist", {"id": "gt.0"})
        self._req("DELETE", "users", {"id": "gt.0", "is_test": "eq.false"})
        self._req("DELETE", "visits", {"id": "gt.0"})

    def set_test_by_email(self, email, flag):
        """Marca (o desmarca) como cuenta de prueba las cuentas de ese mail. Devuelve cuantas cambio."""
        email = (email or "").strip().lower()
        users = [u for u in self._req("GET", "users", {"select": "id,email", "email": f"ilike.{email}"})
                 if (u.get("email") or "").strip().lower() == email]
        for u in users:
            self._req("PATCH", "users", {"id": f"eq.{u['id']}"}, {"is_test": bool(flag)})
        return len(users)

    def feedback_summary(self):
        tests = {u["id"] for u in self._req("GET", "users", {"select": "id", "is_test": "eq.true"})}
        rows = [r for r in self._req("GET", "feedback", {"select": "kind,user_id"}) if r.get("user_id") not in tests]
        out = {"votos_utiles": 0, "votos_no_sirve": 0, "comentarios": 0}
        for r in rows:
            out[{"vote_up": "votos_utiles", "vote_down": "votos_no_sirve", "text": "comentarios"}[r["kind"]]] += 1
        return out

    def users_due_survey(self, days):
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        return self._req("GET", "users", {
            "select": "id,name,telegram_chat_id", "status": "eq.active", "survey_sent_at": "is.null",
            "linked_at": f"lt.{cutoff}", "telegram_chat_id": "not.is.null"})

    def mark_survey_sent(self, user_id):
        self._req("PATCH", "users", {"id": f"eq.{user_id}"},
                  {"survey_sent_at": datetime.now(timezone.utc).isoformat()})

    def delete_user(self, user_id):
        # borra tambien la fila de la lista de espera (nombre, mail, lo que buscaba)
        rows = self._req("GET", "users", {"select": "email", "id": f"eq.{user_id}"})
        email = (rows[0].get("email") or "").strip().lower() if rows else ""
        self._req("DELETE", "users", {"id": f"eq.{user_id}"})
        if email:
            for w in self._req("GET", "waitlist", {"select": "id,email", "email": f"ilike.{email}"}):
                if (w.get("email") or "").strip().lower() == email:
                    self._req("DELETE", "waitlist", {"id": f"eq.{w['id']}"})

    def delete_by_email(self, email):
        """Borra todo lo de un mail (cuentas y lista de espera). Devuelve (cuentas, filas de lista)."""
        email = (email or "").strip().lower()
        users = [u for u in self._req("GET", "users", {"select": "id,email", "email": f"ilike.{email}"})
                 if (u.get("email") or "").strip().lower() == email]
        waits = [w for w in self._req("GET", "waitlist", {"select": "id,email", "email": f"ilike.{email}"})
                 if (w.get("email") or "").strip().lower() == email]
        for u in users:
            self._req("DELETE", "users", {"id": f"eq.{u['id']}"})
        for w in waits:
            self._req("DELETE", "waitlist", {"id": f"eq.{w['id']}"})
        return len(users), len(waits)

    def kv_get(self, key):
        rows = self._req("GET", "kv", {"select": "value", "key": f"eq.{key}"})
        return rows[0]["value"] if rows else None

    def kv_set(self, key, value):
        self._req("POST", "kv", None, {"key": key, "value": str(value)},
                  prefer="resolution=merge-duplicates,return=minimal")

    # --- administracion ---
    def waitlist_pending(self, limit=20):
        return self._req("GET", "waitlist", {"select": "id,name,email,looking_for,source_tag,newsletter,created_at",
                                             "invited": "eq.false", "order": "id.asc",
                                             "limit": str(limit)})

    def waitlist_get(self, wid):
        rows = self._req("GET", "waitlist", {"select": "*", "id": f"eq.{wid}"})
        return rows[0] if rows else None

    def stats(self):
        resp = self.http.post(f"{self.base}/rpc/admin_stats", json={}, headers=self.headers, timeout=30)
        if resp.status_code >= 300:
            raise RuntimeError(f"Supabase admin_stats: {resp.status_code} {resp.text[:300]}")
        out = resp.json()
        # Los numeros de personas se calculan aca, asi no dependen de la version de la funcion en Supabase
        # y las cuentas de prueba nunca cuentan.
        try:
            users = self._req("GET", "users", {"select": "status,filters_saved_at,is_test"})
            real = [u for u in users if not u.get("is_test")]
            out.update({
                "invitadas": len(real),
                "con_filtros": sum(1 for u in real if u.get("filters_saved_at")),
                "activas": sum(1 for u in real if u.get("status") == "active"),
                "pausadas": sum(1 for u in real if u.get("status") == "paused"),
                "cuentas_de_prueba": len(users) - len(real),
            })
        except Exception as e:
            print(f"[db] no pude calcular stats de personas: {e}")
        return out

    def create_user(self, name, email, tag, waitlist_id=None, newsletter=False):
        user = {"code": new_code(), "link_token": new_token(), "name": name, "email": email,
                "source_tag": tag, "status": "invited", "filters": {}, "newsletter": newsletter}
        rows = self._req("POST", "users", None, user, prefer="return=representation")
        if waitlist_id is not None:
            self._req("PATCH", "waitlist", {"id": f"eq.{waitlist_id}"}, {"invited": True})
        return rows[0]


def _report(users, votes):
    up, down = {}, {}
    for v in votes:
        d = up if v["kind"] == "vote_up" else down if v["kind"] == "vote_down" else None
        if d is not None:
            d[v["user_id"]] = d.get(v["user_id"], 0) + 1
    return [{"id": u["id"], "name": u.get("name"), "email": u.get("email"), "tag": u.get("source_tag"), "status": u.get("status"),
             "linked": u.get("telegram_chat_id") is not None, "test": bool(u.get("is_test")), "filters": bool(u.get("filters_saved_at") or u.get("filters")),
             "alerts": int(u.get("alerts_sent") or 0), "backlog": int(u.get("backlog_sent") or 0),
             "up": up.get(u["id"], 0), "down": down.get(u["id"], 0)} for u in users]


ACTIVE_WINDOW = timedelta(minutes=15)   # margen entre una pasada y la otra de la misma fuente
ACTIVE_MAX_AGE = timedelta(hours=48)


def _ts(v):
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(v).replace("Z", "+00:00"))


def _only_active(rows):
    now = datetime.now(timezone.utc)
    rows = [r for r in rows if not r.get("hidden_reason") and r.get("last_seen_at")]
    latest = {}
    for r in rows:
        t = _ts(r["last_seen_at"])
        latest[r.get("source")] = max(latest.get(r.get("source")), t) if r.get("source") in latest else t
    return [r for r in rows
            if _ts(r["last_seen_at"]) >= latest[r.get("source")] - ACTIVE_WINDOW
            and now - _ts(r["last_seen_at"]) <= ACTIVE_MAX_AGE]


class MemoryDB:
    """Misma interfaz que SupabaseDB, en memoria."""

    def __init__(self):
        self.users, self.events, self.kv, self.waitlist = {}, [], {}, {}
        self.feedback = []
        self._uid = 0

    def add_user(self, **kw):
        self._uid += 1
        u = {"id": self._uid, "name": "x", "filters": {}, "telegram_chat_id": None,
             "cursor_event_id": 0, "status": "invited", "code": new_code(),
             "link_token": new_token(), "email": None, "source_tag": None}
        u.update(kw)
        self.users[u["id"]] = u
        return u

    def active_listings(self):
        return _only_active(copy.deepcopy(getattr(self, "listings", [])))

    def delivered_urls_since(self, since):
        return [e["listing"].get("url") for e in self.events if not e["silent"] and e["listing"].get("url")]

    def add_event(self, listing, kind="new", price=None, prev_price=None, silent=False):
        eid = len(self.events) + 1
        self.events.append({"id": eid, "kind": kind, "price": price, "prev_price": prev_price,
                            "silent": silent, "listing": listing})
        return eid

    def active_users(self):
        return [copy.deepcopy(u) for u in self.users.values()
                if u["status"] == "active" and u["telegram_chat_id"] is not None]

    def events_after(self, min_id, limit=500):
        return [copy.deepcopy(e) for e in self.events if e["id"] > min_id and not e["silent"]][:limit]

    def claim(self, user_id, old_cursor, new_cursor):
        u = self.users[user_id]
        if u["cursor_event_id"] != old_cursor:
            return False
        u["cursor_event_id"] = new_cursor
        return True

    def release(self, user_id, claimed_cursor, back_to):
        u = self.users[user_id]
        if u["cursor_event_id"] == claimed_cursor:
            u["cursor_event_id"] = back_to

    def users_basic(self):
        return [copy.deepcopy(u) for u in self.users.values()]

    def set_status(self, user_id, status):
        self.users[user_id]["status"] = status

    def max_event_id(self):
        return max((e["id"] for e in self.events), default=0)

    def user_by_link_token(self, token):
        return next((copy.deepcopy(u) for u in self.users.values() if u["link_token"] == token), None)

    def user_by_chat(self, chat_id):
        return next((copy.deepcopy(u) for u in self.users.values() if u["telegram_chat_id"] == chat_id), None)

    def link_user(self, user_id, chat_id, cursor, first=False):
        for uid, u in self.users.items():
            if uid != user_id and u.get("telegram_chat_id") == chat_id:
                u["telegram_chat_id"] = None
        self.users[user_id].update(telegram_chat_id=chat_id, cursor_event_id=cursor, status="active")
        if first:
            self.users[user_id]["linked_at"] = datetime.now(timezone.utc)

    # --- feedback ---
    def add_feedback(self, user_id, kind, message=None, event_id=None):
        self.feedback.append({"user_id": user_id, "kind": kind, "message": message, "event_id": event_id})

    def votes_of(self, user_id):
        last = {}
        for f in self.feedback:
            if f["user_id"] == user_id and f["kind"] in ("vote_up", "vote_down") and f.get("message"):
                last[f["message"]] = f["kind"]
        return list(last.items())[::-1]

    def reason_count(self, user_id, code):
        return sum(1 for f in self.feedback if f["user_id"] == user_id and f["kind"] == "vote_reason"
                   and str(f.get("message") or "").startswith(f"{code}|"))

    def scam_reporters(self, url):
        return {f["user_id"] for f in self.feedback if f["kind"] == "vote_reason" and f.get("message") == f"e|{url}"}

    def hide_by_url(self, url, reason):
        for l in getattr(self, "listings", []):
            if l.get("url") == url:
                l["hidden_reason"] = reason
        return True

    def clear_vote(self, user_id, event_id, message):
        self.feedback = [f for f in self.feedback if not (
            f["user_id"] == user_id and f["kind"] in ("vote_up", "vote_down")
            and f["event_id"] == event_id and f["message"] == message)]

    def bump_sent(self, user_id, field, n):
        if field in ("alerts_sent", "backlog_sent") and n > 0 and user_id in self.users:
            self.users[user_id][field] = int(self.users[user_id].get(field) or 0) + n

    def users_report(self):
        return _report([dict(u) for u in self.users.values()],
                       [{"user_id": f["user_id"], "kind": f["kind"]} for f in self.feedback])

    def reset_beta(self):
        self.waitlist.clear()
        keep = {i: u for i, u in self.users.items() if u.get("is_test")}
        self.users.clear(); self.users.update(keep)
        self.feedback[:] = [f for f in self.feedback if f["user_id"] in keep]

    def set_test_by_email(self, email, flag):
        email = (email or "").strip().lower()
        us = [u for u in self.users.values() if (u.get("email") or "").strip().lower() == email]
        for u in us:
            u["is_test"] = bool(flag)
        return len(us)

    def feedback_summary(self):
        real = [f for f in self.feedback if not self.users.get(f["user_id"], {}).get("is_test")]
        c = lambda k: sum(1 for f in real if f["kind"] == k)
        return {"votos_utiles": c("vote_up"), "votos_no_sirve": c("vote_down"), "comentarios": c("text")}

    def users_due_survey(self, days):
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        return [copy.deepcopy(u) for u in self.users.values()
                if u["status"] == "active" and u.get("linked_at") and u["linked_at"] < cutoff
                and not u.get("survey_sent_at")]

    def mark_survey_sent(self, user_id):
        self.users[user_id]["survey_sent_at"] = datetime.now(timezone.utc)

    def delete_user(self, user_id):
        u = self.users.pop(user_id, None)
        email = ((u or {}).get("email") or "").strip().lower()
        for wid in [i for i, w in self.waitlist.items() if email and (w.get("email") or "").strip().lower() == email]:
            del self.waitlist[wid]

    def delete_by_email(self, email):
        email = (email or "").strip().lower()
        us = [i for i, u in self.users.items() if (u.get("email") or "").strip().lower() == email]
        ws = [i for i, w in self.waitlist.items() if (w.get("email") or "").strip().lower() == email]
        for i in us:
            del self.users[i]
        for i in ws:
            del self.waitlist[i]
        return len(us), len(ws)

    def kv_get(self, key):
        return self.kv.get(key)

    def kv_set(self, key, value):
        self.kv[key] = str(value)

    def waitlist_pending(self, limit=20):
        return [w for w in self.waitlist.values() if not w["invited"]][:limit]

    def waitlist_get(self, wid):
        return self.waitlist.get(int(wid))

    def stats(self):
        real = [u for u in self.users.values() if not u.get("is_test")]
        return {"activas": sum(1 for u in real if u["status"] == "active"),
                "invitadas": len(real), "lista_de_espera": len(self.waitlist_pending())}

    def create_user(self, name, email, tag, waitlist_id=None, newsletter=False):
        u = self.add_user(name=name, email=email, source_tag=tag, newsletter=newsletter)
        if waitlist_id is not None and int(waitlist_id) in self.waitlist:
            self.waitlist[int(waitlist_id)]["invited"] = True
        return copy.deepcopy(u)
