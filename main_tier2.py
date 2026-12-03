# -*- coding: utf-8 -*-
"""
Tier 2: monitorea todas las inmobiliarias "generic" del registro
(agencies.json) que estén activas. GitHub Actions lo llama cada ~15 min
(ver .github/workflows/scrape_tier2.yml).

Arranca vacío hasta que agencies_registry.py tenga entradas con
"scraper_type": "generic" y "tier": 2 — se van sumando a medida que las
vamos verificando (ver main_discovery.py, que las propone automáticamente).
"""
import time

import pipeline
from dedupe import listing_key
from agencies_registry import load_registry, save_registry, mark_scraped
from sources import generic_agency, sitemap_agency

SCRAPERS = {
    "generic": generic_agency.scrape_agency,
    "sitemap": sitemap_agency.scrape_agency,
}


def main():
    entries = load_registry()
    tier2_entries = [
        e for e in entries
        if e.get("tier") == 2 and e.get("active") and e.get("scraper_type") in SCRAPERS
    ]

    print(f"Inmobiliarias Tier 2 activas: {len(tier2_entries)}")
    if not tier2_entries:
        print("Todavía no hay ninguna. main_discovery.py las va sumando de a poco.")
        return

    per_entry = []  # (entry, listings, ok)
    all_listings = []

    for entry in tier2_entries:
        print(f"Scrapeando {entry['name']}...")
        try:
            listings, ok = SCRAPERS[entry["scraper_type"]](entry)
        except Exception as e:
            print(f"  [ERROR] {entry['name']}: {e}")
            listings, ok = [], False

        all_listings.extend(listings)
        per_entry.append((entry, listings, ok))
        time.sleep(2)

    summary = pipeline.process(all_listings)
    for entry, listings, ok in per_entry:
        found_new = any(listing_key(l) in summary["new_keys"] for l in listings)
        mark_scraped(entry, found_new, ok)

    save_registry(entries)
    print("Listo.")


if __name__ == "__main__":
    main()
