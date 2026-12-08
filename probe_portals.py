"""Mira como vienen los anuncios en Fotocasa y pisos.com (HTML o datos embebidos)."""
import json
import re
import requests
from bs4 import BeautifulSoup
from config import REQUEST_HEADERS

URLS = [
    "https://www.fotocasa.es/en/rental/flats/barcelona-capital/el-poblenou/l",
    "https://www.fotocasa.es/es/alquiler/viviendas/barcelona-capital/el-poblenou/l",
    "https://www.pisos.com/alquiler/pisos-barcelona_capital/",
    "https://www.pisos.com/alquiler/pisos-poblenou_barcelona/",
]
for u in URLS:
    print(f"\n===== {u}")
    try:
        r = requests.get(u, headers=REQUEST_HEADERS, timeout=30)
    except Exception as e:
        print("ERROR", e); continue
    print("http", r.status_code, len(r.text), "final:", r.url)
    soup = BeautifulSoup(r.text, "html.parser")
    anchors = [a for a in soup.find_all("a", href=True) if re.search(r"/\d+/d($|\?)|/alquilar/piso-|/inmueble/|/alquiler/piso-", a["href"])]
    print("anchors tipo ficha:", len(anchors))
    for a in anchors[:4]:
        print("  href:", a["href"][:130], "\n  texto:", a.get_text(" ", strip=True)[:200])
    scripts = soup.find_all("script")
    for s in scripts:
        t = s.string or ""
        if len(t) > 5000 and ("realEstates" in t or "price" in t.lower()):
            print("  script grande:", len(t), "| inicio:", t[:140].replace("\n", " "))
            for m in list(re.finditer(r'"(price|rawPrice|surface|rooms|detail|url)"\s*:', t))[:6]:
                print("    ", t[max(0, m.start() - 30): m.start() + 110].replace("\n", " "))
            break
    ld = soup.find_all("script", type="application/ld+json")
    print("ld+json:", len(ld), [(x.string or "")[:100] for x in ld[:2]])
    print("€ en texto visible:", soup.get_text(" ").count("€"), "| total html:", r.text.count("€"))
