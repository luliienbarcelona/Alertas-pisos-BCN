"""Como ordenar Fotocasa por fecha de publicacion."""
import json
import requests
from bs4 import BeautifulSoup
from config import REQUEST_HEADERS

base = "https://www.fotocasa.es/es/alquiler/viviendas/barcelona-capital/todas-las-zonas/l"
for q in ("", "?sortType=publicationDate", "?sortType=date", "?sortType=scoring", "?sortType=price&sortOrderDesc=false", "?sortType=publicationDate&sortOrderDesc=true"):
    r = requests.get(base + q, headers=REQUEST_HEADERS, timeout=30)
    soup = BeautifulSoup(r.text, "html.parser")
    big = max((s.string or "" for s in soup.find_all("script")), key=len)
    try:
        items = json.loads(big)["initialSearch"]["result"]["realEstates"]
        print(f"{q or '(sin parametro)':55} http {r.status_code} dias: {[i['date']['diff'] for i in items[:12]]} unidad: {items[0]['date']['unit']} precios: {[i['rawPrice'] for i in items[:6]]}")
    except Exception as e:
        print(q, r.status_code, "ERR", type(e).__name__)
