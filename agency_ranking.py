"""Quien publica mas alquileres de Barcelona en Fotocasa (anuncios mas recientes), y cuales de esas
inmobiliarias ya tenemos activas, descartadas o no estan en la lista."""
import collections, json, re, time, unicodedata
import requests
from config import REQUEST_HEADERS
from sources.fotocasa import URL, _page_items

def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)

reg = json.load(open("agencies.json"))
by = [(norm(a["name"]), norm(a["domain"].split(".")[0]), a) for a in reg]
def lookup(alias):
    n = norm(alias)
    for nm, dm, a in by:
        if n and (n in nm or nm in n or n in dm or (len(dm) > 4 and dm in n)):
            return "ACTIVA" if a.get("active") else "descartada"
    return "NO ESTA"

cnt, typ, sample = collections.Counter(), {}, {}
total = 0
for page in range(1, 31):
    try:
        r = requests.get(URL + (f"/{page}" if page > 1 else "") + "?sortType=publicationDate", headers=REQUEST_HEADERS, timeout=30)
        items = _page_items(r.text)
    except Exception as e:
        print("pagina", page, type(e).__name__); break
    if not items: break
    for it in items:
        if it.get("isTemporaryRental") or "IS_TEMPORARY" in (it.get("dynamicFeatures") or []): continue
        total += 1
        k = it.get("clientAlias") or "(particular)"
        cnt[k] += 1
        typ[k] = it.get("clientType")
        if page == 1 and total == 1: print("claves cliente:", [x for x in it if "lient" in x or "ontact" in x])
    time.sleep(1.2)
print(f"anuncios de larga estancia leidos: {total}, anunciantes distintos: {len(cnt)}\n")
print(f"{'anunciante':38} {'tipo':12} {'anuncios':>8}  en la lista")
for k, n in cnt.most_common(60):
    print(f"{k[:38]:38} {str(typ[k])[:12]:12} {n:>8}  {lookup(k)}")
