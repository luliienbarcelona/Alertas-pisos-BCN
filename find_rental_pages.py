"""(1) Para fuentes mal configuradas: busca en su home los links a las paginas de alquiler.
(2) Prueba si los portales grandes se pueden leer desde GitHub Actions."""
import re
import time
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup
from config import REQUEST_HEADERS

AGENCIAS = {
    "doncasa": "https://doncasa.com/",
    "finquesmarba": "https://www.finquesmarba.com/ca/",
    "atemporal": "https://www.atemporalbarcelona.es/",
    "shbarcelona.es": "https://www.shbarcelona.es/",
    "tecnocasa": "https://www.tecnocasa.es/",
    "fincasfinurba": "https://www.fincasfinurba.com/es/",
    "donpiso": "https://www.donpiso.com/",
    "finques auger": "https://www.fincasauger.com/",
    "vivados": "https://www.vivados.es/",
}
PORTALES = [
    "https://www.pisos.com/alquiler/pisos-barcelona_capital/",
    "https://www.habitaclia.com/alquiler-vivienda-en-barcelona/listaanuncios.htm",
    "https://www.yaencontre.com/alquiler/pisos/barcelona",
    "https://www.enalquiler.com/pisos-en-alquiler/barcelona",
    "https://www.trovit.es/alquiler-pisos/barcelona",
    "https://www.nestoria.es/barcelona/piso/alquiler",
    "https://www.tucasa.com/alquiler/barcelona/",
    "https://www.idealista.com/alquiler-viviendas/barcelona-barcelona/",
    "https://www.fotocasa.es/es/alquiler/viviendas/barcelona-capital/todas-las-zonas/l",
    "https://www.alquilerseguro.es/alquiler-pisos/barcelona",
    "https://www.redpiso.es/alquiler-viviendas/barcelona",
    "https://www.century21.es/alquiler/pisos/barcelona",
    "https://www.engelsvoelkers.com/es/properties/res/rent/apartment/catalonia/barcelona",
    "https://www.housfy.com/alquiler/barcelona",
    "https://www.remax.es/alquiler/barcelona",
    "https://www.kelify.com/alquiler-pisos-barcelona",
]
KEY = re.compile(r"alquil|lloguer|rent|alquiler", re.I)


def get(url):
    try:
        return requests.get(url, headers=REQUEST_HEADERS, timeout=25)
    except Exception as e:
        print(f"   ERROR {type(e).__name__}: {str(e)[:80]}")
        return None


print("######## PAGINAS DE ALQUILER EN CADA HOME ########")
for name, home in AGENCIAS.items():
    print(f"\n=== {name} {home}")
    r = get(home)
    if r is None:
        continue
    print("  home http", r.status_code, len(r.text), "bytes")
    soup = BeautifulSoup(r.text, "html.parser")
    seen = []
    for a in soup.find_all("a", href=True):
        h = urljoin(home, a["href"])
        t = a.get_text(" ", strip=True)[:50]
        if KEY.search(h) or KEY.search(t):
            if h not in seen and "#" not in h[-1:]:
                seen.append(h)
                print("  ->", h, "|", t)
        if len(seen) >= 8:
            break
    time.sleep(1)

print("\n\n######## PORTALES: SE PUEDEN LEER DESDE ACTIONS? ########")
print(f"{'http':>5} {'bytes':>8} {'€':>4} {'<a>':>5}  url")
for u in PORTALES:
    r = get(u)
    if r is not None:
        print(f"{r.status_code:>5} {len(r.text):>8} {r.text.count('€'):>4} {r.text.lower().count('<a '):>5}  {u}  -> {r.url if r.url != u else ''}")
    time.sleep(1)
