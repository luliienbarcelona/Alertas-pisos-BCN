import json, re, requests
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from config import REQUEST_HEADERS
def get(u):
    r = requests.get(u, headers=REQUEST_HEADERS, timeout=30); print("\n=====", u, r.status_code, len(r.text), "€", r.text.count("€")); return r
r = get("https://atipika.com/es/alquilar-propiedades/piso/")
s = BeautifulSoup(r.text, "html.parser")
n = 0
for a in s.find_all("a", href=True):
    h = a["href"]
    if re.search(r"/es/[^/]+/[^/]+/[^/]+/?$", h) and "alquilar-propiedades" not in h and n < 12:
        print("  ", h[:120], "|", a.get_text(" ", strip=True)[:70]); n += 1
for a in s.find_all("a", href=re.compile(r"ref|propiedad|piso-en|alquiler-")):
    print("  A", a["href"][:120], "|", a.get_text(" ", strip=True)[:60]); n += 1
    if n > 22: break
print("  paginacion:", [a["href"][:90] for a in s.find_all("a", href=re.compile(r"page|pagina|[?&]p="))][:4])
r = get("https://www.engelvoelkers.com/es/es/inmuebles/res/alquiler/piso")
m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', r.text, re.S)
if m:
    d = json.loads(m.group(1))
    def walk(o, path="", depth=0):
        if depth > 7: return
        if isinstance(o, dict):
            for k, v in o.items():
                if isinstance(v, list) and v and isinstance(v[0], dict) and any(x in v[0] for x in ("price", "id", "title")) and len(v) > 5:
                    print("  lista", path + "/" + k, len(v), list(v[0].keys())[:25])
                walk(v, path + "/" + k, depth + 1)
        elif isinstance(o, list):
            for i, v in enumerate(o[:3]): walk(v, path + f"[{i}]", depth + 1)
    walk(d)
    print("  total keys", list(d.get("props", {}).get("pageProps", {}).keys())[:20])
s2 = BeautifulSoup(r.text, "html.parser")
print("  links exposes:", [a["href"][:100] for a in s2.find_all("a", href=re.compile("exposes"))][:3])
r = get("https://www.maxricart.com/casas-y-pisos-de-lujo-en-alquiler-barcelona/1")
s3 = BeautifulSoup(r.text, "html.parser")
cards = s3.find_all("a", href=re.compile(r"/propiedades/alquiler/"))
print("  max ricart fichas:", len(cards), "unicas", len({a['href'] for a in cards}))
print("  ejemplo texto:", re.sub(r"\s+", " ", cards[0].get_text(" ", strip=True))[:300] if cards else None)
print("  pag 2:", get("https://www.maxricart.com/casas-y-pisos-de-lujo-en-alquiler-barcelona/2").status_code)
