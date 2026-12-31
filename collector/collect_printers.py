#!/usr/bin/env python3
"""
GépRadar HU·SK — Dedicated HU & SK Laser Printer Collector & Incremental Catalog Merger.

Collects live laser printer & laser multifunction (MFP) offers + thumbnails from
7 verified HU & SK stores already integrated into GépRadar:
  HU: Euronics.hu, Digitalko.hu, Olcsóbbat.hu (HU marketwide min.)
  SK: Datacomp.sk, Tekra.sk, AndreaShop.sk, Pricemania.sk (SK marketwide min.)

Strictly filters out inkjets, photo/3D/label/thermal printers, toners, drums,
papers, and service packs; runs EAN + brand-normalized printer MPN matching via
collector/product_matcher.py; merges idempotently into data/catalog.json while
preserving all existing home appliances untouched; and updates data/price_history.json.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from bs4 import BeautifulSoup

_BASE = Path(__file__).resolve().parent
ROOT = _BASE.parent
DATA_DIR = ROOT / "data"
CATALOG_PATH = DATA_DIR / "catalog.json"
HIST_PATH = DATA_DIR / "price_history.json"

sys.path.insert(0, str(_BASE))
import collect_all as ca  # noqa: E402
import collect_images as ci  # noqa: E402
import product_matcher as pm  # noqa: E402


def _extract_ean_from_card(card) -> str:
    """Try to pull a valid EAN/GTIN from schema.org microdata or data attributes if present."""
    for sel in (
        'meta[itemprop="gtin13"]',
        'meta[itemprop="gtin14"]',
        'meta[itemprop="gtin"]',
        'meta[itemprop="ean"]',
        '[data-ean]',
        '[data-gtin]',
    ):
        el = card.select_one(sel)
        if el:
            val = el.get("content") or el.get("data-ean") or el.get("data-gtin") or el.get_text(strip=True)
            ean = pm.normalize_ean(val)
            if ean:
                return ean
    return ""


def collect_euronics_printers() -> List[Dict[str, Any]]:
    s = ca.make_session()
    cats = [
        ("https://euronics.hu/szamitastechnika-gamer/nyomtato-szkenner/lezernyomtato-c1594473", 4, False),
        ("https://euronics.hu/szamitastechnika-gamer/nyomtato-szkenner/multifunkcios-nyomtato-c1594468", 5, True),
    ]
    items: List[Dict[str, Any]] = []
    seen = set()
    for base_url, max_pages, is_mixed in cats:
        for page in range(1, max_pages + 1):
            url = base_url if page == 1 else f"{base_url}?page={page}"
            html = ca.safe_get(s, url)
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select('[itemtype*="Product"]')
            if not cards:
                break
            added = 0
            for c in cards:
                u_el = c.select_one('meta[itemprop="url"]')
                a_el = c.select_one("a[href]")
                purl = (u_el.get("content") if u_el else None) or (a_el["href"] if a_el else "")
                if not purl:
                    continue
                if purl.startswith("/"):
                    purl = "https://euronics.hu" + purl
                if purl in seen:
                    continue
                seen.add(purl)

                nm_el = c.select_one('span[itemprop="name"]')
                name = ca.clean_text(nm_el.get_text(" ", strip=True) if nm_el else "")
                pr_el = c.select_one('[itemprop="price"]')
                price = ca.parse_price(
                    (pr_el.get("content") if pr_el else "") or (pr_el.get_text(" ", strip=True) if pr_el else ""),
                    "HUF",
                )
                if not name or not price:
                    continue
                if not ca.is_valid_laser_printer(name, price, from_mixed_cat=is_mixed):
                    continue

                br_el = c.select_one('[itemprop="brand"] meta[itemprop="name"]')
                brand = pm.detect_brand(name, br_el.get("content", "") if br_el else "")
                desc_el = c.select_one('meta[itemprop="description"]')
                desc = ca.clean_text(desc_el.get("content", "") if desc_el else "")
                rat_el = c.select_one('meta[itemprop="ratingValue"]')
                rev_el = c.select_one('meta[itemprop="reviewCount"]')

                off_el = c.select_one('[itemprop="offers"]')
                old_price = None
                if off_el:
                    p_matches = [ca.parse_price(x, "HUF") for x in re.findall(r"\d[\d\s\xa0]*Ft", off_el.get_text(" ", strip=True))]
                    p_matches = [x for x in p_matches if x and x > price]
                    if p_matches:
                        old_price = max(p_matches)

                img = ci.pick_card_img(c, "https://euronics.hu/", "euronics_hu")
                items.append({
                    "storeId": "euronics_hu",
                    "name": name,
                    "brand": brand,
                    "ean": _extract_ean_from_card(c),
                    "price": price,
                    "oldPrice": old_price,
                    "currency": "HUF",
                    "url": purl,
                    "shipping": 1990,
                    "specsText": f"{name} {desc}",
                    "rating": float(rat_el["content"]) if rat_el and rat_el.get("content") else None,
                    "reviews": int(rev_el["content"]) if rev_el and rev_el.get("content") and rev_el["content"].isdigit() else 0,
                    "inStock": True,
                    "image": img,
                })
                added += 1
            if added == 0 or f"?page={page + 1}" not in html:
                break
            time.sleep(0.12)
    return items


def collect_digitalko_printers() -> List[Dict[str, Any]]:
    s = ca.make_session()
    cats = [
        ("https://www.digitalko.hu/iroda-es-szamitastechnika-nyomtato-osszes/lezer-nyomtato/?nr=1", 6),
        ("https://www.digitalko.hu/iroda-es-szamitastechnika-nyomtato-osszes/multifunkcios-lezer-nyomtato/?nr=1", 6),
    ]
    items: List[Dict[str, Any]] = []
    seen = set()
    for first_url, max_pages in cats:
        is_mfp_cat = "multifunkcios" in first_url
        next_url = first_url
        kat_id = None
        for page in range(1, max_pages + 1):
            html = ca.safe_get(s, next_url)
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            if page == 1:
                m_kat = re.search(r"index\.php\?kat=(\d+)", html)
                if m_kat:
                    kat_id = m_kat.group(1)
            cards = soup.select(".tf_thumb")
            if not cards:
                break
            added = 0
            for c in cards:
                h3 = c.select_one("h3")
                name = ca.clean_text(h3.get_text(" ", strip=True)) if h3 else ""
                a = c.select_one('a[href^="/"]')
                if not name or not a:
                    continue
                purl = "https://www.digitalko.hu" + a["href"]
                if purl in seen:
                    continue
                seen.add(purl)

                tfj = c.select_one(".tfj")
                price_txt = tfj.get_text(" ", strip=True) if tfj else c.get_text(" ", strip=True)
                all_ft = [ca.parse_price(x, "HUF") for x in re.findall(r"\d[\d\s.]+\s*Ft", price_txt)]
                all_ft = [x for x in all_ft if x and x >= 5000]
                if not all_ft:
                    continue
                price = min(all_ft)
                old_price = max(all_ft) if len(all_ft) > 1 and max(all_ft) > price else None
                if not ca.is_valid_laser_printer(name, price, from_mixed_cat=False):
                    continue

                rak_el = c.select_one(".raktaron")
                rak_txt = rak_el.get_text(" ", strip=True) if rak_el else ""
                m_ship = re.search(r"Szállítási díj:\s*([\d.\s]+)\s*Ft", rak_txt, re.I)
                ship = ca.parse_price(m_ship.group(1), "HUF") if m_ship else 1990
                img = ci.pick_card_img(c, "https://www.digitalko.hu/", "digitalko_hu")
                extra_spec = " multifunkciós" if is_mfp_cat else ""

                items.append({
                    "storeId": "digitalko_hu",
                    "name": name,
                    "brand": pm.detect_brand(name),
                    "ean": _extract_ean_from_card(c),
                    "price": price,
                    "oldPrice": old_price,
                    "currency": "HUF",
                    "url": purl,
                    "shipping": ship if ship is not None else 1990,
                    "specsText": name + extra_spec,
                    "inStock": "raktáron" in rak_txt.lower(),
                    "image": img,
                })
                added += 1
            if added == 0 or not kat_id or f"oldal={page + 1}" not in html:
                break
            next_url = f"https://www.digitalko.hu/index.php?kat={kat_id}&nr=1&ossz_alkat=&order=nepszeru&irany=asc&limit=25&oldal={page + 1}&epo=25"
            time.sleep(0.12)
    return items


def collect_olcsobbat_printers() -> List[Dict[str, Any]]:
    s = ca.make_session()
    base = "https://www.olcsobbat.hu/nyomtato/nyomtato_technologia--lezer/"
    items: List[Dict[str, Any]] = []
    seen = set()
    for page in range(1, 12):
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
            if "Ft" not in txt or len(txt) > 950:
                continue
            name = ca.clean_text(a.get_text(" ", strip=True))
            if not name or len(name) < 6 or "további ajánlat" in name.lower() or re.match(r"^\d+\s*ajánlat", name, re.I):
                continue
            if re.match(r"^(?:legnépszerűbb|legolcsóbb|legújabb|legjobbra értékelt)\b", name, re.I):
                continue
            prices = [ca.parse_price(x, "HUF") for x in re.findall(r"\d[\d\s\xa0]+Ft", txt)]
            prices = [x for x in prices if x and x >= 10000]
            if not prices:
                continue
            price = min(prices)
            # Require strict laser check (Olcsóbbat occasionally has miscategorized items)
            if not ca.is_valid_laser_printer(name, price, from_mixed_cat=False):
                continue
            seen.add(purl)
            m_sc = re.search(r"(\d+)\s*(?:bolt|webshop|ajánlat)", txt, re.I)
            sc = int(m_sc.group(1)) if m_sc else 0
            # Grab thumbnail from row if present
            img_el = row.select_one("img[data-src], img[src]")
            img = ci.clean_img_url((img_el.get("data-src") or img_el.get("src")) if img_el else "", "https://www.olcsobbat.hu/")
            items.append({
                "storeId": "olcsobbat_hu",
                "name": name,
                "brand": pm.detect_brand(name),
                "ean": "",
                "price": price,
                "oldPrice": None,
                "currency": "HUF",
                "url": purl,
                "shipping": 1990,
                "specsText": name,
                "storePromo": f"Olcsóbbat.hu · {sc} magyar bolt összehasonlítva" if sc else "Olcsóbbat.hu HU árösszehasonlító",
                "inStock": True,
                "image": img,
            })
            added += 1
        if added == 0 or f"pagenum={page + 1}" not in html:
            break
        time.sleep(0.12)
    return items


def collect_datacomp_printers() -> List[Dict[str, Any]]:
    s = ca.make_session()
    cats = [
        ("https://www.datacomp.sk/tlaciarne-a-tonery-laserove-tlaciarne-ciernobiele_c326.html", 6, "mono"),
        ("https://www.datacomp.sk/tlaciarne-a-tonery-laserove-tlaciarne-farebne_c327.html", 5, "color"),
        ("https://www.datacomp.sk/tlaciarne-a-tonery-multifunkcne-tlaciarne-laserove-multifunkcne_c325.html", 6, "mfp"),
    ]
    items: List[Dict[str, Any]] = []
    seen = set()
    for base_url, max_pages, hint in cats:
        for page in range(1, max_pages + 1):
            url = base_url if page == 1 else f"{base_url}?page={page}"
            html = ca.safe_get(s, url, force_utf8=True)
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select(".prodbox")
            if not cards:
                break
            added = 0
            for c in cards:
                a = c.select_one("a.stiplname") or c.select_one(".prodname a[href]")
                if not a:
                    continue
                purl = urllib.parse.urljoin("https://www.datacomp.sk/", a["href"])
                if purl in seen:
                    continue
                seen.add(purl)
                name = ca.clean_text(a.get_text(" ", strip=True))
                txt = c.get_text(" ", strip=True)
                prices = [ca.parse_price(x, "EUR") for x in re.findall(r"\d[\d\s\xa0]*,\d{2}\s*€", txt)]
                prices = [x for x in prices if x]
                if not name or not prices:
                    continue
                price = min(prices)
                if not ca.is_valid_laser_printer(name, price * ca.FX_EUR_HUF, from_mixed_cat=False):
                    continue
                img = ci.pick_card_img(c, "https://www.datacomp.sk/", "datacomp_sk")
                extra = " színes" if hint == "color" else (" multifunkciós" if hint == "mfp" else "")
                items.append({
                    "storeId": "datacomp_sk",
                    "name": name,
                    "brand": pm.detect_brand(name),
                    "ean": _extract_ean_from_card(c),
                    "price": price,
                    "oldPrice": None,
                    "currency": "EUR",
                    "url": purl,
                    "shipping": 5,
                    "specsText": name + extra,
                    "inStock": "skladom" in txt.lower(),
                    "image": img,
                })
                added += 1
            if added == 0 or f"?page={page + 1}" not in html:
                break
            time.sleep(0.12)
    return items


def collect_tekra_printers() -> List[Dict[str, Any]]:
    s = ca.make_session()
    cats = [
        ("https://www.tekra.sk/laserove-tlaciarne/", 6, "mono"),
        ("https://www.tekra.sk/farebne-laserove-tlaciarne/", 5, "color"),
        ("https://www.tekra.sk/laserove-multifunkcie/", 6, "mfp"),
        ("https://www.tekra.sk/farebne-laserove-multifunkcie/", 5, "color_mfp"),
    ]
    items: List[Dict[str, Any]] = []
    seen = set()
    for base_url, max_pages, hint in cats:
        for page in range(1, max_pages + 1):
            url = base_url if page == 1 else f"{base_url}strana-{page}/"
            html = ca.safe_get(s, url)
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select('[data-micro="product"]')
            if not cards:
                break
            added = 0
            for c in cards:
                a = c.select_one("a.name, a[href]")
                if not a:
                    continue
                purl = urllib.parse.urljoin("https://www.tekra.sk/", a["href"])
                if purl in seen:
                    continue
                seen.add(purl)
                nm_el = c.select_one('[data-micro="name"], .name')
                name = ca.clean_text(nm_el.get_text(" ", strip=True)) if nm_el else ""
                pr_el = c.select_one('[data-micro="price"], .price-final')
                price = ca.parse_price(
                    (pr_el.get("content") if pr_el else "") or (pr_el.get_text(" ", strip=True) if pr_el else ""),
                    "EUR",
                )
                if not name or not price:
                    continue
                if not ca.is_valid_laser_printer(name, price * ca.FX_EUR_HUF, from_mixed_cat=False):
                    continue
                old_el = c.select_one(".price-standard")
                old_price = ca.parse_price(old_el.get_text(" ", strip=True) if old_el else "", "EUR")
                if old_price and old_price <= price:
                    old_price = None
                txt = c.get_text(" ", strip=True)
                img = ci.pick_card_img(c, "https://www.tekra.sk/", "tekra_sk")
                extra = ""
                if "color" in hint:
                    extra += " színes"
                if "mfp" in hint:
                    extra += " multifunkciós"
                items.append({
                    "storeId": "tekra_sk",
                    "name": name,
                    "brand": pm.detect_brand(name),
                    "ean": _extract_ean_from_card(c),
                    "price": price,
                    "oldPrice": old_price,
                    "currency": "EUR",
                    "url": purl,
                    "shipping": 5,
                    "specsText": name + extra,
                    "inStock": "skladom" in txt.lower(),
                    "image": img,
                })
                added += 1
            if added == 0 or f"strana-{page + 1}/" not in html:
                break
            time.sleep(0.12)
    return items


def collect_andreashop_printers() -> List[Dict[str, Any]]:
    s = ca.make_session()
    cats = [
        ("https://www.andreashop.sk/laserove-ciernobiele-tlaciarne-c19265", 4, "mono"),
        ("https://www.andreashop.sk/laserove-farebne-tlaciarne-c19264", 4, "color"),
    ]
    items: List[Dict[str, Any]] = []
    seen = set()
    for base_url, max_pages, hint in cats:
        for page in range(1, max_pages + 1):
            url = base_url if page == 1 else f"{base_url}?page={page}"
            html = ca.safe_get(s, url)
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select(".products__item")
            if not cards:
                break
            added = 0
            for c in cards:
                a = c.select_one("a.products__name")
                if not a:
                    continue
                purl = a["href"]
                if purl.startswith("/"):
                    purl = "https://www.andreashop.sk" + purl
                if purl in seen:
                    continue
                seen.add(purl)
                raw_name = ca.clean_text(a.get("title") or a.get_text(" ", strip=True))
                has_coupon_tag = "kupón" in raw_name.lower() or "kupon" in raw_name.lower()
                name = ca.strip_promo_noise(raw_name)
                if not name:
                    continue
                pr_el = c.select_one(".products__price--actual, .products__price__value")
                price = ca.parse_price(pr_el.get_text(" ", strip=True) if pr_el else "", "EUR")
                if not price:
                    continue
                if not ca.is_valid_laser_printer(name, price * ca.FX_EUR_HUF, from_mixed_cat=False):
                    continue
                old_el = c.select_one(".products__price--old, .products__price--before, del")
                old_price = ca.parse_price(old_el.get_text(" ", strip=True) if old_el else "", "EUR")
                if old_price and old_price <= price:
                    old_price = None
                desc_el = c.select_one(".products__desc")
                desc = ca.clean_text(desc_el.get_text(" ", strip=True)) if desc_el else ""
                avail_el = c.select_one(".products__availability__title")
                in_stock = bool(avail_el and ("in_stock" in (avail_el.get("class") or []) or "skladom" in avail_el.get_text().lower()))
                img = ci.pick_card_img(c, "https://www.andreashop.sk/", "andreashop_sk")
                extra = " színes" if hint == "color" else ""
                items.append({
                    "storeId": "andreashop_sk",
                    "name": name,
                    "brand": pm.detect_brand(name),
                    "ean": _extract_ean_from_card(c),
                    "price": price,
                    "oldPrice": old_price,
                    "currency": "EUR",
                    "url": purl,
                    "shipping": 5,
                    "specsText": f"{raw_name} {desc}{extra}",
                    "storePromo": "+ kupóny na ďalší nákup" if has_coupon_tag else "",
                    "inStock": in_stock,
                    "image": img,
                })
                added += 1
            if added == 0 or f"?page={page + 1}" not in html:
                break
            time.sleep(0.12)
    return items


def collect_pricemania_printers() -> List[Dict[str, Any]]:
    s = ca.make_session()
    cats = [
        ("https://www.pricemania.sk/laserove-tlaciarne/", 10, False, ""),
        ("https://www.pricemania.sk/multifunkcne-zariadenia/?p=v-1746-9276", 10, True, " multifunkciós"),
    ]
    items: List[Dict[str, Any]] = []
    seen = set()
    for base, max_p, is_mixed, extra in cats:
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
                h_el = r.select_one("h2, h3, .product-row__title, a[title]")
                name = ca.clean_text((h_el.get_text(" ", strip=True) if h_el else "") or (div.get("title") or ""))
                if not name:
                    img_alt = r.select_one("img[alt]")
                    name = ca.clean_text((img_alt.get("alt", "").split(" - cena")[0]) if img_alt else "")
                if not name:
                    continue
                txt = r.get_text(" ", strip=True)
                m_p = re.search(r"od\s*(\d[\d\s\xa0]*[,.]\d{2})\s*€", txt, re.I)
                price = ca.parse_price(m_p.group(1), "EUR") if m_p else None
                if not price:
                    continue
                if not ca.is_valid_laser_printer(name, price * ca.FX_EUR_HUF, from_mixed_cat=is_mixed):
                    continue
                m_sc = re.search(r"v\s*(\d+)\s*obchod", txt, re.I)
                shop_cnt = int(m_sc.group(1)) if m_sc else 1
                img = ci.pick_card_img(r, "https://www.pricemania.sk/", "pricemania_sk")
                items.append({
                    "storeId": "pricemania_sk",
                    "name": name,
                    "brand": pm.detect_brand(name),
                    "ean": "",
                    "price": price,
                    "oldPrice": None,
                    "currency": "EUR",
                    "url": purl,
                    "shipping": 5,
                    "specsText": name + extra,
                    "storePromo": f"Pricemania.sk · {shop_cnt} SK bolt összehasonlítva",
                    "inStock": True,
                    "image": img,
                })
                added += 1
            if added == 0:
                break
            time.sleep(0.12)
    return items


def build_printer_products(raw_offers: List[Dict[str, Any]], fx_rate: float) -> List[Dict[str, Any]]:
    """Convert raw printer offers into GépRadar compact product stubs ready for pm.rematch_catalog()."""
    stubs: List[Dict[str, Any]] = []
    skipped_no_brand = 0
    skipped_no_model = 0

    for o in raw_offers:
        brand = o.get("brand") or pm.detect_brand(o["name"])
        if not brand:
            skipped_no_brand += 1
            continue
        model = pm.extract_model_code(o["name"], brand, o.get("skuHint", ""))
        norm_m = pm.normalize_model(model, brand)
        ean = pm.normalize_ean(o.get("ean", ""))
        if not ean and (not norm_m or len(norm_m) < 4):
            skipped_no_model += 1
            continue

        # Clean overly verbose Slovak spec-dump titles (e.g. Tekra "Kyocera ECOSYS PA5500x/ A4/ 55ppm/ ...")
        clean_name = o["name"]
        if len(clean_name) > 78 and ("," in clean_name or "/" in clean_name):
            head = re.split(r"\s*[/,]\s*", clean_name, maxsplit=1)[0].strip()
            if len(head) >= 10:
                clean_name = head
        if clean_name.isupper() and len(clean_name) > 10:
            clean_name = f"{brand} {model}"

        specs = ca.extract_specs_snippet(f"{o['name']} {o.get('specsText', '')}", "lezernyomtato")
        w_years, w_eu = pm.parse_warranty_years(o.get("warranty"), o.get("storePromo", ""))

        offer: Dict[str, Any] = {
            "s": o["storeId"],
            "p": o["price"],
            "op": o.get("oldPrice"),
            "sh": o.get("shipping", 0),
            "u": o["url"],
            "st": 1 if o.get("inStock") else 0,
            "pr": o.get("storePromo", ""),
        }
        if w_years:
            offer["w"] = w_years
        if w_eu:
            offer["wEu"] = True

        pid = re.sub(r"[^a-z0-9]+", "-", f"lezernyomtato-{brand.lower()}-{norm_m or ean}").strip("-")
        stub: Dict[str, Any] = {
            "id": pid,
            "b": brand,
            "m": model or norm_m.upper(),
            "nm": norm_m,
            "n": clean_name,
            "c": "lezernyomtato",
            "e": "",
            "sp": specs,
            "r": o.get("rating"),
            "rc": o.get("reviews", 0),
            "o": [offer],
        }
        if o.get("image"):
            stub["im"] = o["image"]
        if ean:
            stub["ean"] = ean
        stubs.append(stub)

    print(f"Prepared {len(stubs)} printer stubs (skipped_no_brand={skipped_no_brand}, skipped_no_model={skipped_no_model})", flush=True)
    return stubs


def run() -> None:
    t0 = time.time()
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    fx_rate = float(catalog.get("meta", {}).get("fxEurHuf") or ca.FX_EUR_HUF)
    ca.FX_EUR_HUF = fx_rate

    jobs = {
        "euronics_hu": collect_euronics_printers,
        "digitalko_hu": collect_digitalko_printers,
        "olcsobbat_hu": collect_olcsobbat_printers,
        "datacomp_sk": collect_datacomp_printers,
        "tekra_sk": collect_tekra_printers,
        "andreashop_sk": collect_andreashop_printers,
        "pricemania_sk": collect_pricemania_printers,
    }

    raw_offers: List[Dict[str, Any]] = []
    per_store: Dict[str, int] = {}
    with ThreadPoolExecutor(max_workers=7) as ex:
        futs = {ex.submit(fn): sid for sid, fn in jobs.items()}
        for f in as_completed(futs):
            sid = futs[f]
            try:
                res = f.result()
                per_store[sid] = len(res)
                raw_offers.extend(res)
                print(f"[PRINTER OK] {sid:15s}: {len(res):4d} raw offers", flush=True)
            except Exception as exc:
                per_store[sid] = 0
                print(f"[PRINTER ERR] {sid:15s}: {exc}", flush=True)

    print(f"Total raw laser printer offers: {len(raw_offers)} in {time.time() - t0:.1f}s", flush=True)
    printer_stubs = build_printer_products(raw_offers, fx_rate)

    # First match printers among themselves so we can audit & fetch missing thumbnails cleanly
    printer_catalog_in = {
        "meta": {"fxEurHuf": fx_rate},
        "stores": catalog["stores"],
        "products": printer_stubs,
    }
    matched_printers_cat, p_stats = pm.rematch_catalog(printer_catalog_in, fx_eur_huf=fx_rate)
    printers = matched_printers_cat["products"]

    # Normalize merged laser printer spec chips (no conflicting Mono+Színes or duplicate lap/perc)
    for p in printers:
        raw_sp = list(p.get("sp") or [])
        if "Színes" in raw_sp and "Mono" in raw_sp:
            raw_sp = [x for x in raw_sp if x != "Mono"]
        cleaned_sp: List[str] = []
        has_ppm = False
        for chip in raw_sp:
            if chip.endswith("lap/perc"):
                if has_ppm:
                    continue
                has_ppm = True
            if chip not in cleaned_sp:
                cleaned_sp.append(chip)
        # Ensure Mono/Színes stays first for clean visual scannability
        cleaned_sp.sort(key=lambda x: (0 if x in ("Színes", "Mono") else (1 if x == "Multifunkciós" else (2 if x == "Duplex" else (3 if x == "Wi-Fi" else (4 if x == "LAN" else 5))))))
        p["sp"] = cleaned_sp[:5]

    # Upgrade thumbnails by store priority + og:image fallback for any laser printer missing an image
    prio_rank = {sid: i for i, sid in enumerate(ci.STORE_PRIORITY)}
    missing_imgs = [p for p in printers if not p.get("im")]
    if missing_imgs:
        to_fetch = []
        for p in missing_imgs[:120]:
            offers_sorted = sorted(p["o"], key=lambda o: prio_rank.get(o["s"], 99))
            if offers_sorted:
                to_fetch.append((p, offers_sorted[0]["u"]))
        filled = 0
        with ThreadPoolExecutor(max_workers=8) as ex:
            futs = {ex.submit(ci.fetch_og_image, u): p for p, u in to_fetch}
            for f in as_completed(futs):
                p = futs[f]
                im = f.result()
                if im:
                    p["im"] = im
                    filled += 1
        print(f"Printer og:image fallback: +{filled}/{len(missing_imgs)} thumbnails", flush=True)

    # Merge idempotently into baseline catalog (preserve ALL existing non-printer appliances untouched!)
    non_printers = [p for p in catalog.get("products", []) if p.get("c") != "lezernyomtato"]
    combined = {
        "meta": dict(catalog.get("meta", {})),
        "stores": catalog["stores"],
        "products": non_printers + printers,
    }
    final_catalog, final_stats = pm.rematch_catalog(combined, fx_eur_huf=fx_rate)
    now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    final_catalog["meta"]["lastUpdated"] = now_iso
    final_catalog["lastUpdated"] = now_iso

    # Summarize laser printer stats specifically
    smap = {s["id"]: s for s in final_catalog["stores"]}
    final_printers = [p for p in final_catalog["products"] if p["c"] == "lezernyomtato"]
    p_multi = sum(1 for p in final_printers if len(p["o"]) >= 2)
    p_cross = sum(
        1
        for p in final_printers
        if {"HU", "SK"}.issubset({smap[o["s"]]["country"] for o in p["o"] if o["s"] in smap})
    )
    p_imgs = sum(1 for p in final_printers if p.get("im"))
    p_hu = sum(1 for p in final_printers if any(smap[o["s"]]["country"] == "HU" for o in p["o"] if o["s"] in smap))
    p_sk = sum(1 for p in final_printers if any(smap[o["s"]]["country"] == "SK" for o in p["o"] if o["s"] in smap))

    print("\n=== LASER PRINTER MERGE SUMMARY ===")
    print(f"  Raw offers per store:   {json.dumps(per_store, ensure_ascii=False)}")
    print(f"  Unique laser printers:  {len(final_printers)} (HU={p_hu}, SK={p_sk})")
    print(f"  Multi-store printers:   {p_multi}")
    print(f"  Cross-border HU+SK:     {p_cross}")
    print(f"  With thumbnails:        {p_imgs}/{len(final_printers)}")
    print(f"  Total catalog products: {len(final_catalog['products'])} (appliances={len(non_printers)} preserved)")

    CATALOG_PATH.write_text(
        json.dumps(final_catalog, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    print(f"Saved {CATALOG_PATH} ({CATALOG_PATH.stat().st_size / 1024:.1f} KB)")

    # Append price history snapshot for laser printers too
    hist = json.loads(HIST_PATH.read_text(encoding="utf-8")) if HIST_PATH.exists() else {}
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for p in final_printers:
        hu_prices = [o["p"] for o in p["o"] if smap.get(o["s"], {}).get("country") == "HU"]
        sk_prices = [round(o["p"] * fx_rate) for o in p["o"] if smap.get(o["s"], {}).get("country") == "SK"]
        old_prices = [
            round(o["op"] * fx_rate) if smap.get(o["s"], {}).get("currency") == "EUR" else o["op"]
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
    HIST_PATH.write_text(json.dumps(hist, ensure_ascii=False), encoding="utf-8")
    print(f"Updated {HIST_PATH} (total tracked products: {len(hist)}) in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    run()
