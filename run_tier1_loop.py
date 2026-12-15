# -*- coding: utf-8 -*-
"""
Runner en loop para el Tier 1.

Por que existe: el cron de GitHub Actions "*/5" no se cumple (en la practica
corria cada ~19 min, con picos de 31). Para enterarnos rapido de un piso
nuevo, en vez de depender del cron, un solo job corre ~55 minutos y repite
el scraping cada ~2.5 minutos adentro. El cron (cada 30 min) solo sirve para
relanzar el job; con `concurrency` en el workflow los lanzamientos se encolan
y se ejecutan uno atras del otro, asi que no quedan huecos aunque GitHub
demore el cron.

Cuidado con las inmobiliarias: cada sitio se consulta una vez por iteracion
(~cada 2.5 min). Fotocasa, que es un portal grande con proteccion anti-bots,
se consulta solo 1 de cada FOTOCASA_EVERY iteraciones (~cada 10 min).

Estado: los anuncios ya no se guardan en archivos del repo sino en la base
(ver ingest.py). Solo health.json se commitea.

En cada vuelta tambien atiende al bot de Telegram (telegram_link.run_once), asi que vincular
cuentas, invitar y las encuestas tardan minutos y no dependen del cron de GitHub.

Variables de entorno (opcionales, para pruebas):
  LOOP_INTERVAL_SECONDS (default 150), LOOP_DURATION_SECONDS (default 3300)
"""
import os
import random
import subprocess
import sys
import time

import main as tier1

INTERVAL = int(os.environ.get("LOOP_INTERVAL_SECONDS", "150"))
DURATION = int(os.environ.get("LOOP_DURATION_SECONDS", str(55 * 60)))
FOTOCASA_EVERY = 4
MIN_SLEEP = 20
BOT_EVERY = int(os.environ.get("BOT_EVERY_SECONDS", "1"))  # pausa entre pasadas del bot (la espera real es el long polling)
BOT_POLL = int(os.environ.get("BOT_POLL_SECONDS", "20"))   # el bot espera hasta 20 s a que llegue algo y responde al instante
SAFETY_MARGIN = 30  # no arrancar una iteracion si no hay tiempo de terminarla


def _git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True)


def _dirty(path: str) -> bool:
    return bool(_git("status", "--porcelain", path).stdout.strip())


def commit_state(files, message: str) -> bool:
    """Commitea y pushea los archivos de estado que hayan cambiado. Nunca
    levanta excepcion: un problema de git no debe tumbar el loop."""
    try:
        existing = [f for f in files if os.path.exists(f)]
        for f in existing:
            _git("add", f)
        if _git("diff", "--staged", "--quiet").returncode == 0:
            return False
        _git("commit", "-m", message)
        for attempt in range(2):
            _git("pull", "--rebase", "--autostash", "origin", "main")
            res = _git("push", "origin", "HEAD:main")
            if res.returncode == 0:
                return True
            print(f"[loop] push fallo (intento {attempt + 1}): {res.stderr.strip()[:200]}")
        return False
    except Exception as e:
        print(f"[loop] error de git: {e}")
        return False


def _code_changed():
    """True si en main hay codigo nuevo (algo que no sea el estado del scraper ni la landing)."""
    try:
        if _git("fetch", "--quiet", "origin", "main").returncode != 0:
            return False
        names = _git("diff", "--name-only", "HEAD", "origin/main").stdout.split()
        ignorar = ("health.json", "landing/", "README", "supabase/", ".github/")
        codigo = [n for n in names if not n.startswith(ignorar) and n != "requirements.txt"]
        if "requirements.txt" in names:
            print("[loop] cambió requirements.txt: no me actualizo solo, hace falta relanzar el job")
            return False
        return bool(codigo)
    except Exception as e:
        print(f"[loop] no pude comprobar si hay codigo nuevo: {e}")
        return False


def _reload_with_new_code(deadline, stop, bot_thread):
    """Trae el codigo nuevo y reinicia el proceso entre vueltas, sin cortar el job de Actions: asi no hace falta
    cancelar scrape_fast a mano para que cargue un cambio."""
    commit_state(["health.json"], "Actualizar salud de las fuentes [skip ci]")
    res = _git("pull", "--rebase", "--autostash", "origin", "main")
    if res.returncode != 0:
        print(f"[loop] no pude traer el codigo nuevo: {res.stderr.strip()[:200]}")
        return
    remaining = int(deadline - time.monotonic())
    if remaining < 120:
        return
    print(f"[loop] codigo nuevo en main: reinicio con lo nuevo (quedan {remaining}s)")
    stop.set()
    if bot_thread:
        bot_thread.join(timeout=30)
    os.environ["LOOP_DURATION_SECONDS"] = str(remaining)
    os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)])


def _make_bot():
    """Arma el bot (Telegram + base) una sola vez. Devuelve una funcion que atiende una pasada,
    o None si faltan las variables de entorno (por ejemplo en pruebas locales)."""
    try:
        import mailer
        from config import TELEGRAM_BOT_TOKEN
        from db import SupabaseDB
        from telegram_link import run_once
        from tg import Telegram
        url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_SERVICE_KEY")
        if not (url and key and TELEGRAM_BOT_TOKEN):
            return None
        db, tg = SupabaseDB(url, key), Telegram(TELEGRAM_BOT_TOKEN)
        landing = os.environ.get("LANDING_URL", "")
        invite = mailer.send_invite if mailer.configured() else None
        confirm = mailer.send_waitlist_confirmation if mailer.configured() else None
        return lambda quiet=False, poll=0: run_once(db, tg, landing_url=landing, send_invite=invite, quiet=quiet,
                                                    send_confirmation=confirm, poll=poll)
    except Exception as e:
        print(f"[loop] no pude armar el bot: {e}")
        return None


def _make_heartbeat():
    """Devuelve una funcion que anota en la base 'el scraper sigue vivo' (kv heartbeat), o None.
    La lee watchdog.py, que avisa a la admin si pasa mucho tiempo sin señales."""
    try:
        from datetime import datetime, timezone
        from db import SupabaseDB
        url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_SERVICE_KEY")
        if not (url and key):
            return None
        db = SupabaseDB(url, key)
        return lambda: db.kv_set("heartbeat", datetime.now(timezone.utc).isoformat())
    except Exception as e:
        print(f"[loop] no pude armar el latido: {e}")
        return None


def _start_bot_thread(bot, stop):
    """El bot corre en su propio hilo durante todo el job, sin esperar a que termine cada vuelta
    del scraper (que dura ~2 min): asi los botones 👍/👎, el vinculo y las invitaciones responden
    en unos segundos."""
    import threading

    def loop():
        while not stop.is_set():
            try:
                bot(quiet=True, poll=BOT_POLL)
            except Exception as e:
                print(f"[loop] el bot fallo: {e}")
            stop.wait(BOT_EVERY)

    t = threading.Thread(target=loop, name="bot", daemon=True)
    t.start()
    return t


def main():
    bot = _make_bot()
    beat = _make_heartbeat()
    deadline = time.monotonic() + DURATION
    i = 0
    print(f"[loop] arrancando: intervalo {INTERVAL}s, duracion {DURATION}s, bot cada {BOT_EVERY}s")
    import threading
    stop = threading.Event()
    bot_thread = _start_bot_thread(bot, stop) if bot else None
    while True:
        started = time.monotonic()
        print(f"\n[loop] iteracion {i} ({time.strftime('%H:%M:%S')})")
        try:
            tier1.main(include_fotocasa=(i % FOTOCASA_EVERY == 0))  # Fotocasa: ~cada 10 min
        except Exception as e:
            print(f"[loop] la iteracion {i} fallo: {e}")
        if beat:
            try:
                beat()
            except Exception as e:
                print(f"[loop] no pude anotar el latido: {e}")

        if _dirty("health.json"):
            commit_state(["health.json"], "Actualizar salud de las fuentes [skip ci]")

        if _code_changed():
            _reload_with_new_code(deadline, stop, bot_thread)

        i += 1
        elapsed = time.monotonic() - started
        wait = max(INTERVAL - elapsed, MIN_SLEEP) + random.uniform(0, 15)
        if time.monotonic() + wait + SAFETY_MARGIN >= deadline:
            break
        time.sleep(wait)

    stop.set()
    if bot_thread:
        bot_thread.join(timeout=30)
    commit_state(["health.json"], "Actualizar salud de las fuentes [skip ci]")
    print(f"[loop] listo, {i} iteraciones")


if __name__ == "__main__":
    main()
