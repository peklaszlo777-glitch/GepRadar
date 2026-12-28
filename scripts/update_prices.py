#!/usr/bin/env python3
"""
GépRadar HU·SK — Server-side Automated Price & Feed Updater (GitHub Actions / CLI).

Zero external / paid dependencies (Python 3 standard library only).
Responsibilities:
1. Fetch daily ECB EUR/HUF mid-market reference FX rate (optional, graceful fallback).
2. Download configured XML (Heureka.sk <SHOPITEM>, Árukereső.hu <product>, Google/RSS <item>)
   and JSON feeds server-side without browser CORS limitations.
3. Run EAN/GTIN (primary) + brand-normalized MPN (secondary) matching via
   collector/product_matcher.py across existing catalog + incoming feed offers.
4. Save updated static JSON to data/catalog.json & docs/data/catalog.json with
   an ISO-8601 `lastUpdated` timestamp, and rebuild docs/index.html via build_bundle.py.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
CATALOG_PATH = DATA_DIR / "catalog.json"
FEEDS_CONFIG_PATH = DATA_DIR / "feeds.json"

sys.path.insert(0, str(ROOT / "collector"))
import product_matcher as pm  # noqa: E402

USER_AGENT = "GepRadar-PriceUpdater/2.0 (+https://github.com/peklaszlo777-glitch/GepRadar)"


def http_get_text(url_or_path: str, timeout: int = 30) -> str:
    """Read text from an HTTP(S) URL or local file path."""
    if re.match(r"^https?://", url_or_path, re.I):
        req = urllib.request.Request(
            url_or_path,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/xml, application/json, text/xml, */*;q=0.8",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            charset = resp.headers.get_content_charset() or "utf-8"
            try:
                return raw.decode(charset, errors="replace")
            except LookupError:
                return raw.decode("utf-8", errors="replace")
    return Path(url_or_path).read_text(encoding="utf-8")


def fetch_ecb_eur_huf(ecb_url: str, fallback: float) -> Tuple[float, bool]:
    """Fetch latest ECB daily EUR/HUF mid-market rate from free official XML."""
    if not ecb_url:
        return fallback, False
    try:
        xml_text = http_get_text(ecb_url, timeout=15)
        m = re.search(r"currency=['\"]HUF['\"]\s+rate=['\"]([0-9.]+)['\"]", xml_text)
        if m:
            rate = round(float(m.group(1)), 2)
            if 250.0 <= rate <= 550.0:
                return rate, True
    except Exception as exc:
        print(f"[WARN] ECB FX fetch skipped ({exc}); keeping {fallback}", flush=True)
    return fallback, False


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _xml_child_map(elem: ET.Element) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for child in elem:
        key = _strip_ns(child.tag).lower()
        txt = (child.text or "").strip()
        if txt and key not in out:
            out[key] = txt
        # Heureka nested <DELIVERY><DELIVERY_PRICE> support
        if key == "delivery":
            for sub in child:
                skey = _strip_ns(sub.tag).lower()
                stxt = (sub.text or "").strip()
                if stxt and skey not in out:
                    out[skey] = stxt
    return out


def _parse_float(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw) if raw >= 0 else None
    s = re.sub(r"[^\d.,]", "", str(raw).replace("\xa0", ""))
    if not s:
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def parse_xml_feed(xml_text: str, feed_cfg: Dict[str, Any], store_by_id: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Parse Heureka.sk (<SHOPITEM>), Árukereső.hu (<product>), or RSS/Google (<item>) XML feeds."""
    root = ET.fromstring(xml_text.lstrip("\ufeff").strip())
    items: List[Dict[str, Any]] = []
    default_store = feed_cfg.get("storeId") or ""

    for elem in root.iter():
        tag = _strip_ns(elem.tag).lower()
        if tag not in ("shopitem", "product", "item"):
            continue
        fields = _xml_child_map(elem)

        def pick(*names: str) -> str:
            for nm in names:
                v = fields.get(nm.lower(), "")
                if v:
                    return v
            return ""

        name = pick("productname", "product", "name", "title")
        price = _parse_float(pick("price_vat", "price", "sale_price"))
        if not name or not price or price <= 0:
            continue

        sid = pick("store_id") or default_store or ("andreashop_sk" if "price_vat" in fields else "euronics_hu")
        store = store_by_id.get(sid)
        if not store:
            continue

        brand = pm.detect_brand(name, pick("manufacturer", "brand"))
        cat = pm.detect_category(name, pick("category", "categorytext", "product_type"))
        ean = pm.normalize_ean(pick("ean", "gtin", "gtin13", "barcode"))
        sku = pick("productno", "mpn", "sku", "identifier", "item_id")
        model = pm.extract_model_code(name, brand, sku)
        if not ean and not model:
            continue

        ship = _parse_float(pick("delivery_price", "delivery_cost", "shipping"))
        if ship is None:
            ship = store.get("smallShipping", 0) if cat in pm.SMALL_CATS else store.get("defaultShipping", 0)

        old_price = _parse_float(pick("price_old", "old_price", "regular_price"))
        if old_price is not None and old_price <= price:
            old_price = None

        promo = pick("promo", "description")[:120]
        w_years, w_eu = pm.parse_warranty_years(pick("warranty", "warranty_years", "warranty_months"), promo)
        url = pick("url", "link") or store.get("homeUrl", "#")
        image = pick("imgurl", "image_url", "image", "image_link")
        energy = pick("energy", "energy_efficiency_class")

        offer: Dict[str, Any] = {
            "s": sid,
            "p": round(price, 2) if store.get("currency") == "EUR" else int(round(price)),
            "op": (round(old_price, 2) if store.get("currency") == "EUR" else int(round(old_price))) if old_price else None,
            "sh": round(ship, 2) if store.get("currency") == "EUR" else int(round(ship)),
            "u": url,
            "st": 1,
            "pr": promo,
        }
        if w_years:
            offer["w"] = w_years
        if w_eu:
            offer["wEu"] = True

        prod_stub: Dict[str, Any] = {
            "id": re.sub(r"[^a-z0-9]+", "-", f"{cat}-{(brand or 'item').lower()}-{(pm.normalize_model(model, brand) or ean).lower()}").strip("-"),
            "b": brand or name.split()[0],
            "m": model or ean,
            "n": name,
            "c": cat,
            "e": energy,
            "sp": [],
            "r": None,
            "rc": 0,
            "o": [offer],
        }
        if image:
            prod_stub["im"] = image
        if ean:
            prod_stub["ean"] = ean
        items.append(prod_stub)

    return items


def parse_json_feed(json_text: str, feed_cfg: Dict[str, Any], store_by_id: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Parse a JSON feed (list of offers/products or dict with products/items/offers array)."""
    parsed = json.loads(json_text)
    rows: List[Dict[str, Any]] = []
    if isinstance(parsed, list):
        rows = parsed
    elif isinstance(parsed, dict):
        for key in ("products", "items", "offers", "data"):
            if isinstance(parsed.get(key), list):
                rows = parsed[key]
                break

    items: List[Dict[str, Any]] = []
    default_store = feed_cfg.get("storeId") or ""

    for row in rows:
        if not isinstance(row, dict):
            continue
        # Already in GépRadar compact product schema?
        if "o" in row and isinstance(row["o"], list) and row.get("n"):
            items.append(row)
            continue

        name = str(row.get("name") or row.get("title") or row.get("productName") or "").strip()
        price = _parse_float(row.get("price") or row.get("price_vat") or row.get("priceVat"))
        if not name or not price or price <= 0:
            continue

        sid = str(row.get("storeId") or row.get("store_id") or default_store).strip()
        store = store_by_id.get(sid)
        if not store:
            continue

        brand = pm.detect_brand(name, str(row.get("brand") or row.get("manufacturer") or ""))
        cat = pm.detect_category(name, str(row.get("category") or ""))
        ean = pm.normalize_ean(row.get("ean") or row.get("gtin") or row.get("barcode") or "")
        sku = str(row.get("mpn") or row.get("model") or row.get("sku") or row.get("productNo") or "").strip()
        model = pm.extract_model_code(name, brand, sku)
        if not ean and not model:
            continue

        ship = _parse_float(row.get("shipping") or row.get("delivery_cost") or row.get("deliveryPrice"))
        if ship is None:
            ship = store.get("smallShipping", 0) if cat in pm.SMALL_CATS else store.get("defaultShipping", 0)

        old_price = _parse_float(row.get("oldPrice") or row.get("old_price"))
        if old_price is not None and old_price <= price:
            old_price = None

        promo = str(row.get("promo") or "")[:120]
        w_years, w_eu = pm.parse_warranty_years(row.get("warrantyYears") or row.get("warranty"), promo)
        if row.get("euWarranty") or row.get("wEu"):
            w_eu = True

        offer: Dict[str, Any] = {
            "s": sid,
            "p": round(price, 2) if store.get("currency") == "EUR" else int(round(price)),
            "op": (round(old_price, 2) if store.get("currency") == "EUR" else int(round(old_price))) if old_price else None,
            "sh": round(ship, 2) if store.get("currency") == "EUR" else int(round(ship)),
            "u": str(row.get("url") or store.get("homeUrl", "#")),
            "st": 1 if row.get("inStock", True) else 0,
            "pr": promo,
        }
        if w_years:
            offer["w"] = w_years
        if w_eu:
            offer["wEu"] = True

        prod_stub: Dict[str, Any] = {
            "id": re.sub(r"[^a-z0-9]+", "-", f"{cat}-{(brand or 'item').lower()}-{(pm.normalize_model(model, brand) or ean).lower()}").strip("-"),
            "b": brand or name.split()[0],
            "m": model or ean,
            "n": name,
            "c": cat,
            "e": str(row.get("energy") or ""),
            "sp": list(row.get("specs") or [])[:5],
            "r": row.get("rating"),
            "rc": int(row.get("reviews") or 0),
            "o": [offer],
        }
        if row.get("image") or row.get("im"):
            prod_stub["im"] = str(row.get("image") or row.get("im"))
        if ean:
            prod_stub["ean"] = ean
        items.append(prod_stub)

    return items


def load_feed_configs(extra_feeds: List[Tuple[str, str]]) -> Tuple[str, List[Dict[str, Any]]]:
    ecb_url = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
    feeds: List[Dict[str, Any]] = []

    if FEEDS_CONFIG_PATH.exists():
        cfg = json.loads(FEEDS_CONFIG_PATH.read_text(encoding="utf-8"))
        ecb_url = cfg.get("ecbFxUrl", ecb_url)
        feeds.extend(cfg.get("feeds", []))

    env_feeds = os.environ.get("GEPRADAR_FEEDS_JSON", "").strip()
    if env_feeds:
        try:
            parsed_env = json.loads(env_feeds)
            if isinstance(parsed_env, list):
                feeds.extend(parsed_env)
            elif isinstance(parsed_env, dict) and isinstance(parsed_env.get("feeds"), list):
                feeds.extend(parsed_env["feeds"])
        except json.JSONDecodeError as exc:
            print(f"[WARN] Invalid GEPRADAR_FEEDS_JSON ignored: {exc}", flush=True)

    for idx, (url_or_path, store_id) in enumerate(extra_feeds):
        fmt = "json" if url_or_path.lower().endswith(".json") else "xml"
        feeds.append({
            "id": f"cli_feed_{idx + 1}",
            "storeId": store_id,
            "format": fmt,
            "url": url_or_path,
            "enabled": True,
        })

    return ecb_url, feeds


def update_prices(
    extra_feeds: Optional[List[Tuple[str, str]]] = None,
    skip_ecb: bool = False,
    skip_bundle: bool = False,
    dry_run: bool = False,
) -> Dict[str, Any]:
    if not CATALOG_PATH.exists():
        raise FileNotFoundError(f"Baseline catalog not found: {CATALOG_PATH}")

    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    store_by_id = {s["id"]: s for s in catalog.get("stores", [])}
    current_fx = float(catalog.get("meta", {}).get("fxEurHuf") or 365.58)

    ecb_url, feeds = load_feed_configs(extra_feeds or [])

    if skip_ecb:
        fx_rate, fx_updated = current_fx, False
    else:
        fx_rate, fx_updated = fetch_ecb_eur_huf(ecb_url, current_fx)

    incoming_products: List[Dict[str, Any]] = []
    feed_report: List[Dict[str, Any]] = []

    for fcfg in feeds:
        if not fcfg.get("enabled") or not str(fcfg.get("url") or "").strip():
            continue
        url = str(fcfg["url"]).strip()
        fmt = str(fcfg.get("format") or ("json" if url.lower().endswith(".json") else "xml")).lower()
        fid = fcfg.get("id") or url
        try:
            body = http_get_text(url)
            if fmt == "json":
                parsed = parse_json_feed(body, fcfg, store_by_id)
            else:
                parsed = parse_xml_feed(body, fcfg, store_by_id)
            incoming_products.extend(parsed)
            feed_report.append({"id": fid, "status": "ok", "offers": len(parsed)})
            print(f"[OK] Feed '{fid}': {len(parsed)} parsed items", flush=True)
        except Exception as exc:
            feed_report.append({"id": fid, "status": "error", "error": str(exc)})
            print(f"[WARN] Feed '{fid}' failed: {exc}", flush=True)

    # Combine baseline catalog + incoming feed items and run EAN + normalized-model matcher
    combined_catalog = {
        "meta": dict(catalog.get("meta", {})),
        "stores": catalog.get("stores", []),
        "products": list(catalog.get("products", [])) + incoming_products,
    }
    matched_catalog, match_stats = pm.rematch_catalog(combined_catalog, fx_eur_huf=fx_rate)

    now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    matched_catalog["meta"]["lastUpdated"] = now_iso
    if not matched_catalog["meta"].get("collectedAt"):
        matched_catalog["meta"]["collectedAt"] = now_iso
    matched_catalog["meta"]["fxUpdatedFromEcb"] = fx_updated
    matched_catalog["meta"]["matcherStats"] = match_stats
    if feed_report:
        matched_catalog["meta"]["feedRuns"] = feed_report
    matched_catalog["lastUpdated"] = now_iso

    print(
        f"Matched catalog: {match_stats['inputProducts']} -> {match_stats['outputProducts']} unique products "
        f"(mergedByEan={match_stats['mergedByEan']}, mergedByModel={match_stats['mergedByModel']}) | "
        f"Multi-store={matched_catalog['meta']['multiStoreProducts']} | "
        f"Cross-border HU+SK={matched_catalog['meta']['crossBorderHuSkProducts']} | "
        f"FX={fx_rate} | lastUpdated={now_iso}",
        flush=True,
    )

    if not dry_run:
        CATALOG_PATH.write_text(
            json.dumps(matched_catalog, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        print(f"Saved {CATALOG_PATH} ({CATALOG_PATH.stat().st_size / 1024:.1f} KB)", flush=True)

        if not skip_bundle:
            sys.path.insert(0, str(ROOT))
            import build_bundle  # noqa: E402
            build_bundle.build()

    return {
        "lastUpdated": now_iso,
        "fxEurHuf": fx_rate,
        "fxUpdated": fx_updated,
        "matchStats": match_stats,
        "feeds": feed_report,
        "meta": matched_catalog["meta"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="GépRadar HU·SK automated XML/JSON price updater")
    parser.add_argument(
        "--feed",
        action="append",
        default=[],
        help="Extra feed URL or local file path (optional storeId prefix: store_id=url_or_path)",
    )
    parser.add_argument("--no-ecb", action="store_true", help="Skip fetching live ECB EUR/HUF rate")
    parser.add_argument("--no-bundle", action="store_true", help="Skip rebuilding docs/index.html bundle")
    parser.add_argument("--dry-run", action="store_true", help="Run matching without writing output files")
    args = parser.parse_args()

    extra: List[Tuple[str, str]] = []
    for raw in args.feed:
        if "=" in raw and not raw.startswith(("http://", "https://")):
            sid, path_or_url = raw.split("=", 1)
            extra.append((path_or_url.strip(), sid.strip()))
        else:
            extra.append((raw.strip(), ""))

    update_prices(
        extra_feeds=extra,
        skip_ecb=args.no_ecb,
        skip_bundle=args.no_bundle,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    main()
