import os, tempfile, unittest
from unittest import mock

from sources import generic_agency
from store import FileStore
from ingest import ingest

HTML = """
<html><body>
<div class="card"><a href="/pisos/1">Piso Poblenou</a><p>Poblenou, 62 m2, 2 hab. 1.450 €</p></div>
<div class="card"><a href="/pisos/2">Piso Sants</a><p>Sants Barcelona 80 m2 3 hab. 1.100 €</p></div>
<div class="card"><a href="/pisos/3">Piso Badalona</a><p>Badalona 70 m2 900 €</p></div>
<div class="card"><a href="/pisos/4">Piso en venta</a><p>Gràcia 90 m2 420.000 €</p></div>
<div class="card"><a href="/pisos/5">Oficina en alquiler</a><p>Eixample 40 m2 800 €</p></div>
</body></html>
"""

class Resp:
    text = HTML
    def raise_for_status(self): pass

ENTRY = {"name": "Agencia X", "domain": "x.com", "rental_url": "https://x.com/alquiler",
         "href_pattern": r"^/pisos/\d+$", "tier": 2, "scraper_type": "generic"}

class Pipeline(unittest.TestCase):
    def test_all_barcelona_no_user_filters(self):
        with mock.patch("sources.generic_agency.requests.get", return_value=Resp()):
            listings, ok = generic_agency.scrape_agency(ENTRY)
        self.assertTrue(ok)
        zones = {l["url"].rsplit("/", 1)[1]: l["zone"] for l in listings}
        # Poblenou, Sants, Gràcia, Eixample entran (cualquier barrio); Badalona no es Barcelona.
        self.assertEqual(zones, {"1": "El Poblenou", "2": "Sants", "4": "Gràcia", "5": "Eixample"})
        path = os.path.join(tempfile.mkdtemp(), "s.json")
        st = FileStore(path)
        s = ingest(listings, st)            # fuente nueva: silenciosa; venta y oficina ocultas
        self.assertEqual((s["silenciosos"], s["ocultos"], s["nuevos"]), (2, 2, 0))
        hidden = {r["url"].rsplit("/", 1)[1]: r["hidden_reason"] for r in FileStore(path).data["listings"].values()}
        self.assertEqual(hidden, {"1": None, "2": None, "4": "price_looks_like_sale", "5": "non_housing"})

if __name__ == "__main__":
    unittest.main()
