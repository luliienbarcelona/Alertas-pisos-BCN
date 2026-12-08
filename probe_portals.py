"""Un anuncio completo de Fotocasa (JSON) y de pisos.com (ld+json), para escribir los lectores."""
import json
import re
import requests
from bs4 import BeautifulSoup
from config import REQUEST_HEADERS

H = REQUEST_HEADERS
u = "https://www.fotocasa.es/es/alquiler/viviendas/barcelona-capital/todas-las-zonas/l"
r = requests.get(u, headers=H, timeout=30)
soup = BeautifulSoup(r.text, "html.parser")
big = max((s.string or "" for s in soup.find_all("script")), key=len)
data = json.loads(big)
res = data["initialSearch"]["result"]
print("claves de result:", list(res.keys()))
for k in ("count", "total", "totalResults", "pagination", "paginator"):
    if k in res:
        print(k, "=", str(res[k])[:200])
print("claves de initialSearch:", list(data["initialSearch"].keys())[:30])
it = res["realEstates"][0]
it = {k: (v[:90] + "..." if isinstance(v, str) and len(v) > 90 else v) for k, v in it.items() if k not in ("multimedia",)}
print("\nREAL ESTATE #0:", json.dumps(it, ensure_ascii=False)[:3500])
it2 = {k: v for k, v in res["resultsV2"]["items"][0].items() if k not in ("multimedia",)}
print("\nRESULTSV2 #0:", json.dumps(it2, ensure_ascii=False)[:1500])
for p in (2, 8, 15, 25):
    rr = requests.get(u + f"/{p}", headers=H, timeout=30)
    s2 = BeautifulSoup(rr.text, "html.parser")
    b2 = max((s.string or "" for s in s2.find_all("script")), key=len)
    try:
        n = len(json.loads(b2)["initialSearch"]["result"]["realEstates"])
    except Exception as e:
        n = f"ERR {type(e).__name__}"
    print(f"pagina {p}: http {rr.status_code}, anuncios {n}, url final {rr.url}")

print("\n######## PISOS.COM ########")
r = requests.get("https://www.pisos.com/alquiler/pisos-barcelona_capital/", headers=H, timeout=30)
soup = BeautifulSoup(r.text, "html.parser")
lds = [x.string for x in soup.find_all("script", type="application/ld+json") if x.string and "SingleFamilyResidence" in x.string]
print(re.sub(r"\s+", " ", lds[0])[:1800])
card = soup.find("a", href=re.compile(r"/alquilar/piso-"))
node = card
for _ in range(4):
    node = node.parent if node.parent else node
print("\nTEXTO DE TARJETA:", node.get_text(" ", strip=True)[:400])
print("tarjetas:", len(soup.select("div.ad-preview")), len(soup.find_all("a", href=re.compile(r"/alquilar/piso-"))))
