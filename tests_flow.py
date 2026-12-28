import unittest
from db import MemoryDB
from notify_users import deliver_pending
from telegram_link import handle_update, process_updates

class FakeTG:
    def __init__(self, results=None): self.sent=[]; self.results=list(results or [])
    def send(self, chat, text, preview=False, buttons=None, preview_url=None):
        r = self.results.pop(0) if self.results else "ok"
        if r=="ok": self.sent.append((chat,text)); self.buttons = getattr(self, "buttons", []) + [buttons]
        return r
    def answer_callback(self, cid, text=""): self.answered = getattr(self, "answered", []) + [(cid, text)]
    def get_updates(self, offset=0): return self.updates

L = lambda **k: dict(dict(zone="El Poblenou", district="Sant Martí", barrio="El Poblenou", price=1500, m2=60, beds=2,
    pets_status="unspecified", hidden_reason=None, source="A", url="https://a/1", rental_type="unknown"), **k)

class Notify(unittest.TestCase):
    def test_counts(self):
        db=MemoryDB(); tg=FakeTG()
        db.add_user(status="active", telegram_chat_id=1, filters={"max_price":1600})
        db.add_user(status="active", telegram_chat_id=2, filters={"max_price":1000})
        db.add_event(L()); db.add_event(L(url="https://a/2", price=900))
        deliver_pending(db,tg,sleep=lambda x:None)
        self.assertEqual(len(tg.sent),3)
        tg.sent.clear(); deliver_pending(db,tg,sleep=lambda x:None)
        self.assertEqual(tg.sent,[])                              # sin duplicados
    def test_retry_releases_cursor(self):
        db=MemoryDB(); u=db.add_user(status="active", telegram_chat_id=1)
        db.add_event(L()); db.add_event(L(url="https://a/2"))
        tg=FakeTG(["ok","retry"])
        s=deliver_pending(db,tg,sleep=lambda x:None)
        self.assertEqual((s["enviados"],s["reintentos"]),(1,1))
        self.assertEqual(db.users[u["id"]]["cursor_event_id"],1)  # reintenta el 2
        deliver_pending(db,tg,sleep=lambda x:None)
        self.assertEqual(len(tg.sent),2)
    def test_blocked_pauses(self):
        db=MemoryDB(); u=db.add_user(status="active", telegram_chat_id=1)
        db.add_event(L())
        deliver_pending(db,FakeTG(["blocked"]),sleep=lambda x:None)
        self.assertEqual(db.users[u["id"]]["status"],"paused")
    def test_claim_race(self):
        db=MemoryDB(); u=db.add_user(status="active", telegram_chat_id=1)
        db.add_event(L())
        self.assertTrue(db.claim(u["id"],0,1)); self.assertFalse(db.claim(u["id"],0,1))
    def test_hidden_not_sent(self):
        db=MemoryDB(); tg=FakeTG(); db.add_user(status="active", telegram_chat_id=1)
        db.add_event(L(hidden_reason="non_housing")); deliver_pending(db,tg,sleep=lambda x:None)
        self.assertEqual(tg.sent,[])

class Link(unittest.TestCase):
    def upd(self, chat, text): return {"update_id": 5, "message": {"chat":{"id":chat}, "text": text}}
    def test_start_links_without_flood(self):
        db=MemoryDB(); tg=FakeTG(); db.add_event(L()); db.add_event(L(url="x"))
        u=db.add_user(link_token="tok_abcdefgh12")
        handle_update(db,tg,self.upd(77,"/start tok_abcdefgh12"),None,"https://l")
        self.assertEqual((db.users[u["id"]]["status"],db.users[u["id"]]["telegram_chat_id"],db.users[u["id"]]["cursor_event_id"]),("active",77,2))
        self.assertIn("vinculad", tg.sent[0][1])
    def test_bad_token(self):
        db=MemoryDB(); tg=FakeTG()
        handle_update(db,tg,self.upd(77,"/start nopenopenope"),None,"https://l")
        self.assertIn("no es válido", tg.sent[0][1])
    def test_pause_resume_delete(self):
        db=MemoryDB(); tg=FakeTG(); u=db.add_user(status="active", telegram_chat_id=9)
        handle_update(db,tg,self.upd(9,"/pausar"),None,""); self.assertEqual(db.users[u["id"]]["status"],"paused")
        handle_update(db,tg,self.upd(9,"/reanudar"),None,""); self.assertEqual(db.users[u["id"]]["status"],"active")
        handle_update(db,tg,self.upd(9,"/borrarme"),None,""); self.assertNotIn(u["id"],db.users)
    def test_admin_only(self):
        db=MemoryDB(); tg=FakeTG(); db.waitlist[1]={"id":1,"name":"Ana","email":"a@x.com","looking_for":"2 hab","invited":False}
        handle_update(db,tg,self.upd(5,"/pendientes"),"99","https://l")
        self.assertIn("No entendí", tg.sent[0][1])                # no admin
        tg.sent.clear()
        handle_update(db,tg,self.upd(99,"/pendientes"),"99","https://l"); self.assertIn("Ana", tg.sent[0][1])
        handle_update(db,tg,self.upd(99,"/invitar 1 ig-story"),"99","https://l")
        self.assertIn("https://l?c=", tg.sent[-1][1]); self.assertTrue(db.waitlist[1]["invited"])
    def test_offset(self):
        db=MemoryDB(); tg=FakeTG(); tg.updates=[self.upd(1,"/ayuda")]
        process_updates(db,tg,"1","")
        self.assertEqual(db.kv_get("tg_offset"),"6")

if __name__=="__main__": unittest.main()


class Invite(unittest.TestCase):
    def setUp(self):
        self.db = MemoryDB(); self.tg = FakeTG()
        self.db.waitlist[1] = {"id": 1, "name": "Ana Pérez", "email": "ana@x.com", "looking_for": "", "invited": False, "newsletter": True}
    def upd(self, text): return {"update_id": 1, "message": {"chat": {"id": 99}, "text": text}}
    def test_invite_sends_mail_and_keeps_newsletter(self):
        sent = []
        handle_update(self.db, self.tg, self.upd("/invitar 1 ig-story"), "99", "https://l", send_invite=lambda *a: sent.append(a))
        self.assertEqual(sent[0][0], "ana@x.com"); self.assertIn("https://l?c=", sent[0][2])
        self.assertIn("Invitación enviada", self.tg.sent[-1][1])
        self.assertTrue(self.db.users[1]["newsletter"])
    def test_invite_mail_failure_falls_back_to_link(self):
        def boom(*a): raise RuntimeError("smtp caído")
        handle_update(self.db, self.tg, self.upd("/invitar 1"), "99", "https://l", send_invite=boom)
        self.assertIn("No pude mandar el mail", self.tg.sent[-1][1]); self.assertIn("https://l?c=", self.tg.sent[-1][1])
        self.assertTrue(self.db.waitlist[1]["invited"])
    def test_invite_without_smtp(self):
        handle_update(self.db, self.tg, self.upd("/invitar 1"), "99", "https://l")
        self.assertIn("reenviala vos", self.tg.sent[-1][1])


class Feedback(unittest.TestCase):
    def setUp(self):
        self.db = MemoryDB(); self.tg = FakeTG()
        self.u = self.db.add_user(name="Ana", telegram_chat_id=5, status="active")
    def msg(self, text, chat=5): return {"update_id": 1, "message": {"chat": {"id": chat}, "text": text}}
    def test_alerts_carry_vote_buttons(self):
        self.db.add_event(L())
        deliver_pending(self.db, self.tg, sleep=lambda s: None)
        self.assertEqual(self.tg.buttons[-1][0][0][1], "v:up:1"); self.assertEqual(self.tg.buttons[-1][0][1][1], "v:dn:1")
    def test_vote(self):
        cb = {"id": "c1", "data": "v:dn:7", "message": {"chat": {"id": 5}}}
        handle_update(self.db, self.tg, {"update_id": 1, "callback_query": cb}, "99", "https://l")
        self.assertEqual(self.db.feedback[-1]["kind"], "vote_down"); self.assertEqual(self.db.feedback[-1]["event_id"], 7)
        self.assertEqual(self.tg.answered[-1][0], "c1")
    def test_vote_from_stranger_or_garbage_is_ignored(self):
        for cb in ({"id": "c", "data": "v:up:1", "message": {"chat": {"id": 404}}},
                   {"id": "c", "data": "hack", "message": {"chat": {"id": 5}}}):
            handle_update(self.db, self.tg, {"update_id": 1, "callback_query": cb}, "99", "https://l")
        self.assertEqual(self.db.feedback, [])
    def test_feedback_command_and_free_text_reach_admin(self):
        handle_update(self.db, self.tg, self.msg("/feedback Falta Sants <b>"), "99", "https://l")
        handle_update(self.db, self.tg, self.msg("me encantó"), "99", "https://l")
        self.assertEqual([f["message"] for f in self.db.feedback], ["Falta Sants <b>", "me encantó"])
        admin = [t for c, t in self.tg.sent if c == "99"]
        self.assertEqual(len(admin), 2); self.assertIn("&lt;b&gt;", admin[0])
    def test_unlinked_person_free_text_is_not_feedback(self):
        handle_update(self.db, self.tg, self.msg("hola", chat=777), "99", "https://l")
        self.assertEqual(self.db.feedback, [])
    def test_survey_after_7_days_only_once(self):
        from datetime import datetime, timedelta, timezone
        from survey import send_surveys
        self.u["linked_at"] = datetime.now(timezone.utc) - timedelta(days=8)
        new = self.db.add_user(name="Bea", telegram_chat_id=6, status="active")
        new["linked_at"] = datetime.now(timezone.utc) - timedelta(days=2)
        self.assertEqual(send_surveys(self.db, self.tg), 1)
        self.assertEqual(send_surveys(self.db, self.tg), 0)
        self.assertEqual(self.tg.sent[-1][0], 5)
    def test_start_sets_linked_at_once(self):
        u = self.db.add_user(name="Cris", link_token="tok12345678")
        handle_update(self.db, self.tg, self.msg("/start tok12345678", chat=8), "99", "https://l")
        first = self.db.users[u["id"]]["linked_at"]
        handle_update(self.db, self.tg, self.msg("/start tok12345678", chat=8), "99", "https://l")
        self.assertEqual(self.db.users[u["id"]]["linked_at"], first)


class ProjectUrl(unittest.TestCase):
    def test_normalizes_common_paste_mistakes(self):
        from db import project_url
        for raw in ("https://abc.supabase.co", "https://abc.supabase.co/", " https://abc.supabase.co/rest/v1/ ",
                    "https://abc.supabase.co/rest/v1"):
            self.assertEqual(project_url(raw), "https://abc.supabase.co")
        with self.assertRaises(ValueError): project_url("abc.supabase.co")


class RunOnce(unittest.TestCase):
    def test_full_pass_runs_without_errors(self):
        from telegram_link import run_once
        db = MemoryDB(); tg = FakeTG(); tg.get_updates = lambda offset=0: []
        self.assertEqual(run_once(db, tg, landing_url="https://l"), 0)


class SignupAlerts(unittest.TestCase):
    def setUp(self):
        self.db = MemoryDB(); self.tg = FakeTG()
        self.db.waitlist[1] = {"id": 1, "name": "Ana", "email": "ana@x.com", "looking_for": "2 hab en Gràcia",
                               "invited": False, "newsletter": False, "source_tag": "ig-story"}
    def test_admin_is_told_once_with_invite_button(self):
        from telegram_link import notify_new_signups
        self.assertEqual(notify_new_signups(self.db, self.tg, "99"), 1)
        self.assertEqual(notify_new_signups(self.db, self.tg, "99"), 0)
        self.assertIn("ig-story", self.tg.sent[-1][1]); self.assertEqual(self.tg.buttons[-1][0][0][1], "inv:1")
        self.db.waitlist[2] = {"id": 2, "name": "Bea", "email": "b@x.com", "invited": False}
        self.assertEqual(notify_new_signups(self.db, self.tg, "99"), 1)
    def test_button_invites_only_from_admin_and_only_once(self):
        sent = []
        def press(chat):
            cb = {"id": "c", "data": "inv:1", "message": {"chat": {"id": chat}}}
            handle_update(self.db, self.tg, {"update_id": 1, "callback_query": cb}, "99", "https://l",
                          send_invite=lambda *a: sent.append(a))
        press(555); self.assertEqual(sent, [])            # alguien que no es la admin
        press(99); self.assertEqual(len(sent), 1)         # la admin
        press(99); self.assertEqual(len(sent), 1)         # segundo toque: no duplica
        self.assertIn("ya estaba invitada", self.tg.sent[-1][1])
        self.assertEqual(self.db.users[1]["source_tag"], "ig-story")


class TestRelinkSameChat(unittest.TestCase):
    def test_chat_pasa_a_la_cuenta_nueva(self):
        from db import MemoryDB
        db = MemoryDB()
        a = db.create_user("A", "a@x.com", None)
        b = db.create_user("B", "b@x.com", None)
        db.link_user(a["id"] if isinstance(a, dict) else a, 5, 0)
        db.link_user(b["id"] if isinstance(b, dict) else b, 5, 0)
        self.assertEqual(db.user_by_chat(5)["email"], "b@x.com")


class TestBorrarmeLimpiaListaDeEspera(unittest.TestCase):
    def test_borra_usuario_y_lista_de_espera(self):
        from db import MemoryDB
        db = MemoryDB()
        db.waitlist[1] = {"id": 1, "name": "A", "email": "A@x.com", "invited": True}
        u = db.create_user("A", "a@x.com", None, waitlist_id=1)
        uid = u["id"] if isinstance(u, dict) else u
        db.delete_user(uid)
        self.assertEqual(db.waitlist, {})
        self.assertNotIn(uid, db.users)


class TestPisosDisponiblesAlVincular(unittest.TestCase):
    def _fake_tg(self):
        class T:
            sent = []
            def send(self, chat, text, preview=False, buttons=None, preview_url=None):
                self.sent.append((chat, text, preview_url)); return "ok"
            def answer_callback(self, *a, **k): pass
        t = T(); t.sent = []
        return t

    def _listing(self, key, source, url, price=1200, seen=None):
        from datetime import datetime, timezone, timedelta
        return {"key": key, "source": source, "url": url, "zone": "Gràcia", "district": "Gràcia",
                "barrio": "Vila de Gràcia", "price": price, "m2": 60, "beds": 2, "rental_type": "long_term",
                "pets_status": "unspecified", "needs_review": False, "hidden_reason": None, "title": "Piso",
                "last_seen_at": seen or datetime.now(timezone.utc)}

    def test_muestra_solo_los_activos_que_encajan_y_en_el_primer_vinculo(self):
        from datetime import datetime, timezone, timedelta
        from db import MemoryDB
        from telegram_link import handle_update
        now = datetime.now(timezone.utc)
        db = MemoryDB()
        db.listings = [
            self._listing("a", "Ag1", "https://x/a"),                                   # activo y encaja
            self._listing("b", "Ag1", "https://x/b", price=5000),                        # activo pero caro
            self._listing("c", "Ag1", "https://x/c", seen=now - timedelta(hours=3)),     # ya no se ve: se bajo
            self._listing("d", "Ag2", "https://x/d", seen=now - timedelta(hours=3)),     # otra fuente, tambien vieja
            self._listing("e", "Ag2", "https://x/e", seen=now - timedelta(hours=3)),
        ]
        u = db.add_user(filters={"districts": ["Gràcia"], "max_price": 2000})
        tg = self._fake_tg()
        upd = {"message": {"chat": {"id": 77}, "text": "/start " + u["link_token"]}}
        handle_update(db, tg, upd, "1", "https://l/")
        urls = [s[2] for s in tg.sent if s[2]]
        # d y e son de una fuente cuya ultima pasada fue hace 3 h (por ejemplo si fallo): se
        # siguen mostrando porque no hay prueba de que se hayan bajado
        self.assertEqual(sorted(urls), ["https://x/a", "https://x/d", "https://x/e"])
        self.assertIn("https://x/a", urls)
        self.assertNotIn("https://x/b", urls)
        self.assertNotIn("https://x/c", urls)
        n = len(tg.sent)
        handle_update(db, tg, upd, "1", "https://l/")   # segundo /start: no repite los pisos
        self.assertEqual(len(tg.sent), n + 1)

    def test_sin_pisos_avisa_que_no_hay(self):
        from db import MemoryDB
        from telegram_link import handle_update
        db = MemoryDB(); db.listings = []
        u = db.add_user(filters={"districts": ["Gràcia"]})
        tg = self._fake_tg()
        handle_update(db, tg, {"message": {"chat": {"id": 5}, "text": "/start " + u["link_token"]}}, "1", "https://l/")
        self.assertTrue(any("no hay pisos publicados" in s[1] for s in tg.sent))


class TestVigilante(unittest.TestCase):
    def test_avisa_una_vez_y_avisa_la_recuperacion(self):
        from datetime import datetime, timezone, timedelta
        from db import MemoryDB
        import watchdog
        class T:
            def __init__(s): s.sent = []
            def send(s, chat, text, **k): s.sent.append(text); return "ok"
        db, tg = MemoryDB(), T()
        now = datetime.now(timezone.utc)
        db.kv_set("heartbeat", (now - timedelta(minutes=10)).isoformat())
        watchdog.check(db, tg, "1", now); self.assertEqual(tg.sent, [])
        db.kv_set("heartbeat", (now - timedelta(minutes=40)).isoformat())
        watchdog.check(db, tg, "1", now); watchdog.check(db, tg, "1", now)
        self.assertEqual(len(tg.sent), 1)          # una sola vez
        db.kv_set("heartbeat", now.isoformat())
        watchdog.check(db, tg, "1", now)
        self.assertEqual(len(tg.sent), 2)          # aviso de recuperacion
        watchdog.check(db, tg, "1", now); self.assertEqual(len(tg.sent), 2)


class TestVotoGuardaElLink(unittest.TestCase):
    def test_voto_con_link_del_piso(self):
        from db import MemoryDB
        from telegram_link import handle_vote
        db = MemoryDB()
        u = db.add_user(filters={})
        db.link_user(u["id"], 9, 0)
        class T:
            def answer_callback(s, *a, **k): s.last = a
        t = T()
        cb = {"id": "1", "data": "v:dn:0", "message": {"chat": {"id": 9},
              "text": "DISPONIBLE AHORA\\nLes Corts\\nhttps://x.com/piso-1"}}
        handle_vote(db, t, cb)
        self.assertEqual(db.feedback[-1]["message"], "https://x.com/piso-1")
        self.assertEqual(db.feedback[-1]["kind"], "vote_down")


class TestBorrarAdmin(unittest.TestCase):
    def test_borrar_por_mail_solo_admin(self):
        from db import MemoryDB
        from telegram_link import handle_update
        class T:
            def __init__(s): s.sent = []
            def send(s, chat, text, **k): s.sent.append(text); return "ok"
        db = MemoryDB(); tg = T()
        db.waitlist[1] = {"id": 1, "name": "A", "email": "a@x.com", "invited": True}
        db.create_user("A", "a@x.com", None, waitlist_id=1)
        handle_update(db, tg, {"message": {"chat": {"id": 5}, "text": "/borrar a@x.com"}}, "1", "https://l/")
        self.assertEqual(len(db.users), 1)            # una persona cualquiera no puede
        handle_update(db, tg, {"message": {"chat": {"id": 1}, "text": "/borrar A@x.com"}}, "1", "https://l/")
        self.assertEqual((len(db.users), len(db.waitlist)), (0, 0))
        self.assertIn("1 cuenta", tg.sent[-1])


class TestVotoVisible(unittest.TestCase):
    def test_voto_marca_el_boton_y_cambiar_no_cuenta_doble(self):
        from db import MemoryDB
        from telegram_link import handle_vote
        class T:
            def __init__(s): s.edits = []
            def answer_callback(s, *a, **k): pass
            def edit_buttons(s, chat, mid, buttons): s.edits.append(buttons)
        db = MemoryDB(); u = db.add_user(filters={}); db.link_user(u["id"], 9, 0); t = T()
        msg = {"chat": {"id": 9}, "message_id": 5, "text": "Piso\nhttps://x.com/p1"}
        handle_vote(db, t, {"id": "1", "data": "v:up:0", "message": msg})
        self.assertIn("✅", t.edits[-1][0][0][0])
        handle_vote(db, t, {"id": "2", "data": "v:dn:0", "message": msg})
        self.assertIn("✅", t.edits[-1][0][1][0])
        votos = [f for f in db.feedback if f["kind"].startswith("vote")]
        self.assertEqual([f["kind"] for f in votos], ["vote_down"])


class TestContadoresYReset(unittest.TestCase):
    def test_cuenta_pisos_recibidos_y_reset(self):
        from db import MemoryDB
        from telegram_link import handle_update
        class T:
            def __init__(s): s.sent = []
            def send(s, chat, text, **k): s.sent.append(text); return "ok"
        db, tg = MemoryDB(), T()
        u = db.add_user(name="Ana", filters={})
        db.bump_sent(u["id"], "alerts_sent", 3); db.bump_sent(u["id"], "backlog_sent", 5)
        handle_update(db, tg, {"message": {"chat": {"id": 1}, "text": "/usuarios"}}, "1", "https://l/")
        self.assertIn("avisos 3, disponibles 5", tg.sent[-1])
        handle_update(db, tg, {"message": {"chat": {"id": 1}, "text": "/reset"}}, "1", "https://l/")
        self.assertEqual(len(db.users), 1)                       # sin "confirmar" no borra
        handle_update(db, tg, {"message": {"chat": {"id": 7}, "text": "/reset confirmar"}}, "1", "https://l/")
        self.assertEqual(len(db.users), 1)                       # solo la admin
        handle_update(db, tg, {"message": {"chat": {"id": 1}, "text": "/reset confirmar"}}, "1", "https://l/")
        self.assertEqual(len(db.users), 0)


class TestCuentaDePrueba(unittest.TestCase):
    def test_prueba_no_cuenta_y_sobrevive_al_reset(self):
        from db import MemoryDB
        from telegram_link import handle_update
        class T:
            def __init__(s): s.sent = []
            def send(s, chat, text, **k): s.sent.append(text); return "ok"
        db, tg = MemoryDB(), T()
        mine = db.add_user(name="Luli", email="l@x.com", status="active")
        db.add_user(name="Ana", email="a@x.com", status="active")
        adm = lambda t: handle_update(db, tg, {"message": {"chat": {"id": 1}, "text": t}}, "1", "https://l/")
        adm("/prueba l@x.com")
        self.assertEqual(db.stats()["invitadas"], 1)
        adm("/usuarios"); self.assertIn("(prueba)", tg.sent[-1])
        adm("/reset confirmar")
        self.assertEqual(list(db.users), [mine["id"]])
        adm("/prueba l@x.com no"); self.assertEqual(db.stats()["invitadas"], 1)


class TestMensajesLargos(unittest.TestCase):
    def test_usuarios_se_parte_en_varios_mensajes(self):
        from db import MemoryDB
        from telegram_link import handle_update
        class T:
            def __init__(s): s.sent = []
            def send(s, chat, text, **k): s.sent.append(text); return "ok"
        db, tg = MemoryDB(), T()
        for i in range(60):
            db.add_user(name=f"Persona numero {i} con nombre largo", email=f"persona.numero.{i}.largo@ejemplo.com", filters={})
        handle_update(db, tg, {"message": {"chat": {"id": 1}, "text": "/usuarios"}}, "1", "https://l/")
        self.assertGreater(len(tg.sent), 1)
        self.assertTrue(all(len(m) <= 4096 for m in tg.sent))
        self.assertIn("Persona numero 59", "\n".join(tg.sent))


class TestUsuariosHtml(unittest.TestCase):
    def test_mail_y_nombre_no_rompen_el_html_de_telegram(self):
        from db import MemoryDB
        from telegram_link import handle_update
        class T:
            def __init__(s): s.sent = []
            def send(s, chat, text, **k): s.sent.append(text); return "ok"
        db, tg = MemoryDB(), T()
        db.add_user(name="Ana <b> & Co", email="ana@x.com", filters={})
        handle_update(db, tg, {"message": {"chat": {"id": 1}, "text": "/usuarios"}}, "1", "https://l/")
        out = "\n".join(tg.sent)
        self.assertNotIn("<ana@x.com>", out)
        self.assertIn("ana@x.com", out)
        self.assertIn("&lt;b&gt;", out)


class TestConfirmacionListaDeEspera(unittest.TestCase):
    def test_manda_una_sola_vez_y_sigue_si_una_falla(self):
        from telegram_link import confirm_new_signups
        db = MemoryDB()
        db.waitlist[1] = {"id": 1, "name": "Ana", "email": "ana@x.com", "invited": False}
        db.waitlist[2] = {"id": 2, "name": "Mala", "email": "mala@x.com", "invited": False}
        db.waitlist[3] = {"id": 3, "name": "Eva", "email": "eva@x.com", "invited": False}
        enviados = []
        def envio(to, name):
            if to == "mala@x.com":
                raise RuntimeError("casilla invalida")
            enviados.append(to)
        self.assertEqual(confirm_new_signups(db, envio), 2)
        self.assertEqual(enviados, ["ana@x.com", "eva@x.com"])
        self.assertEqual(confirm_new_signups(db, envio), 0)  # no repite
        db.waitlist[4] = {"id": 4, "name": "Zoe", "email": "zoe@x.com", "invited": False}
        self.assertEqual(confirm_new_signups(db, envio), 1)
        self.assertEqual(confirm_new_signups(db, None), 0)  # sin SMTP no hace nada


class TestListasDeVotos(unittest.TestCase):
    def upd(self, chat, text):
        return {"update_id": 1, "message": {"chat": {"id": chat}, "text": text}}

    def test_utiles_descartados_sinvotar(self):
        db = MemoryDB(); tg = FakeTG()
        u = db.add_user(status="active", telegram_chat_id=9, filters={"max_price": 2000})
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        db.listings = [L(url="https://a/1", last_seen_at=now), L(url="https://a/2", price=1700, last_seen_at=now),
                       L(url="https://a/3", price=1800, title="<x>", last_seen_at=now)]
        db.add_feedback(u["id"], "vote_up", message="https://a/1", event_id=1)
        db.add_feedback(u["id"], "vote_down", message="https://a/2", event_id=2)
        db.add_feedback(u["id"], "vote_down", message="https://a/9", event_id=3)   # ya no publicado
        handle_update(db, tg, self.upd(9, "/utiles"), None, "")
        self.assertIn("https://a/1", tg.sent[-1][1]); self.assertNotIn("https://a/2", tg.sent[-1][1])
        handle_update(db, tg, self.upd(9, "/descartados"), None, "")
        t = tg.sent[-1][1]
        self.assertIn("https://a/2", t); self.assertIn("https://a/9", t); self.assertIn("ya no figura", t)
        handle_update(db, tg, self.upd(9, "/sinvotar"), None, "")
        t = tg.sent[-1][1]
        self.assertIn("https://a/3", t); self.assertNotIn("https://a/1", t); self.assertNotIn("https://a/2", t)
        # cambiar de voto: el ultimo manda
        db.add_feedback(u["id"], "vote_up", message="https://a/2", event_id=2)
        handle_update(db, tg, self.upd(9, "/utiles"), None, "")
        self.assertIn("https://a/2", tg.sent[-1][1])
        # sin cuenta vinculada no responde estos comandos
        handle_update(db, tg, self.upd(555, "/utiles"), None, "")
        self.assertNotIn("https://a/", tg.sent[-1][1])


class TestComandoFiltros(unittest.TestCase):
    def test_filtros_manda_link_personal(self):
        db = MemoryDB(); tg = FakeTG()
        db.add_user(status="active", telegram_chat_id=9, code="abcd2345")
        handle_update(db, tg, {"update_id": 1, "message": {"chat": {"id": 9}, "text": "/filtros"}}, None, "https://l.example/")
        self.assertIn("https://l.example/?c=abcd2345", tg.sent[-1][1])


class TestResumenDiario(unittest.TestCase):
    def test_build(self):
        from datetime import datetime, timezone, timedelta
        import daily_summary as d
        now = datetime(2026, 12, 8, 7, 30, tzinfo=timezone.utc); iso = lambda h: (now - timedelta(hours=h)).isoformat()
        data = {"now": now,
                "users": [{"id": 1, "name": "Ana", "status": "active", "is_test": False, "telegram_chat_id": 5, "linked_at": iso(3), "created_at": iso(100), "alerts_sent": 4, "backlog_sent": 5},
                          {"id": 2, "name": "Luli", "status": "active", "is_test": True, "telegram_chat_id": 6, "linked_at": iso(300), "created_at": iso(300), "alerts_sent": 9, "backlog_sent": 9}],
                "waitlist": [{"id": 1, "source_tag": "ig", "created_at": iso(2), "invited": False}],
                "feedback": [{"id": 1, "user_id": 1, "kind": "vote_down", "message": "u", "created_at": iso(1)},
                             {"id": 2, "user_id": 1, "kind": "text", "message": "Muy <b>bueno</b>", "created_at": iso(1)},
                             {"id": 3, "user_id": 2, "kind": "vote_up", "message": "u", "created_at": iso(1)}],
                "events": [{"id": 1, "kind": "price_drop", "listing_key": "a", "silent": False}],
                "new_listings": [{"key": "a", "source": "Selekta", "hidden_reason": None}, {"key": "b", "source": "Loca", "hidden_reason": "room"}],
                "visits": [{"event": "landing_view", "source_tag": "ig"}], "active": [{"source": "Selekta"}],
                "heartbeat": iso(0.1), "prev_sent": 5}
        text, total = d.build(data)
        self.assertEqual(total, 9)                      # la cuenta de prueba no suma
        self.assertIn("👍 0  👎 1", text)               # el voto de la cuenta de prueba no cuenta
        self.assertIn("&lt;b&gt;", text)                # texto de terceros escapado
        self.assertIn("1 nuevos en 24 h (Selekta 1)", text)  # el piso oculto no cuenta
        self.assertIn("4 en 24 h", text)
        self.assertNotIn("—", text)


class TestSugerirFiltros(unittest.TestCase):
    def test_tres_negativos_seguidos_sugiere_filtros_una_vez(self):
        from db import MemoryDB
        from telegram_link import handle_vote, WELCOME
        class T:
            def __init__(s): s.sent = []
            def answer_callback(s, *a, **k): pass
            def send(s, chat, text, **k):
                if not text.startswith("¿Qué pasó"):   # la pregunta del motivo no cuenta
                    s.sent.append(text)
                return "ok"
        db = MemoryDB(); u = db.add_user(filters={}); db.link_user(u["id"], 9, 0); t = T()
        def vota(kind, n):
            handle_vote(db, t, {"id": "1", "data": f"v:{kind}:{n}", "message": {"chat": {"id": 9}, "text": f"Piso\nhttps://x.com/p{n}"}})
        vota("dn", 1); vota("dn", 2)
        self.assertEqual(t.sent, [])
        vota("dn", 3)
        self.assertEqual(len(t.sent), 1); self.assertIn("/filtros", t.sent[0])
        vota("dn", 4); vota("dn", 5)
        self.assertEqual(len(t.sent), 1)                # no insiste
        db2 = MemoryDB(); u2 = db2.add_user(filters={}); db2.link_user(u2["id"], 8, 0); t2 = T()
        for kind, n in (("dn", 1), ("up", 2), ("dn", 3), ("dn", 4)):
            handle_vote(db2, t2, {"id": "1", "data": f"v:{kind}:{n}", "message": {"chat": {"id": 8}, "text": f"P\nhttps://x.com/q{n}"}})
        self.assertEqual(t2.sent, [])                   # hubo un 👍 entre los ultimos 3
        self.assertIn("/filtros", WELCOME)


class TestAnuncio(unittest.TestCase):
    def test_vista_previa_y_confirmar(self):
        db = MemoryDB(); tg = FakeTG()
        a = db.add_user(status="active", telegram_chat_id=1); b = db.add_user(status="active", telegram_chat_id=2)
        db.add_user(status="paused", telegram_chat_id=3); db.add_user(status="active", telegram_chat_id=None)
        U = lambda t, c=99: {"update_id": 1, "message": {"chat": {"id": c}, "text": t}}
        handle_update(db, tg, U("/anunciar\nHola <3\nNovedad: /filtros"), "99", "")
        self.assertIn("2 persona", tg.sent[-1][1]); self.assertIn("Hola &lt;3", tg.sent[-1][1])
        self.assertEqual([c for c, _ in tg.sent if c != 99], [])         # la vista previa no sale a nadie
        handle_update(db, tg, U("/anunciar confirmar", 5), "99", "")      # no admin: no hace nada
        self.assertEqual([c for c, _ in tg.sent if c in (1, 2)], [])
        handle_update(db, tg, U("/anunciar confirmar"), "99", "")
        self.assertEqual(sorted(c for c, _ in tg.sent if c in (1, 2, 3)), [1, 2])   # pausada y sin Telegram, no
        n = len(tg.sent); handle_update(db, tg, U("/anunciar confirmar"), "99", "")
        self.assertIn("No hay ningún anuncio", tg.sent[-1][1]); self.assertEqual(len([1 for c, _ in tg.sent if c in (1, 2)]), 2)


class TestCupoAutomatico(unittest.TestCase):
    def setUp(self):
        import telegram_link
        self._auto = telegram_link.AUTO_INVITAR
        telegram_link.AUTO_INVITAR = True      # estos tests prueban la invitacion automatica, que hoy esta apagada por defecto
        self.addCleanup(setattr, telegram_link, "AUTO_INVITAR", self._auto)
        from datetime import datetime, timezone, timedelta
        self.now = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)
        self.old = (self.now - timedelta(hours=60)).isoformat()
        self.new = (self.now - timedelta(hours=5)).isoformat()

    def test_pausa_las_inactivas_y_invita_a_la_siguiente(self):
        from telegram_link import housekeeping
        db = MemoryDB(); tg = FakeTG()
        db.kv_set("cupo_max", 3)
        db.add_user(status="active", telegram_chat_id=1, created_at=self.old)
        db.add_user(status="invited", telegram_chat_id=None, created_at=self.old, name="Vieja")     # se pausa
        db.add_user(status="invited", telegram_chat_id=None, created_at=self.new)                    # todavia tiene tiempo
        db.add_user(status="invited", telegram_chat_id=None, created_at=self.old, is_test=True)      # prueba: no se toca
        for i, n in enumerate(("W1", "W2", "W3")):
            db.waitlist[i + 1] = {"id": i + 1, "name": n, "email": f"{n}@x.com", "invited": False}
        enviados = []
        paused, invited = housekeeping(db, tg, "99", "https://l.example/", lambda to, name, link: enviados.append(to), now=self.now)
        self.assertEqual((paused, invited), (1, 1))               # 3 de cupo: activa + nueva + W1
        self.assertEqual(enviados, ["W1@x.com"])
        self.assertIn("Vieja", " ".join(t for _, t in tg.sent))
        self.assertEqual(housekeeping(db, tg, "99", "https://l.example/", lambda *a: None, now=self.now), (0, 0))   # cupo lleno

    def test_antes_de_la_fecha_no_pausa_y_cupo_cero_no_invita(self):
        from datetime import datetime, timezone
        from telegram_link import housekeeping
        db = MemoryDB(); tg = FakeTG()
        db.add_user(status="invited", telegram_chat_id=None, created_at=self.old)
        db.waitlist[1] = {"id": 1, "name": "W", "email": "w@x.com", "invited": False}
        early = datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc)
        self.assertEqual(housekeeping(db, tg, "99", "https://l/", lambda *a: None, now=early), (0, 1))
        db2 = MemoryDB(); db2.kv_set("cupo_max", 0); db2.waitlist[1] = {"id": 1, "name": "W", "email": "w@x.com", "invited": False}
        self.assertEqual(housekeeping(db2, FakeTG(), "99", "https://l/", lambda *a: None, now=self.now), (0, 0))

    def test_comando_cupo(self):
        db = MemoryDB(); tg = FakeTG()
        handle_update(db, tg, {"update_id": 1, "message": {"chat": {"id": 99}, "text": "/cupo 25"}}, "99", "")
        self.assertIn("de 25 ocupados", tg.sent[-1][1])


class TestEdadDelAviso(unittest.TestCase):
    def test_detectado_hace(self):
        from datetime import datetime, timezone, timedelta
        from notify import format_listing_message
        now = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
        l = {"price": 1000, "m2": 50, "url": "https://x/1", "first_seen_at": (now - timedelta(minutes=3)).isoformat()}
        self.assertIn("Detectado hace 3 min", format_listing_message(l, "new", now=now))
        l["first_seen_at"] = (now - timedelta(days=2, hours=1)).isoformat()
        self.assertIn("primera vez hace 2 días", format_listing_message(l, "available", now=now))
        self.assertNotIn("⏱", format_listing_message(l, "price_drop", prev_price=1100, now=now))


class TestResumenUnaVezAlDia(unittest.TestCase):
    def test_hora_y_una_sola_vez(self):
        from datetime import datetime, timezone
        import daily_summary as d
        calls = []
        from unittest import mock
        for p in (mock.patch.object(d, "build", lambda data: ("resumen", 7)), mock.patch.object(d, "collect", lambda db, now: {})):
            p.start(); self.addCleanup(p.stop)
        class TG:
            def send(s, chat, text, **k): calls.append(chat); return "ok"
        db = MemoryDB()
        antes = datetime(2026, 12, 8, 7, 0, tzinfo=timezone.utc)     # 08:00 en Barcelona
        despues = datetime(2026, 12, 8, 7, 45, tzinfo=timezone.utc)  # 08:45
        self.assertFalse(d.send_daily(db, TG(), "99", now=antes))
        self.assertTrue(d.send_daily(db, TG(), "99", now=despues))
        self.assertFalse(d.send_daily(db, TG(), "99", now=despues))  # ya salio hoy
        self.assertTrue(d.send_daily(db, TG(), "99", now=despues, force=True))
        manana = datetime(2026, 12, 9, 7, 45, tzinfo=timezone.utc)
        self.assertTrue(d.send_daily(db, TG(), "99", now=manana))
        self.assertEqual(len(calls), 3)


class TestFotoPrincipal(unittest.TestCase):
    def test_extrae_foto_de_sh_sin_og_image(self):
        import photos
        html = '<html><head><meta property="og:title" content="Generico"></head><body><img src="/logo.png"><img src="https://gh.serveishabitatge.com/inmuebles/imagenes/16556/abc.jpg"></body></html>'
        self.assertEqual(photos.extract_photo(html), "https://gh.serveishabitatge.com/inmuebles/imagenes/16556/abc.jpg")
        self.assertEqual(photos.extract_photo('<meta property="og:image" content="https://x/y.jpg">'), "https://x/y.jpg")

    def test_solo_busca_en_fuentes_sin_vista_previa(self):
        import photos
        self.assertIsNone(photos.photo_for({"source": "Fotocasa", "url": "https://www.fotocasa.es/x"}))

    def test_sendphoto_cae_a_mensaje_si_falla(self):
        from tg import Telegram
        calls = []
        class R:
            def __init__(s, c, t=""): s.status_code, s.text = c, t
        class S:
            def post(s, url, json=None, timeout=0):
                calls.append(url.rsplit("/", 1)[-1])
                return R(400, "bad") if url.endswith("sendPhoto") else R(200)
        t = Telegram("T", session=S())
        self.assertEqual(t.send(1, "hola", photo_url="https://x/y.jpg", buttons=[[("a", "b")]]), "ok")
        self.assertEqual(calls, ["sendPhoto", "sendMessage"])


class TestControlSemanal(unittest.TestCase):
    def test_arma_el_mensaje(self):
        import collections, weekly_agencies as w
        reg = [{"name": "aProperties", "domain": "aproperties.es", "active": True},
               {"name": "Lucas Fox", "domain": "lucasfox.es", "active": False}]
        cnt = collections.Counter({"aProperties Real Estate": 11, "Dils Lucas Fox": 3, "Nueva & Co <b>": 4, "HOUSINGANYWHERE": 100})
        txt = w.build(cnt, 118, reg)
        self.assertIn("Dils Lucas Fox: 3", txt)
        self.assertIn("Nueva &amp; Co &lt;b&gt;: 4", txt)
        self.assertNotIn("HOUSING", txt)
        self.assertIn("1 inmobiliarias, 11 anuncios", txt)


class TestMotivoDelPulgarAbajo(unittest.TestCase):
    def _setup(self):
        from db import MemoryDB
        class T:
            def __init__(s): s.sent, s.edits = [], []
            def send(s, chat, text, preview=False, buttons=None, **k): s.sent.append((text, buttons)); return "ok"
            def answer_callback(s, *a, **k): pass
            def edit_buttons(s, chat, mid, buttons): s.edits.append(buttons)
        db = MemoryDB(); u = db.add_user(filters={}); db.link_user(u["id"], 9, 0)
        return db, T(), u

    def test_pregunta_el_motivo_y_lo_guarda(self):
        from telegram_link import handle_update
        db, t, u = self._setup()
        msg = {"chat": {"id": 9}, "message_id": 5, "text": "Piso\nhttps://x.com/p1"}
        handle_update(db, t, {"callback_query": {"id": "1", "data": "v:dn:3", "message": msg}}, "1", "https://l/")
        text, buttons = t.sent[0]
        self.assertIn("https://x.com/p1", text)
        self.assertEqual(len(buttons), 9)                      # 8 motivos + Omitir
        self.assertEqual(buttons[0][0][1], "r:z:3")
        q = {"chat": {"id": 9}, "message_id": 6, "text": text}
        handle_update(db, t, {"callback_query": {"id": "2", "data": "r:z:3", "message": q}}, "1", "https://l/")
        self.assertEqual(db.feedback[-1]["kind"], "vote_reason")
        self.assertEqual(db.feedback[-1]["message"], "z|https://x.com/p1")
        self.assertIn("✅", t.edits[-1][0][0][0])

    def test_otro_espera_el_texto(self):
        from telegram_link import handle_update
        db, t, u = self._setup()
        q = {"chat": {"id": 9}, "message_id": 6, "text": "¿Qué pasó?\nhttps://x.com/p2"}
        handle_update(db, t, {"callback_query": {"id": "2", "data": "r:o:0", "message": q}}, "1", "https://l/")
        handle_update(db, t, {"message": {"chat": {"id": 9}, "text": "Es un sótano sin luz"}}, "1", "https://l/")
        self.assertEqual(db.feedback[-1]["message"], "o|https://x.com/p2|Es un sótano sin luz")
        n = len(db.feedback)
        handle_update(db, t, {"message": {"chat": {"id": 9}, "text": "otro mensaje cualquiera"}}, "1", "https://l/")
        self.assertEqual(db.feedback[-1]["kind"], "text")      # ya no esperaba motivo
        self.assertEqual(len(db.feedback), n + 1)

    def test_omitir_no_guarda_nada(self):
        from telegram_link import handle_update
        db, t, u = self._setup()
        q = {"chat": {"id": 9}, "message_id": 6, "text": "x https://x.com/p3"}
        handle_update(db, t, {"callback_query": {"id": "2", "data": "r:x:0", "message": q}}, "1", "https://l/")
        self.assertEqual(db.feedback, [])
        self.assertEqual(t.edits[-1], [])


class TestAvisoCambioDeFiltros(unittest.TestCase):
    def test_avisa_cuantos_encajan_y_que_aflojar(self):
        from db import MemoryDB
        from telegram_link import filters_changed_notice
        class T:
            def __init__(s): s.sent = []
            def send(s, chat, text, **k): s.sent.append(text); return "ok"
        db = MemoryDB(); t = T()
        u = db.add_user(status="active", telegram_chat_id=7, filters={"max_price": 2000})
        activos = [dict(L(url=f"https://a/{i}", price=1500 + i * 100)) for i in range(6)]
        filters_changed_notice(db, t, db.users_basic(), activos)
        self.assertEqual(t.sent, [])                          # primera vez: solo toma la base
        db.users[u["id"]]["filters"] = {"max_price": 1600}
        filters_changed_notice(db, t, db.users_basic(), activos)
        self.assertEqual(len(t.sent), 1)
        self.assertIn("2 pisos", t.sent[0]); self.assertIn("precio máximo", t.sent[0]); self.assertIn("serían 6", t.sent[0])
        filters_changed_notice(db, t, db.users_basic(), activos)
        self.assertEqual(len(t.sent), 1)                      # sin cambios: no repite
        db.users[u["id"]]["filters"] = {"max_price": 3000}
        filters_changed_notice(db, t, db.users_basic(), activos)
        self.assertIn("6 pisos", t.sent[-1])


class TestPisosDeRezago(unittest.TestCase):
    def test_manda_los_viejos_que_encajan_y_nunca_vio(self):
        from datetime import datetime, timedelta, timezone
        from db import MemoryDB
        import catchup
        class T:
            def __init__(s): s.sent = []
            def send(s, chat, text, **k): s.sent.append(text); return "ok"
        now = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)      # 13 h en Barcelona
        db = MemoryDB(); t = T()
        u = db.add_user(status="active", telegram_chat_id=7, filters={"max_price": 2000},
                        linked_at=(now - timedelta(days=10)).isoformat())
        def piso(i, horas, **k):
            return dict(L(url=f"https://a/{i}", price=1500), first_seen_at=(now - timedelta(hours=horas)).isoformat(),
                        last_seen_at="2099-01-01T00:00:00+00:00", **k)
        db.listings = [piso(1, 48), piso(2, 30), piso(3, 5), piso(4, 60, price=3000), piso(5, 100), piso(6, 90),
                       piso(7, 80), piso(8, 70), piso(9, 65)]
        db.add_event(piso(5, 100), silent=False)                       # a este ya le llego como aviso: no se repite
        n = catchup.enviar_rezago(db, t, db.users_basic(), now=now, check=lambda u: True)
        self.assertEqual(n, 5)                                         # tope por vuelta
        enviados = " ".join(t.sent)
        self.assertNotIn("a/3", enviados); self.assertNotIn("a/4", enviados)   # muy nuevo (<24 h) / fuera de filtros
        self.assertNotIn("a/5", enviados)
        n2 = catchup.enviar_rezago(db, t, db.users_basic(), now=now, check=lambda u: True)
        self.assertEqual(n2, 1)                                        # quedaba 1 (de 6 posibles, 5 ya mandados)
        self.assertEqual(catchup.enviar_rezago(db, t, db.users_basic(), now=now, check=lambda u: True), 0)   # no repite
        self.assertEqual(catchup.enviar_rezago(db, T(), db.users_basic(), now=now.replace(hour=1), check=lambda u: True), 0)  # de noche no


class TestRezagoNoRepiteElResumenInicial(unittest.TestCase):
    def _setup(self, n):
        from datetime import datetime, timedelta, timezone
        from db import MemoryDB
        class T:
            def __init__(s): s.sent = []
            def send(s, chat, text, **k): s.sent.append(text); return "ok"
        now = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
        db = MemoryDB(); t = T()
        db.add_user(status="active", telegram_chat_id=7, filters={}, linked_at=(now - timedelta(days=2)).isoformat())
        db.listings = [dict(L(url=f"https://a/{i}"), first_seen_at=(now - timedelta(hours=60 + i)).isoformat(),
                            last_seen_at="2099-01-01T00:00:00+00:00") for i in range(n)]
        return db, t, now

    def test_manda_el_resto_que_no_entro_en_el_primer_resumen(self):
        import catchup
        db, t, now = self._setup(22)   # al conectar eran 22: el resumen mostro los 20 mas nuevos
        catchup.enviar_rezago(db, t, db.users_basic(), now=now, check=lambda u: True)
        self.assertEqual(len(t.sent), 2)
        self.assertTrue(any("a/20" in x for x in t.sent) and any("a/21" in x for x in t.sent))

    def test_no_manda_lo_que_ya_no_esta_en_la_web(self):
        import catchup
        db, t, now = self._setup(22)
        catchup.enviar_rezago(db, t, db.users_basic(), now=now, check=lambda u: u.endswith("/21"))
        self.assertEqual(len(t.sent), 1); self.assertIn("a/21", t.sent[0])
        catchup.enviar_rezago(db, t, db.users_basic(), now=now, check=lambda u: True)   # lo que no estaba no vuelve
        self.assertEqual(len(t.sent), 1)

    def test_si_no_se_puede_comprobar_no_manda(self):
        import catchup
        db, t, now = self._setup(22)
        catchup.enviar_rezago(db, t, db.users_basic(), now=now, check=lambda u: None)
        self.assertEqual(t.sent, [])

    def test_disponible_detecta_404_y_portada(self):
        import catchup
        R = lambda code, url, text="": type("R", (), dict(status_code=code, url=url, text=text))
        self.assertFalse(catchup.disponible("https://x.com/a/1", get=lambda u: R(404, u)))
        self.assertFalse(catchup.disponible("https://x.com/a/1", get=lambda u: R(200, "https://x.com/")))
        self.assertFalse(catchup.disponible("https://x.com/a/1", get=lambda u: R(200, u, "Este anuncio ya no está disponible")))
        self.assertTrue(catchup.disponible("https://x.com/a/1", get=lambda u: R(200, u, "piso")))
        self.assertIsNone(catchup.disponible("https://x.com/a/1", get=lambda u: R(403, u)))


class TestVotoEnMensajeConFoto(unittest.TestCase):
    def test_el_link_sale_del_caption(self):
        from db import MemoryDB
        from telegram_link import handle_update
        class T:
            def send(s, *a, **k): return "ok"
            def answer_callback(s, *a, **k): pass
            def edit_buttons(s, *a, **k): pass
        db = MemoryDB(); u = db.add_user(filters={}); db.link_user(u["id"], 9, 0)
        msg = {"chat": {"id": 9}, "message_id": 5, "caption": "Piso foto\nhttps://x.com/p9"}   # mensaje con foto: sin "text"
        handle_update(db, T(), {"callback_query": {"id": "1", "data": "v:up:0", "message": msg}}, "1", "https://l/")
        self.assertEqual(db.feedback[-1]["message"], "https://x.com/p9")


class TestBotonDeEstafa(unittest.TestCase):
    def _setup(self):
        from db import MemoryDB
        class T:
            def __init__(s): s.sent, s.edits = [], []
            def send(s, chat, text, **k): s.sent.append(text); return "ok"
            def answer_callback(s, *a, **k): pass
            def edit_buttons(s, chat, mid, buttons): s.edits.append(buttons)
        db = MemoryDB()
        a = db.add_user(name="A", filters={}); db.link_user(a["id"], 9, 0)
        b = db.add_user(name="B", filters={}); db.link_user(b["id"], 8, 0)
        db.listings = [dict(L(url="https://x.com/p1"), first_seen_at="2026-12-10T10:00:00+00:00", last_seen_at="2099-01-01T00:00:00+00:00")]
        return db, T(), a, b

    def _tap(self, db, t, chat, link="https://x.com/p1"):
        from telegram_link import handle_update
        msg = {"chat": {"id": chat}, "message_id": 5, "text": "Piso\n" + link}
        handle_update(db, t, {"callback_query": {"id": "1", "data": "v:sc:7", "message": msg}}, "1", "https://l/")

    def test_una_persona_avisa_a_la_admin_y_no_oculta(self):
        import os
        os.environ["TELEGRAM_CHAT_ID"] = "1"
        db, t, a, b = self._setup()
        self._tap(db, t, 9)
        self.assertTrue(any("p1" in x for x in t.sent))
        self.assertIsNone(db.listings[0].get("hidden_reason"))
        self.assertEqual(t.edits[-1][1][1][0].startswith("✅"), True)

    def test_dos_personas_lo_ocultan_para_todas(self):
        db, t, a, b = self._setup()
        self._tap(db, t, 9); self._tap(db, t, 8)
        self.assertEqual(db.listings[0]["hidden_reason"], "scam")

    def test_la_misma_persona_dos_veces_no_alcanza(self):
        db, t, a, b = self._setup()
        self._tap(db, t, 9); self._tap(db, t, 9)
        self.assertIsNone(db.listings[0].get("hidden_reason"))


class TestAnunciosFalsos(unittest.TestCase):
    def _l(self, i, zone, price=600, m2=105, beds=3, source="Fotocasa"):
        return {"source": source, "url": f"https://f.es/{i}", "zone": zone, "title": f"Piso {i}",
                "price": price, "m2": m2, "beds": beds}

    def test_ficha_calcada_en_barrios_distintos_se_oculta(self):
        import os, tempfile
        from store import FileStore
        from ingest import ingest
        st = FileStore(os.path.join(tempfile.mkdtemp(), "s.json"))
        ingest([self._l(0, "Sants", price=1200, m2=60, beds=2)], st)       # la fuente ya existe: no es silenciosa
        zonas = ["La Dreta de l'Eixample", "Pedralbes", "El Camp d'en Grassot i Gràcia Nova", "El Poblenou"]
        s = ingest([self._l(i + 1, z, price=800) for i, z in enumerate(zonas)] + [self._l(9, "Sants", price=1300, m2=60, beds=2)], st)
        h = {r["url"].rsplit("/", 1)[1]: r["hidden_reason"] for r in st.data["listings"].values()}
        self.assertEqual([h[str(i)] for i in (1, 2, 3, 4)], ["suspicious_pattern"] * 4)
        self.assertIsNone(h["9"])
        self.assertEqual(s["nuevos"], 1)

    def test_edificio_real_mismo_barrio_no_se_oculta(self):
        from scam_pattern import firmas_sospechosas
        items = [dict(key=i, source="F", price=900, m2=50, beds=2, barrio="El Poblenou") for i in range(4)]
        self.assertEqual(firmas_sospechosas(items), set())

    def test_precio_por_m2_imposible(self):
        from quality import classify
        self.assertEqual(classify(dict(self._l(1, "Pedralbes")))["hidden_reason"], "price_too_low")
        self.assertIsNone(classify(dict(self._l(2, "Pedralbes", price=1000)))["hidden_reason"])


class TestBuscaFueraDeBarcelona(unittest.TestCase):
    def test_detecta_municipios_de_afuera(self):
        from telegram_link import busca_fuera_de_barcelona as f
        self.assertEqual(f("Castelldefels, 1200€, piso cerca de la playa 2 habitaciones"), "Castelldefels")
        self.assertEqual(f("L'Hospitalet o Cornellà"), "Hospitalet")
        self.assertIsNone(f("Barcelona o Badalona"))
        self.assertIsNone(f("Poblenou, 2 hab"))
        self.assertIsNone(f(None))


class TestAvisoMasLimpio(unittest.TestCase):
    def test_sin_lineas_vacias_y_con_anunciante(self):
        from notify import format_listing_message
        base = dict(L(url="https://x.com/p"), rental_type="unknown", pets_status="unspecified", source="Fotocasa")
        t = format_listing_message(base)
        self.assertNotIn("Desconocido\n🐶", t); self.assertNotIn("No especificado", t)
        self.assertNotIn("🏠 ⚠️", t)
        t = format_listing_message(dict(base, advertiser="Pisos Pro", pets_status="allowed"))
        self.assertIn("Fotocasa · anuncia: Pisos Pro", t); self.assertIn("Mascotas: Sí se aceptan", t)


class TestMensajeParaContactar(unittest.TestCase):
    def _setup(self):
        from db import MemoryDB
        class T:
            def __init__(s): s.sent = []
            def send(s, chat, text, **k): s.sent.append(text); return "ok"
            def answer_callback(s, *a, **k): pass
            def edit_buttons(s, *a, **k): pass
        db = MemoryDB(); u = db.add_user(name="Ana Pérez", filters={}); db.link_user(u["id"], 9, 0)
        return db, T(), u

    def _msg(self, db, t, text):
        from telegram_link import handle_update
        handle_update(db, t, {"message": {"chat": {"id": 9}, "text": text}}, "1", "https://l/")

    def _boton(self, db, t):
        from telegram_link import handle_update
        m = {"chat": {"id": 9}, "message_id": 5, "text": "Piso\nhttps://x.com/p1"}
        handle_update(db, t, {"callback_query": {"id": "1", "data": "w:0", "message": m}}, "1", "https://l/")

    def test_sin_guardar_trae_ejemplo_y_con_guardado_trae_el_suyo(self):
        db, t, u = self._setup()
        self._boton(db, t)
        self.assertIn("Todavía no guardaste", t.sent[-1]); self.assertIn("Soy Ana", t.sent[-1]); self.assertIn("x.com/p1", t.sent[-1])
        self._msg(db, t, "/mimensaje")
        self._msg(db, t, "Hola! Soy Ana, diseñadora, puedo visitar el jueves.")
        self.assertIn("Guardado", t.sent[-1])
        self._boton(db, t)
        self.assertIn("diseñadora", t.sent[-1]); self.assertNotIn("Todavía", t.sent[-1])

    def test_el_texto_despues_de_mimensaje_no_cuenta_como_feedback(self):
        db, t, u = self._setup()
        self._msg(db, t, "/mimensaje"); self._msg(db, t, "mi mensaje")
        self.assertEqual([f for f in db.feedback if f["kind"] == "text"], [])

    def test_mimensaje_con_texto_y_borrar(self):
        db, t, u = self._setup()
        self._msg(db, t, "/mimensaje Hola soy Ana")
        self._boton(db, t); self.assertIn("Hola soy Ana", t.sent[-1])
        self._msg(db, t, "/mimensaje borrar")
        self._boton(db, t); self.assertIn("Todavía no guardaste", t.sent[-1])


class TestResumenSemanalYSugerencias(unittest.TestCase):
    def _db(self, filters):
        from db import MemoryDB
        class T:
            def __init__(s): s.sent = []
            def send(s, chat, text, **k): s.sent.append(text); return "ok"
            def answer_callback(s, *a, **k): pass
            def edit_buttons(s, *a, **k): pass
        db = MemoryDB(); u = db.add_user(name="Hugo", filters=filters); db.link_user(u["id"], 9, 0)
        return db, T(), u

    def test_semanal_solo_a_quien_tiene_pocos_y_una_vez_por_semana(self):
        from datetime import datetime, timezone
        from telegram_link import resumen_semanal
        db, t, u = self._db({"max_price": 800, "min_beds": 2})
        lunes = datetime(2026, 12, 14, 9, 30, tzinfo=timezone.utc)   # 10:30 en Madrid
        act = [dict(L(url=f"https://a/{i}", price=1500, beds=1), first_seen_at=lunes.isoformat()) for i in range(5)]
        self.assertEqual(resumen_semanal(db, t, db.users_basic(), activos=act, now=lunes), 1)
        self.assertIn("Resumen de la semana", t.sent[-1])
        self.assertEqual(resumen_semanal(db, t, db.users_basic(), activos=act, now=lunes), 0)      # no repite la semana
        self.assertEqual(resumen_semanal(db, t, db.users_basic(), activos=act, now=lunes.replace(day=15)), 0)  # martes

    def test_semanal_no_escribe_a_quien_ya_tiene_muchos(self):
        from datetime import datetime, timezone
        from telegram_link import resumen_semanal
        db, t, u = self._db({})
        lunes = datetime(2026, 12, 14, 9, 30, tzinfo=timezone.utc)
        act = [dict(L(url=f"https://a/{i}"), first_seen_at=lunes.isoformat()) for i in range(6)]
        self.assertEqual(resumen_semanal(db, t, db.users_basic(), activos=act, now=lunes), 0)

    def test_sugiere_revisar_el_precio_a_la_segunda_vez(self):
        from telegram_link import handle_update
        db, t, u = self._db({"max_price": 900})
        for i in (1, 2):
            m = {"chat": {"id": 9}, "message_id": 5, "text": f"Piso\nhttps://x.com/p{i}"}
            handle_update(db, t, {"callback_query": {"id": "1", "data": "r:p:0", "message": m}}, "1", "https://l/")
        self.assertTrue(any("tu tope es 900" in x for x in t.sent))
        self.assertEqual(sum("tu tope es" in x for x in t.sent), 1)


class TestResponderFeedback(unittest.TestCase):
    def test_la_admin_responde_y_le_llega_a_la_persona(self):
        from db import MemoryDB
        from telegram_link import handle_update
        class T:
            def __init__(s): s.sent = []
            def send(s, chat, text, **k): s.sent.append((chat, text)); return "ok"
        db = MemoryDB(); u = db.add_user(name="Pablo", filters={}); db.link_user(u["id"], 55, 0)
        t = T()
        upd = {"message": {"chat": {"id": 1}, "text": "Te respondo acá!",
                           "reply_to_message": {"text": f"💬 Feedback de Pablo (#{u['id']}):\nY a donde me responden?"}}}
        handle_update(db, t, upd, "1", "https://l/")
        self.assertEqual(t.sent[0][0], 55); self.assertIn("Respuesta de Luli", t.sent[0][1])
        self.assertIn("Te respondo acá!", t.sent[0][1]); self.assertEqual(t.sent[1][0], 1)

    def test_otra_persona_no_puede_usarlo(self):
        from db import MemoryDB
        from telegram_link import handle_update
        class T:
            def __init__(s): s.sent = []
            def send(s, chat, text, **k): s.sent.append((chat, text)); return "ok"
        db = MemoryDB(); u = db.add_user(name="Pablo", filters={}); db.link_user(u["id"], 55, 0)
        v = db.add_user(name="Otra", filters={}); db.link_user(v["id"], 66, 0)
        t = T()
        upd = {"message": {"chat": {"id": 66}, "text": "hola", "reply_to_message": {"text": f"Feedback de Pablo (#{u['id']}):"}}}
        handle_update(db, t, upd, "1", "https://l/")
        self.assertNotIn(55, [c for c, _ in t.sent])


class TestBetaCerrada(unittest.TestCase):
    def test_la_lista_de_espera_no_se_invita_sola(self):
        import telegram_link
        from datetime import datetime, timezone
        from telegram_link import housekeeping
        self.assertFalse(telegram_link.AUTO_INVITAR)
        db = MemoryDB(); tg = FakeTG()
        db.kv_set("cupo_max", 50)
        db.add_user(status="active", telegram_chat_id=1)
        db.add_waitlist("Nueva", "n@x.com") if hasattr(db, "add_waitlist") else None
        enviados = []
        housekeeping(db, tg, "99", "https://l/", lambda to, name, link: enviados.append(to),
                     now=datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc))
        self.assertEqual(enviados, [])


class TestEncuesta(unittest.TestCase):
    def test_flujo_completo(self):
        from db import MemoryDB
        from telegram_link import handle_update
        import encuesta
        class T:
            def __init__(s): s.sent = []
            def send(s, chat, text, **k): s.sent.append((chat, text, k.get("buttons"))); return "ok"
            def answer_callback(s, *a, **k): pass
        db = MemoryDB(); u = db.add_user(name="Ana Perez", filters={}); db.link_user(u["id"], 55, 0)
        t = T()
        handle_update(db, t, {"message": {"chat": {"id": 1}, "text": "/encuesta confirmar"}}, "1", "https://l/")
        self.assertIn("lanzamos la beta", t.sent[-2][1]) if len(t.sent) > 1 else None
        envio = [x for x in t.sent if x[0] == 55][0]
        self.assertIn("1/7", envio[1]); self.assertIn("Ana", envio[1])
        for qn, code in [(1, "4"), (2, "b"), (3, "c"), (4, "a"), (5, "a")]:
            handle_update(db, t, {"callback_query": {"id": "c", "data": f"q:{qn}:{code}", "message": {"chat": {"id": 55}}}}, "1", "https://l/")
        self.assertIn("6/7", [x for x in t.sent if x[0] == 55][-1][1])
        # tocar de nuevo una pregunta vieja no suma
        handle_update(db, t, {"callback_query": {"id": "c", "data": "q:1:5", "message": {"chat": {"id": 55}}}}, "1", "https://l/")
        handle_update(db, t, {"message": {"chat": {"id": 55}, "text": "Una app que me avisa de pisos reales"}}, "1", "https://l/")
        self.assertIn("7/7", [x for x in t.sent if x[0] == 55][-1][1])
        handle_update(db, t, {"message": {"chat": {"id": 55}, "text": "Que avise de pisos en venta"}}, "1", "https://l/")
        self.assertIn("gracias", [x for x in t.sent if x[0] == 55][-1][1].lower())
        admin = [x[1] for x in t.sent if x[0] == "1" or x[0] == 1]
        self.assertTrue(any("Feedback de Ana Perez" in a and "pisos en venta" in a for a in admin))
        self.assertEqual(db.kv_get(f"enc_{u['id']}"), "hecha")
        self.assertIn("util=4", db.kv_get(f"encres_{u['id']}"))
        # no se la repite a quien ya la hizo
        n = len(t.sent)
        handle_update(db, t, {"message": {"chat": {"id": 1}, "text": "/encuesta confirmar"}}, "1", "https://l/")
        self.assertFalse([x for x in t.sent[n:] if x[0] == 55])
        handle_update(db, t, {"message": {"chat": {"id": 1}, "text": "/encuesta resultados"}}, "1", "https://l/")
        self.assertIn("completaron 1", t.sent[-1][1])
        db.users[u["id"]]["is_test"] = True    # una cuenta de prueba no cuenta en los resultados
        handle_update(db, t, {"message": {"chat": {"id": 1}, "text": "/encuesta resultados"}}, "1", "https://l/")
        self.assertIn("enviada a 0, completaron 0", t.sent[-1][1])
