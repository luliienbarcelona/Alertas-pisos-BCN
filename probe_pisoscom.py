"""Mira la estructura de las tarjetas de pisos.com (ordenadas por fecha) para escribir el lector."""
import re, requests
from bs4 import BeautifulSoup
from config import REQUEST_HEADERS
for u in ["https://www.pisos.com/alquiler/pisos-barcelona_capital/fecharecientedesde-desc/",
          "https://www.pisos.com/alquiler/pisos-barcelona_capital/fecharecientedesde-desc/2/"]:
    r = requests.get(u, headers=REQUEST_HEADERS, timeout=30)
    print("==", u, r.status_code, len(r.text))
    soup = BeautifulSoup(r.text, "html.parser")
    cards = soup.select("div.ad-preview")
    print("cards div.ad-preview:", len(cards))
    for c in cards[:2]:
        print(" data-attrs:", {k: v for k, v in c.attrs.items() if k != "class"})
        print(str(c)[:1800].replace("\n", " "))
        print("---")
    for a in soup.select("a.ad-preview__title")[:3]:
        print("title link:", a.get("href"), a.get_text(strip=True)[:80])
