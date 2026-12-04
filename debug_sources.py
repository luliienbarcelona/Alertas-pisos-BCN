# -*- coding: utf-8 -*-
"""Diagnostico: por que aProperties, Selekta y ShBarcelona encuentran links pero 0 pisos.
Para las primeras fichas de cada sitio muestra el texto que ve el scraper y que regla falla."""
import re
import requests
from bs4 import BeautifulSoup

from config import REQUEST_HEADERS
from sources import aproperties, selekta, shbarcelona
from sources.zone_match import ancestor_texts, match_zone


def check(name, url, mod):
    print(f"\n===== {name} {url}")
    r = requests.get(url, headers=REQUEST_HEADERS, timeout=25)
    print("http", r.status_code, len(r.text), "bytes")
    soup = BeautifulSoup(r.text, "html.parser")
    anchors = soup.find_all("a", href=mod.CARD_HREF_RE)
    print("links:", len(anchors))
    for a in anchors[:3]:
        print("--- href:", a.get("href"))
        for lvl, t in enumerate(ancestor_texts(a, levels=4)):
            print(f"  nivel {lvl}: precio={bool(mod.PRICE_RE.search(t))} m2={bool(mod.M2_RE.search(t))} "
                  f"zona={match_zone(t)!r} :: {t[:220]!r}")


check("aProperties", aproperties.BASE_URL, aproperties)
check("Selekta", selekta.BASE_URL, selekta)
check("ShBarcelona", shbarcelona.URL, shbarcelona)


def snippet(html, needle, n=3, width=200):
    out, i = [], 0
    while len(out) < n:
        i = html.find(needle, i)
        if i < 0:
            break
        out.append(html[max(0, i - width):i + width].replace("\n", " "))
        i += len(needle)
    return out


print("\n\n########## DETALLE EXTRA ##########")
r = requests.get(selekta.BASE_URL, headers=REQUEST_HEADERS, timeout=25)
soup = BeautifulSoup(r.text, "html.parser")
a = soup.find("a", href=selekta.CARD_HREF_RE)
print("\n== Selekta: HTML del contenedor de la primera ficha (hasta 6 niveles)")
node = a
for lvl in range(7):
    if node is None:
        break
    print(f"-- nivel {lvl} <{node.name}> texto={node.get_text(' ', strip=True)[:150]!r}")
    node = node.parent
big = a
for _ in range(5):
    big = big.parent if big.parent else big
print("HTML nivel 5 (recortado):", str(big)[:1500])
print("apariciones de '€' en toda la pagina:", r.text.count("€"), snippet(r.text, "€", 2))

r = requests.get(shbarcelona.URL, headers=REQUEST_HEADERS, timeout=25)
soup = BeautifulSoup(r.text, "html.parser")
print("\n== ShBarcelona")
print("title:", soup.title.string if soup.title else None)
print("hrefs de muestra:", [x.get("href") for x in soup.find_all("a", href=True)][:25])
print("__NEXT_DATA__:", "__NEXT_DATA__" in r.text, "| ld+json:", "ld+json" in r.text)
print("'--' en hrefs:", [x.get("href") for x in soup.find_all("a", href=True) if "--" in x.get("href")][:5])
print("apariciones de '€':", r.text.count("€"), snippet(r.text, "€", 2))
print("texto visible (primeros 600):", soup.get_text(" ", strip=True)[:600])


print("\n\n########## FINQUES GRAU / TEIXIDOR: por que quedan todos ocultos ##########")
from quality import enrich_listing
from sources import finques_grau, finques_teixidor
for name, mod in (("Finques Grau", finques_grau), ("Finques Teixidor", finques_teixidor)):
    found = mod.scrape_all_zones()
    print(f"\n== {name}: {len(found)} anuncios")
    for l in found[:8]:
        e = enrich_listing(dict(l))
        print(f"  no_vivienda={e.get('is_non_housing')} | {l['price']} € | {l.get('m2')} m2 | {' '.join(str(l['title']).split())[:70]} | {l['url']}")
