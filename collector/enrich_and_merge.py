#!/usr/bin/env python3
"""
Enriches the 10-store raw catalog with:
1. Preciz.hu (11th direct verified HU store — Gorenje, Bosch, AEG, Electrolux specialist)
2. Pricemania.sk (Slovak multi-shop price aggregator — live SK floor price + shop count + direct link)
3. Olcsóbbat.hu (Hungarian multi-shop price aggregator — live HU floor price + direct link)
4. Daily Price History Snapshot log (data/price_history.json) for HU vs SK price tracking!
"""

import json
import os
import re
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from bs4 import BeautifulSoup

_BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(_BASE))
import collect_all as ca

DATA_DIR = str(_BASE.parent / "data")

PRECIZ_STORE = {
    "id": "preciz_hu", "name": "Preciz.hu", "country": "HU", "currency": "HUF",
    "vat": 27, "trust": 98, "reviews": 11600, "badge": "Árukereső Megbízható · Bosch/AEG/Gorenje",
    "defaultShipping": 5990, "smallShipping": 1990, "pickupFree": True,
    "pickupNote": "Szaküzleti átvétel / országos kiszállítás",
    "warranty": "Hivatalos magyar gyári garancia + promóciós cashback",
    "homeUrl": "https://www.preciz.hu/", "searchUrl": "https://www.preciz.hu/kereses/?q="
}

PRICEMANIA_AGG = {
    "id": "pricemania_sk", "name": "Pricemania.sk (SK piac min.)", "country": "SK", "currency": "EUR",
    "vat": 23, "trust": 96, "reviews": 120000, "badge": "SK árösszehasonlító (több szlovák bolt)",
    "defaultShipping": 15, "smallShipping": 5, "pickupFree": False,
    "pickupNote": "Szlovák árösszehasonlító — több SK webáruház legjobb ára",
    "warranty": "SK / EU gyári garancia (24 hó)",
    "homeUrl": "https://www.pricemania.sk/", "searchUrl": "https://www.pricemania.sk/vyhladavanie/?q=",
    "isAggregator": True
}

OLCSOBBAT_AGG = {
    "id": "olcsobbat_hu", "name": "Olcsóbbat.hu (HU piac min.)", "country": "HU", "currency": "HUF",
    "vat": 27, "trust": 96, "reviews": 95000, "badge": "HU árösszehasonlító (több magyar bolt)",
    "defaultShipping": 5990, "smallShipping": 1990, "pickupFree": False,
    "pickupNote": "Magyar árösszehasonlító — több magyar webáruház legjobb ára",
    "warranty": "Magyar sávos kötelező jótállás (2–3 év)",
    "homeUrl": "https://www.olcsobbat.hu/", "searchUrl": "https://www.olcsobbat.hu/kereses/?q=",
    "isAggregator": True
}


def collect_preciz():
    """Preciz.hu — .product_box with /pn2/ pagination."""
    s = ca.make_session()
    cats = [
        ("mosogep", "https://www.preciz.hu/szabadonallo-termekek/mosogep/", 4),
        ("szaritogep", "https://www.preciz.hu/szabadonallo-termekek/szaritogep/", 3),
        ("huto", "https://www.preciz.hu/szabadonallo-termekek/hutoszekreny/", 5),
        ("huto", "https://www.preciz.hu/beepitheto-termekek/beepitheto-hutoszekreny/", 3),
        ("fagyaszto", "https://www.preciz.hu/szabadonallo-termekek/fagyaszto/", 3),
        ("mosogatogep", "https://www.preciz.hu/szabadonallo-termekek/mosogatogep/", 3),
        ("mosogatogep", "https://www.preciz.hu/beepitheto-termekek/beepitheto-mosogatogep/", 4),
        ("suto", "https://www.preciz.hu/beepitheto-termekek/beepitheto-suto/", 4),
        ("fozolap", "https://www.preciz.hu/beepitheto-termekek/beepitheto-fozolap/", 5),
        ("tuzhely", "https://www.preciz.hu/szabadonallo-termekek/tuzhely/", 3),
        ("paraelszivo", "https://www.preciz.hu/beepitheto-termekek/beepitheto-paraelszivo/", 5),
        ("mikro", "https://www.preciz.hu/beepitheto-termekek/beepitheto-mikrohullamu-suto/", 2),
        ("porszivo", "https://www.preciz.hu/kisgepek/porszivo/", 3),
    ]
    items = []
    seen = set()
    for cat, base, max_p in cats:
        for page in range(1, max_p + 1):
            url = base if page == 1 else f"{base}pn{page}/"
            html = ca.safe_get(s, url)
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select(".product_box")
            if not cards:
                break
            added = 0
            for c in cards:
                a = c.select_one('a[href$=".html"]')
                if not a:
                    continue
                purl = urllib.parse.urljoin("https://www.preciz.hu/", a["href"])
                if purl in seen:
                    continue
                seen.add(purl)
                links = [x.get_text(" ", strip=True) for x in c.select("a") if len(x.get_text(strip=True)) > 8]
                name = ca.clean_text(links[0]) if links else ""
                if not name:
                    continue
                txt = c.get_text(" ", strip=True)
                prices = [ca.parse_price(x, "HUF") for x in re.findall(r"\d[\d\s\xa0]*Ft", txt)]
                prices = [x for x in prices if x and x >= 10000]
                if not prices:
                    continue
                price = min(prices)
                old_price = max(prices) if len(prices) > 1 and max(prices) > price else None
                actual_cat = "robotporszivo" if (cat == "porszivo" and "robot" in name.lower()) else cat
                items.append({
                    "storeId": "preciz_hu", "category": actual_cat, "name": name,
                    "brand": ca.detect_brand(name), "price": price, "oldPrice": old_price,
                    "currency": "HUF", "url": purl,
                    "shipping": PRECIZ_STORE["smallShipping"] if actual_cat in ca.SMALL_CATS else PRECIZ_STORE["defaultShipping"],
                    "energy": ca.extract_energy(txt),
                    "specsText": name,
                    "inStock": "raktár" in txt.lower() or True
                })
                added += 1
            if added == 0 or f"pn{page + 1}/" not in html:
                break
            time.sleep(0.12)
    return items


def collect_pricemania():
    """Pricemania.sk — real Slovak price aggregator across 14 appliance categories."""
    s = ca.make_session()
    cats = [
        ("mosogep", "https://www.pricemania.sk/pracky/", 6),
        ("szaritogep", "https://www.pricemania.sk/susicky-bielizne/", 4),
        ("huto", "https://www.pricemania.sk/chladnicky/", 6),
        ("fagyaszto", "https://www.pricemania.sk/mraznicky/", 3),
        ("mosogatogep", "https://www.pricemania.sk/umyvacky-riadu/", 5),
        ("suto", "https://www.pricemania.sk/rury-na-pecenie/", 5),
        ("fozolap", "https://www.pricemania.sk/varne-dosky/", 5),
        ("tuzhely", "https://www.pricemania.sk/sporaky/", 3),
        ("mikro", "https://www.pricemania.sk/mikrovlnne-rury/", 4),
        ("robotporszivo", "https://www.pricemania.sk/roboticke-vysavace/", 4),
        ("porszivo", "https://www.pricemania.sk/tycove-vysavace/", 4),
        ("porszivo", "https://www.pricemania.sk/vysavace/", 4),
        ("kavefozo", "https://www.pricemania.sk/kavovary/", 5),
        ("airfryer", "https://www.pricemania.sk/fritezy/", 4),
        ("lezernyomtato", "https://www.pricemania.sk/laserove-tlaciarne/", 8),
        ("lezernyomtato", "https://www.pricemania.sk/multifunkcne-zariadenia/?p=v-1746-9276", 8),
    ]
    items = []
    seen = set()
    for cat, base, max_p in cats:
        is_mixed_mfp = "multifunkcne-zariadenia" in base
        for page in range(max_p):
            sep = "&" if "?" in base else "?"
            url = base if page == 0 else f"{base}{sep}start={page * 20}"
            html = ca.safe_get(s, url)
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            rows = soup.select(".product-row")
            if not rows:
                break
            added = 0
            for r in rows:
                div = r.select_one("[data-href]") or r.select_one("a[href]")
                if not div:
                    continue
                href = div.get("data-href") or div.get("href") or ""
                if not href or href in seen:
                    continue
                seen.add(href)
                purl = urllib.parse.urljoin("https://www.pricemania.sk/", href)
                # Product name
                h_el = r.select_one("h2, h3, .product-row__title, a[title]")
                name = ca.clean_text((h_el.get_text(" ", strip=True) if h_el else "") or (div.get("title") or ""))
                if not name:
                    img = r.select_one("img[alt]")
                    name = ca.clean_text((img.get("alt", "").split(" - cena")[0]) if img else "")
                if not name:
                    continue
                txt = r.get_text(" ", strip=True)
                m_p = re.search(r"od\s*(\d[\d\s\xa0]*[,.]\d{2})\s*€", txt, re.I)
                price = ca.parse_price(m_p.group(1), "EUR") if m_p else None
                if not price:
                    continue
                if cat == "lezernyomtato" and not ca.is_valid_laser_printer(name, price * ca.FX_EUR_HUF, from_mixed_cat=is_mixed_mfp):
                    continue
                m_sc = re.search(r"v\s*(\d+)\s*obchod", txt, re.I)
                shop_cnt = int(m_sc.group(1)) if m_sc else 1
                items.append({
                    "storeId": "pricemania_sk", "category": cat, "name": name,
                    "brand": ca.detect_brand(name), "price": price, "oldPrice": None,
                    "currency": "EUR", "url": purl,
                    "shipping": PRICEMANIA_AGG["smallShipping"] if cat in ca.SMALL_CATS else PRICEMANIA_AGG["defaultShipping"],
                    "energy": ca.extract_energy(txt),
                    "specsText": name,
                    "storePromo": f"Pricemania.sk · {shop_cnt} SK bolt összehasonlítva",
                    "shopCount": shop_cnt,
                    "inStock": True
                })
                added += 1
            if added == 0:
                break
            time.sleep(0.12)
    return items


def collect_olcsobbat():
    """Olcsóbbat.hu — real Hungarian multi-shop aggregator across appliance + laser printer categories."""
    s = ca.make_session()
    cats = [
        ("mosogep", "https://www.olcsobbat.hu/mosogep-szaritogep/termek_tipusa_26--mosogep/", 6),
        ("szaritogep", "https://www.olcsobbat.hu/mosogep-szaritogep/termek_tipusa_26--szaritogep/", 4),
        ("huto", "https://www.olcsobbat.hu/hutogep/", 6),
        ("fagyaszto", "https://www.olcsobbat.hu/fagyasztoszekreny/", 3),
        ("mosogatogep", "https://www.olcsobbat.hu/mosogatogep/", 5),
        ("suto", "https://www.olcsobbat.hu/suto/", 5),
        ("fozolap", "https://www.olcsobbat.hu/fozolap/", 5),
        ("tuzhely", "https://www.olcsobbat.hu/tuzhely/", 3),
        ("paraelszivo", "https://www.olcsobbat.hu/paraelszivo/", 4),
        ("mikro", "https://www.olcsobbat.hu/mikrohullamu-suto/", 4),
        ("porszivo", "https://www.olcsobbat.hu/porszivo/", 6),
        ("kavefozo", "https://www.olcsobbat.hu/kavefozo/", 5),
        ("lezernyomtato", "https://www.olcsobbat.hu/nyomtato/nyomtato_technologia--lezer/", 11),
    ]
    items = []
    seen = set()
    for cat, base, max_p in cats:
        for page in range(1, max_p + 1):
            url = base if page == 1 else f"{base}?pagenum={page}"
            html = ca.safe_get(s, url)
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            added = 0
            for a in soup.select('a[href*="/termek/"]'):
                href = a["href"]
                purl = urllib.parse.urljoin("https://www.olcsobbat.hu/", href)
                if purl in seen:
                    continue
                row = a.find_parent(class_="row") or a.find_parent("li")
                if not row:
                    continue
                txt = row.get_text(" ", strip=True)
                if "Ft" not in txt or len(txt) > 900:
                    continue
                name = ca.clean_text(a.get_text(" ", strip=True))
                if not name or len(name) < 6 or "további ajánlat" in name.lower():
                    continue
                if re.match(r"^(?:legnépszerűbb|legolcsóbb|legújabb|legjobbra értékelt)\b", name, re.I):
                    continue
                prices = [ca.parse_price(x, "HUF") for x in re.findall(r"\d[\d\s\xa0]+Ft", txt)]
                prices = [x for x in prices if x and x >= 10000]
                if not prices:
                    continue
                price = min(prices)
                if cat == "lezernyomtato" and not ca.is_valid_laser_printer(name, price, from_mixed_cat=False):
                    continue
                seen.add(purl)
                actual_cat = "robotporszivo" if (cat == "porszivo" and "robot" in name.lower()) else cat
                m_sc = re.search(r"(\d+)\s*(?:bolt|webshop|ajánlat)", txt, re.I)
                sc = int(m_sc.group(1)) if m_sc else 0
                items.append({
                    "storeId": "olcsobbat_hu", "category": actual_cat, "name": name,
                    "brand": ca.detect_brand(name), "price": price, "oldPrice": None,
                    "currency": "HUF", "url": purl,
                    "shipping": OLCSOBBAT_AGG["smallShipping"] if actual_cat in ca.SMALL_CATS else OLCSOBBAT_AGG["defaultShipping"],
                    "energy": ca.extract_energy(txt),
                    "specsText": name,
                    "storePromo": f"Olcsóbbat.hu · {sc} magyar bolt összehasonlítva" if sc else "Olcsóbbat.hu HU árösszehasonlító",
                    "shopCount": sc,
                    "inStock": True
                })
                added += 1
            if added == 0 or f"pagenum={page + 1}" not in html:
                break
            time.sleep(0.12)
    return items


def run():
    t0 = time.time()
    jobs = {
        "preciz_hu": collect_preciz,
        "pricemania_sk": collect_pricemania,
        "olcsobbat_hu": collect_olcsobbat,
    }
    extra_offers = []
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(fn): sid for sid, fn in jobs.items()}
        for f in as_completed(futs):
            sid = futs[f]
            try:
                res = f.result()
                extra_offers.extend(res)
                print(f"[OK] {sid:16s}: {len(res):5d} offers", flush=True)
            except Exception as e:
                print(f"[ERR] {sid:16s}: {e}", flush=True)

    print(f"Extra collected in {time.time() - t0:.1f}s: {len(extra_offers)}")

    # Merge cleanly with previously collected 10-store raw_offers.json
    raw_path = os.path.join(DATA_DIR, "raw_offers.json")
    existing = json.load(open(raw_path, "r", encoding="utf-8"))
    # Remove any previous runs of these 3 IDs so script is idempotent
    base_offers = [o for o in existing if o["storeId"] not in {"preciz_hu", "pricemania_sk", "olcsobbat_hu"}]
    all_raw = base_offers + extra_offers
    with open(raw_path, "w", encoding="utf-8") as f:
        json.dump(all_raw, f, ensure_ascii=False)
    print(f"Total merged raw offers: {len(all_raw)}")

    # Extend STORES & STORE_BY_ID in collect_all module
    all_stores = list(ca.STORES) + [PRECIZ_STORE, OLCSOBBAT_AGG, PRICEMANIA_AGG]
    ca.STORES = all_stores
    ca.STORE_BY_ID = {s["id"]: s for s in all_stores}

    # Re-run exact matcher on all 13 sources (11 direct stores + 2 marketwide aggregators!)
    sys.argv = ["collect_all.py", "--from-raw"]
    ca.run_all()

    # Build/append real daily price-history snapshot (data/price_history.json)
    cat = json.load(open(os.path.join(DATA_DIR, "catalog.json"), "r", encoding="utf-8"))
    smap = {s["id"]: s for s in cat["stores"]}
    hist_path = os.path.join(DATA_DIR, "price_history.json")
    hist = json.load(open(hist_path, "r", encoding="utf-8")) if os.path.exists(hist_path) else {}
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    for p in cat["products"]:
        hu_prices = [o["p"] for o in p["o"] if smap[o["s"]]["country"] == "HU"]
        sk_prices = [round(o["p"] * ca.FX_EUR_HUF) for o in p["o"] if smap[o["s"]]["country"] == "SK"]
        old_prices = [
            round(o["op"] * ca.FX_EUR_HUF) if smap[o["s"]]["currency"] == "EUR" else o["op"]
            for o in p["o"] if o.get("op")
        ]
        snap = {
            "d": today,
            "hu": min(hu_prices) if hu_prices else None,
            "sk": min(sk_prices) if sk_prices else None,
            "rrp": max(old_prices) if old_prices else None,
        }
        arr = hist.setdefault(p["id"], [])
        if arr and arr[-1]["d"] == today:
            arr[-1] = snap
        else:
            arr.append(snap)
            if len(arr) > 90:
                del arr[:-90]

    with open(hist_path, "w", encoding="utf-8") as f:
        json.dump(hist, f, ensure_ascii=False)
    print(f"Updated daily price history snapshot for {len(hist)} products -> {hist_path}")


if __name__ == "__main__":
    run()
