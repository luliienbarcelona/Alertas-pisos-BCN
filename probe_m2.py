"""Abre fichas de pisos sin m2 y muestra donde aparece (o no) la superficie y las habitaciones."""
import re, sys
import requests
from bs4 import BeautifulSoup
from config import REQUEST_HEADERS

URLS = [
    "https://selektaproperties.com/inmuebles/piso-amueblado-en-sagrera-sant-andreu/",
    "https://selektaproperties.com/inmuebles/piso-en-calle-mallorca-el-clot-sant-marti/",
    "https://selektaproperties.com/inmuebles/balmes-sant-gervasi-galvany/",
    "https://www.locabarcelona.com/en/property/property-marina-del-prat-vermell-barcelona-lapc82mot322/",
    "https://www.locabarcelona.com/en/property/apartment-long-term-rent-camp-de-larpa-del-clot-barcelona-la12bes885/",
    "https://www.locabarcelona.com/en/property/elegant-commercial-space-of-3-bedrooms-for-rent-longterm/",
]
KEY = re.compile(r"(m2|m²|mt2|sqm|sq\.? ?m|metros|superf|surface|area|dorm|habit|bedroom|room|hab\b)", re.I)

for u in URLS:
    print(f"\n===== {u}")
    try:
        r = requests.get(u, headers=REQUEST_HEADERS, timeout=25)
    except Exception as e:
        print("ERROR", e); continue
    print("http", r.status_code, len(r.text), "bytes")
    soup = BeautifulSoup(r.text, "html.parser")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
    shown = 0
    for m in KEY.finditer(text):
        a, b = max(0, m.start() - 60), min(len(text), m.end() + 60)
        print("  ...", text[a:b])
        shown += 1
        if shown >= 12:
            break
    if not shown:
        print("  (sin coincidencias) inicio del texto:", text[:400])
    # datos estructurados que a veces traen la superficie
    raw = BeautifulSoup(r.text, "html.parser")
    for s in raw.find_all("script", type="application/ld+json")[:3]:
        print("  ld+json:", (s.string or "")[:400])
