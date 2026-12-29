import unittest
from matching import matches, normalize_filters

L = dict(zone="El Poblenou", price=1500, m2=60, beds=2, pets_status="unspecified", hidden_reason=None)

class T(unittest.TestCase):
    def test_empty_filters_match_all(self):
        self.assertTrue(matches({}, L))
    def test_price(self):
        self.assertFalse(matches({"max_price": 1400}, L))
        self.assertTrue(matches({"max_price": 1500}, L))
        self.assertTrue(matches({"max_price": 1000}, dict(L, price=None)))  # unknown pasa
    def test_m2_beds_unknown_pass(self):
        self.assertFalse(matches({"min_m2": 70}, L))
        self.assertFalse(matches({"min_m2": 70}, dict(L, m2=None)))  # pidio minimo: sin dato no se manda
        self.assertTrue(matches({}, dict(L, m2=None)))
        self.assertFalse(matches({"min_beds": 3}, L))
        self.assertFalse(matches({"min_beds": 3}, dict(L, beds=None)))  # pidio 2+: sin dato no se manda
        self.assertTrue(matches({"min_beds": 1}, dict(L, beds=None)))
    def test_barrio_and_district(self):
        self.assertTrue(matches({"barrios": ["El Poblenou"]}, L))
        self.assertFalse(matches({"barrios": ["El Clot"]}, L))
        self.assertTrue(matches({"districts": ["Sant Martí"]}, L))
        self.assertFalse(matches({"districts": ["Eixample"]}, L))
    def test_district_only_listing(self):
        d = dict(L, zone="Sant Martí")
        self.assertTrue(matches({"barrios": ["El Poblenou"]}, d))   # barrio desconocido pasa
        self.assertFalse(matches({"barrios": ["Sants"]}, d))
        self.assertTrue(matches({"districts": ["Sant Martí"]}, d))
    def test_pets(self):
        self.assertFalse(matches({"has_pets": True}, dict(L, pets_status="rejected")))
        self.assertTrue(matches({"has_pets": False}, dict(L, pets_status="rejected")))
    def test_hidden_and_drops(self):
        self.assertFalse(matches({}, dict(L, hidden_reason="non_housing")))
        self.assertFalse(matches({"price_drops": False}, L, kind="price_drop"))
        self.assertTrue(matches({}, L, kind="price_drop"))
    def test_garbage_filters(self):
        f = normalize_filters({"max_price": "abc", "districts": ["Narnia", "Eixample"], "min_m2": -5, "barrios": "x"})
        self.assertEqual(f["districts"], ["Eixample"]); self.assertIsNone(f["max_price"]); self.assertIsNone(f["min_m2"]); self.assertEqual(f["barrios"], [])
        self.assertTrue(matches("no es un dict", L))

if __name__ == "__main__":
    unittest.main()


class TestFichaSitemap(unittest.TestCase):
    def test_no_confunde_otro_municipio_con_barrio_de_barcelona(self):
        from sources.sitemap_agency import parse_property_page as P
        html = ('<html><head><title>Apartamento alquiler en Gavá Mar - Gavá</title></head><body>'
                '<main><h1>Apartamento en Gavá Mar</h1><p>1.200 € 71 m2</p>'
                '<aside>Gràcia 1.600 € 136 m2 3 hab.</aside></main></body></html>')
        self.assertIsNone(P(html, "https://x.es/gava/apartamento-alquiler-en-gava-mar-gava"))

    def test_zona_y_datos_de_la_ficha_propia(self):
        from sources.sitemap_agency import parse_property_page as P
        html = ('<html><head><title>Piso en alquiler en Gràcia, Barcelona</title></head><body>'
                '<nav>Eixample 9.999 € 999 m2</nav><main><h1>Piso en Vila de Gràcia</h1>'
                '<p>1.450 € 62 m2 2 hab.</p></main></body></html>')
        r = P(html, "https://x.es/barcelona/piso-gracia")
        self.assertEqual(r[1], "La Vila de Gràcia")
        self.assertEqual(r[2].group(1), "1.450")


class TestCalidadVotos(unittest.TestCase):
    """Casos reales que la gente voto 👎."""
    def _c(self, **kw):
        from quality import classify
        l = dict(source="x", title="Piso Gràcia", zone="Gràcia", price=1000, m2=60, beds=2, url="https://x.com/pisos/1")
        l.update(kw)
        return classify(l)

    def test_noticia_no_es_piso(self):
        l = self._c(url="https://www.eixsagradafamilia.com/cat/noticia/ampliat-el-termini-per-sollicitar-lajut")
        self.assertEqual(l["hidden_reason"], "not_a_listing")

    def test_llogat_no_disponible(self):
        self.assertEqual(self._c(title="Llogat Sagrada Familia 3 habitacions 74 m² Còrsega 1.225 €")["hidden_reason"], "unavailable")
        self.assertIsNone(self._c(title="Piso en alquiler, no llogat")["hidden_reason"])

    def test_habitacion_suelta(self):
        l = self._c(url="https://rentola.es/listings/amazing-single-bedroom-with-balcony-in-a-5-bedroom-apartment-pa79dfb",
                    beds=5, m2=39, price=650)
        self.assertEqual(l["hidden_reason"], "room")
        self.assertEqual(self._c(beds=4, m2=39, price=630)["hidden_reason"], "room")
        self.assertIsNone(self._c(beds=3, m2=90)["hidden_reason"])
        self.assertIsNone(self._c(beds=1, m2=40)["hidden_reason"])

    def test_zona_ignora_nombre_de_calle(self):
        from barrios import find_zone
        z = find_zone("Alaska, Carrer de Sant Antoni Maria Claret, 08041 Barcelona El Camp d'en Grassot i Gràcia Nova")
        self.assertEqual(z[0], "El Camp d'en Grassot i Gràcia Nova")
        self.assertEqual(find_zone("Piso en Sant Antoni, Barcelona")[0], "Sant Antoni")
        self.assertIsNotNone(find_zone("Calle Mallorca Eixample 80 m2"))

    def test_piso_de_2_habitaciones_no_es_habitacion_suelta(self):
        l = self._c(url="https://bcnliving.es/propiedad/piso-de-alquiler-de-2-habitaciones-con-balcon-junto-al-turo-park/",
                    beds=2, m2=70)
        self.assertIsNone(l["hidden_reason"])
        self.assertEqual(self._c(url="https://rentola.es/listings/warm-single-bedroom-in-sants-p0e7551")["hidden_reason"], "room")


class TestAlquilado(unittest.TestCase):
    def test_etiqueta_alquilado_en_tarjeta(self):
        from sources.card_guard import is_rented_text
        self.assertTrue(is_rented_text("Alquilado Piso en calle Mallorca El Clot 1.214 €"))
        self.assertTrue(is_rented_text("Llogat Sagrada Familia 3 habitacions 1.225 €"))
        self.assertFalse(is_rented_text("Piso en alquiler amueblado en Gràcia 1.200 €"))


class TestFueraDeBarcelona(unittest.TestCase):
    def test_otras_localidades_en_la_url(self):
        from quality import classify
        base = dict(source="x", title="Casa adosada", zone="El Besòs i el Maresme", price=3280, m2=264, beds=5)
        self.assertEqual(classify(dict(base, url="https://www.premiumhouses.es/sant-vicenc-de-montalt/adosado-en-alquiler"))["hidden_reason"], "outside_barcelona")
        self.assertIsNone(classify(dict(base, url="https://www.premiumhouses.es/barcelona-ciudad/fort-pienc/piso-en-alquiler"))["hidden_reason"])

    def test_filtro_url_premiumhouses(self):
        from sources.sitemap_agency import _LANG_PREFIX_RE
        self.assertTrue(_LANG_PREFIX_RE.match("https://www.premiumhouses.es/ru/sant-vicenc/x"))
        self.assertFalse(_LANG_PREFIX_RE.match("https://www.premiumhouses.es/barcelona-ciudad/x"))


class TestLocalComercial(unittest.TestCase):
    def test_local_en_titulo(self):
        from quality import classify, enrich_listing
        def hid(t):
            l = {"url": "https://x.com/a", "title": t, "price": 1500, "m2": 60, "beds": 2, "snippet": ""}
            enrich_listing(l)
            return classify(l)["hidden_reason"]
        self.assertEqual(hid("Available now 1.500€ Cozy local in Camp de l'Arpa"), "non_housing")
        self.assertEqual(hid("Local comercial en Gràcia"), "non_housing")
        self.assertIsNone(hid("Piso luminoso close to local shops"))


class TestFichaDetalle(unittest.TestCase):
    def test_selekta_y_loca(self):
        from sources.detail_fill import parse_selekta, parse_loca, fill_from_detail
        t = "Sant Andreu · Barcelona Construidos 60 m 2 Tipo Piso Habitaciones 2 Baños 1 Estado inmueble Entrar a vivir Precio Alquiler 1.403€ Descripción Acogedora"
        self.assertEqual(parse_selekta(t), (60.0, 2, False))
        t2 = "Construidos 85 m 2 Tipo Piso Habitaciones 2 Baños 2 Precio Alquiler 1.214€ Alquilado Descripción Piso de vivienda"
        self.assertEqual(parse_selekta(t2), (85.0, 2, True))
        self.assertEqual(parse_selekta("Superficie útil 55,60 m 2 Tipo Piso Habitaciones 2")[0], 55.6)
        self.assertEqual(parse_loca("Add to favorites 70 m2 2 Bedrooms 2 Bathrooms Balcony"), (70.0, 2, False))
        self.assertEqual(parse_loca("Add to favorites 26 m2 1 Bedroom 1 Bathroom")[:2], (26.0, 1))
        # el piso alquilado se descarta y el resto se completa; sin pedidos si ya tiene los datos
        import sources.detail_fill as d
        d._cache.clear()
        d._cache["u1"] = (60.0, 2, False); d._cache["u2"] = (85.0, 2, True)
        ls = [{"url": "u1", "m2": None, "beds": None}, {"url": "u2", "m2": None, "beds": None},
              {"url": "u3", "m2": 50.0, "beds": 1}]
        out = fill_from_detail(ls, parse_selekta, "t")
        self.assertEqual([(l["url"], l["m2"], l["beds"]) for l in out], [("u1", 60.0, 2), ("u3", 50.0, 1)])
        d._cache.clear()


class TestPaginaIndice(unittest.TestCase):
    def test_alquilar_no_es_un_piso(self):
        from quality import classify, enrich_listing
        def hid(u):
            l = {"url": u, "title": "alquilar Propiedades de lujo", "price": 2400, "m2": 246, "beds": 3, "snippet": ""}
            enrich_listing(l); return classify(l)["hidden_reason"]
        self.assertEqual(hid("https://www.premiumhouses.es/alquilar"), "not_a_listing")
        self.assertEqual(hid("https://www.premiumhouses.es/en/rent/"), "not_a_listing")
        self.assertIsNone(hid("https://www.premiumhouses.es/barcelona/piso-en-alquiler-eixample-123"))


class TestFotocasa(unittest.TestCase):
    ITEM = {"rawPrice": 1500, "buildingType": "Flat", "address": {"neighborhood": "El Poblenou", "district": "Sant Martí"},
            "features": [{"key": "surface", "value": 70}, {"key": "rooms", "value": 2}],
            "detail": {"es-ES": "/es/alquiler/vivienda/barcelona-capital/ascensor/123456789/d"},
            "description": "Piso luminoso con ascensor.", "date": {"diff": 0, "unit": "NOW"}, "dynamicFeatures": []}

    def test_parse(self):
        from sources.fotocasa import parse_item
        l = parse_item(self.ITEM)
        self.assertEqual((l["price"], l["m2"], l["beds"]), (1500.0, 70.0, 2))
        self.assertEqual(l["url"], "https://www.fotocasa.es/es/alquiler/vivienda/barcelona-capital/ascensor/123456789/d")
        self.assertFalse(l["is_short_term"]); self.assertFalse(l["silent_new"])
        self.assertIn("Poblenou", l["zone"])
        old = dict(self.ITEM, date={"diff": 30, "unit": "DAYS"})
        self.assertTrue(parse_item(old)["silent_new"])
        temp = dict(self.ITEM, isTemporaryRental=True)
        self.assertTrue(parse_item(temp)["is_short_term"])
        self.assertIsNone(parse_item(dict(self.ITEM, rawPrice=None)))


class TestDuplicadoEntreFuentes(unittest.TestCase):
    def test_mismo_piso_de_dos_fuentes_se_avisa_una_vez(self):
        from ingest import ingest
        from store import FileStore
        import tempfile, os
        with tempfile.TemporaryDirectory() as d:
            st = FileStore(os.path.join(d, "s.json"))
            base = {"zone": "El Poblenou", "title": "Piso en El Poblenou", "price": 1500.0, "m2": 70.0, "beds": 2, "snippet": ""}
            a = dict(base, url="https://agencia.com/p1", source="Agencia A")
            b = dict(base, url="https://www.fotocasa.es/x/1/d", source="Fotocasa")
            r1 = ingest([a], st)
            r2 = ingest([b], st)
            self.assertEqual(r1["nuevos"] + r1["silenciosos"], 1)
            self.assertEqual(r2["nuevos"] + r2["silenciosos"], 0)   # el mismo piso: no se vuelve a avisar
            self.assertEqual(st.data["listings"]["https://www.fotocasa.es/x/1/d"]["hidden_reason"], "duplicate")


class TestFotocasaBarrioExacto(unittest.TestCase):
    def test_porta_no_cae_al_distrito(self):
        from sources.fotocasa import parse_item
        it = dict(TestFotocasa.ITEM, address={"neighborhood": "Porta", "district": "Nou Barris"})
        self.assertEqual(parse_item(it)["zone"], "Porta")


class TestActualizarConocidos(unittest.TestCase):
    def test_completa_m2_de_un_piso_ya_guardado(self):
        from ingest import ingest
        from store import FileStore
        import tempfile, os
        with tempfile.TemporaryDirectory() as d:
            st = FileStore(os.path.join(d, "s.json"))
            base = {"zone": "El Poblenou", "title": "Piso en El Poblenou", "price": 1500.0, "beds": None, "snippet": "",
                    "url": "https://agencia.com/p9", "source": "Agencia A"}
            ingest([dict(base, m2=None)], st)
            self.assertIsNone(st.data["listings"]["https://agencia.com/p9"]["m2"])
            ingest([dict(base, m2=70.0, beds=2)], st)
            r = st.data["listings"]["https://agencia.com/p9"]
            self.assertEqual((r["m2"], r["beds"]), (70.0, 2))


class TestPisosCom(unittest.TestCase):
    def test_parse_card(self):
        from bs4 import BeautifulSoup
        from sources.pisoscom import parse_card
        html = ('<div class="ad-preview" data-lnk-href="/alquilar/piso-el_raval08001-1_2/"><a class="ad-preview__title">Piso en El Raval</a>'
                '<span>1.250 €</span><span>2 habs.</span><span>55 m²</span></div>')
        l = parse_card(BeautifulSoup(html, "html.parser").div)
        self.assertEqual((l["price"], l["m2"], l["beds"]), (1250.0, 55.0, 2))
        self.assertEqual(l["url"], "https://www.pisos.com/alquilar/piso-el_raval08001-1_2/")
        self.assertEqual(l["zone"], "El Raval")


class TestHousingAnywhere(unittest.TestCase):
    def test_se_oculta(self):
        from sources.fotocasa import parse_item
        from quality import classify
        it = dict(TestFotocasa.ITEM, clientAlias="HOUSINGANYWHERE")
        l = classify(parse_item(it))
        self.assertEqual(l["hidden_reason"], "short_term")
        l2 = classify({"zone": "Gràcia", "title": "Piso", "snippet": "disponible a traves de HousingAnywhere", "price": 1500.0,
                       "url": "https://x/1", "source": "pisos.com", "is_short_term": False})
        self.assertEqual(l2["hidden_reason"], "short_term")


class TestPisosComBarrio(unittest.TestCase):
    def test_hostafrancs_no_cae_al_distrito(self):
        from bs4 import BeautifulSoup
        from sources.pisoscom import parse_card
        html = ('<div class="ad-preview" data-lnk-href="/alquilar/piso-sants_montjuic_hostafrancs-1_2/"><a class="ad-preview__title">'
                'Piso en Sants-Montjuic Hostafrancs (Distrito Sants-Montjuïc)</a><span>708 €</span><span>2 habs.</span><span>40 m²</span></div>')
        self.assertEqual(parse_card(BeautifulSoup(html, "html.parser").div)["zone"], "Hostafrancs")


class TestGemelos(unittest.TestCase):
    def test_gemelos_con_barrio_distinto_y_tolerancia(self):
        from twins import is_twin
        a = {"source": "Fotocasa", "barrio": "El Guinardó", "price": 1337.0, "m2": 72.0, "beds": 2}
        b = {"source": "pisos.com", "barrio": "Horta-Guinardó", "price": 1337.0, "m2": 72.0, "beds": None}
        self.assertTrue(is_twin(a, b)); self.assertTrue(is_twin(b, a))
        self.assertTrue(is_twin(a, dict(b, price=1330.0, m2=73.0)))          # redondeos de cada portal
        self.assertFalse(is_twin(a, dict(b, price=1500.0)))                  # otro precio: otro piso
        self.assertFalse(is_twin(a, dict(b, barrio="El Raval")))             # otro distrito
        self.assertFalse(is_twin(a, dict(a)))                                # misma fuente: no es gemelo
        self.assertFalse(is_twin(a, dict(b, m2=None)))                       # sin m2 no se puede asegurar
        self.assertFalse(is_twin(dict(a, barrio="El Guinardó"), dict(b, barrio="El Carmel", beds=2)))  # dos barrios distintos


class TestSlugFalso(unittest.TestCase):
    def test_huella_de_fotocasa(self):
        from scam_pattern import slug_sospechoso
        base = "https://www.fotocasa.es/es/alquiler/vivienda/barcelona-capital/%s/191724828/d"
        falso = {"url": base % "aire-acondicionado-parking-ascensor-patio-amueblado-television-se-aceptan-mascotas-internet", "price": 415, "m2": 39}
        self.assertTrue(slug_sospechoso(falso))
        real = dict(falso, price=900)
        self.assertFalse(slug_sospechoso(real))
        self.assertTrue(slug_sospechoso(real, {slug_ for slug_ in [__import__("scam_pattern").slug(falso["url"])]}) is False)
        otro = {"url": base % "ascensor", "price": 300, "m2": 40}
        self.assertFalse(slug_sospechoso(otro))


class TestMascotasSinNombrarlas(unittest.TestCase):
    def test_no_se_aceptan_animales(self):
        from quality import enrich_listing
        for frase in ("Piso luminoso. No se aceptan animales.", "No se permiten mascotas", "Sin animales"):
            l = enrich_listing({"title": "Piso", "snippet": frase, "url": "https://x.es/1"})
            self.assertEqual(l["pets_status"], "rejected", frase)
        l = enrich_listing({"title": "Piso", "snippet": "Se aceptan mascotas", "url": "https://x.es/2"})
        self.assertNotEqual(l["pets_status"], "rejected")
