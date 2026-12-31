#!/usr/bin/env python3
"""
GépRadar HU·SK — Fast Product Thumbnail Image Collector.
Reuses category listing pages across all 13 open HU & SK stores (polite concurrency)
to attach crisp, fast-loading, real HTTPS product thumbnail URLs ("im") to data/catalog.json.
Also supports a fallback og:image pass for any remaining unmatched products.
"""

import json
import os
import re
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from bs4 import BeautifulSoup

_BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(_BASE))
import collect_all as ca

DATA_DIR = _BASE.parent / "data"
CATALOG_PATH = DATA_DIR / "catalog.json"

# Prefer crisp, lightweight, white/transparent-background thumbnails from reliable CDNs
STORE_PRIORITY = [
    "euronics_hu",
    "markabolt_hu",
    "trikolor_hu",
    "andreashop_sk",
    "preciz_hu",
    "digitalko_hu",
    "espotrebice_sk",
    "tekra_sk",
    "datacomp_sk",
    "fourhome_hu",
    "fourhome_sk",
    "pricemania_sk",
    "olcsobbat_hu",
]

BAD_IMG_PARTS = (
    "space.gif",
    "transparent.gif",
    "ajax-spinner",
    "logo.svg",
    "notfound",
    "energy-label",
    "energy_label",
    "energiacimke",
    "sticker_",
    "ribbon",
    "badge",
    "icon_",
    "raktaron",
    "eprel_documents",
    "blog.olcsobbat",
    "placeholder",
    "no-image",
    "no_image",
)


def clean_img_url(raw_url, base_url):
    if not raw_url:
        return ""
    u = str(raw_url).strip()
    if not u or u.startswith("data:"):
        return ""
    if u.startswith("//"):
        u = "https:" + u
    else:
        u = urllib.parse.urljoin(base_url, u)
    if u.startswith("http://"):
        u = "https://" + u[len("http://"):]
    low = u.lower()
    if any(b in low for b in BAD_IMG_PARTS):
        return ""
    if not re.search(r"\.(?:jpg|jpeg|png|webp)(?:\?|$)", low):
        return ""
    return u


def pick_card_img(card, base_url, store_id):
    if store_id == "euronics_hu":
        el = card.select_one('img.align-self-center, [itemprop="image"], img.img-fluid:not(.product-sticker__image):not(.product__eprel-label)')
        return clean_img_url((el.get("data-src") or el.get("src")) if el else "", base_url)
    if store_id == "markabolt_hu":
        el = card.select_one("img")
        return clean_img_url((el.get("data-src") or el.get("src")) if el else "", base_url)
    if store_id == "trikolor_hu":
        el = card.select_one("img.js-main-img, img.product__img")
        return clean_img_url((el.get("data-src") or el.get("src")) if el else "", base_url)
    if store_id == "digitalko_hu":
        el = card.select_one("img.lazy, img[data-src*='kepek/termek']")
        return clean_img_url((el.get("data-src") or el.get("src")) if el else "", base_url)
    if store_id == "andreashop_sk":
        el = card.select_one("img[data-src*='/products/'], img[src*='/products/']")
        u = clean_img_url((el.get("data-src") or el.get("src")) if el else "", base_url)
        return u
    if store_id == "espotrebice_sk":
        el = card.select_one('img.img-responsive, img[itemprop="image"]')
        u = clean_img_url((el.get("data-src") or el.get("src")) if el else "", base_url)
        return u
    if store_id == "tekra_sk":
        el = card.select_one("img[data-micro-image], img")
        u = clean_img_url((el.get("src") or el.get("data-src") or el.get("data-micro-image")) if el else "", base_url)
        return u
    if store_id == "datacomp_sk":
        el = card.select_one("img")
        return clean_img_url((el.get("data-src") or el.get("src")) if el else "", base_url)
    if store_id == "preciz_hu":
        el = card.select_one("img[data-image], img.lazy-load")
        return clean_img_url((el.get("data-image") or el.get("data-src") or el.get("src")) if el else "", base_url)
    if store_id == "pricemania_sk":
        el = card.select_one('img[src*="/assets/product/"], img')
        return clean_img_url((el.get("data-src") or el.get("src")) if el else "", base_url)
    if store_id in ("fourhome_hu", "fourhome_sk"):
        el = card.select_one("img.product-thumbnail__photo, img[data-srcset], img")
        if not el:
            return ""
        srcset = el.get("data-srcset") or el.get("srcset") or ""
        m = re.search(r"(https?://\S+250x250\S+)", srcset)
        if not m:
            m = re.search(r"(https?://\S+\.(?:jpg|jpeg|png|webp))", srcset)
        return clean_img_url(m.group(1) if m else (el.get("data-src") or el.get("src")), base_url)
    return ""


def scrape_euronics_imgs():
    s = ca.make_session()
    cats = [
        ("https://euronics.hu/haztartasi-nagygepek/mosogepek-c1594249", 8),
        ("https://euronics.hu/haztartasi-nagygepek/szaritogepek-c1594323", 4),
        ("https://euronics.hu/haztartasi-nagygepek/hutoszekrenyek-c1594248", 8),
        ("https://euronics.hu/haztartasi-nagygepek/beepitheto-keszulekek/beepitheto-hutoszekreny-c1594420", 3),
        ("https://euronics.hu/haztartasi-nagygepek/fagyasztok-c1594262", 4),
        ("https://euronics.hu/haztartasi-nagygepek/szabadonallo-mosogatogepek-c1594389", 4),
        ("https://euronics.hu/haztartasi-nagygepek/beepitheto-keszulekek/beepitheto-mosogatogep-c1594421", 4),
        ("https://euronics.hu/haztartasi-nagygepek/beepitheto-keszulekek/beepitheto-suto-c1594503", 5),
        ("https://euronics.hu/haztartasi-nagygepek/beepitheto-keszulekek/fozolapok-c1594541", 5),
        ("https://euronics.hu/haztartasi-nagygepek/tuzhelyek-c1594388", 4),
        ("https://euronics.hu/haztartasi-nagygepek/beepitheto-keszulekek/paraelszivok-c1594397", 4),
        ("https://euronics.hu/haztartasi-nagygepek/mikrohullamu-sutok-c1594064", 4),
        ("https://euronics.hu/haztartasi-nagygepek/beepitheto-keszulekek/beepitheto-mikrohullamu-suto-c1594504", 2),
        ("https://euronics.hu/haztartasi-kisgepek/porszivo-goztisztito/robotporszivo-c1594308", 4),
        ("https://euronics.hu/haztartasi-kisgepek/porszivo-goztisztito/kezi-porszivo-c1594287", 4),
        ("https://euronics.hu/haztartasi-kisgepek/porszivo-goztisztito/porzsak-nelkuli-porszivo-c1594067", 3),
        ("https://euronics.hu/haztartasi-kisgepek/porszivo-goztisztito/porzsakos-porszivo-c1594061", 3),
        ("https://euronics.hu/haztartasi-kisgepek/kavezas/kavefozogepek-c1594056", 5),
        ("https://euronics.hu/haztartasi-kisgepek/sutes-fozes/airfryer-es-olajsuto-c1594255", 4),
        ("https://euronics.hu/szamitastechnika-gamer/nyomtato-szkenner/lezernyomtato-c1594473", 4),
        ("https://euronics.hu/szamitastechnika-gamer/nyomtato-szkenner/multifunkcios-nyomtato-c1594468", 5),
    ]
    out = {}
    for base, max_p in cats:
        for p in range(1, max_p + 1):
            html = ca.safe_get(s, base if p == 1 else f"{base}?page={p}")
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select('[itemtype*="Product"]')
            if not cards:
                break
            for c in cards:
                u_el = c.select_one('meta[itemprop="url"]')
                a_el = c.select_one("a[href]")
                purl = (u_el.get("content") if u_el else None) or (a_el["href"] if a_el else "")
                if purl.startswith("/"):
                    purl = "https://euronics.hu" + purl
                im = pick_card_img(c, "https://euronics.hu/", "euronics_hu")
                if purl and im:
                    out[purl] = im
            if f"?page={p + 1}" not in html:
                break
            time.sleep(0.08)
    return out


def scrape_markabolt_imgs():
    s = ca.make_session()
    urls = [
        "https://www.markabolt.hu/mosogep/?&min=-1",
        "https://www.markabolt.hu/szaritogep/?&min=-1",
        "https://www.markabolt.hu/hutogep/?&min=-1",
        "https://www.markabolt.hu/mosogatogep/?&min=-1",
        "https://www.markabolt.hu/suto/?&min=-1",
        "https://www.markabolt.hu/fozolap/?&min=-1",
        "https://www.markabolt.hu/tuzhely/?&min=-1",
        "https://www.markabolt.hu/paraelszivo/?&min=-1",
        "https://www.markabolt.hu/mikrosuto/?&min=-1",
        "https://www.markabolt.hu/porszivo/?&min=-1",
        "https://www.markabolt.hu/kavefozo/?&min=-1",
    ]
    out = {}
    for u in urls:
        html = ca.safe_get(s, u, timeout=20)
        if not html:
            continue
        soup = BeautifulSoup(html, "lxml")
        for c in soup.select(".productItem"):
            a = c.select_one("a.productItem__titleLink")
            if not a:
                continue
            purl = urllib.parse.urljoin("https://www.markabolt.hu/", a["href"])
            im = pick_card_img(c, "https://www.markabolt.hu/", "markabolt_hu")
            if im:
                out[purl] = im
        time.sleep(0.1)
    return out


def scrape_trikolor_imgs():
    s = ca.make_session()
    bases = [
        "https://www.trikolor.hu/AEG-mosogep", "https://www.trikolor.hu/Bosch-mosogep",
        "https://www.trikolor.hu/Electrolux-mosogep", "https://www.trikolor.hu/AEG-moso-szaritogep",
        "https://www.trikolor.hu/Bosch-moso-szaritogep", "https://www.trikolor.hu/Electrolux-moso-szaritogep",
        "https://www.trikolor.hu/AEG-szaritogep", "https://www.trikolor.hu/Bosch-szaritogep",
        "https://www.trikolor.hu/Electrolux-szaritogep", "https://www.trikolor.hu/Szabadonallo-kombinalt-hutok",
        "https://www.trikolor.hu/Beepitheto-kombinalt-hutok", "https://www.trikolor.hu/Szabadonallo-Hutoszekrenyek",
        "https://www.trikolor.hu/Beepitheto-Hutoszekrenyek", "https://www.trikolor.hu/No-Frost-hutok",
        "https://www.trikolor.hu/Szabadonallo-Fagyasztok", "https://www.trikolor.hu/Beepitheto-Fagyasztok",
        "https://www.trikolor.hu/spl/456603/Mosogatogepek", "https://www.trikolor.hu/IKEA-METOD-kompatibilis-mosogatogepek",
        "https://www.trikolor.hu/AEG-fozolapok", "https://www.trikolor.hu/Bosch-fozolapok",
        "https://www.trikolor.hu/Electrolux-fozolapok", "https://www.trikolor.hu/60-cm-es-fozolapok",
        "https://www.trikolor.hu/spl/719857/Kombinalt-tuzhely", "https://www.trikolor.hu/spl/714086/Elektromos-tuzhely",
        "https://www.trikolor.hu/spl/155666/Kompakt-suto", "https://www.trikolor.hu/Beepitheto-Mikro",
        "https://www.trikolor.hu/Szabadonallo-Mikro", "https://www.trikolor.hu/Teleszkopos-paraelszivok",
        "https://www.trikolor.hu/Fali-kurtos-paraelszivo", "https://www.trikolor.hu/Felso-szekrenybe-epitheto-paraelszivo",
        "https://www.trikolor.hu/Robotporszivok", "https://www.trikolor.hu/Vezetek-nelkuli-porszivok",
        "https://www.trikolor.hu/Porzsak-nelkuli-porszivok", "https://www.trikolor.hu/Porzsakos-porszivok",
        "https://www.trikolor.hu/beepitheto_kavefozo", "https://www.trikolor.hu/airfryer",
    ]
    out = {}
    for base in bases:
        for p in range(1, 5):
            html = ca.safe_get(s, base if p == 1 else f"{base}?page={p}")
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select("article.js-product")
            if not cards:
                break
            for c in cards:
                links = [a for a in c.select("a[href]") if a.get_text(strip=True)]
                if not links:
                    continue
                a = max(links, key=lambda x: len(x.get_text(strip=True)))
                purl = urllib.parse.urljoin("https://www.trikolor.hu/", a["href"])
                im = pick_card_img(c, "https://www.trikolor.hu/", "trikolor_hu")
                if im:
                    out[purl] = im
            if f"?page={p + 1}" not in html:
                break
            time.sleep(0.08)
    return out


def scrape_digitalko_imgs():
    s = ca.make_session()
    cats = [
        ("https://www.digitalko.hu/haztartas-otthon-kulter/mosogep-szaritogep/?nr=1&ossz_alkat", 10),
        ("https://www.digitalko.hu/konyhai-termekek/huto-fagyaszto-szabadonallo-osszes/?nr=1&ossz_alkat", 10),
        ("https://www.digitalko.hu/konyhai-termekek/huto-fagyaszto-beepitheto-osszes/?nr=1&ossz_alkat", 5),
        ("https://www.digitalko.hu/konyhai-termekek/mosogatogep-osszes/?nr=1&ossz_alkat", 8),
        ("https://www.digitalko.hu/konyhai-termekek/suto-fozolap-tuzhely-beepitheto-osszes/?nr=1&ossz_alkat", 8),
        ("https://www.digitalko.hu/konyhai-termekek/suto-fozolap-tuzhely-szabadonallo-osszes/?nr=1&ossz_alkat", 5),
        ("https://www.digitalko.hu/konyhai-termekek/mikrohullamu-suto-osszes/?nr=1&ossz_alkat", 4),
        ("https://www.digitalko.hu/konyhai-termekek/paraelszivo-osszes/?nr=1&ossz_alkat", 4),
        ("https://www.digitalko.hu/konyhai-termekek/kavefozo-kaveorlo-kiegeszito-osszes/?nr=1&ossz_alkat", 6),
        ("https://www.digitalko.hu/haztartas-otthon-kulter/porszivo-takaritogep-osszes/?nr=1&ossz_alkat", 6),
        ("https://www.digitalko.hu/iroda-es-szamitastechnika-nyomtato-osszes/lezer-nyomtato/?nr=1", 6),
        ("https://www.digitalko.hu/iroda-es-szamitastechnika-nyomtato-osszes/multifunkcios-lezer-nyomtato/?nr=1", 6),
    ]
    out = {}
    for first_url, max_p in cats:
        next_url = first_url
        kat_id = None
        for p in range(1, max_p + 1):
            html = ca.safe_get(s, next_url)
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            if p == 1:
                mk = re.search(r"index\.php\?kat=(\d+)", html)
                if mk:
                    kat_id = mk.group(1)
            cards = soup.select(".tf_thumb")
            if not cards:
                break
            for c in cards:
                a = c.select_one('a[href^="/"]')
                if not a:
                    continue
                purl = "https://www.digitalko.hu" + a["href"]
                im = pick_card_img(c, "https://www.digitalko.hu/", "digitalko_hu")
                if im:
                    out[purl] = im
            if not kat_id or f"oldal={p + 1}" not in html:
                break
            next_url = f"https://www.digitalko.hu/index.php?kat={kat_id}&nr=1&ossz_alkat=&order=nepszeru&irany=asc&limit=25&oldal={p + 1}&epo=25"
            time.sleep(0.08)
    return out


def scrape_andreashop_imgs():
    s = ca.make_session()
    cats = [
        ("https://www.andreashop.sk/pracky-c20036", 12), ("https://www.andreashop.sk/pracky-so-susickou-c761", 4),
        ("https://www.andreashop.sk/susicky-c760", 6), ("https://www.andreashop.sk/chladnicky-kombinovane-c757", 10),
        ("https://www.andreashop.sk/zabudovatelne-kombinovane-chladnicky-c2762", 5), ("https://www.andreashop.sk/chladnicky-americke-c756", 4),
        ("https://www.andreashop.sk/chladnicky-jednodverove-c2763", 4), ("https://www.andreashop.sk/mraznicky-c2777", 5),
        ("https://www.andreashop.sk/umyvacky-riadu-c20053", 6), ("https://www.andreashop.sk/zabudovatelne-umyvacky-riadu-c20056", 6),
        ("https://www.andreashop.sk/rury-na-pecenie-c2770", 8), ("https://www.andreashop.sk/varne-dosky-c2772", 7),
        ("https://www.andreashop.sk/sporaky-c2778", 5), ("https://www.andreashop.sk/digestory-c2774", 5),
        ("https://www.andreashop.sk/mikrovlnne-rury-volne-stojace-c19234", 5), ("https://www.andreashop.sk/mikrovlnne-rury-zabudovatelne-c19236", 3),
        ("https://www.andreashop.sk/roboticke-vysavace-c20565", 6), ("https://www.andreashop.sk/akumulatorove-vysavace-c2867", 6),
        ("https://www.andreashop.sk/bezsackove-vysavace-c2866", 4), ("https://www.andreashop.sk/automaticke-kavovary-c20768", 6),
        ("https://www.andreashop.sk/pakove-kavovary-c20769", 4), ("https://www.andreashop.sk/fritezy-c2885", 5),
        ("https://www.andreashop.sk/laserove-ciernobiele-tlaciarne-c19265", 4), ("https://www.andreashop.sk/laserove-farebne-tlaciarne-c19264", 4),
    ]
    out = {}
    for base, max_p in cats:
        for p in range(1, max_p + 1):
            html = ca.safe_get(s, base if p == 1 else f"{base}?page={p}")
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select(".products__item")
            if not cards:
                break
            for c in cards:
                a = c.select_one("a.products__name")
                if not a:
                    continue
                purl = urllib.parse.urljoin("https://www.andreashop.sk/", a["href"])
                im = pick_card_img(c, "https://www.andreashop.sk/", "andreashop_sk")
                if im:
                    out[purl] = im
            if f"?page={p + 1}" not in html:
                break
            time.sleep(0.08)
    return out


def scrape_espotrebice_imgs():
    s = ca.make_session()
    cats = [
        ("https://www.e-spotrebice.sk/112-pracky-s-prednym-plnenim", 8), ("https://www.e-spotrebice.sk/113-pracky-s-hornym-plnenim", 3),
        ("https://www.e-spotrebice.sk/94-pracky-so-susickou", 3), ("https://www.e-spotrebice.sk/57-susicky", 5),
        ("https://www.e-spotrebice.sk/59-kombinovane-chladnicky", 8), ("https://www.e-spotrebice.sk/61-americke-chladnicky", 4),
        ("https://www.e-spotrebice.sk/58-chladnicky", 4), ("https://www.e-spotrebice.sk/64-mraznicky-skrinove", 4),
        ("https://www.e-spotrebice.sk/65-vstavane-mraznicky", 2), ("https://www.e-spotrebice.sk/16-umyvacky-riadu", 8),
        ("https://www.e-spotrebice.sk/10-vstavane-rury", 8), ("https://www.e-spotrebice.sk/12-indukcne-varne-dosky", 6),
        ("https://www.e-spotrebice.sk/13-sklokeramicke-varne-dosky", 3), ("https://www.e-spotrebice.sk/14-plynove-varne-dosky", 3),
        ("https://www.e-spotrebice.sk/116-kombinovane-sporaky", 3), ("https://www.e-spotrebice.sk/117-elektricke-sporaky", 3),
        ("https://www.e-spotrebice.sk/17-odsavace-par", 6), ("https://www.e-spotrebice.sk/20-mikrovlnne-rury", 5),
        ("https://www.e-spotrebice.sk/22-kavovary", 4),
    ]
    out = {}
    for base, max_p in cats:
        for p in range(1, max_p + 1):
            html = ca.safe_get(s, base if p == 1 else f"{base}?p={p}")
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select('[itemtype*="Product"]')
            if not cards:
                break
            for c in cards:
                u_el = c.select_one('meta[itemprop="url"]') or c.select_one('a[itemprop="url"]')
                purl = (u_el.get("content") or u_el.get("href")) if u_el else ""
                im = pick_card_img(c, "https://www.e-spotrebice.sk/", "espotrebice_sk")
                if purl and im:
                    out[purl] = im
            if f"?p={p + 1}" not in html:
                break
            time.sleep(0.08)
    return out


def scrape_tekra_imgs():
    s = ca.make_session()
    cats = [
        ("https://www.tekra.sk/pracky/", 8), ("https://www.tekra.sk/susicky-pradla/", 5),
        ("https://www.tekra.sk/chladnicky/", 8), ("https://www.tekra.sk/mraznicky/", 4),
        ("https://www.tekra.sk/umyvacky-riadu/", 6), ("https://www.tekra.sk/vstavane-rury/", 6),
        ("https://www.tekra.sk/varne-dosky/", 5), ("https://www.tekra.sk/sporaky/", 4),
        ("https://www.tekra.sk/digestory/", 5), ("https://www.tekra.sk/mikrovlnne-rury/", 4),
        ("https://www.tekra.sk/vysavace/", 5), ("https://www.tekra.sk/kavovary/", 4),
        ("https://www.tekra.sk/fritezy/", 3),
        ("https://www.tekra.sk/laserove-tlaciarne/", 6), ("https://www.tekra.sk/farebne-laserove-tlaciarne/", 5),
        ("https://www.tekra.sk/laserove-multifunkcie/", 6), ("https://www.tekra.sk/farebne-laserove-multifunkcie/", 5),
    ]
    out = {}
    for base, max_p in cats:
        for p in range(1, max_p + 1):
            html = ca.safe_get(s, base if p == 1 else f"{base}strana-{p}/")
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select('[data-micro="product"]')
            if not cards:
                break
            for c in cards:
                a = c.select_one("a.name, a[href]")
                if not a:
                    continue
                purl = urllib.parse.urljoin("https://www.tekra.sk/", a["href"])
                im = pick_card_img(c, "https://www.tekra.sk/", "tekra_sk")
                if im:
                    out[purl] = im
            if f"strana-{p + 1}/" not in html:
                break
            time.sleep(0.08)
    return out


def scrape_datacomp_imgs():
    s = ca.make_session()
    cats = [
        ("https://www.datacomp.sk/elektro-a-tv-velke-spotrebice-pracky_c5507.html", 6),
        ("https://www.datacomp.sk/elektro-a-tv-velke-spotrebice-susicky-pradla_c5596.html", 4),
        ("https://www.datacomp.sk/elektro-a-tv-velke-spotrebice-chladnicky_c5965.html", 6),
        ("https://www.datacomp.sk/elektro-a-tv-velke-spotrebice-mraznicky_c6157.html", 3),
        ("https://www.datacomp.sk/elektro-a-tv-velke-spotrebice-umyvacky-riadu_c5598.html", 5),
        ("https://www.datacomp.sk/elektro-a-tv-velke-spotrebice-rury-a-varne-dosky_c5964.html", 5),
        ("https://www.datacomp.sk/elektro-a-tv-velke-spotrebice-sporaky_c6025.html", 3),
        ("https://www.datacomp.sk/elektro-a-tv-velke-spotrebice-odsavace-par-digestory_c5984.html", 4),
        ("https://www.datacomp.sk/elektro-a-tv-velke-spotrebice-mikrovlnne-rury_c3915.html", 4),
        ("https://www.datacomp.sk/elektro-a-tv-male-spotrebice-vysavace_c1511.html", 6),
        ("https://www.datacomp.sk/tlaciarne-a-tonery-laserove-tlaciarne-ciernobiele_c326.html", 6),
        ("https://www.datacomp.sk/tlaciarne-a-tonery-laserove-tlaciarne-farebne_c327.html", 5),
        ("https://www.datacomp.sk/tlaciarne-a-tonery-multifunkcne-tlaciarne-laserove-multifunkcne_c325.html", 6),
    ]
    out = {}
    for base, max_p in cats:
        for p in range(1, max_p + 1):
            html = ca.safe_get(s, base if p == 1 else f"{base}?page={p}", force_utf8=True)
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select(".prodbox")
            if not cards:
                break
            for c in cards:
                a = c.select_one("a.stiplname") or c.select_one(".prodname a[href]")
                if not a:
                    continue
                purl = urllib.parse.urljoin("https://www.datacomp.sk/", a["href"])
                im = pick_card_img(c, "https://www.datacomp.sk/", "datacomp_sk")
                if im:
                    out[purl] = im
            if f"?page={p + 1}" not in html:
                break
            time.sleep(0.08)
    return out


def scrape_preciz_imgs():
    s = ca.make_session()
    cats = [
        ("https://www.preciz.hu/szabadonallo-termekek/mosogep/", 4),
        ("https://www.preciz.hu/szabadonallo-termekek/szaritogep/", 3),
        ("https://www.preciz.hu/szabadonallo-termekek/hutoszekreny/", 5),
        ("https://www.preciz.hu/beepitheto-termekek/beepitheto-hutoszekreny/", 3),
        ("https://www.preciz.hu/szabadonallo-termekek/fagyaszto/", 3),
        ("https://www.preciz.hu/szabadonallo-termekek/mosogatogep/", 3),
        ("https://www.preciz.hu/beepitheto-termekek/beepitheto-mosogatogep/", 4),
        ("https://www.preciz.hu/beepitheto-termekek/beepitheto-suto/", 4),
        ("https://www.preciz.hu/beepitheto-termekek/beepitheto-fozolap/", 5),
        ("https://www.preciz.hu/szabadonallo-termekek/tuzhely/", 3),
        ("https://www.preciz.hu/beepitheto-termekek/beepitheto-paraelszivo/", 5),
        ("https://www.preciz.hu/beepitheto-termekek/beepitheto-mikrohullamu-suto/", 2),
        ("https://www.preciz.hu/kisgepek/porszivo/", 3),
    ]
    out = {}
    for base, max_p in cats:
        for p in range(1, max_p + 1):
            html = ca.safe_get(s, base if p == 1 else f"{base}pn{p}/")
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select(".product_box")
            if not cards:
                break
            for c in cards:
                a = c.select_one('a[href$=".html"]')
                if not a:
                    continue
                purl = urllib.parse.urljoin("https://www.preciz.hu/", a["href"])
                im = pick_card_img(c, "https://www.preciz.hu/", "preciz_hu")
                if im:
                    out[purl] = im
            if f"pn{p + 1}/" not in html:
                break
            time.sleep(0.08)
    return out


def scrape_pricemania_imgs():
    s = ca.make_session()
    cats = [
        ("https://www.pricemania.sk/pracky/", 6), ("https://www.pricemania.sk/susicky-bielizne/", 4),
        ("https://www.pricemania.sk/chladnicky/", 6), ("https://www.pricemania.sk/mraznicky/", 3),
        ("https://www.pricemania.sk/umyvacky-riadu/", 5), ("https://www.pricemania.sk/rury-na-pecenie/", 5),
        ("https://www.pricemania.sk/varne-dosky/", 5), ("https://www.pricemania.sk/sporaky/", 3),
        ("https://www.pricemania.sk/mikrovlnne-rury/", 4), ("https://www.pricemania.sk/roboticke-vysavace/", 4),
        ("https://www.pricemania.sk/tycove-vysavace/", 4), ("https://www.pricemania.sk/vysavace/", 4),
        ("https://www.pricemania.sk/kavovary/", 5), ("https://www.pricemania.sk/fritezy/", 4),
        ("https://www.pricemania.sk/laserove-tlaciarne/", 10),
        ("https://www.pricemania.sk/multifunkcne-zariadenia/?p=v-1746-9276", 10),
    ]
    out = {}
    for base, max_p in cats:
        sep = "&" if "?" in base else "?"
        for p in range(max_p):
            html = ca.safe_get(s, base if p == 0 else f"{base}{sep}start={p * 20}")
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            rows = soup.select(".product-row")
            if not rows:
                break
            for r in rows:
                div = r.select_one("[data-href]") or r.select_one("a[href]")
                if not div:
                    continue
                href = div.get("data-href") or div.get("href") or ""
                if not href:
                    continue
                purl = urllib.parse.urljoin("https://www.pricemania.sk/", href)
                im = pick_card_img(r, "https://www.pricemania.sk/", "pricemania_sk")
                if im:
                    out[purl] = im
            time.sleep(0.08)
    return out


def scrape_4home_imgs(country="HU"):
    s = ca.make_session()
    is_hu = country == "HU"
    host = "https://www.4home.hu" if is_hu else "https://www.4home.sk"
    sid = "fourhome_hu" if is_hu else "fourhome_sk"
    cats = [
        (f"{host}/kavefozok-es-eszpresszok/" if is_hu else f"{host}/kavovary-espressa/", 4),
        (f"{host}/robot-porszivok-1/" if is_hu else f"{host}/roboticke-vysavace/", 3),
        (f"{host}/porszivok-1/" if is_hu else f"{host}/akumulatorove-vysavace/", 4),
        (f"{host}/mikrohullamu-sutok/" if is_hu else f"{host}/mikrovlnne-rury/", 3),
        (f"{host}/forrolevegos-sutok/" if is_hu else f"{host}/fritezy/", 4),
    ]
    out = {}
    for base, max_p in cats:
        for p in range(1, max_p + 1):
            html = ca.safe_get(s, base if p == 1 else f"{base}?page={p}")
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select(".products-list-item.product-thumbnail")
            if not cards:
                break
            for c in cards:
                a = c.select_one("a[href]")
                if not a:
                    continue
                purl = urllib.parse.urljoin(host, a["href"])
                im = pick_card_img(c, host + "/", sid)
                if im:
                    out[purl] = im
            if f"page={p + 1}" not in html:
                break
            time.sleep(0.08)
    return out


def fetch_og_image(url):
    try:
        r = ca.make_session().get(url, timeout=8)
        if r.status_code != 200:
            return ""
        soup = BeautifulSoup(r.text[:60000], "lxml")
        og = soup.select_one('meta[property="og:image"], meta[name="og:image"]')
        if og and og.get("content"):
            u = clean_img_url(og["content"], url)
            if u:
                return u
        for sc in soup.select('script[type="application/ld+json"]'):
            txt = sc.string or ""
            m = re.search(r'"image"\s*:\s*(?:\[\s*)?"(https?://[^"]+)"', txt)
            if m:
                u = clean_img_url(m.group(1).replace("\\/", "/"), url)
                if u:
                    return u
    except Exception:
        pass
    return ""


def norm_url(u):
    return (u or "").strip().split("#")[0].rstrip("/")


def run():
    t0 = time.time()
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    products = catalog["products"]

    jobs = {
        "euronics_hu": scrape_euronics_imgs,
        "markabolt_hu": scrape_markabolt_imgs,
        "trikolor_hu": scrape_trikolor_imgs,
        "digitalko_hu": scrape_digitalko_imgs,
        "andreashop_sk": scrape_andreashop_imgs,
        "espotrebice_sk": scrape_espotrebice_imgs,
        "tekra_sk": scrape_tekra_imgs,
        "datacomp_sk": scrape_datacomp_imgs,
        "preciz_hu": scrape_preciz_imgs,
        "pricemania_sk": scrape_pricemania_imgs,
        "fourhome_hu": lambda: scrape_4home_imgs("HU"),
        "fourhome_sk": lambda: scrape_4home_imgs("SK"),
    }

    url_to_img = {}
    with ThreadPoolExecutor(max_workers=12) as ex:
        futs = {ex.submit(fn): sid for sid, fn in jobs.items()}
        for f in as_completed(futs):
            sid = futs[f]
            try:
                res = f.result()
                for purl, im in res.items():
                    url_to_img[norm_url(purl)] = im
                print(f"[IMG OK] {sid:15s}: {len(res):4d} thumbnails", flush=True)
            except Exception as e:
                print(f"[IMG ERR] {sid:15s}: {e}", flush=True)

    # Pass 1: Match from listing thumbnails by priority store
    matched = 0
    missing = []
    prio_rank = {sid: i for i, sid in enumerate(STORE_PRIORITY)}
    for p in products:
        best_im = p.get("im", "")
        candidates = []
        for o in p["o"]:
            im = url_to_img.get(norm_url(o["u"]))
            if im:
                candidates.append((prio_rank.get(o["s"], 99), im))
        if candidates:
            candidates.sort(key=lambda x: x[0])
            best_im = candidates[0][1]
        if best_im:
            p["im"] = best_im
            matched += 1
        else:
            missing.append(p)

    print(f"\nPass 1 (listing pages, {time.time() - t0:.1f}s): {matched}/{len(products)} products have thumbnails ({len(missing)} missing)", flush=True)

    # Pass 2: Fallback og:image fetch for missing products (cap at 500 to stay fast & polite)
    if missing:
        to_fetch = []
        for p in missing[:500]:
            offers_sorted = sorted(p["o"], key=lambda o: prio_rank.get(o["s"], 99))
            if offers_sorted:
                to_fetch.append((p, offers_sorted[0]["u"]))
        filled = 0
        with ThreadPoolExecutor(max_workers=10) as ex:
            futs = {ex.submit(fetch_og_image, u): p for p, u in to_fetch}
            for f in as_completed(futs):
                p = futs[f]
                im = f.result()
                if im:
                    p["im"] = im
                    filled += 1
        matched += filled
        print(f"Pass 2 (og:image fallback): +{filled} thumbnails -> {matched}/{len(products)} total ({matched * 100 / len(products):.1f}%)", flush=True)

    catalog["meta"]["productsWithImages"] = matched
    CATALOG_PATH.write_text(json.dumps(catalog, ensure_ascii=False), encoding="utf-8")
    print(f"Saved updated {CATALOG_PATH} ({CATALOG_PATH.stat().st_size / 1024:.1f} KB) in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    run()
