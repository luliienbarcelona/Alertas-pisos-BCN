"""Detalle del formato de datos de Fotocasa (JSON embebido) y pisos.com (ld+json, paginacion, zonas)."""
import json
import re
import requests
from bs4 import BeautifulSoup
from config import REQUEST_HEADERS

H = REQUEST_HEADERS
print("######## FOTOCASA ########")
u = "https://www.fotocasa.es/es/alquiler/viviendas/barcelona-capital/todas-las-zonas/l"
r = requests.get(u, headers=H, timeout=30)
soup = BeautifulSoup(r.text, "html.parser")
big = max((s.string or "" for s in soup.find_all("script")), key=len)
print("script mas grande:", len(big))
ids = set(re.findall(r'/(\d{8,10})/d', big))
print("ids de anuncio distintos en el JSON:", len(ids), sorted(ids)[:5])
html_ids = set(re.findall(r'/(\d{8,10})/d', r.text))
print("ids en todo el html:", len(html_ids))
try:
    data = json.loads(big)
    def walk(o, path="", depth=0):
        if depth > 6:
            return
        if isinstance(o, dict):
            for k, v in o.items():
                if isinstance(v, list) and v and isinstance(v[0], dict) and any(x in v[0] for x in ("price", "rawPrice", "id", "detail")) and len(v) > 5:
                    print("LISTA candidata:", path + "/" + k, "len", len(v), "claves:", list(v[0].keys())[:25])
                walk(v, path + "/" + k, depth + 1)
        elif isinstance(o, list):
            for i, v in enumerate(o[:3]):
                walk(v, path + f"[{i}]", depth + 1)
    walk(data)
except Exception as e:
    print("no es JSON puro:", type(e).__name__, str(e)[:100])
m = re.search(r'\{[^{}]*"rawPrice"[^{}]*\}', big)
print("ejemplo con rawPrice:", m.group(0)[:600] if m else None)
i = big.find(sorted(ids)[0]) if ids else -1
print("contexto del primer id:", big[max(0, i - 700):i + 300].replace("\n", " ") if i >= 0 else None)
print("paginacion html:", re.findall(r'href="([^"]*/l/\d+[^"]*)"', r.text)[:3])

print("\n######## PISOS.COM ########")
u = "https://www.pisos.com/alquiler/pisos-barcelona_capital/"
r = requests.get(u, headers=H, timeout=30)
soup = BeautifulSoup(r.text, "html.parser")
lds = [x.string for x in soup.find_all("script", type="application/ld+json") if x.string and "SingleFamilyResidence" in x.string]
print("ld+json de anuncios:", len(lds))
print(lds[0][:900] if lds else None)
print("links a paginas siguientes:", [a["href"] for a in soup.find_all("a", href=True) if re.search(r"/\d+/$", a["href"]) and "pisos-barcelona" in a["href"]][:4])
zonas = sorted({a["href"] for a in soup.find_all("a", href=True) if re.search(r"/alquiler/pisos-[a-z_]+/$", a["href"])})
print("links a zonas:", len(zonas), zonas[:25])
