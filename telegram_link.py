# -*- coding: utf-8 -*-
"""
Atiende al bot de Telegram (sin servidor: se corre cada pocos minutos desde
GitHub Actions y lee los mensajes pendientes con getUpdates).

Personas:
  /start <token>   vincula el chat con la cuenta (el token viene del boton de la landing)
  /pausar          deja de recibir avisos
  /reanudar        vuelve a recibir (solo avisos nuevos, no los de mientras estaba en pausa)
  /feedback <texto> manda una opinion (cualquier mensaje sin comando tambien cuenta)
  Botones 👍/👎 en cada aviso: se guardan como votos
  /borrarme        borra su cuenta y sus datos
  /ayuda
Administradora (chat de ADMIN_CHAT_ID):
  /stats           numeros de la beta (lista de espera, activas, visitas)
  /pendientes      lista la lista de espera (y cada persona nueva te llega sola, con boton "Invitar")
  /invitar <id> [etiqueta]   crea la invitacion y devuelve el link para reenviar
  /usuarios        por cuenta: Telegram, filtros, pisos recibidos (avisos y disponibles) y votos
  /prueba <mail>   marca esa cuenta como de prueba: recibe avisos, no cuenta y no se borra con /reset
  /reset confirmar  deja en cero lista de espera, cuentas, feedback y visitas (para empezar la beta limpia)
  /borrar <mail>   borra cuentas y lista de espera de ese mail (para limpiar pruebas)
"""
import html
import os
import re
import time
from datetime import datetime, timedelta, timezone

import catchup
import photos
from matching import matches
from notify import alert_buttons, format_listing_message

HELP = (
    "Comandos:\n/pausar: dejar de recibir avisos\n/reanudar: volver a recibirlos\n"
    "/filtros: editar tus filtros (te mando tu link personal)\n/utiles: ver los pisos que marcaste 👍\n/descartados: ver los que marcaste 👎\n"
    "/mimensaje: guardar tu mensaje para contactar (el botón ✉️ de cada aviso te lo trae)\n"
    "/sinvotar: pisos publicados ahora que encajan con tus filtros y todavía no votaste\n"
    "/feedback: contarme qué mejorarías (o escribime cualquier mensaje)\n"
    "/borrarme: borrar mi cuenta y mis datos\n/ayuda: este mensaje"
)
WELCOME = (
    "Listo, quedaste vinculada/o. 🎉\n\nDesde ahora te aviso por acá apenas aparezca un piso "
    "nuevo que encaje con tus filtros (y si baja de precio). Cada aviso trae el link directo "
    "a la web de la inmobiliaria.\n\nSi querés cambiar zonas, precio o m², escribí /filtros.\n\n" + HELP
)


BACKLOG_LIMIT = 20


def _line(l):
    """Una linea de lista para un piso (todo el texto dinamico va escapado: el bot manda HTML)."""
    place = l.get("barrio") or l.get("district") or ""
    bits = [f"{int(l['price']):,}".replace(",", ".") + " €" if l.get("price") else "", place,
            f"{l['m2']:g} m²" if l.get("m2") else "", f"{l['beds']} hab" if l.get("beds") else ""]
    return "• " + html.escape(" · ".join(b for b in bits if b)) + "\n" + html.escape(l.get("url") or "")


def list_votes(db, user, up):
    """/utiles y /descartados: los pisos que esta persona voto, con su link."""
    kind = "vote_up" if up else "vote_down"
    urls = [u for u, k in db.votes_of(user["id"]) if k == kind]
    if not urls:
        return ("Todavía no marcaste ningún piso con 👍." if up else "Todavía no marcaste ningún piso con 👎.")
    by_url = {l.get("url"): l for l in db.active_listings()}
    lines = [_line(by_url[u]) if u in by_url else "• (ya no figura publicado)\n" + html.escape(u) for u in urls]
    return (f"Pisos que marcaste {'👍' if up else '👎'} ({len(urls)}):\n\n" + "\n\n".join(lines))


def list_unvoted(db, user):
    """/sinvotar: pisos publicados ahora que encajan con sus filtros y no tienen voto suyo."""
    voted = {u for u, _ in db.votes_of(user["id"])}
    mine = [l for l in db.active_listings() if matches(user.get("filters"), l, "new") and l.get("url") not in voted]
    if not mine:
        return "No tenés pisos pendientes de votar: ya marcaste todos los que están publicados y encajan con tus filtros. 🙌"
    shown = mine[:BACKLOG_LIMIT]
    head = f"Pisos publicados que encajan con tus filtros y todavía no votaste ({len(mine)}"
    head += f", te muestro los {len(shown)} más nuevos):\n\n" if len(mine) > len(shown) else "):\n\n"
    return head + "\n\n".join(_line(l) for l in shown)


def send_backlog(db, tg, chat_id, user, limit=BACKLOG_LIMIT, sleep=time.sleep):
    """Pisos que ya estan publicados ahora y encajan con los filtros de la persona (los mas
    nuevos primero). Despues de esto solo recibe lo que aparezca nuevo o baje de precio."""
    mine = [l for l in db.active_listings() if matches(user.get("filters"), l, "new")]
    if not mine:
        tg.send(chat_id, "Ahora mismo no hay pisos publicados que encajen con tus filtros. "
                         "Apenas aparezca uno, te aviso. 🙌")
        return 0
    shown = mine[:limit]
    extra = len(mine) - len(shown)
    intro = (f"Hay {len(mine)} piso{'s' if len(mine) != 1 else ''} publicado{'s' if len(mine) != 1 else ''} "
             f"ahora que encaja{'n' if len(mine) != 1 else ''} con tus filtros. "
             + (f"Te muestro los {len(shown)} más nuevos. " if extra else "Acá están. ")
             + "Desde ahora te aviso de cada piso nuevo o que baje de precio.")
    tg.send(chat_id, intro)
    sent = 0
    for l in shown:
        kw = {"photo_url": photo} if (photo := photos.photo_for(l)) else {}
        res = tg.send(chat_id, format_listing_message(l, "available"), preview_url=l.get("url"),
                      buttons=alert_buttons(0), **kw)
        if res == "blocked":
            break
        sent += 1
        catchup.marcar(db, user["id"], [l.get("url")])   # queda registrado que ya lo vio
        sleep(0.1)
    db.bump_sent(user["id"], "backlog_sent", sent)
    return sent


def handle_update(db, tg, update, admin_chat_id, landing_url, send_invite=None):
    """send_invite(email, name, link): envia la invitacion por mail (o None si no hay SMTP)."""
    cb = update.get("callback_query")
    if cb:
        if (cb.get("data") or "").startswith("inv:"):
            return handle_invite_button(db, tg, cb, admin_chat_id, landing_url, send_invite)
        if (cb.get("data") or "").startswith("r:"):
            return handle_reason(db, tg, cb)
        if (cb.get("data") or "").startswith("w:"):
            return handle_contact(db, tg, cb)
        if (cb.get("data") or "").startswith("q:"):
            import encuesta
            return encuesta.responder_boton(db, tg, cb)
        return handle_vote(db, tg, cb)
    msg = update.get("message") or {}
    chat_id = (msg.get("chat") or {}).get("id")
    text = (msg.get("text") or "").strip()
    if chat_id is None or not text:
        return
    cmd, _, arg = re.sub(r"^(/\S+)\s", r"\1 ", text, count=1).partition(" ")
    cmd = cmd.split("@")[0].lower()
    arg = arg.strip()

    # La admin contesta un feedback tocando "Responder" sobre el mensaje "💬 Feedback de X (#id)": le llega a esa persona.
    citado = ((msg.get("reply_to_message") or {}).get("text") or "")
    if admin_chat_id and str(chat_id) == str(admin_chat_id) and not text.startswith("/"):
        m = re.search(r"Feedback de .*\(#(\d+)\)", citado)
        if m:
            dest = next((u for u in db.users_basic() if u["id"] == int(m.group(1))), None)
            if dest and dest.get("telegram_chat_id") is not None:
                res = tg.send(dest["telegram_chat_id"], f"💬 Respuesta de Luli:\n{html.escape(text)}", preview=False)
                if res == "ok":    # Telegram confirmo la entrega: solo entonces se dice que llego
                    tg.send(chat_id, f"✅ Se lo mandé a {html.escape(dest.get('name') or '?')} (#{dest['id']}).", preview=False)
                else:
                    tg.send(chat_id, f"⚠️ No pude entregárselo a {html.escape(dest.get('name') or '?')} "
                                     f"({'bloqueó el bot' if res == 'blocked' else 'error de Telegram, probá de nuevo'}).", preview=False)
            else:
                tg.send(chat_id, "No pude mandárselo: esa persona no tiene Telegram conectado.", preview=False)
            return

    def reply(t):
        # Telegram rechaza mensajes de mas de 4096 caracteres: se manda en partes, cortando por lineas.
        parts, cur = [], ""
        for line in str(t).split("\n"):
            if cur and len(cur) + len(line) + 1 > 3500:
                parts.append(cur)
                cur = ""
            cur = f"{cur}\n{line}" if cur else line
        parts.append(cur)
        for part in parts:
            tg.send(chat_id, part, preview=False)

    if cmd == "/start":
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", arg or ""):
            reply("Hola 👋 Para activar los avisos necesitás entrar con tu link de invitación y "
                  "tocar el botón de Telegram.")
            return
        user = db.user_by_link_token(arg)
        if not user:
            reply("Ese link no es válido o ya venció. Pedí uno nuevo.")
            return
        first = not user.get("linked_at")
        db.link_user(user["id"], chat_id, db.max_event_id(), first=first)
        reply(WELCOME)
        if first:  # la primera vez, ademas de los nuevos, le muestro lo que ya esta publicado
            try:
                send_backlog(db, tg, chat_id, user)
            except Exception as e:
                print(f"[link] no pude mandar los pisos disponibles: {e}")
        return

    me = db.user_by_chat(chat_id)
    if cmd == "/ayuda":
        reply(HELP)
    elif cmd == "/filtros" and me:
        if landing_url and me.get("code"):
            reply(f"Para cambiar tus filtros (zonas, precio, m², habitaciones), entrá a tu link personal y "
                  f"tocá «Editar mis filtros»:\n{html.escape(landing_url)}?c={html.escape(me['code'])}\n\n"
                  "Es personal, no lo compartas. Los avisos nuevos van a usar los filtros que guardes.")
        else:
            reply("No pude armar tu link ahora. Escribime y lo resolvemos.")
    elif cmd == "/utiles" and me:
        reply(list_votes(db, me, True))
    elif cmd == "/descartados" and me:
        reply(list_votes(db, me, False))
    elif cmd == "/mimensaje" and me:
        if arg.lower() == "borrar":
            db.kv_set(f"msg_{me['id']}", "")
            reply("Listo, borré tu mensaje guardado.")
        elif arg:
            guardar_mensaje(db, me, arg)
            reply("Guardado. Desde ahora, el botón ✉️ Escribirle de cada aviso te trae este mensaje listo para copiar. 🙌")
        else:
            db.kv_set(f"msgwait_{me['id']}", str(int(time.time())))
            actual = db.kv_get(f"msg_{me['id']}")
            reply("Escribí ahora el mensaje que querés mandarle a las inmobiliarias y lo guardo (sirve por 20 minutos). "
                  "Los que más contestan son los que cuentan quién sos, qué trabajo tenés y cuándo podés visitar.\n\n"
                  + (f"Tu mensaje actual:\n<code>{html.escape(actual)}</code>" if actual else
                     "Te dejo uno de ejemplo para que lo adaptes:\n<code>" + html.escape(mensaje_ejemplo(me)) + "</code>"))
    elif cmd == "/sinvotar" and me:
        reply(list_unvoted(db, me))
    elif cmd == "/pausar" and me:
        db.set_status(me["id"], "paused")
        reply("Pausado. Con /reanudar volvés a recibir avisos.")
    elif cmd == "/reanudar" and me:
        db.link_user(me["id"], chat_id, db.max_event_id())
        reply("Reanudado. Vas a recibir los pisos que aparezcan desde ahora.")
    elif cmd == "/feedback" and me:
        if arg:
            save_feedback(db, tg, me, arg, admin_chat_id)
            reply("¡Gracias! Me llegó tu mensaje. Lo leo yo y, si hace falta, te respondo por acá mismo. 🙌")
        else:
            reply("Escribime tu opinión después del comando, o directamente como mensaje común.")
    elif cmd == "/borrarme" and me:
        db.delete_user(me["id"])
        reply("Listo, borré tu cuenta y tus datos.")
    elif cmd in ("/pendientes", "/invitar", "/stats", "/borrar", "/usuarios", "/reset", "/prueba", "/anunciar", "/cupo", "/encuesta") and str(chat_id) == str(admin_chat_id):
        if cmd == "/stats":
            st = db.stats()
            st = {**st, **db.feedback_summary()}
            reply("\n".join(f"{k}: {html.escape(str(v))}" for k, v in st.items()))
        elif cmd == "/usuarios":
            rows = db.users_report()
            esc = lambda v: html.escape(str(v or ""))
            reply("\n".join(
                f"#{r['id']} {esc(r['name']) or '?'}" + (f" · {esc(r['email'])}" if r.get("email") else "")
                + (f" [{esc(r['tag'])}]" if r["tag"] else "") + (" (prueba)" if r["test"] else "")
                + f": {'vinculada' if r['linked'] else 'sin Telegram'}, "
                  f"{'con filtros' if r['filters'] else 'sin filtros'} | "
                  f"avisos {r['alerts']}, disponibles {r['backlog']}, 👍{r['up']} 👎{r['down']}"
                for r in rows) or "Todavía no hay cuentas.")
        elif cmd == "/prueba":
            mail, _, off = arg.strip().partition(" ")
            if "@" not in mail:
                reply("Uso: /prueba <mail>  (esa cuenta recibe avisos pero no cuenta en las estadísticas ni se borra con /reset). "
                      "Para sacarle la marca: /prueba <mail> no")
                return
            n = db.set_test_by_email(mail, off.strip().lower() != "no")
            reply(f"Listo: {n} cuenta(s) de {mail} " + ("ya no son de prueba." if off.strip().lower() == "no"
                  else "marcadas como de prueba: reciben avisos, no cuentan y sobreviven al /reset.") if n
                  else f"No encontré ninguna cuenta con {mail}.")
        elif cmd == "/reset":
            if arg.strip().lower() != "confirmar":
                reply("Esto borra TODA la lista de espera, las cuentas (menos las de prueba), el feedback y las visitas "
                      "(no toca los pisos). Si estás segura, escribí: /reset confirmar")
                return
            db.reset_beta()
            reply("Listo: lista de espera, cuentas, feedback y visitas en cero (las cuentas de prueba siguen).")
        elif cmd == "/cupo":
            if arg.isdigit():
                db.kv_set("cupo_max", int(arg))
            cap, ocupados, users = cupo_estado(db)
            reply(f"Cupo: {ocupados} de {cap} ocupados "
                  f"({sum(1 for u in users if u['status'] == 'active')} activas, "
                  f"{sum(1 for u in users if u['status'] == 'invited')} invitadas sin conectar, "
                  f"{sum(1 for u in users if u['status'] == 'paused')} pausadas). "
                  f"Lista de espera: {len(db.waitlist_pending(limit=200))}.\n"
                  + ("Invitación automática desactivada (cupo 0)." if cap == 0 else
                     "Cuando hay cupo libre invito solo a la siguiente de la lista.")
                  + "\nPara cambiar el cupo: /cupo 25")
        elif cmd == "/encuesta":
            import encuesta
            if arg.lower() == "confirmar":
                sent = failed = 0
                for u in db.active_users():
                    full = db.user_by_chat(u["telegram_chat_id"]) or u
                    if str(db.kv_get(f"enc_{u['id']}") or "") in ("hecha",):
                        continue
                    ok = encuesta.empezar(db, tg, dict(u, name=full.get("name")))
                    sent += ok
                    failed += (not ok)
                reply(f"Encuesta enviada a {sent} persona(s)" + (f"; {failed} no la recibieron." if failed else ".")
                      + "\nVer avance: /encuesta resultados. Las respuestas abiertas te llegan como feedback y las podés contestar con Responder.")
            elif arg.lower() == "resultados":
                reply(encuesta.resultados(db))
            else:
                n = len(db.active_users())
                reply(f"Mandaría una encuesta de {encuesta.TOTAL} preguntas (5 con botones, 2 abiertas: describir la herramienta en una frase "
                      f"y qué agregarías o cambiarías) a {n} persona(s) activas. A quien ya la completó no se la repito.\n"
                      "Para mandarla: /encuesta confirmar")
        elif cmd == "/anunciar":
            if arg.lower() == "confirmar":
                draft = db.kv_get("anuncio_borrador")
                if not draft:
                    reply("No hay ningún anuncio preparado. Escribí /anunciar seguido del texto.")
                    return
                sent = failed = 0
                for u in db.active_users():
                    try:
                        ok = tg.send(u["telegram_chat_id"], html.escape(draft)) == "ok"
                    except Exception:
                        ok = False
                    sent += ok
                    failed += (not ok)
                db.kv_set("anuncio_borrador", "")
                reply(f"Anuncio enviado a {sent} persona(s)" + (f"; {failed} no lo recibieron (bloquearon el bot o hubo un error)." if failed else "."))
            elif not arg:
                reply("Uso: /anunciar <texto>  (te muestro una vista previa) y después /anunciar confirmar para mandarlo a todas las cuentas activas con Telegram.")
            else:
                db.kv_set("anuncio_borrador", arg)
                n = len(db.active_users())
                reply(f"Vista previa (se mandaría a {n} persona(s)):\n\n{html.escape(arg)}\n\n"
                      "Si está bien, escribí /anunciar confirmar. Para cambiarlo, volvé a escribir /anunciar con el texto nuevo.")
        elif cmd == "/borrar":
            if "@" not in arg:
                reply("Uso: /borrar <mail>  (borra cuentas y lista de espera de ese mail)")
                return
            n_users, n_wait = db.delete_by_email(arg.strip())
            reply(f"Listo: borré {n_users} cuenta(s) y {n_wait} fila(s) de la lista de espera de {arg.strip()}.")
        elif cmd == "/pendientes":
            rows = db.waitlist_pending()
            reply("\n".join(f"#{w['id']} {html.escape(str(w['name']))} ({html.escape(str(w['email']))}): {html.escape((w.get('looking_for') or '')[:80])}"
                            for w in rows) or "No hay nadie en la lista de espera.")
        else:
            wid, _, tag = arg.partition(" ")
            w = db.waitlist_get(wid) if wid.isdigit() else None
            if not w:
                reply("Uso: /invitar <id> [etiqueta]")
                return
            reply(do_invite(db, w, tag.strip() or None, landing_url, send_invite))
    elif me and not text.startswith("/") and __import__("encuesta").espera_texto(db, me):   # respuesta abierta de la encuesta
        __import__("encuesta").responder_texto(db, tg, me, chat_id, text, admin_chat_id)
    elif me and not text.startswith("/") and take_msg_wait(db, me):   # venia de /mimensaje
        guardar_mensaje(db, me, text)
        reply("Guardado. Desde ahora, el botón ✉️ Escribirle de cada aviso te trae este mensaje listo para copiar. 🙌")
    elif me and not text.startswith("/"):  # texto libre de una persona vinculada = feedback
        wait_link = take_reason_wait(db, me)
        if wait_link is not None:     # venia de elegir "Otro" en el motivo de un 👎
            db.add_feedback(me["id"], "vote_reason", message=f"o|{wait_link}|{text[:500]}")
            reply("¡Gracias por contarme! Lo tengo en cuenta. 🙌")
        else:
            save_feedback(db, tg, me, text, admin_chat_id)
            reply("¡Gracias! Me llegó tu mensaje. Lo leo yo y, si hace falta, te respondo por acá mismo. 🙌")
    else:
        reply("No entendí. " + HELP)


def do_invite(db, w, tag, landing_url, send_invite):
    """Crea la invitacion de alguien de la lista de espera y le manda el mail. Devuelve el texto para la admin."""
    if w.get("invited"):
        return f"{w['name']} ya estaba invitada. Para reenviar el link tenés que usar el mail que ya salió."
    user = db.create_user(w["name"], w["email"], tag or w.get("source_tag"), w["id"],
                          newsletter=bool(w.get("newsletter")))
    link = f"{landing_url}?c={user['code']}"
    sent, err = False, ""
    if send_invite:
        try:
            send_invite(w["email"], w["name"], link)
            sent = True
        except Exception as e:  # el mail nunca debe perder la invitacion
            err = str(e)[:200]
            print(f"[link] no se pudo mandar el mail a {w['email']}: {e}")
    if sent:
        return f"Invitación enviada por mail a {w['name']} ({w['email']}).\nPor si querés reenviarla vos:\n{link}"
    why = f"Motivo: {html.escape(err)}\n" if err else "No hay SMTP configurado.\n"
    return f"No pude mandar el mail. {why}Invitación para {w['name']}, reenviala vos:\n{link}"


CUPO_POR_DEFECTO = 20
AUTOPAUSE_HORAS = 48
# a quienes ya se les aviso de un plazo de 48 h no se les pausa antes de esta fecha
AUTOPAUSE_DESDE = datetime(2026, 12, 9, tzinfo=timezone.utc)
_housekeeping_last = [0.0]


def _utc(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def cupo_estado(db):
    users = [u for u in db.users_basic() if not u.get("is_test")]
    cap = int(db.kv_get("cupo_max") or CUPO_POR_DEFECTO)
    ocupados = sum(1 for u in users if u["status"] in ("invited", "active"))
    return cap, ocupados, users


# Beta cerrada (dic 2026): la lista de espera NO se invita sola. Las invitaciones se hacen a mano con /invitar o el boton Invitar.
AUTO_INVITAR = os.environ.get("AUTO_INVITAR", "0") == "1"


def housekeeping(db, tg, admin_chat, landing_url, send_invite, now=None):
    """Cada tanto: (1) pausa cuentas invitadas que no conectaron Telegram en 48 h, lo que libera su cupo;
    (2) si hay cupo libre, invita a la siguiente persona de la lista de espera. Avisa a la admin de todo."""
    now = now or datetime.now(timezone.utc)
    cap, ocupados, users = cupo_estado(db)
    paused = []
    if now >= AUTOPAUSE_DESDE:
        for u in users:
            if (u["status"] == "invited" and u.get("telegram_chat_id") is None and u.get("created_at")
                    and now - _utc(u["created_at"]) > timedelta(hours=AUTOPAUSE_HORAS)):
                db.set_status(u["id"], "paused")
                paused.append(u.get("name") or f"#{u['id']}")
        ocupados -= len(paused)
    if paused and admin_chat:
        tg.send(admin_chat, f"⏸️ Pausé {len(paused)} cuenta(s) que no conectaron Telegram en {AUTOPAUSE_HORAS} h "
                            f"(se libera su cupo): {html.escape(', '.join(paused))}")
    invited = 0
    libres = cap - ocupados
    if AUTO_INVITAR and libres > 0 and send_invite and landing_url:
        avisadas = set((db.kv_get("fuera_bcn_avisadas") or "").split())
        for w in db.waitlist_pending(limit=libres + 20):
            if invited >= libres:
                break
            fuera = busca_fuera_de_barcelona(w.get("looking_for"))
            if fuera:   # el bot solo cubre la ciudad de Barcelona: no se invita solo, se le consulta a la admin una vez
                if str(w["id"]) not in avisadas and admin_chat:
                    tg.send(admin_chat, f"📍 {html.escape(w['name'])} busca en {html.escape(fuera)}, fuera de Barcelona ciudad. "
                                        f"No la invité sola. Si querés invitarla igual, usá el botón Invitar del aviso de su alta.")
                    avisadas.add(str(w["id"]))
                    db.kv_set("fuera_bcn_avisadas", " ".join(sorted(avisadas)))
                continue
            res = do_invite(db, w, None, landing_url, send_invite)
            invited += 1
            if admin_chat:
                tg.send(admin_chat, f"🎟️ Había cupo libre ({ocupados + invited}/{cap}): invité a {html.escape(w['name'])} "
                                    f"automáticamente.\n{res}")
    return len(paused), invited


FUERA_DE_BCN = ("castelldefels", "badalona", "hospitalet", "sant cugat", "sitges", "cornella", "esplugues", "sant adria",
                "santa coloma", "viladecans", "gava", "sabadell", "terrassa", "mataro", "el prat", "prat de llobregat",
                "sant joan desp", "sant just", "montgat", "tiana", "premia", "rubi", "vilanova", "cerdanyola", "molins de rei",
                "sant boi", "sant feliu", "granollers", "girona", "tarragona", "madrid", "valencia")


def busca_fuera_de_barcelona(texto):
    """Devuelve el municipio si el texto de busqueda nombra uno fuera de Barcelona ciudad y no nombra Barcelona."""
    import unicodedata
    t = unicodedata.normalize("NFKD", (texto or "").lower()).encode("ascii", "ignore").decode()
    if re.search(r"barcelona|barna|bcn", t):
        return None
    for m in FUERA_DE_BCN:
        if re.search(r"\b" + re.escape(m), t):
            return m.capitalize()
    return None


_RELAX = (("max_price", None, "subir el precio máximo o sacarlo"), ("min_m2", None, "bajar los m² mínimos o sacarlos"),
          ("min_beds", None, "bajar las habitaciones mínimas"), ("barrios", [], "sumar más barrios"),
          ("districts", [], "sumar más distritos"))


def _mejor_relajo(f, activos):
    """(cuantos pisos entrarian, que aflojar) con el filtro que mas suma, o None."""
    best = None
    for k, empty, hint in _RELAX:
        if f.get(k) in (None, [], ""):
            continue
        m = sum(1 for l in activos if matches({**f, k: empty}, l, "new"))
        if best is None or m > best[0]:
            best = (m, hint)
    return best


SEMANAL_MAX_ENCAJAN = 3     # solo se escribe a quien tiene pocos pisos: al resto no hace falta
SEMANAL_DIA, SEMANAL_DESDE, SEMANAL_HASTA = 0, 10, 13    # lunes de 10 a 13 h (Madrid)


def resumen_semanal(db, tg, users, activos=None, now=None):
    """Lunes: a quien tiene pocos pisos que le encajen le cuenta cuantos entraron en la semana, cuantos hay hoy
    y que filtro conviene aflojar, para que no se desanime."""
    from zoneinfo import ZoneInfo
    now = now or datetime.now(timezone.utc)
    loc = now.astimezone(ZoneInfo("Europe/Madrid"))
    if loc.weekday() != SEMANAL_DIA or not (SEMANAL_DESDE <= loc.hour < SEMANAL_HASTA):
        return 0
    semana = loc.strftime("%G-%V")
    enviados = 0
    for u in users:
        if u.get("is_test") or u.get("telegram_chat_id") is None or u.get("status") != "active":
            continue
        if db.kv_get(f"semanal_{u['id']}") == semana:
            continue
        db.kv_set(f"semanal_{u['id']}", semana)
        if activos is None:
            activos = db.active_listings()
        f = u.get("filters") or {}
        mios = [l for l in activos if matches(f, l, "new")]
        if len(mios) > SEMANAL_MAX_ENCAJAN:
            continue
        corte = now - timedelta(days=7)
        nuevos = sum(1 for l in mios if l.get("first_seen_at") and _utc(l["first_seen_at"]) >= corte)
        t = (f"📬 Resumen de la semana: entraron {nuevos} piso{'s' if nuevos != 1 else ''} nuevo{'s' if nuevos != 1 else ''} "
             f"que encaja{'n' if nuevos != 1 else ''} con tus filtros y hoy hay {len(mios)} publicado{'s' if len(mios) != 1 else ''}. "
             "Con filtros tan ajustados llegan pocos avisos, y eso es normal.")
        best = _mejor_relajo(f, activos)
        if best and best[0] > len(mios):
            t += f"\n\nLo que más suma: {best[1]}. Con eso hoy serían {best[0]}."
        t += "\n\nPodés cambiarlos con /filtros. Y seguís recibiendo cada piso nuevo apenas sale. 🙌"
        tg.send(u["telegram_chat_id"], t, preview=False)
        enviados += 1
    return enviados


def filters_changed_notice(db, tg, users, activos=None):
    """Si una persona cambio sus filtros (los edita en la web), le cuenta cuantos pisos publicados le encajan hoy
    y, si son muy pocos, que filtro conviene aflojar. La primera vez solo guarda como estaba (no avisa a nadie)."""
    import json
    sent = 0
    for u in users:
        if u.get("is_test") or u.get("telegram_chat_id") is None or u.get("status") != "active":
            continue
        f = u.get("filters") or {}
        sig = json.dumps(f, sort_keys=True, ensure_ascii=False)
        key = f"filtros_vistos_{u['id']}"
        before = db.kv_get(key)
        if before == sig:
            continue
        db.kv_set(key, sig)
        if not before:      # primera vez que lo veo: es la base, no un cambio
            continue
        if activos is None:
            activos = db.active_listings()
        n = sum(1 for l in activos if matches(f, l, "new"))
        if n >= 4:
            text = f"✅ Actualicé tus filtros. Hoy hay {n} pisos publicados que encajan con lo que pediste; te voy avisando de los nuevos."
        else:
            best = None
            for k, empty, hint in _RELAX:
                if f.get(k) in (None, [], ""):
                    continue
                alt = {**f, k: empty}
                m = sum(1 for l in activos if matches(alt, l, "new"))
                if best is None or m > best[0]:
                    best = (m, hint)
            text = (f"✅ Actualicé tus filtros. Hoy hay {n} piso{'s' if n != 1 else ''} publicado{'s' if n != 1 else ''} que "
                    f"encaja{'n' if n != 1 else ''}. Con filtros tan ajustados te van a llegar pocos avisos.")
            if best and best[0] > n:
                text += f" Lo que más suma: {best[1]} (con eso hoy serían {best[0]})."
            text += " Podés cambiarlos con /filtros."
        tg.send(u["telegram_chat_id"], text, preview=False)
        sent += 1
    return sent


def housekeeping_throttled(db, tg, admin_chat, landing_url, send_invite, every=300):
    if time.monotonic() - _housekeeping_last[0] < every:
        return 0, 0
    _housekeeping_last[0] = time.monotonic()
    try:
        if admin_chat and hasattr(db, "_req"):
            from daily_summary import send_daily
            send_daily(db, tg, admin_chat)
        try:
            users = db.users_basic()
            filters_changed_notice(db, tg, users)
        except Exception as e:
            print(f"[link] aviso de filtros fallo: {type(e).__name__}: {e}")
        try:
            resumen_semanal(db, tg, db.users_basic())
        except Exception as e:
            print(f"[link] resumen semanal fallo: {type(e).__name__}: {e}")
        try:
            n = catchup.enviar_rezago(db, tg, db.users_basic(), sleep=time.sleep)
            if n:
                print(f"[link] pisos viejos enviados: {n}")
        except Exception as e:
            print(f"[link] rezago fallo: {type(e).__name__}: {e}")
        return housekeeping(db, tg, admin_chat, landing_url, send_invite)
    except Exception as e:
        print(f"[link] housekeeping fallo: {type(e).__name__}: {e}")
        return 0, 0


def notify_new_signups(db, tg, admin_chat_id):
    """Avisa a la admin de cada persona nueva en la lista de espera, con un boton para invitarla."""
    if not admin_chat_id:
        return 0
    last = int(db.kv_get("wl_notified") or 0)
    rows = [w for w in db.waitlist_pending(limit=50) if w["id"] > last]
    for w in rows:
        origin = f"\nViene de: {html.escape(w['source_tag'])}" if w.get("source_tag") else ""
        looking = f"\nBusca: {html.escape((w.get('looking_for') or '')[:160])}" if w.get("looking_for") else ""
        news = "\nQuiere novedades" if w.get("newsletter") else ""
        tg.send(admin_chat_id, f"🆕 Nueva persona en la lista de espera (#{w['id']}):\n"
                               f"{html.escape(w['name'])} ({html.escape(w['email'])}){looking}{origin}{news}",
                buttons=[[("✅ Invitar", f"inv:{w['id']}")]])
    if rows:
        db.kv_set("wl_notified", max(w["id"] for w in rows))
    return len(rows)


def confirm_new_signups(db, send_confirmation):
    """Manda el mail "estas en la lista de espera" a cada persona nueva (una sola vez, con marca en kv).
    Si un mail falla se registra y se sigue: una casilla mala no frena a las demas."""
    if not send_confirmation:
        return 0
    last = int(db.kv_get("wl_confirmed") or 0)
    rows = [w for w in db.waitlist_pending(limit=50) if w["id"] > last and w.get("email")]
    sent = 0
    for w in rows:
        try:
            send_confirmation(w["email"], w.get("name"))
            sent += 1
        except Exception as e:
            print(f"[link] no pude mandar la confirmacion a la lista #{w['id']}: {type(e).__name__}")
    if rows:
        db.kv_set("wl_confirmed", max(w["id"] for w in rows))
    return sent


def handle_invite_button(db, tg, cb, admin_chat_id, landing_url, send_invite):
    """Boton "Invitar" del aviso de nueva persona. Solo funciona desde el chat de la admin."""
    m = re.fullmatch(r"inv:(\d{1,18})", cb.get("data") or "")
    chat_id = ((cb.get("message") or {}).get("chat") or {}).get("id")
    if not m or str(chat_id) != str(admin_chat_id):
        tg.answer_callback(cb.get("id"), "")
        return
    w = db.waitlist_get(m.group(1))
    tg.answer_callback(cb.get("id"), "Invitando...")
    tg.send(chat_id, do_invite(db, w, None, landing_url, send_invite) if w else "No encontré esa persona.")


def save_feedback(db, tg, user, text, admin_chat_id):
    text = text[:6000]     # Telegram permite 4096 por mensaje: un feedback largo llega a la persona admin en partes
    db.add_feedback(user["id"], "text", message=text)
    if admin_chat_id:
        cuerpo = html.escape(text)
        partes = [cuerpo[i:i + 3500] for i in range(0, len(cuerpo), 3500)] or [""]
        for n, parte in enumerate(partes):
            cab = f"💬 Feedback de {html.escape(user.get('name') or '?')} (#{user['id']}):\n" if n == 0 else "(sigue)\n"
            tg.send(admin_chat_id, cab + parte)


def nudge_filters(db, tg, user, chat_id):
    """Si sus ultimos 3 votos son 👎, sugiere ajustar los filtros (una sola vez por persona)."""
    key = f"nudge_filtros_{user['id']}"
    if db.kv_get(key):
        return
    recent = [k for _, k in db.votes_of(user["id"])[:3]]
    if len(recent) == 3 and all(k == "vote_down" for k in recent):
        db.kv_set(key, "1")
        tg.send(chat_id, "Veo que varios pisos no te sirven. 🤔 Si querés, ajustá tus filtros (zonas, precio, "
                         "m², habitaciones) escribiendo /filtros. Así te mando solo lo que te sirve.")


# Motivos del 👎 (codigo -> texto del boton, texto corto para reportes). El codigo viaja en callback_data "r:<codigo>:<evento>".
REASONS = {
    "z": ("📍 Está fuera de mi zona", "fuera de zona"),
    "p": ("💰 El precio no me cierra", "precio"),
    "t": ("📐 Tamaño o habitaciones no coinciden", "tamaño/habitaciones"),
    "n": ("🚫 No es un alquiler normal (habitación, temporada, local...)", "no es alquiler normal"),
    "d": ("🔁 Ya lo había visto", "repetido"),
    "g": ("👎 No me gusta (fotos, estado, estilo)", "no me gusta"),
    "u": ("⛔ Ya no está disponible", "no disponible"),
    "e": ("🚩 Parece estafa o anuncio falso", "estafa"),
    "o": ("✍️ Otro (te escribo)", "otro"),
}
REASON_WAIT_MIN = 20


def ask_reason(tg, chat_id, link, event_id):
    """Despues de un 👎: pregunta el motivo con botones (opcional). El link va en el texto para saber de que piso es."""
    rows = [[(label, f"r:{code}:{event_id}")] for code, (label, _) in REASONS.items()]
    rows.append([("Omitir", f"r:x:{event_id}")])
    tg.send(chat_id, "¿Qué pasó con este piso? Elegí lo que mejor lo explique, así lo voy mejorando. "
            "(Ojo: el 👎 no oculta pisos parecidos, para cambiar lo que te llega usá /filtros.)\n" + (link or ""),
            preview=False, buttons=rows)


def handle_reason(db, tg, cb):
    """Botones de motivo del 👎. 'otro' deja esperando el proximo mensaje de texto como motivo."""
    m = re.fullmatch(r"r:([a-z]):(\d{1,18})", cb.get("data") or "")
    msg = cb.get("message") or {}
    chat_id = (msg.get("chat") or {}).get("id")
    me = db.user_by_chat(chat_id) if chat_id is not None and m else None
    code = m.group(1) if m else None
    if not me or (code not in REASONS and code != "x"):
        tg.answer_callback(cb.get("id"), "")
        return
    link = re.search(r"https?://\S+", msg.get("text") or msg.get("caption") or "")
    link = link.group(0) if link else ""
    edit = getattr(tg, "edit_buttons", None)
    if code == "x":
        if edit and msg.get("message_id") is not None:
            edit(chat_id, msg["message_id"], [])
        tg.answer_callback(cb.get("id"), "")
        return
    try:
        db.add_feedback(me["id"], "vote_reason", message=f"{code}|{link}", event_id=int(m.group(2)))
        sugerir_cambio_de_filtro(db, tg, me, code, chat_id)
    except Exception as e:   # por ejemplo si la base todavia no acepta este tipo de feedback: el boton igual responde
        print(f"[link] no pude guardar el motivo: {e}")
    if edit and msg.get("message_id") is not None:
        edit(chat_id, msg["message_id"], [[("✅ " + REASONS[code][0], "r:done:0")]])
    if code == "e" and link:
        registrar_estafa(db, tg, me, link, int(m.group(2)), ya_guardado=True)
    if code == "u" and link:
        try:   # se comprueba en vivo: si de verdad esta caido, deja de mandarse y de entrar a los resumenes
            from catchup import disponible
            if disponible(link) is False:
                db.hide_by_url(link, "unavailable")
        except Exception as e:
            print(f"[link] no pude comprobar si seguia disponible: {e}")
    if code == "o":
        db.kv_set(f"reason_wait_{me['id']}", f"{int(time.time())}|{link}")
        tg.send(chat_id, "Dale, escribime en un mensaje qué pasó con este piso. ✍️", preview=False)
    tg.answer_callback(cb.get("id"), "¡Gracias! Lo tengo en cuenta. 🙌")


ESTAFA_MIN_PERSONAS = 2


def registrar_estafa(db, tg, me, link, event_id, ya_guardado=False):
    """Una persona marco un piso como posible estafa. Se avisa a la admin y, si lo marcan 2 personas distintas,
    se oculta para todas (los demas dejan de recibirlo y no entra a resumenes ni rezago)."""
    if not link:
        return
    if not ya_guardado:
        try:
            db.add_feedback(me["id"], "vote_reason", message=f"e|{link}", event_id=event_id)
        except Exception as e:
            print(f"[link] no pude guardar el aviso de estafa: {e}")
    try:
        quienes = db.scam_reporters(link) | {me["id"]}
    except Exception:
        quienes = {me["id"]}
    oculto = False
    if len(quienes) >= ESTAFA_MIN_PERSONAS:
        oculto = db.hide_by_url(link, "scam")
    admin = os.environ.get("TELEGRAM_CHAT_ID")
    if admin and hasattr(tg, "send"):
        tg.send(admin, f"🚩 {html.escape(me.get('name') or '')} marcó un posible fraude ({len(quienes)} persona(s)"
                       f"{', ya lo oculté para todas' if oculto else ''}):\n{html.escape(link)}", preview=False)


SUGERIR_DESDE = 2          # a la 2da vez que marca el mismo motivo se le propone revisar el filtro
SUGERIR_CADA_DIAS = 7


def sugerir_cambio_de_filtro(db, tg, me, code, chat_id):
    """Si una persona marca varias veces el mismo motivo (zona, precio, tamaño) en sus 👎, le muestra ese filtro
    tal como lo tiene y le propone revisarlo."""
    if code not in ("z", "p", "t"):
        return False
    key = f"sugerido_{me['id']}_{code}"
    ultimo = db.kv_get(key)
    if ultimo and time.time() - int(ultimo) < SUGERIR_CADA_DIAS * 86400:
        return False
    if db.reason_count(me["id"], code) < SUGERIR_DESDE:
        return False
    f = me.get("filters") or {}
    if code == "p":
        mx, mn = f.get("max_price"), f.get("min_price")
        hoy = (f"tu tope es {mx:.0f} €" if mx else "no tenés tope") + (f" y tu mínimo {mn:.0f} €" if mn else "")
        t = f"Ya van {SUGERIR_DESDE} pisos que marcás con 👎 por el precio ({hoy}). Si querés afinarlo, escribí /filtros."
    elif code == "t":
        partes = [x for x in (f"{f['min_m2']:.0f} m² mínimo" if f.get("min_m2") else "", f"{f['min_beds']} hab. mínimo" if f.get("min_beds") else "") if x]
        hoy = " y ".join(partes) or "sin mínimos"
        t = f"Ya van {SUGERIR_DESDE} pisos que marcás con 👎 por el tamaño o las habitaciones ({hoy}). Si querés afinarlo, escribí /filtros."
    else:
        zonas = list(f.get("barrios") or []) + list(f.get("districts") or [])
        hoy = (", ".join(zonas[:6]) + ("…" if len(zonas) > 6 else "")) if zonas else "toda Barcelona"
        t = f"Ya van {SUGERIR_DESDE} pisos que marcás con 👎 por la zona (hoy buscás en: {html.escape(hoy)}). Si querés afinarlo, escribí /filtros."
    tg.send(chat_id, t, preview=False)
    db.kv_set(key, str(int(time.time())))
    return True


MSG_WAIT_MIN = 20
MSG_MAX = 900


def mensaje_ejemplo(user):
    nombre = (user.get("name") or "").split(" ")[0] or "[tu nombre]"
    return (f"Hola, buenas! Soy {nombre}. Vi tu anuncio del piso y me interesa mucho. Busco alquilar a largo plazo, "
            "[tu trabajo / situación] y puedo mandar la documentación que haga falta. Puedo visitarlo [días y horarios]. "
            "¿Sigue disponible? Gracias!")


def guardar_mensaje(db, user, text):
    db.kv_set(f"msg_{user['id']}", text.strip()[:MSG_MAX])
    db.kv_set(f"msgwait_{user['id']}", "")


def take_msg_wait(db, user):
    """True si esta persona toco /mimensaje hace poco y falta su texto."""
    raw = db.kv_get(f"msgwait_{user['id']}")
    if not raw:
        return False
    try:
        return time.time() - int(raw) <= MSG_WAIT_MIN * 60
    except ValueError:
        return False


def handle_contact(db, tg, cb):
    """Boton ✉️ Escribirle: devuelve el mensaje guardado de la persona (o uno de ejemplo para que lo personalice)."""
    msg = cb.get("message") or {}
    chat_id = (msg.get("chat") or {}).get("id")
    me = db.user_by_chat(chat_id) if chat_id is not None else None
    tg.answer_callback(cb.get("id"), "")
    if not me:
        return
    link = re.search(r"https?://\S+", msg.get("text") or msg.get("caption") or "")
    donde = f"\n\nPiso: {html.escape(link.group(0))}" if link else ""
    guardado = db.kv_get(f"msg_{me['id']}")
    if guardado:
        tg.send(chat_id, "✉️ Tu mensaje, tocalo para copiarlo y pegalo en la web o el WhatsApp de la inmobiliaria:\n\n"
                         f"<code>{html.escape(guardado)}</code>{donde}\n\nCambiarlo: /mimensaje", preview=False)
    else:
        tg.send(chat_id, "✉️ Todavía no guardaste tu mensaje. Te dejo uno de ejemplo, tocalo para copiarlo:\n\n"
                         f"<code>{html.escape(mensaje_ejemplo(me))}</code>{donde}\n\n"
                         "Los mensajes personalizados reciben más respuestas. Mandame /mimensaje, escribí el tuyo una vez "
                         "y desde ahora este botón te lo trae listo.", preview=False)


def take_reason_wait(db, user):
    """Link del piso si esta persona dijo 'Otro' hace poco y falta su texto; lo consume."""
    raw = db.kv_get(f"reason_wait_{user['id']}")
    if not raw:
        return None
    db.kv_set(f"reason_wait_{user['id']}", "")
    ts, _, link = str(raw).partition("|")
    try:
        fresh = time.time() - int(ts) <= REASON_WAIT_MIN * 60
    except ValueError:
        fresh = False
    return link if fresh else None


def handle_vote(db, tg, cb):
    """Botones 👍/👎 de los avisos: callback_data = v:up:<id evento> o v:dn:<id evento>."""
    m = re.fullmatch(r"v:(up|dn|sc):(\d{1,18})", cb.get("data") or "")
    msg = cb.get("message") or {}
    chat_id = (msg.get("chat") or {}).get("id")
    me = db.user_by_chat(chat_id) if chat_id is not None and m else None
    if me:
        # el voto guarda tambien el link del piso (sale del texto del aviso): los avisos de
        # "disponible ahora" no tienen numero de evento, y asi se sabe de que piso es cada voto
        link = re.search(r"https?://\S+", msg.get("text") or msg.get("caption") or "")
        link = link.group(0) if link else None
        kind = m.group(1)
        up = kind == "up"
        edit = getattr(tg, "edit_buttons", None)
        if kind == "sc":
            registrar_estafa(db, tg, me, link, int(m.group(2)))
            if edit and msg.get("message_id") is not None:
                edit(chat_id, msg["message_id"], alert_buttons(m.group(2), "sc"))
            tg.answer_callback(cb.get("id"), "¡Gracias! Lo marqué para revisar. Si otra persona también lo marca, lo saco para todas.")
            return
        db.clear_vote(me["id"], int(m.group(2)), link)   # cambiar de opinion reemplaza, no suma
        db.add_feedback(me["id"], "vote_up" if up else "vote_down", message=link, event_id=int(m.group(2)))
        if edit and msg.get("message_id") is not None:   # el boton elegido queda marcado
            edit(chat_id, msg["message_id"], alert_buttons(m.group(2), kind))
    if me and not up:
        if hasattr(tg, "send"):
            ask_reason(tg, chat_id, link, m.group(2))
        nudge_filters(db, tg, me, chat_id)
    tg.answer_callback(cb.get("id"), ("¡Gracias! Tus favoritos con link los ves con /utiles." if up else "¡Gracias por tu voto! Podés cambiarlo cuando quieras.") if me else "")


def process_updates(db, tg, admin_chat_id=None, landing_url="", send_invite=None, poll=0):
    offset = int(db.kv_get("tg_offset") or 0)
    updates = tg.get_updates(offset, poll=poll) if poll else tg.get_updates(offset)
    for u in updates:
        try:
            handle_update(db, tg, u, admin_chat_id or os.environ.get("TELEGRAM_CHAT_ID"), landing_url, send_invite)
        except Exception as e:  # un mensaje raro no puede trabar la cola
            print(f"[link] error con update {u.get('update_id')}: {e}")
        offset = max(offset, u["update_id"] + 1)
    if updates:
        db.kv_set("tg_offset", offset)
    return len(updates)


def run_once(db, tg, landing_url="", send_invite=None, quiet=False, send_confirmation=None, poll=0):
    """Una pasada completa del bot: atiende mensajes y manda las encuestas que toquen."""
    from survey import send_surveys
    n = process_updates(db, tg, landing_url=landing_url, send_invite=send_invite, poll=poll)
    surveys = send_surveys(db, tg)
    signups = notify_new_signups(db, tg, os.environ.get("TELEGRAM_CHAT_ID"))
    confirmed = confirm_new_signups(db, send_confirmation)
    housekeeping_throttled(db, tg, os.environ.get("TELEGRAM_CHAT_ID"), landing_url, send_invite)
    if confirmed:
        print(f"[link] {confirmed} confirmaciones de lista de espera enviadas")
    if not quiet or n or surveys or signups:
        print(f"[link] {n} mensajes procesados, {surveys} encuestas enviadas, {signups} personas nuevas avisadas")
    return n


if __name__ == "__main__":
    from config import TELEGRAM_BOT_TOKEN
    import mailer
    from db import SupabaseDB
    from tg import Telegram

    db = SupabaseDB(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    run_once(db, Telegram(TELEGRAM_BOT_TOKEN), landing_url=os.environ.get("LANDING_URL", ""),
             send_invite=mailer.send_invite if mailer.configured() else None,
             send_confirmation=mailer.send_waitlist_confirmation if mailer.configured() else None)
