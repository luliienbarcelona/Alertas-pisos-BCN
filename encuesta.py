# -*- coding: utf-8 -*-
"""
Encuesta de balance con botones (la beta es gratis a cambio de feedback). La manda la admin con /encuesta.
Estado por persona en kv: enc_<id> = numero de la pregunta que toca; encres_<id> = respuestas "q1=4;q2=b;...".
Las preguntas 1-5 son botones; las 6 y 7 se contestan con un mensaje comun.
"""
import html

CERRADAS = [
    ("¿Qué tan útil te resultaron los avisos?",
     [("1 ⭐", "1"), ("2 ⭐", "2"), ("3 ⭐", "3"), ("4 ⭐", "4"), ("5 ⭐", "5")], "util"),
    ("¿Cuántos avisos viste que no te interesaban?",
     [("Casi ninguno", "a"), ("Algunos", "b"), ("Bastantes", "c"), ("La mayoría", "d")], "irrelevantes"),
    ("¿A cuántas inmobiliarias les escribiste por un aviso de acá?",
     [("A ninguna", "a"), ("1 a 3", "b"), ("4 a 10", "c"), ("Más de 10", "d")], "escribi"),
    ("¿Conseguiste alguna visita?",
     [("Ninguna todavía", "a"), ("Una", "b"), ("Dos o más", "c"), ("Ya alquilé 🎉", "d")], "visitas"),
    ("¿Se la recomendarías a una amiga que busca piso?",
     [("Sí", "a"), ("Tal vez", "b"), ("No", "c")], "recomienda"),
]
ABIERTAS = [
    ("Si tuvieras que describirle esta herramienta a una amiga en una frase, ¿cómo lo harías? ✍️", "describe"),
    ("Última: si pudieras agregarle o cambiarle UNA cosa, ¿cuál sería? ✍️", "cambiaria"),
]
TOTAL = len(CERRADAS) + len(ABIERTAS)

INTRO = (
    "Hola {first}! 👋 Ya pasaron unas semanas desde que lanzamos la beta. Como la herramienta es gratis a cambio de "
    "tu opinión, me ayudás muchísimo si contestás estas {total} preguntas rápidas (casi todas con un toque). "
    "Dura menos de 2 minutos."
)


def _fila(qn, opciones):
    return [[(label, f"q:{qn}:{code}") for label, code in opciones[:3]], [(l, f"q:{qn}:{c}") for l, c in opciones[3:]]]


def pregunta(tg, chat_id, qn, intro=None):
    """Manda la pregunta numero qn (1..TOTAL)."""
    cab = (intro + "\n\n") if intro else ""
    if qn <= len(CERRADAS):
        texto, opciones, _ = CERRADAS[qn - 1]
        filas = [f for f in _fila(qn, opciones) if f]
        tg.send(chat_id, f"{cab}<b>{qn}/{TOTAL}</b> {html.escape(texto)}", buttons=filas, preview=False)
    else:
        texto, _ = ABIERTAS[qn - len(CERRADAS) - 1]
        tg.send(chat_id, f"{cab}<b>{qn}/{TOTAL}</b> {html.escape(texto)}\n\nEscribime tu respuesta como mensaje común.",
                preview=False)


def empezar(db, tg, user):
    """Arranca la encuesta para una persona. Devuelve True si Telegram entrego el mensaje."""
    first = (user.get("name") or "").split(" ")[0] or ""
    db.kv_set(f"enc_{user['id']}", "1")
    db.kv_set(f"encres_{user['id']}", "")
    try:
        pregunta(tg, user["telegram_chat_id"], 1, INTRO.format(first=first, total=TOTAL))
        return True
    except Exception:
        return False


def _guardar(db, user_id, clave, valor):
    actual = db.kv_get(f"encres_{user_id}") or ""
    db.kv_set(f"encres_{user_id}", (actual + ";" if actual else "") + f"{clave}={valor}")


def _fin(db, tg, user, chat_id):
    db.kv_set(f"enc_{user['id']}", "hecha")
    tg.send(chat_id, "¡Listo, gracias! 🙌 Lo leo yo y lo uso para mejorar la herramienta.", preview=False)


def responder_boton(db, tg, cb):
    """Callback q:<n>:<codigo>. Ignora toques repetidos o de una pregunta que ya no toca."""
    import re
    m = re.fullmatch(r"q:(\d{1,2}):(\w{1,3})", cb.get("data") or "")
    chat_id = ((cb.get("message") or {}).get("chat") or {}).get("id")
    me = db.user_by_chat(chat_id) if m and chat_id is not None else None
    if not me:
        tg.answer_callback(cb.get("id"), "")
        return
    qn, code = int(m.group(1)), m.group(2)
    if str(db.kv_get(f"enc_{me['id']}")) != str(qn) or qn > len(CERRADAS):
        tg.answer_callback(cb.get("id"), "Ya contestaste esta.")
        return
    _guardar(db, me["id"], CERRADAS[qn - 1][2], code)
    db.kv_set(f"enc_{me['id']}", str(qn + 1))
    tg.answer_callback(cb.get("id"), "¡Gracias!")
    pregunta(tg, chat_id, qn + 1)


def espera_texto(db, user):
    """Numero de la pregunta abierta que esta esperando respuesta, o None."""
    raw = str(db.kv_get(f"enc_{user['id']}") or "")
    return int(raw) if raw.isdigit() and int(raw) > len(CERRADAS) else None


def responder_texto(db, tg, user, chat_id, text, admin_chat_id):
    """Guarda la respuesta abierta, la manda a la admin (para poder contestarle) y sigue."""
    qn = espera_texto(db, user)
    etiqueta = ABIERTAS[qn - len(CERRADAS) - 1][1]
    db.add_feedback(user["id"], "text", message=f"[Encuesta {etiqueta}] {text[:2000]}")
    if admin_chat_id:
        tg.send(admin_chat_id, f"💬 Feedback de {html.escape(user.get('name') or '?')} (#{user['id']}):\n"
                               f"[Encuesta, {etiqueta}] {html.escape(text[:3000])}")
    if qn < TOTAL:
        db.kv_set(f"enc_{user['id']}", str(qn + 1))
        pregunta(tg, chat_id, qn + 1)
    else:
        _fin(db, tg, user, chat_id)


def resultados(db):
    """Texto resumen para la admin: cuantas contestaron y como."""
    from collections import Counter
    tests = {u["id"] for u in db.users_basic() if u.get("is_test")}
    activos = [u for u in db.active_users() if u["id"] not in tests]   # las cuentas de prueba no cuentan
    enviadas = hechas = 0
    cont = {c[2]: Counter() for c in CERRADAS}
    for u in activos:
        estado = str(db.kv_get(f"enc_{u['id']}") or "")
        if not estado:
            continue
        enviadas += 1
        hechas += estado == "hecha"
        for par in (db.kv_get(f"encres_{u['id']}") or "").split(";"):
            if "=" in par:
                k, v = par.split("=", 1)
                if k in cont:
                    cont[k][v] += 1
    lineas = [f"📋 Encuesta: enviada a {enviadas}, completaron {hechas}."]
    for texto, opciones, clave in CERRADAS:
        if cont[clave]:
            nombres = {c: l for l, c in opciones}
            lineas.append(f"\n{texto}\n" + "\n".join(f"  {nombres.get(c, c)}: {n}" for c, n in sorted(cont[clave].items())))
    return "\n".join(lineas)
