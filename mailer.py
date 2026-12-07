# -*- coding: utf-8 -*-
"""
Envio de la invitacion por mail (SMTP). Al aprobar a alguien con /invitar,
el link personal le llega a su casilla: asi el mail queda verificado (solo
lo recibe quien es dueña de esa casilla).

Variables de entorno (GitHub Secrets):
  SMTP_USER       casilla desde la que se manda (ej. una cuenta de Gmail)
  SMTP_PASSWORD   contraseña de aplicacion (en Gmail: Cuenta de Google > Seguridad > Contraseñas de aplicaciones)
  SMTP_HOST       default smtp.gmail.com
  SMTP_PORT       default 465
  SMTP_SECURITY   ssl (default), starttls o none
  SMTP_FROM_NAME  nombre que ve quien recibe (default: Alerta de pisos BCN)
"""
import html
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

SUBJECT = "Tu acceso a Alerta de pisos BCN"


def configured():
    return bool(os.environ.get("SMTP_USER") and os.environ.get("SMTP_PASSWORD"))


def build_invite(to_email, name, link, from_addr, from_name):
    first = (name or "").strip().split(" ")[0] or "hola"
    text = (
        f"Hola {first}!\n\n"
        "Ya podés entrar a la beta de Alerta de pisos BCN. Con tu link personal elegís qué "
        "buscás (zonas, precio, metros) y conectás Telegram para recibir los avisos apenas "
        "se publique un piso nuevo.\n\n"
        f"Tu acceso: {link}\n\n"
        "Es personal, no lo compartas. Cualquier cosa, respondé este mail.\n\n"
        "Luli (@luliienbarcelona)\n"
    )
    safe_link = html.escape(link, quote=True)
    body = (
        f"<p>Hola {html.escape(first)}!</p>"
        "<p>Ya podés entrar a la beta de <b>Alerta de pisos BCN</b>. Con tu link personal elegís "
        "qué buscás (zonas, precio, metros) y conectás Telegram para recibir los avisos apenas se "
        "publique un piso nuevo.</p>"
        f'<p><a href="{safe_link}" style="display:inline-block;background:#006048;color:#fff;'
        'padding:12px 20px;border-radius:10px;text-decoration:none;font-weight:600">Entrar a la beta</a></p>'
        f'<p style="color:#6b665f;font-size:13px">Si el botón no anda, copiá este link: {safe_link}<br>'
        "Es personal, no lo compartas. Cualquier cosa, respondé este mail.</p>"
        "<p>Luli (@luliienbarcelona)</p>"
    )
    msg = EmailMessage()
    msg["Subject"] = SUBJECT
    msg["From"] = formataddr((from_name, from_addr))
    msg["To"] = to_email
    msg.set_content(text)
    msg.add_alternative(body, subtype="html")
    return msg


WAITLIST_SUBJECT = "Estás en la lista de espera de Alerta de pisos BCN"


def build_waitlist_confirmation(to_email, name, from_addr, from_name):
    first = (name or "").strip().split(" ")[0] or "hola"
    text = (
        f"Hola {first}!\n\n"
        "Gracias por anotarte a la beta de Alerta de pisos BCN. Los primeros 20 lugares ya se "
        "ocuparon, así que quedaste en la lista de espera.\n\n"
        "Voy sumando gente de a tandas, a medida que mejoro la herramienta con el feedback de "
        "las primeras personas. Apenas haya un lugar para vos, te llega otro mail con tu acceso "
        "personal. Mientras tanto no tenés que hacer nada.\n\n"
        "Si no ves mis mails, revisá la carpeta de spam. Y si querés contarme algo más de lo que "
        "buscás, respondé este mail.\n\n"
        "Luli (@luliienbarcelona)\n"
    )
    body = (
        f"<p>Hola {html.escape(first)}!</p>"
        "<p>Gracias por anotarte a la beta de <b>Alerta de pisos BCN</b>. Los primeros 20 lugares ya "
        "se ocuparon, así que quedaste en la <b>lista de espera</b>.</p>"
        "<p>Voy sumando gente de a tandas, a medida que mejoro la herramienta con el feedback de las "
        "primeras personas. Apenas haya un lugar para vos, te llega otro mail con tu acceso personal. "
        "Mientras tanto no tenés que hacer nada.</p>"
        '<p style="color:#6b665f;font-size:13px">Si no ves mis mails, revisá la carpeta de spam. '
        "Y si querés contarme algo más de lo que buscás, respondé este mail.</p>"
        "<p>Luli (@luliienbarcelona)</p>"
    )
    msg = EmailMessage()
    msg["Subject"] = WAITLIST_SUBJECT
    msg["From"] = formataddr((from_name, from_addr))
    msg["To"] = to_email
    msg.set_content(text)
    msg.add_alternative(body, subtype="html")
    return msg


def _send(msg):
    user = os.environ["SMTP_USER"]
    password = os.environ["SMTP_PASSWORD"]
    host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
    port = int(os.environ.get("SMTP_PORT", "465"))
    security = os.environ.get("SMTP_SECURITY", "ssl").lower()
    if security == "ssl":
        with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=30) as s:
            s.login(user, password)
            s.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=30) as s:
            if security == "starttls":
                s.starttls(context=ssl.create_default_context())
            if security != "none":
                s.login(user, password)
            s.send_message(msg)


def send_waitlist_confirmation(to_email, name):
    """Mail de "estas en la lista de espera". Lanza excepcion si falla."""
    from_name = os.environ.get("SMTP_FROM_NAME", "Alerta de pisos BCN")
    _send(build_waitlist_confirmation(to_email, name, os.environ["SMTP_USER"], from_name))


def send_invite(to_email, name, link):
    """Manda la invitacion. Lanza excepcion si falla (el que llama decide que hacer)."""
    user = os.environ["SMTP_USER"]
    password = os.environ["SMTP_PASSWORD"]
    host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
    port = int(os.environ.get("SMTP_PORT", "465"))
    security = os.environ.get("SMTP_SECURITY", "ssl").lower()
    from_name = os.environ.get("SMTP_FROM_NAME", "Alerta de pisos BCN")
    msg = build_invite(to_email, name, link, user, from_name)

    if security == "ssl":
        with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=30) as s:
            s.login(user, password)
            s.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=30) as s:
            if security == "starttls":
                s.starttls(context=ssl.create_default_context())
            if security != "none":
                s.login(user, password)
            s.send_message(msg)
