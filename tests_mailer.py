import email, os, unittest
from email import policy
from aiosmtpd.controller import Controller
import mailer

class Box:
    def __init__(self): self.msgs = []
    async def handle_DATA(self, server, session, envelope):
        self.msgs.append(envelope); return "250 OK"

class T(unittest.TestCase):
    def test_send_invite_over_smtp(self):
        box = Box(); c = Controller(box, hostname="127.0.0.1", port=8026); c.start()
        os.environ.update(SMTP_USER="luli@example.com", SMTP_PASSWORD="x", SMTP_HOST="127.0.0.1",
                          SMTP_PORT="8026", SMTP_SECURITY="none", SMTP_FROM_NAME="Alerta de pisos BCN")
        try:
            self.assertTrue(mailer.configured())
            mailer.send_invite("ana@x.com", "Ana Pérez", "https://l.example/?c=abcd2345")
        finally:
            c.stop()
        self.assertEqual(len(box.msgs), 1)
        e = box.msgs[0]
        parsed = email.message_from_bytes(e.content, policy=policy.default)
        body = parsed.get_body(("plain",)).get_content() + parsed.get_body(("html",)).get_content()
        self.assertEqual(e.rcpt_tos, ["ana@x.com"])
        self.assertIn("https://l.example/?c=abcd2345", body); self.assertIn("Hola Ana", body)
        self.assertTrue(parsed["Subject"].startswith("Tu acceso")); self.assertIn("Entrar a la beta", body)

    def test_waitlist_confirmation(self):
        box = Box(); c = Controller(box, hostname="127.0.0.1", port=8027); c.start()
        os.environ.update(SMTP_USER="luli@example.com", SMTP_PASSWORD="x", SMTP_HOST="127.0.0.1",
                          SMTP_PORT="8027", SMTP_SECURITY="none", SMTP_FROM_NAME="Alerta de pisos BCN")
        try:
            mailer.send_waitlist_confirmation("ana@x.com", "Ana Pérez")
        finally:
            c.stop()
        e = box.msgs[0]
        parsed = email.message_from_bytes(e.content, policy=policy.default)
        body = parsed.get_body(("plain",)).get_content()
        self.assertEqual(e.rcpt_tos, ["ana@x.com"])
        self.assertIn("lista de espera", parsed["Subject"]); self.assertIn("Hola Ana", body)
        self.assertNotIn("\u2014", body)

    def test_not_configured(self):
        for k in ("SMTP_USER", "SMTP_PASSWORD"): os.environ.pop(k, None)
        self.assertFalse(mailer.configured())

if __name__ == "__main__": unittest.main()
