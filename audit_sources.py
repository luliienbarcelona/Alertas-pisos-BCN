"""Auditoria de todas las fuentes activas: abre cada sitio como lo hace el scraper y cuenta
links a fichas, tarjetas que pasan los filtros y pedidos fallidos. Sirve para detectar fuentes
rotas (0 links, 403, JS) y diferenciarlas de las que simplemente no tienen nada en tus zonas."""
import re
import time
import requests

from agencies_registry import load_registry
from config import REQUEST_HEADERS
from sources import generic_agency, sitemap_agency


def http(url):
    try:
        r = requests.get(url, headers=REQUEST_HEADERS, timeout=25)
        return r.status_code, len(r.text), r.text.count("€"), r.text.lower().count("<a ")
    except Exception as e:
        return type(e).__name__, 0, 0, 0


def main():
    entries = [e for e in load_registry() if e.get("active")]
    print(f"Fuentes activas: {len(entries)}\n")
    print(f"{'fuente':26} {'tipo':9} {'http':>5} {'bytes':>7} {'€':>4} {'<a>':>5}  resultado")
    for e in entries:
        url = e.get("rental_url") or ""
        st, size, euros, anchors = http(url) if url else ("-", 0, 0, 0)
        res = ""
        try:
            if e.get("scraper_type") == "generic":
                pat = re.compile(e["href_pattern"]) if e.get("href_pattern") else generic_agency.DEFAULT_HREF_RE
                prefix = e.get("domain_prefix") or ("https://" + e["domain"])
                ls, n_anchor, ok = generic_agency._scrape_page(url, pat, prefix, e["domain"], e)
                res = f"links a fichas: {n_anchor}, tarjetas validas en tus zonas: {len(ls)}, ok={ok}"
            elif e.get("scraper_type") == "sitemap":
                urls = sitemap_agency._collect_property_urls(e)
                res = f"urls de fichas en el sitemap: {len(urls) if urls is not None else 'error'}"
            else:
                res = "(modulo propio / navegador: se mira por salud.json)"
        except Exception as ex:
            res = f"ERROR {type(ex).__name__}: {str(ex)[:80]}"
        print(f"{e['name'][:26]:26} {str(e.get('scraper_type'))[:9]:9} {str(st):>5} {size:>7} {euros:>4} {anchors:>5}  {res}")
        time.sleep(1)


if __name__ == "__main__":
    main()
