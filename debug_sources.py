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
