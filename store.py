# -*- coding: utf-8 -*-
"""
Donde se guardan los anuncios y los "eventos" (anuncio nuevo / bajo de
precio). Dos implementaciones con la misma interfaz:

- SupabaseStore: la de verdad (Postgres de Supabase via su API REST).
- FileStore: un JSON local, solo para desarrollo y tests.

get_store() elige segun las variables de entorno SUPABASE_URL y
SUPABASE_SERVICE_KEY. La service key es secreta: va en GitHub Secrets, nunca
en el codigo ni en la landing.

Interfaz:
    fetch_known()  -> {key: {"price": float|None, "source": str}}
    touch({key: source})  marca anuncios vistos ahora (last_seen_at)
    write(rows, events)   rows: anuncios nuevos o con precio cambiado (upsert)
                          events: [{listing_key, kind, price, prev_price, silent}]
"""
import json
import os
import time

import requests

from db import auth_headers, project_url

# Todas las filas de listings deben tener exactamente estas claves
# (PostgREST rechaza inserts masivos con claves distintas).
LISTING_COLUMNS = (
    "key", "source", "url", "zone", "district", "barrio", "title", "price",
    "prev_price", "m2", "beds", "rental_type", "pets_status", "needs_review",
    "hidden_reason", "advertiser",
)
EVENT_COLUMNS = ("listing_key", "kind", "price", "prev_price", "silent")


class FileStore:
    def __init__(self, path="local_store.json"):
        self.path = path
        self.data = {"listings": {}, "events": [], "next_event_id": 1}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.data = json.load(f)

    def fetch_known(self):
        return {k: {"price": v.get("price"), "source": v.get("source"), "barrio": v.get("barrio"),
                    "m2": v.get("m2"), "beds": v.get("beds"), "hidden_reason": v.get("hidden_reason"), "url": v.get("url")}
                for k, v in self.data["listings"].items()}

    def touch(self, seen):
        """seen: {key: source}. Marca que el scraper los vio publicados ahora."""
        for k in seen:
            if k in self.data["listings"]:
                self.data["listings"][k]["last_seen_at"] = time.time()
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=1)

    def write(self, rows, events):
        for r in rows:
            self.data["listings"][r["key"]] = dict(r)
        for e in events:
            e = dict(e)
            e["id"] = self.data["next_event_id"]
            self.data["next_event_id"] += 1
            e["created_at"] = time.time()
            self.data["events"].append(e)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=1)


class SupabaseStore:
    PAGE = 1000
    CHUNK = 400

    def __init__(self, url, service_key, session=None):
        self.base = project_url(url) + "/rest/v1"
        self.http = session or requests.Session()
        self.headers = {**auth_headers(service_key), "Content-Type": "application/json"}

    def _check(self, resp, what):
        if resp.status_code >= 300:
            raise RuntimeError(f"Supabase {what}: {resp.status_code} {resp.text[:300]}")

    def fetch_known(self):
        known, start = {}, 0
        while True:
            resp = self.http.get(
                f"{self.base}/listings",
                params={"select": "key,price,source,barrio,m2,beds,hidden_reason,url", "order": "key"},
                headers={**self.headers, "Range-Unit": "items",
                         "Range": f"{start}-{start + self.PAGE - 1}"},
                timeout=30,
            )
            self._check(resp, "leer listings")
            page = resp.json()
            for r in page:
                known[r["key"]] = {"price": r.get("price"), "source": r.get("source"), "barrio": r.get("barrio"),
                                   "m2": r.get("m2"), "beds": r.get("beds"), "hidden_reason": r.get("hidden_reason"), "url": r.get("url")}
            if len(page) < self.PAGE:
                return known
            start += self.PAGE

    def _post(self, table, rows, upsert, what):
        headers = dict(self.headers)
        headers["Prefer"] = ("resolution=merge-duplicates,return=minimal" if upsert
                             else "return=minimal")
        for i in range(0, len(rows), self.CHUNK):
            chunk = rows[i:i + self.CHUNK]
            if table == "listings" and getattr(self, "sin_anunciante", False):
                chunk = [{k: v for k, v in r.items() if k != "advertiser"} for r in chunk]
            resp = self.http.post(f"{self.base}/{table}", json=chunk, headers=headers, timeout=60)
            if table == "listings" and resp.status_code == 400 and "advertiser" in resp.text and not getattr(self, "sin_anunciante", False):
                # la base todavia no tiene la columna advertiser: se guarda igual, sin ese dato
                self.sin_anunciante = True
                print("[store] falta la columna advertiser en listings: se guarda sin anunciante")
                chunk = [{k: v for k, v in r.items() if k != "advertiser"} for r in chunk]
                resp = self.http.post(f"{self.base}/{table}", json=chunk, headers=headers, timeout=60)
            self._check(resp, what)

    def touch(self, seen):
        """seen: {key: source}. Actualiza last_seen_at de los anuncios vistos ahora, sin pisar
        el resto de sus columnas (upsert parcial)."""
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()
        rows = [{"key": k, "source": src, "last_seen_at": now} for k, src in seen.items()]
        self._post("listings", rows, True, "marcar anuncios vistos")

    def write(self, rows, events):
        # Primero los anuncios (los eventos los referencian).
        self._post("listings", rows, True, "guardar listings")
        self._post("events", events, False, "guardar events")


def get_store():
    url = os.environ.get("SUPABASE_URL", "")
    key = os.environ.get("SUPABASE_SERVICE_KEY", "")
    if url and key:
        return SupabaseStore(url, key)
    print("[store] Sin SUPABASE_URL/SUPABASE_SERVICE_KEY: usando local_store.json (solo desarrollo).")
    return FileStore()
