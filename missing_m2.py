"""Lista los pisos activos sin m2 (o sin habitaciones), por fuente, con link."""
import os
from collections import defaultdict
from db import SupabaseDB


def main():
    db = SupabaseDB(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    activos = db.active_listings()
    por = defaultdict(list)
    for l in activos:
        if l.get("m2") is None:
            por[l.get("source")].append(l)
    total = sum(len(v) for v in por.values())
    print(f"Activos: {len(activos)} | sin m2: {total}")
    for src, ls in sorted(por.items(), key=lambda kv: -len(kv[1])):
        tot_src = sum(1 for l in activos if l.get("source") == src)
        print(f"\n===== {src}: {len(ls)} de {tot_src} sin m2 =====")
        for l in ls:
            print(f"- {l.get('price')}€ | hab={l.get('beds')} | {l.get('barrio') or l.get('district')} | {str(l.get('title'))[:70]}\n  {l.get('url')}")


if __name__ == "__main__":
    main()
