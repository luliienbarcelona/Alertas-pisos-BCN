# -*- coding: utf-8 -*-
"""
Tier 2 "JS": igual que main_tier2.py, pero solo para las inmobiliarias
del registro con "scraper_type": "playwright" (las que necesitan un
navegador real para ver algo). Corre cada 30 min, no cada 15
(ver .github/workflows/scrape_tier2_js.yml), porque abrir Chromium por
cada inmobiliaria es varias veces más lento que un request normal.

Comparte la misma base de datos que los demás scrapers: un anuncio ya
registrado por un lado no se vuelve a registrar por el otro.
"""
import time

import pipeline
from dedupe import listing_key
from agencies_registry import load_registry, save_registry, mark_scraped
from sources import playwright_agency


def main():
    entries = load_registry()
    js_entries = [
        e for e in entries
        if e.get("tier") == 2 and e.get("active") and e.get("scraper_type") == "playwright"
    ]

    print(f"Inmobiliarias Tier 2 (JS) activas: {len(js_entries)}")
    if not js_entries:
        print("Todavía no hay ninguna que necesite Playwright.")
        return

    per_entry = []
    all_listings = []

    for entry in js_entries:
        print(f"Scrapeando (con navegador) {entry['name']}...")
        try:
            listings, ok = playwright_agency.scrape_agency(entry)
        except Exception as e:
            print(f"  [ERROR] {entry['name']}: {e}")
            listings, ok = [], False

        all_listings.extend(listings)
        per_entry.append((entry, listings, ok))

    summary = pipeline.process(all_listings)
    for entry, listings, ok in per_entry:
        found_new = any(listing_key(l) in summary["new_keys"] for l in listings)
        mark_scraped(entry, found_new, ok)

    save_registry(entries)
    print("Listo.")


if __name__ == "__main__":
    main()
