import re, requests
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from config import REQUEST_HEADERS
START = ["https://www.atipika.com/", "https://www.maxricart.com/", "https://www.engelvoelkers.com/es/es/properties/res/rent/apartment/catalonia/barcelona",
         "https://www.engelvoelkers.com/es/es/properties/res/rent/apartment/catalonia/barcelona?page=1"]
for u in START:
    print("\n=====", u)
    try:
        r = requests.get(u, headers=REQUEST_HEADERS, timeout=30)
    except Exception as e:
        print("ERROR", type(e).__name__, str(e)[:100]); continue
    t = r.text
    print("http", r.status_code, "final", r.url[:100], "bytes", len(t), "€", t.count("€"), "NEXT_DATA", "__NEXT_DATA__" in t, "ld+json", t.count("ld+json"))
    s = BeautifulSoup(t, "html.parser")
    links = []
    for a in s.find_all("a", href=True):
        h, txt = a["href"], a.get_text(" ", strip=True)[:50]
        if re.search(r"alquil|lloguer|rent|exposes|propert|inmueble|properties", h, re.I):
            links.append((urljoin(r.url, h)[:130], txt))
    seen = set()
    for l in links:
        if l[0] in seen: continue
        seen.add(l[0]); print("  ", l)
        if len(seen) >= 14: break
