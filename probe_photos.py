"""Donde declara cada inmobiliaria la foto principal de un piso (og:image, ld+json, <img>)."""
import json, re, requests
from bs4 import BeautifulSoup
from config import REQUEST_HEADERS
URLS = [
 "https://shbarcelona.es/es/alquiler-pisos/larga-estancia/barcelona/sants-montjuic/piso-ref-231p9rap1a-16556",
 "https://selektaproperties.com/inmuebles/piso-amueblado-en-sagrera-sant-andreu/",
 "https://www.locabarcelona.com/en/property/property-marina-del-prat-vermell-barcelona-lapc82mot322/",
 "https://www.fotocasa.es/es/alquiler/vivienda/barcelona-capital/aire-acondicionado-amueblado-television/191606117/d",
 "https://www.pisos.com/alquilar/piso-el_raval08001-70066872813_109200/",
]
for u in URLS:
    print("\n=====", u)
    try:
        r = requests.get(u, headers=REQUEST_HEADERS, timeout=25)
    except Exception as e:
        print("ERROR", e); continue
    print("http", r.status_code, len(r.text))
    s = BeautifulSoup(r.text, "html.parser")
    for p in ("og:image", "og:title", "twitter:image"):
        t = s.find("meta", attrs={"property": p}) or s.find("meta", attrs={"name": p})
        print(" ", p, "=", (t.get("content") if t else None))
    for sc in s.find_all("script", type="application/ld+json")[:4]:
        im = re.findall(r'"(?:image|thumbnailUrl|contentUrl)"\s*:\s*(\[[^\]]{0,300}|"[^"]{0,200})', sc.string or "")
        if im: print("  ld image:", im[:2])
    imgs = []
    for i in s.find_all("img"):
        src = i.get("src") or i.get("data-src") or i.get("data-lazy-src") or ""
        if re.search(r"\.(jpe?g|webp|png)", src, re.I) and not re.search(r"logo|icon|flag|sprite", src, re.I):
            imgs.append(src)
    print("  imgs:", len(imgs), imgs[:4])
