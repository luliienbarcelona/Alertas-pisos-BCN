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
        self.assertTrue(matches({"min_m2": 70}, dict(L, m2=None)))
        self.assertFalse(matches({"min_beds": 3}, L))
        self.assertTrue(matches({"min_beds": 3}, dict(L, beds=None)))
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
