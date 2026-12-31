#!/usr/bin/env python3
"""
GépRadar HU·SK — Real Multi-Store Home Appliance Collector & Matcher.
Collects real, live product offers from 10 verified Hungarian & Slovak online stores
respecting robots.txt and polite per-host concurrency, normalizes brands & MPNs,
matches identical models across HU & SK stores, and outputs structured JSON catalogs.
"""

import json
import os
import re
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
import requests
from bs4 import BeautifulSoup

OUT_DIR = str(Path(__file__).resolve().parent.parent / "data")
os.makedirs(OUT_DIR, exist_ok=True)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept-Language": "hu-HU,hu;q=0.9,sk-SK;q=0.8,sk;q=0.7,en;q=0.5",
}

FX_EUR_HUF = 365.58  # ECB reference rate Dec 24, 2026

# Canonical store metadata (verified HU & SK online retailers)
STORES = [
    {
        "id": "euronics_hu", "name": "Euronics.hu", "country": "HU", "currency": "HUF",
        "vat": 27, "trust": 96, "reviews": 24800, "badge": "Árukereső Megbízható · 60+ üzlet",
        "defaultShipping": 5990, "smallShipping": 1990, "pickupFree": True,
        "pickupNote": "60+ magyar áruházban ingyenes átvétel",
        "warranty": "Hivatalos magyar gyártói garancia",
        "homeUrl": "https://euronics.hu/", "searchUrl": "https://euronics.hu/kereses?q="
    },
    {
        "id": "digitalko_hu", "name": "Digitalko.hu", "country": "HU", "currency": "HUF",
        "vat": 27, "trust": 96, "reviews": 19400, "badge": "Árukereső Megbízható Bolt",
        "defaultShipping": 6990, "smallShipping": 1990, "pickupFree": True,
        "pickupNote": "Budapesti átvétel / országos futár",
        "warranty": "Hivatalos gyári garancia",
        "homeUrl": "https://www.digitalko.hu/", "searchUrl": "https://www.digitalko.hu/kereses/?kereses="
    },
    {
        "id": "markabolt_hu", "name": "Márkabolt.hu", "country": "HU", "currency": "HUF",
        "vat": 27, "trust": 98, "reviews": 18400, "badge": "Kiemelt márkapartner (98%)",
        "defaultShipping": 4990, "smallShipping": 1990, "pickupFree": True,
        "pickupNote": "Bemutatótermek + saját szállítás",
        "warranty": "Hivatalos AEG/Electrolux/Liebherr/Bosch garancia",
        "homeUrl": "https://www.markabolt.hu/", "searchUrl": "https://www.markabolt.hu/kereses?search="
    },
    {
        "id": "trikolor_hu", "name": "Trikolor.hu", "country": "HU", "currency": "HUF",
        "vat": 27, "trust": 98, "reviews": 7215, "badge": "Nagygép szakáruház (98%)",
        "defaultShipping": 4990, "smallShipping": 1990, "pickupFree": False,
        "pickupNote": "Országos szakfutár + beüzemelés opció",
        "warranty": "Hivatalos márkaszerviz garancia",
        "homeUrl": "https://www.trikolor.hu/", "searchUrl": "https://www.trikolor.hu/shop_search.php?search="
    },
    {
        "id": "fourhome_hu", "name": "4home.hu", "country": "HU", "currency": "HUF",
        "vat": 27, "trust": 96, "reviews": 31500, "badge": "Árukereső Megbízható · Kisgépek",
        "defaultShipping": 1990, "smallShipping": 1490, "pickupFree": False,
        "pickupNote": "Csomagpont / házhozszállítás (gyakran ingyenes)",
        "warranty": "2–3 év hivatalos jótállás",
        "homeUrl": "https://www.4home.hu/", "searchUrl": "https://www.4home.hu/kereses/?q="
    },
    {
        "id": "andreashop_sk", "name": "AndreaShop.sk", "country": "SK", "currency": "EUR",
        "vat": 23, "trust": 98, "reviews": 26700, "badge": "Heureka Overené 98% · Magyar ügyfélszolgálat",
        "defaultShipping": 19, "smallShipping": 5, "pickupFree": True,
        "pickupNote": "Dunaszerdahely / Šaľa / Pozsony (határ közelben!)",
        "warranty": "EU gyári garancia + magyar ügyintézés",
        "homeUrl": "https://www.andreashop.sk/", "searchUrl": "https://www.andreashop.sk/vyhladavanie?q="
    },
    {
        "id": "espotrebice_sk", "name": "e-spotrebice.sk", "country": "SK", "currency": "EUR",
        "vat": 23, "trust": 97, "reviews": 4207, "badge": "Heureka 4,8★ · Nagygép szakáruház",
        "defaultShipping": 15, "smallShipping": 5, "pickupFree": True,
        "pickupNote": "Szlovákiai ingyenes szállítás sok modellre / átvétel",
        "warranty": "Hivatalos EU gyártói jótállás",
        "homeUrl": "https://www.e-spotrebice.sk/", "searchUrl": "https://www.e-spotrebice.sk/vyhladavanie?search_query="
    },
    {
        "id": "tekra_sk", "name": "Tekra.sk", "country": "SK", "currency": "EUR",
        "vat": 23, "trust": 96, "reviews": 2751, "badge": "Heureka 4,7★ · Overené zákazníkmi",
        "defaultShipping": 16, "smallShipping": 5, "pickupFree": True,
        "pickupNote": "Szlovákia-szerte futár / átvételi pont",
        "warranty": "Hivatalos EU gyártói jótállás",
        "homeUrl": "https://www.tekra.sk/", "searchUrl": "https://www.tekra.sk/vyhladavanie/?string="
    },
    {
        "id": "datacomp_sk", "name": "Datacomp.sk", "country": "SK", "currency": "EUR",
        "vat": 23, "trust": 96, "reviews": 38900, "badge": "Heureka Overené · Kassa & Pozsony",
        "defaultShipping": 18, "smallShipping": 5, "pickupFree": True,
        "pickupNote": "Kassa / Pozsony / Eperjes (Kelet-HU közelben!)",
        "warranty": "Hivatalos SK/EU szervizgarancia",
        "homeUrl": "https://www.datacomp.sk/", "searchUrl": "https://www.datacomp.sk/search.asp?stiid=&search="
    },
    {
        "id": "fourhome_sk", "name": "4home.sk", "country": "SK", "currency": "EUR",
        "vat": 23, "trust": 97, "reviews": 44200, "badge": "Heureka Overené · Kisgépek SK",
        "defaultShipping": 5, "smallShipping": 4, "pickupFree": False,
        "pickupNote": "Packeta / SK futár (gyakran ingyenes)",
        "warranty": "EU 24 hónap garancia",
        "homeUrl": "https://www.4home.sk/", "searchUrl": "https://www.4home.sk/vyhladavanie/?q="
    },
]

STORE_BY_ID = {s["id"]: s for s in STORES}

# Canonical categories
LARGE_CATS = {"mosogep", "szaritogep", "huto", "fagyaszto", "mosogatogep", "suto", "fozolap", "tuzhely", "paraelszivo"}
SMALL_CATS = {"mikro", "robotporszivo", "porszivo", "kavefozo", "airfryer", "lezernyomtato"}

MIN_PRICE_HUF = {
    "mosogep": 65000, "szaritogep": 85000, "huto": 55000, "fagyaszto": 55000,
    "mosogatogep": 75000, "suto": 55000, "fozolap": 38000, "tuzhely": 70000,
    "paraelszivo": 22000, "mikro": 18000, "robotporszivo": 35000, "porszivo": 18000,
    "kavefozo": 22000, "airfryer": 15000, "lezernyomtato": 25000
}

EXCLUDE_KEYWORDS = [
    "tartozék", "tartozek", "kiegészítő", "kiegeszito", "szűrő", "szuro", "filter",
    "porzsák", "porzsak", "vreck", "sáčky", "sacky", "vízkőoldó", "vizkooldo",
    "odvápň", "odvapn", "tisztító", "tisztito", "čistič", "cistic", "tablett",
    "kapszul", "kapsul", "összeépítő", "osszeepito", "medzikus", "tömlő", "tomlo",
    "hadic", "cső", "alkatrész", "alkatresz", "príslušenstvo", "prislusenstvo",
    "náhradn", "nahradn", "kefe", "kefék", "mop ", "rongy", "kendő", "tepsi",
    "rács", "sütősín", "teleszkópos sín", "szén ", "aktívszén", "aktív szén",
    "pótalkatrész", "tömítés", "fúvóka", "szívófej", "csatlakozó", "adapter",
    "tejhabosító", "zacc", "kiütő", "tamper", "pohár", "bögre", "kávébab",
    "szemes kávé", "őrölt kávé", "kávékapszula", "podložk", "tlmiace", "výfukov",
    "vložk", "náplň", "sada ", "készlet ", "csomag ", "szett ", "set ", " + ",
    "kotyogós", "french press", "dugattyús", "moka ", "daráló", "kávédaráló",
    "kávéőrlő", "mlynček", "mlyncek", "vízforraló", "kanvic", "kenyérpirító",
    "hriankovač", "turmix", "botmixer", "vasaló", "žehličk", "főzőedény",
    "serpenyő", "lábas", "sütőpapír", "szilikon", "forma ", "kosár ",
    "autóhűtő", "autochladničk", "hűtőtáska", "borhűtő", "vinoték", "minibár",
    "fűtő", "ventilátor", "párásító", "párátlanító", "légtisztító",
    "fűnyíró", "kosačk", "lombszívó", "fukár", "hamuporszívó", "ipari porszívó",
    "ablaktisztító", "gőztisztító", "takarítógép", "szőnyegtisztító"
]

KNOWN_BRANDS = [
    ("De'Longhi", ["de'longhi", "delonghi", "de longhi"]),
    ("Bosch", ["bosch"]),
    ("Siemens", ["siemens"]),
    ("AEG", ["aeg"]),
    ("Electrolux", ["electrolux"]),
    ("LG", ["lg"]),
    ("Samsung", ["samsung"]),
    ("Whirlpool", ["whirlpool"]),
    ("Beko", ["beko"]),
    ("Gorenje", ["gorenje"]),
    ("Hisense", ["hisense"]),
    ("Haier", ["haier"]),
    ("Candy", ["candy"]),
    ("Hoover", ["hoover"]),
    ("Miele", ["miele"]),
    ("Liebherr", ["liebherr"]),
    ("Indesit", ["indesit"]),
    ("Zanussi", ["zanussi"]),
    ("Amica", ["amica"]),
    ("Mora", ["mora"]),
    ("Teka", ["teka"]),
    ("Philco", ["philco"]),
    ("Concept", ["concept"]),
    ("ECG", ["ecg"]),
    ("Sencor", ["sencor"]),
    ("ETA", ["eta"]),
    ("Philips", ["philips"]),
    ("Krups", ["krups"]),
    ("Saeco", ["saeco"]),
    ("Jura", ["jura"]),
    ("Nivona", ["nivona"]),
    ("Melitta", ["melitta"]),
    ("Sage", ["sage"]),
    ("Dyson", ["dyson"]),
    ("Roborock", ["roborock"]),
    ("Dreame", ["dreame"]),
    ("Xiaomi", ["xiaomi", "mi robot"]),
    ("Rowenta", ["rowenta"]),
    ("Tefal", ["tefal"]),
    ("Ninja", ["ninja"]),
    ("Cosori", ["cosori"]),
    ("Klarstein", ["klarstein"]),
    ("Sharp", ["sharp"]),
    ("TCL", ["tcl"]),
    ("Midea", ["midea"]),
    ("Heinner", ["heinner"]),
    ("Faber", ["faber"]),
    ("Elica", ["elica"]),
    ("Franke", ["franke"]),
    ("Cata", ["cata"]),
    ("Smeg", ["smeg"]),
    ("Nodor", ["nodor"]),
    ("Evido", ["evido"]),
    ("Tesla", ["tesla"]),
    ("Bauknecht", ["bauknecht"]),
    ("iRobot", ["irobot", "roomba"]),
    ("Ecovacs", ["ecovacs", "deebot"]),
    ("Kärcher", ["kärcher", "karcher"]),
    ("Shark", ["shark"]),
    ("Cecotec", ["cecotec"]),
    ("Severin", ["severin"]),
    ("Ariete", ["ariete"]),
    ("G3Ferrari", ["g3ferrari"]),
    ("Navon", ["navon"]),
    ("Dyras", ["dyras"]),
    ("Orava", ["orava"]),
    ("Hyundai", ["hyundai"]),
    ("Rohnson", ["rohnson"]),
    ("Lauben", ["lauben"]),
    ("Siguro", ["siguro"]),
    ("Hotpoint", ["hotpoint"]),
    ("Nespresso", ["nespresso"]),
    ("Tchibo", ["tchibo"]),
    ("SMEG", ["smeg"]),
    ("Russell Hobbs", ["russell hobbs"]),
    ("Kenwood", ["kenwood"]),
    ("KitchenAid", ["kitchenaid"]),
    ("Braun", ["braun"]),
    ("Hausmeister", ["hausmeister"]),
    ("Orion", ["orion"]),
    ("Goddess", ["goddess"]),
    ("Romo", ["romo"]),
    ("Vestfrost", ["vestfrost"]),
    ("Fagor", ["fagor"]),
    ("Lord", ["lord"]),
    ("Eufy", ["eufy"]),
    ("Tapo", ["tapo"]),
    ("Ezviz", ["ezviz"]),
    ("Bissell", ["bissell"]),
    ("Jimmy", ["jimmy"]),
    ("Tineco", ["tineco"]),
    ("Thomas", ["thomas"]),
    ("Zelmer", ["zelmer"]),
    ("Hanseatic", ["hanseatic"]),
    ("Gaggia", ["gaggia"]),
    ("Bialetti", ["bialetti"]),
    ("MPM", ["mpm"]),
    ("Mova", ["mova"]),
    ("Guzzanti", ["guzzanti"]),
    ("Szarvasi", ["szarvasi"]),
    ("Girmi", ["girmi"]),
    ("Niceboy", ["niceboy"]),
    ("Narwal", ["narwal"]),
    ("Aeno", ["aeno"]),
    ("Dr.Coffee", ["dr.coffee", "dr coffee"]),
    ("Bravo", ["bravo"]),
    ("Fieldmann", ["fieldmann"]),
    ("Trevi", ["trevi"]),
    ("Konica Minolta", ["konica minolta", "konica-minolta"]),
    ("Brother", ["brother"]),
    ("Canon", ["canon"]),
    ("Xerox", ["xerox"]),
    ("Kyocera", ["kyocera"]),
    ("Pantum", ["pantum"]),
    ("Lexmark", ["lexmark"]),
    ("Epson", ["epson"]),
    ("Ricoh", ["ricoh"]),
    ("OKI", ["oki"]),
    ("HP", ["hewlett-packard", "hewlett packard", "hp"]),
]

BRAND_LOOKUP = []
for canon, aliases in KNOWN_BRANDS:
    for a in aliases:
        BRAND_LOOKUP.append((a, canon))
BRAND_LOOKUP.sort(key=lambda x: -len(x[0]))


def clean_text(s):
    if not s:
        return ""
    return re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()


def parse_price(txt, currency="HUF"):
    if not txt:
        return None
    txt = txt.replace("\xa0", " ").strip()
    if currency == "EUR":
        # e.g. "1 234,50 €" or "510.20" or "319,00"
        m = re.search(r"(\d[\d\s]*[.,]\d{1,2}|\d[\d\s]*)", txt)
        if not m:
            return None
        num = m.group(1).replace(" ", "")
        if "," in num and "." in num:
            num = num.replace(".", "").replace(",", ".")
        elif "," in num:
            num = num.replace(",", ".")
        try:
            val = float(num)
            return round(val, 2) if val > 0 else None
        except ValueError:
            return None
    else:
        # HUF: e.g. "194 999 Ft" or "193.060 Ft" or "89998.9945"
        m = re.search(r"(\d[\d\s.]*(?:,\d+)?)", txt)
        if not m:
            return None
        raw = m.group(1).strip()
        # Handle float from schema.org content like "89998.9945"
        if re.match(r"^\d+\.\d{1,4}$", raw) and len(raw.split(".")[1]) != 3:
            try:
                val = round(float(raw))
                return val if val > 0 else None
            except ValueError:
                return None
        # Otherwise dots/spaces are thousands separators
        cleaned = raw.split(",")[0].replace(" ", "").replace(".", "")
        try:
            val = int(cleaned)
            return val if val > 0 else None
        except ValueError:
            return None


def detect_brand(title, hint_brand=""):
    if hint_brand:
        hb = hint_brand.strip().lower()
        for alias, canon in BRAND_LOOKUP:
            if hb == alias:
                return canon
            if len(alias) <= 3:
                if re.search(r"(?:^|[\s\-/,(])" + re.escape(alias) + r"(?:$|[\s\-/,)])", " " + hb + " "):
                    return canon
            elif alias in hb:
                return canon
    low = " " + title.lower() + " "
    for alias, canon in BRAND_LOOKUP:
        if re.search(r"(?:^|[\s\-/,(])" + re.escape(alias) + r"(?:$|[\s\-/,)])", low):
            return canon
    return ""


def strip_promo_noise(title):
    # Remove "+ kupóny...", "+ ajándék...", "+ darček..."
    t = re.sub(r"\+\s*(?:kupón|kupon|ajándék|ajandek|darček|darcek|doprava|extra|cashback|garancia).*$", "", title, flags=re.I)
    t = re.sub(r"\s*-\s*(?:Automatická práčka|Spredu plnená práčka|Práčka|Sušička|Chladnička|Umývačka|Vstavaná rúra|Mikrovlnná rúra|Vysávač|Robotický vysávač|Kávovar|Espresso|Fritéza|Laserová multifunkčná tlačiareň|Laserová tlačiareň|Multifunkčná tlačiareň|Tlačiareň).*$", "", t, flags=re.I)
    return clean_text(t)


STOP_TOKENS = {
    "A", "B", "C", "D", "E", "F", "G", "A+", "A++", "A+++", "2IN1", "3IN1", "4IN1", "5IN1", "6IN1",
    "3D", "4D", "6TH", "WIFI", "WI-FI", "LED", "LCD", "TFT", "XXL", "XL", "SLIM", "PRO", "MAX", "PLUS",
    "MINI", "LITE", "NEO", "ECO", "EVO", "AIR", "NEW", "TOP", "SET", "EU", "HU", "SK", "CZ", "CE",
    "INOX", "WHITE", "BLACK", "SILVER", "GREY", "GRAY", "DARK", "BEIGE", "RED", "BLUE", "GOLD", "TITAN",
    "SERIE2", "SERIE4", "SERIE6", "SERIE8", "SERIES2", "SERIES4", "SERIES6", "SERIES8",
    "1000", "1200", "1400", "1500", "1600", "2023", "2024", "2025", "2026", "2027",
    "NOFROST", "TOTALNOFROST", "STEAM", "DIRECTDRIVE", "INVERTER", "SENSICARE", "PROSENSE",
    "MAGNIFICA", "DINAMICA", "PERFECTA", "ELETTA", "LATTEGO", "AIRFRYER", "DUAL", "BASKET",
    "UNLIMITED", "DETECT", "ABSOLUTE", "COMPLETE", "COMPACT", "SILENCE", "POWER", "TURBO",
    "FLEX", "SMART", "HOME", "CONNECT", "CARE", "CLEAN", "FRESH", "DRY", "WASH", "SENSE",
    "100", "200", "300", "400", "500", "600", "700", "800", "900",
    "1000W", "1200W", "1400W", "1500W", "1600W", "1800W", "2000W", "2200W", "2400W", "2750W",
    "6KG", "7KG", "8KG", "9KG", "10KG", "11KG", "12KG", "45CM", "50CM", "55CM", "60CM", "70CM", "80CM", "90CM",
    "15BAR", "19BAR", "20BAR", "18V", "21V", "25V", "60L", "65L", "70L", "71L", "72L", "77L",
    "0W", "1400RPM", "1200RPM", "1000RPM", "5G", "20L", "25L", "30L", "230V", "50HZ",
    "6000", "7000", "8000", "9000", "3000", "5000", "2000", "4000",
    "A3", "A4", "A5", "USB", "USB2", "USB3", "LAN", "ADF", "MFP", "SFP", "PCL", "PCL6", "PS3",
    "RAM", "DPI", "PPM", "1GB", "2GB", "4GB", "64MB", "128MB", "256MB", "512MB", "1024MB",
    "DUPLEX", "MONO", "COLOR", "COLOUR", "LASER", "LASERJET", "ISENSYS", "ECOSYS",
    "VERSALINK", "WORKCENTRE", "PHASER", "BIZHUB", "XPRESS", "AIRPRINT", "ALLINONE",
}


def extract_mpn(title, brand="", sku_hint=""):
    """Extract normalized manufacturer model code (MPN) for accurate cross-store matching."""
    import sys
    _here = str(Path(__file__).resolve().parent)
    if _here not in sys.path:
        sys.path.insert(0, _here)
    import product_matcher as pm
    if brand in pm.PRINTER_BRANDS or (
        brand == "Samsung" and re.search(r"laser|lézer|lezer|xpress|nyomtat|tlač", title or "", re.I)
    ):
        pm_code = pm._extract_printer_model(title, brand)
        if pm_code:
            return canonicalize_mpn(pm_code, brand)

    if sku_hint:
        s = re.sub(r"[^A-Za-z0-9]", "", sku_hint).upper()
        if len(s) >= 5 and re.search(r"[A-Z]", s) and re.search(r"\d", s):
            return canonicalize_mpn(s, brand)

    t = strip_promo_noise(title)

    # Brand-specific precision patterns (Liebherr spaced codes, Whirlpool/Mora 2-token codes, Elica series)
    if brand == "Liebherr":
        ml = re.search(r"\b([A-Za-z]{2,8})\s+(\d{3,4}[A-Za-z0-9]*)\b", t)
        if ml and ml.group(1).lower() not in {"liebherr", "serie", "series", "no", "frost", "plus", "prime", "pure", "peak", "biofresh"}:
            return (ml.group(1) + ml.group(2)).upper()
    elif brand == "Whirlpool":
        mw = re.search(r"\b(WHC\d{2}|WHK\d{2}|WL|WS|WB|WVH|WBO|WIO|WIC|WFO|WSIO|FFB|TDLR|FFT|AKZ9?|OMR\d{2}|WOI\d{2})\s+([A-Z0-9]{3,7})(?:\s+([A-Z0-9]{1,3}))?\b", t, re.I)
        if mw:
            parts = [mw.group(1), mw.group(2)]
            if mw.group(3) and mw.group(3).upper() in {"NE", "AL", "BL", "IX", "WH", "P", "S", "B", "F", "NB", "BM", "BF", "CS", "EU", "EE"}:
                parts.append(mw.group(3))
            code = re.sub(r"[^A-Z0-9]", "", "".join(parts).upper())
            if len(code) >= 6:
                return code
    elif brand == "Mora":
        mm = re.search(r"\b(IM|SM|VM|VDIT|VDP|VT|VTS|OP|OT|OK|K|I|P|C|E|M)\s*([0-9]{3,4}[A-Z0-9]{0,4})\b", t, re.I)
        if mm:
            code = (mm.group(1) + mm.group(2)).upper()
            if len(code) >= 5:
                return code
    elif brand == "Elica":
        me = re.search(r"\b([A-Z]+(?:\s+\d{2})?)\s+(GRIX|BL|WH|IX|A|F)[/ -]?([A-Z0-9/]{2,8})\b", t, re.I)
        if me:
            return re.sub(r"[^A-Z0-9]", "", (me.group(1) + me.group(2) + me.group(3)).upper())

    # First check compound model codes with prefix + number
    compound_pats = [
        r"\b(ECAM|EP|HD|NA|ETAM|ESAM|EA|EX|RI|SM|TQ|TE|TI|TW|TF|CM|CE|EC|EM|KG|KD|KS|FN|GN|CN|CBN|KGN|KGE|KGV|KIN|KIV|KIL|GSA|GSN|GIN|WGG|WGB|WGJ|WGN|WGA|WAN|WAJ|WAU|WQG|WTH|WTR|WTX|WQB|SMV|SMS|SMI|SPV|SPS|SPI|HBG|HBA|HBF|HBJ|HRG|HSG|PUE|PUJ|PIE|PIF|PVS|PXE|PXX|BCS|BBS|BGL|BGB|BGS|BCH|MUM|MUMS|LFR|LF\d|LTR|L6|L7|L8|L9|LR\d|EW\d|EE\d|EE[A-Z]|ES[A-Z]|EO[A-Z]|EI[A-Z]|EK[A-Z]|ET[A-Z]|EN[A-Z]|LN[A-Z]|LY[A-Z]|LX[A-Z]|TR\d|T\d|WW\d|WD\d|DV\d|RB\d|RL\d|RS\d|BRB\d|DW\d|NV\d|NQ\d|NZ\d|VS\d|VR\d|F\d[A-Z]|GBB\d|GBP\d|GBV\d|GSJ\d|GSX\d|RH\d|RC\d|DF\d|DB\d|BM\d|B\d[A-Z]|WUE|WUE\d|WTV|WTE|B3W|B5W|B3T|B5T|B3R|RCNA|RCSA|BCHA|BCNA|BDIN|BDFN|BBIM|BBIE|HII|WN[A-Z]|W\d[A-Z]|WP[A-Z]|NRK|RK\d|RF\d|NRS|GV\d|GS\d|BOS\d|BOP\d|BO\d|IT\d|GI\d|WH\d|WF\d|WD\d|RB\d|RQ\d|RS\d|RT\d|HV\d|HS\d|BI\d|BSA|FFB|WFO|WIO|WIC|WSIO|WFC|WFE|TDLR|FFT|W7|W8|W9|WHC|WHK|W5|AKZ|AKP|OMR|WOI|CST|CS\d|RO\d|RO4|CSS|EY\d|RP\d|BR\d|CCE|CCT|CF\d|CDPN|CDI|CI\d|CDIN|CFBD|H\dW|HW\d|HD\d|HDP|H3W|H3D|H5|HF\d|V\d{1,2}|AF\d{3}|SL\d{3}|OL\d{3}|QREVO|S\d+|L\d{2}S|X\d{2}|Z\d{2}|E\d{2})\s*[-./]?\s*([A-Z0-9][A-Z0-9./-]{2,14})\b"
    ]
    for pat in compound_pats:
        for m in re.finditer(pat, t, re.I):
            cand = (m.group(1) + m.group(2)).upper()
            cand_clean = re.sub(r"[^A-Z0-9]", "", cand)
            if len(cand_clean) >= 5 and cand_clean not in STOP_TOKENS and re.search(r"[A-Z]", cand_clean) and re.search(r"\d", cand_clean):
                # Avoid grabbing measurement strings like "60CM"
                if not re.match(r"^\d+(?:KG|CM|MM|DB|RPM|KW|KWH|W|L|ML|BAR|V|HZ|MIN|PA|AW)$", cand_clean):
                    return canonicalize_mpn(cand_clean, brand)

    # Second pass: scan individual tokens for strong alphanumeric MPNs
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9./-]{3,22}", t)
    candidates = []
    for tok in tokens:
        norm = re.sub(r"[^A-Z0-9]", "", tok.upper())
        if len(norm) < 5 or norm in STOP_TOKENS:
            continue
        if not (re.search(r"[A-Z]", norm) and re.search(r"\d", norm)):
            continue
        if re.match(r"^\d+(?:KG|CM|MM|DB|RPM|KW|KWH|W|L|ML|BAR|V|HZ|MIN|PA|AW|TER|DB|PPM|DPI|MB|GB|STR)$", norm):
            continue
        if re.match(r"^(?:SERIE|SERIES|CLASS|OSZTALY|MODEL|GEN|TYPE|VER)\d+$", norm):
            continue
        # Score token by length and digit+letter richness
        score = len(norm) + (3 if len(re.findall(r"\d", norm)) >= 2 else 0) + (2 if len(re.findall(r"[A-Z]", norm)) >= 2 else 0)
        candidates.append((score, norm))

    if candidates:
        candidates.sort(key=lambda x: -x[0])
        return canonicalize_mpn(candidates[0][1], brand)

    # Third pass: well-known named small appliances without classic MPN (e.g. "Roborock Qrevo S Pro", "Dyson V12 Detect Slim Absolute")
    if brand in {"Roborock", "Dreame", "Dyson", "iRobot", "Ecovacs", "Xiaomi", "Ninja", "Cosori", "Shark", "Tineco"}:
        # Remove brand name and generic words
        slug = re.sub(re.escape(brand), "", t, flags=re.I)
        slug = re.sub(r"\b(robotporszívó|robotporszivo|állóporszívó|alloporszivo|porszívó|porszivo|robotický|vysávač|vysavac|tyčový|forrólevegős|sütő|air\s*fryer|fritéza|fekete|fehér|szürke|ezüst|black|white|grey|silver|čierna|biela|sivá)\b", "", slug, flags=re.I)
        words = [w.upper() for w in re.findall(r"[A-Za-z0-9]+", slug) if len(w) >= 1][:4]
        joined = "".join(words)
        if len(joined) >= 4:
            return joined

    return ""


def canonicalize_mpn(mpn, brand=""):
    """Strip pure regional/packaging suffixes via product_matcher so HU and SK models match accurately."""
    import sys
    _here = str(Path(__file__).resolve().parent)
    if _here not in sys.path:
        sys.path.insert(0, _here)
    import product_matcher as pm
    norm = pm.normalize_model(mpn, brand)
    return norm.upper() if norm else str(mpn or "").upper()


PRINTER_HARD_EXCLUDE = [
    "tintasugaras", "atrament", "inkjet", "inkoust", "pixma", "deskjet", "officejet",
    "envy", "smart tank", "smarttank", "ecotank", "megatank", "maxify", "workforce",
    "expression", "tankov", "tartályos", "tartalyos", "fotónyomtató", "fotonyomtato",
    "photo printer", "selphy", "zoemini", "sprocket", "címkenyomtató", "cimkenyomtato",
    "štítk", "stitk", "hőnyomtató", "honyomtato", "termotlač", "termotlac", "mátrix",
    "ihličk", "ihlick", "3d nyomtató", "3d tlačiareň", "3d tisk", "ploter", "plotter",
    "dobegység", "dobegyseg", "festékkazetta", "tintapatron", "fotópapír", "nyomtatópapír",
    "fuser", "beégető", "beegeto", "átviteli", "hulladéktartály", "zberná nádob",
    "care pack", "carepack", "servisné krytie", "rozšírenie záruk", "garancia kiterjeszt",
    "papírtálca", "papirtalca", "podávač papiera", "podavac papiera", "zásobník papiera",
    "állvány", "stojan", "görgő", "válec", "valec", "náplň", "napln", "cartridge",
    "utántöltő", "szalag", "kábel", "kabel", "nyomtatókábel", "bubon", "fotovalec",
]

LASER_POSITIVE_RE = re.compile(
    r"lézer|lezer|laser|laserjet|lasejet|i-sensys|isensys|ecosys|taskalfa|versalink|"
    r"workcentre|phaser|bizhub|pantum|xpress|proxpress|"
    r"\b(?:hl|dcp|mfc|fax)[\s-]*(?:l|b|1|2|5|6|8|9)\d{2,3}|\blbp[\s-]*\d{3,4}|"
    r"\bmf[\s-]*\d{3,4}|\bxerox\s+[bc]\d{3}|\blexmark\s+(?:b|mb|c|mc|ms|mx|cs|cx)\d{3,4}|"
    r"\boki\s+(?:b|mb|c|mc|es)\d{3,4}|\bricoh\s+(?:sp|im|p|m)",
    re.I,
)


def is_valid_laser_printer(title, price_huf, from_mixed_cat=False):
    """Strict laser/LED printer filter rejecting inkjets, photo/3D/label printers, toners, and parts."""
    if not title or price_huf < MIN_PRICE_HUF["lezernyomtato"] or price_huf > 3500000:
        return False
    low = " " + title.lower() + " "
    for kw in PRINTER_HARD_EXCLUDE:
        if kw in low:
            return False
    # Reject Brother inkjet lines (DCP-T, MFC-T, DCP-J, MFC-J) & Epson EcoTank / dot-matrix lines
    if re.search(r"\b(?:dcp|mfc)[\s-]*[tj]\d", low):
        return False
    if "epson" in low and re.search(r"\b(?:l|et|fx|lq|lx|plq|tm)[\s-]*\d{2,4}", low):
        return False
    # Reject incomplete copier chassis kits
    if any(k in low for k in ("nutné doplnit", "inicializační kit", "inicializacni kit")):
        return False
    # Reject standalone toner / drum / ribbon listings, while allowing printer descriptions noting starter toner
    if re.search(r"\b(?:toner|tonery|drum|kazetta|patron|tinta)\b", low):
        is_starter_mention = bool(re.search(r"start\.?\s*toner|kezdő\s*toner|tonerrel|vč\.\s*toner|s\s*toner", low))
        if not is_starter_mention:
            return False
    # Reject standalone scanners or accessories
    if re.search(r"\b(?:szkenner|skener|scanner)\b", low) and not re.search(r"multifunkc|mfp|nyomtató|tlačiareň|tiskárna|dcp|mfc", low):
        return False
    # Reject Olcsóbbat banner cards if any slip through
    if re.match(r"^\s*(?:legnépszerűbb|legolcsóbb|legújabb|legjobbra értékelt)\b", low):
        return False
    if from_mixed_cat and not LASER_POSITIVE_RE.search(title):
        return False
    return True


def is_accessory_or_junk(title, category, price_huf):
    if category == "lezernyomtato":
        return not is_valid_laser_printer(title, price_huf, from_mixed_cat=False)
    low = " " + title.lower() + " "
    for kw in EXCLUDE_KEYWORDS:
        if kw in low:
            # Exception: allow "airfryer" or "sütő" etc., already not in list; allow "szárító" not in list
            # Exception: allow "mosó-szárító" even if "+" not matched
            return True
    min_p = MIN_PRICE_HUF.get(category, 15000)
    if price_huf < min_p:
        return True
    if price_huf > 3500000:
        return True
    return False


def extract_energy(text):
    if not text:
        return ""
    m = re.search(r"(?:energiaosztály|energetická trieda|trieda|energia\s*osztály)[^A-G]{0,12}\b(A\+{1,3}|[A-G])\b", text, re.I)
    if m:
        return m.group(1).upper()
    return ""


def extract_specs_snippet(text, category):
    if not text:
        return []
    chips = []
    if category == "lezernyomtato":
        # Strip negated attribute phrases like "Wi-Fi: nincs", "Kétoldalas nyomtatás: nincs/kézi", "bez Wi-Fi"
        low = re.sub(
            r"(?:wi[\s-]*fi|duplex|kétoldalas(?:\s+nyomtatás)?|lan|ethernet)\s*[:=-]?\s*(?:nincs|nem|kézi|kezi|nie|no)\b|"
            r"\b(?:nincs|nélkül|bez)\s+(?:wi[\s-]*fi|duplex|lan)\b",
            " ",
            text.lower(),
        )
        is_color = bool(re.search(
            r"színes|szines|color|colour|farebn|barevn|\b[a-z0-9-]*\d{3,4}cd[wn]|\b[a-z0-9-]*\d{3,4}cw\b|\bc\d{3,4}\b|\b(?:cp|cm|cs|cx)\d{3,4}\b|"
            r"color\s+laserjet|laserjet\s+(?:150|178|179|3202|3302|4202|4302|2302)",
            low,
        ))
        chips.append("Színes" if is_color else "Mono")
        if re.search(
            r"multifunkc|all[\s-]*in[\s-]*one|3\s*in\s*1|4\s*in\s*1|\bmfp\b|\bdcp[\s-]*[lb\d]|\bmfc[\s-]*[lb\d]|"
            r"\bmf\d{3,4}|\b(?:mb|mc|mx|cx|cm|bm)\d{3,4}|\bma\d{4}|\bworkcentre\b|laserjet\s+(?:135|137|178|179|m140|m227|m234|m428|3102|3302|4102|4302|2302)",
            low,
        ):
            chips.append("Multifunkciós")
        if re.search(
            r"\bduplex\b|kétoldalas|ketoldalas|obojstran|oboustran|\b(?:hl|dcp|mfc|lbp|mf|m|p|b|c|ms|mx|cs|cx|pa|ma|sp)?[\s-]*[lb]?\d{3,4}(?:d|dn|dw|dwe|cdw|cdn|fdw|fdn|sdw|adw|adwe|dnw|dx)\b",
            low,
        ):
            chips.append("Duplex")
        if re.search(
            r"wi[\s-]*fi|wireless|vezeték nélküli|\b(?:hl|dcp|mfc|lbp|mf|m|p|b|c|ms|mx|cs|cx|pa|ma|sp)?[\s-]*[lb]?\d{3,4}(?:w|we|cw|dw|dwe|nw|fnw|cdw|fdw|sdw|adw|adwe|dnw)\b",
            low,
        ):
            chips.append("Wi-Fi")
        if re.search(
            r"\blan\b|ethernet|hálózati|\b(?:hl|dcp|mfc|lbp|mf|m|p|b|c|ms|mx|cs|cx|pa|ma|sp)?[\s-]*[lb]?\d{3,4}(?:n|dn|nw|fnw|cdn|fdn|dnw)\b",
            low,
        ):
            chips.append("LAN")
        m_ppm = re.search(r"\b([1-9]\d)\s*(?:ppm|lap/perc|oldal/perc|str\.?\s*/\s*min)\b", low)
        if m_ppm:
            chips.append(f"{m_ppm.group(1)} lap/perc")
        if re.search(r"\ba3\b", low):
            chips.append("A3")
        return chips[:5]

    # Capacity kg
    m = re.search(r"\b(\d{1,2}(?:[.,]\d)?)\s*kg\b", text, re.I)
    if m and category in {"mosogep", "szaritogep"}:
        chips.append(f"{m.group(1).replace('.', ',')} kg")
    # RPM
    m = re.search(r"\b(1[0246]00|800|900)\s*(?:ford|rpm|ot)", text, re.I)
    if m and category == "mosogep":
        chips.append(f"{m.group(1)} rpm")
    # Volume L
    m = re.search(r"\b(\d{2,3})\s*(?:l|liter|litrov)\b", text, re.I)
    if m and category in {"huto", "fagyaszto", "suto", "mikro", "airfryer"}:
        chips.append(f"{m.group(1)} L")
    # Place settings (teríték / súprav)
    m = re.search(r"\b(6|8|9|10|11|12|13|14|15|16)\s*(?:teríték|súprav|sad|étkészlet)", text, re.I)
    if m and category == "mosogatogep":
        chips.append(f"{m.group(1)} teríték")
    # Noise dB
    m = re.search(r"\b([3-8]\d)\s*dB\b", text, re.I)
    if m:
        chips.append(f"{m.group(1)} dB")
    # No Frost
    if re.search(r"no\s*frost", text, re.I):
        chips.append("No Frost")
    # Heat pump
    if re.search(r"hőszivattyú|tepelné čerpadlo|tepelným čerpadlom", text, re.I):
        chips.append("Hőszivattyús")
    # Built-in
    if re.search(r"beépíthető|vstavan|zabudovateľ", text, re.I):
        chips.append("Beépíthető")
    # Steam
    if re.search(r"gőz|parn", text, re.I) and category in {"mosogep", "szaritogep", "suto"}:
        chips.append("Gőzprogram")
    # Pyrolysis
    if re.search(r"pirolit|pyrol", text, re.I) and category == "suto":
        chips.append("Pirolitikus")
    # Induction
    if re.search(r"indukci|indukčn", text, re.I) and category in {"fozolap", "tuzhely"}:
        chips.append("Indukciós")
    # Inverter
    if re.search(r"inverter", text, re.I):
        chips.append("Inverter")
    return chips[:5]


def make_session():
    s = requests.Session()
    s.headers.update(HEADERS)
    return s


def safe_get(session, url, timeout=14, force_utf8=False):
    for attempt in range(2):
        try:
            r = session.get(url, timeout=timeout)
            if r.status_code == 200:
                if force_utf8:
                    r.encoding = "utf-8"
                return r.text
            if r.status_code in (404, 410):
                return ""
        except Exception:
            time.sleep(0.5)
    return ""


# =============================================================================
# STORE COLLECTORS (10 REAL HU & SK STORES)
# =============================================================================

def collect_euronics():
    """Euronics.hu — clean schema.org Product microdata, 36 items/page."""
    s = make_session()
    cats = [
        ("mosogep", "https://euronics.hu/haztartasi-nagygepek/mosogepek-c1594249", 8),
        ("szaritogep", "https://euronics.hu/haztartasi-nagygepek/szaritogepek-c1594323", 4),
        ("huto", "https://euronics.hu/haztartasi-nagygepek/hutoszekrenyek-c1594248", 8),
        ("huto", "https://euronics.hu/haztartasi-nagygepek/beepitheto-keszulekek/beepitheto-hutoszekreny-c1594420", 3),
        ("fagyaszto", "https://euronics.hu/haztartasi-nagygepek/fagyasztok-c1594262", 4),
        ("mosogatogep", "https://euronics.hu/haztartasi-nagygepek/szabadonallo-mosogatogepek-c1594389", 4),
        ("mosogatogep", "https://euronics.hu/haztartasi-nagygepek/beepitheto-keszulekek/beepitheto-mosogatogep-c1594421", 4),
        ("suto", "https://euronics.hu/haztartasi-nagygepek/beepitheto-keszulekek/beepitheto-suto-c1594503", 5),
        ("fozolap", "https://euronics.hu/haztartasi-nagygepek/beepitheto-keszulekek/fozolapok-c1594541", 5),
        ("tuzhely", "https://euronics.hu/haztartasi-nagygepek/tuzhelyek-c1594388", 4),
        ("paraelszivo", "https://euronics.hu/haztartasi-nagygepek/beepitheto-keszulekek/paraelszivok-c1594397", 4),
        ("mikro", "https://euronics.hu/haztartasi-nagygepek/mikrohullamu-sutok-c1594064", 4),
        ("mikro", "https://euronics.hu/haztartasi-nagygepek/beepitheto-keszulekek/beepitheto-mikrohullamu-suto-c1594504", 2),
        ("robotporszivo", "https://euronics.hu/haztartasi-kisgepek/porszivo-goztisztito/robotporszivo-c1594308", 4),
        ("porszivo", "https://euronics.hu/haztartasi-kisgepek/porszivo-goztisztito/kezi-porszivo-c1594287", 4),
        ("porszivo", "https://euronics.hu/haztartasi-kisgepek/porszivo-goztisztito/porzsak-nelkuli-porszivo-c1594067", 3),
        ("porszivo", "https://euronics.hu/haztartasi-kisgepek/porszivo-goztisztito/porzsakos-porszivo-c1594061", 3),
        ("kavefozo", "https://euronics.hu/haztartasi-kisgepek/kavezas/kavefozogepek-c1594056", 5),
        ("airfryer", "https://euronics.hu/haztartasi-kisgepek/sutes-fozes/airfryer-es-olajsuto-c1594255", 4),
        ("lezernyomtato", "https://euronics.hu/szamitastechnika-gamer/nyomtato-szkenner/lezernyomtato-c1594473", 4),
        ("lezernyomtato", "https://euronics.hu/szamitastechnika-gamer/nyomtato-szkenner/multifunkcios-nyomtato-c1594468", 5),
    ]
    items = []
    seen_urls = set()
    for cat, base_url, max_pages in cats:
        is_mixed_mfp = "multifunkcios-nyomtato" in base_url
        for page in range(1, max_pages + 1):
            url = base_url if page == 1 else f"{base_url}?page={page}"
            html = safe_get(s, url)
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select('[itemtype*="Product"]')
            if not cards:
                break
            added_on_page = 0
            for c in cards:
                u_el = c.select_one('meta[itemprop="url"]')
                a_el = c.select_one("a[href]")
                purl = (u_el.get("content") if u_el else None) or (a_el["href"] if a_el else "")
                if not purl or purl in seen_urls:
                    continue
                if purl.startswith("/"):
                    purl = "https://euronics.hu" + purl
                seen_urls.add(purl)

                nm_el = c.select_one('span[itemprop="name"]')
                name = clean_text(nm_el.get_text(" ", strip=True) if nm_el else "")
                if not name:
                    continue
                pr_el = c.select_one('[itemprop="price"]')
                price = parse_price((pr_el.get("content") if pr_el else "") or (pr_el.get_text(" ", strip=True) if pr_el else ""), "HUF")
                if not price:
                    continue
                if cat == "lezernyomtato" and not is_valid_laser_printer(name, price, from_mixed_cat=is_mixed_mfp):
                    continue

                br_el = c.select_one('[itemprop="brand"] meta[itemprop="name"]')
                brand = detect_brand(name, br_el.get("content", "") if br_el else "")
                desc_el = c.select_one('meta[itemprop="description"]')
                desc = clean_text(desc_el.get("content", "") if desc_el else "")
                rat_el = c.select_one('meta[itemprop="ratingValue"]')
                rev_el = c.select_one('meta[itemprop="reviewCount"]')

                # Detect old price from offers text
                off_el = c.select_one('[itemprop="offers"]')
                old_price = None
                if off_el:
                    p_matches = [parse_price(x, "HUF") for x in re.findall(r"\d[\d\s\xa0]*Ft", off_el.get_text(" ", strip=True))]
                    p_matches = [x for x in p_matches if x and x > price]
                    if p_matches:
                        old_price = max(p_matches)

                items.append({
                    "storeId": "euronics_hu", "category": cat, "name": name, "brand": brand,
                    "price": price, "oldPrice": old_price, "currency": "HUF", "url": purl,
                    "shipping": STORE_BY_ID["euronics_hu"]["smallShipping"] if cat in SMALL_CATS else STORE_BY_ID["euronics_hu"]["defaultShipping"],
                    "energy": extract_energy(desc + " " + c.get_text(" ", strip=True)),
                    "specsText": desc,
                    "rating": float(rat_el["content"]) if rat_el and rat_el.get("content") else None,
                    "reviews": int(rev_el["content"]) if rev_el and rev_el.get("content") and rev_el["content"].isdigit() else 0,
                    "inStock": True
                })
                added_on_page += 1
            if added_on_page == 0 or f"?page={page + 1}" not in html:
                break
            time.sleep(0.15)
    return items


def collect_markabolt():
    """Márkabolt.hu — ?&min=-1 loads entire category cleanly."""
    s = make_session()
    cats = [
        ("mosogep", "https://www.markabolt.hu/mosogep/?&min=-1"),
        ("szaritogep", "https://www.markabolt.hu/szaritogep/?&min=-1"),
        ("huto", "https://www.markabolt.hu/hutogep/?&min=-1"),
        ("mosogatogep", "https://www.markabolt.hu/mosogatogep/?&min=-1"),
        ("suto", "https://www.markabolt.hu/suto/?&min=-1"),
        ("fozolap", "https://www.markabolt.hu/fozolap/?&min=-1"),
        ("tuzhely", "https://www.markabolt.hu/tuzhely/?&min=-1"),
        ("paraelszivo", "https://www.markabolt.hu/paraelszivo/?&min=-1"),
        ("mikro", "https://www.markabolt.hu/mikrosuto/?&min=-1"),
        ("porszivo", "https://www.markabolt.hu/porszivo/?&min=-1"),
        ("kavefozo", "https://www.markabolt.hu/kavefozo/?&min=-1"),
    ]
    items = []
    seen = set()
    for cat, url in cats:
        html = safe_get(s, url, timeout=20)
        if not html:
            continue
        soup = BeautifulSoup(html, "lxml")
        for c in soup.select(".productItem"):
            a = c.select_one("a.productItem__titleLink")
            if not a:
                continue
            purl = urllib.parse.urljoin("https://www.markabolt.hu/", a["href"])
            if purl in seen:
                continue
            seen.add(purl)

            h2 = c.select_one("h2")
            if not h2:
                continue
            war_el = h2.select_one(".productItem__warranty")
            war_txt = clean_text(war_el.get_text(" ", strip=True)) if war_el else ""
            if war_el:
                war_el.extract()
            name = clean_text(h2.get_text(" ", strip=True))
            pr_el = c.select_one(".priceActual")
            price = parse_price(pr_el.get_text(" ", strip=True) if pr_el else "", "HUF")
            if not price or not name:
                continue
            old_el = c.select_one(".priceDefault")
            old_price = parse_price(old_el.get_text(" ", strip=True) if old_el else "", "HUF")
            if old_price and old_price <= price:
                old_price = None
            en_el = c.select_one(".energyLabel")
            energy = clean_text(en_el.get_text(strip=True)).upper() if en_el else ""
            stock_txt = clean_text(c.select_one(".stockCart").get_text(" ", strip=True)) if c.select_one(".stockCart") else ""

            actual_cat = cat
            if cat == "huto" and re.search(r"fagyasztószekrény|fagyasztóláda", name, re.I):
                actual_cat = "fagyaszto"
            elif cat == "porszivo" and re.search(r"robot", name, re.I):
                actual_cat = "robotporszivo"

            items.append({
                "storeId": "markabolt_hu", "category": actual_cat, "name": name,
                "brand": detect_brand(name), "price": price, "oldPrice": old_price,
                "currency": "HUF", "url": purl,
                "shipping": STORE_BY_ID["markabolt_hu"]["smallShipping"] if actual_cat in SMALL_CATS else STORE_BY_ID["markabolt_hu"]["defaultShipping"],
                "energy": energy if energy in {"A+++", "A++", "A+", "A", "B", "C", "D", "E", "F", "G"} else "",
                "specsText": f"{name} {war_txt}",
                "warranty": war_txt,
                "inStock": "raktár" in stock_txt.lower() or "készlet" in stock_txt.lower() or True
            })
        time.sleep(0.15)
    return items


def collect_trikolor():
    """Trikolor.hu — article.js-product with exact data-sku!"""
    s = make_session()
    cats = [
        ("mosogep", "https://www.trikolor.hu/AEG-mosogep"),
        ("mosogep", "https://www.trikolor.hu/Bosch-mosogep"),
        ("mosogep", "https://www.trikolor.hu/Electrolux-mosogep"),
        ("mosogep", "https://www.trikolor.hu/AEG-moso-szaritogep"),
        ("mosogep", "https://www.trikolor.hu/Bosch-moso-szaritogep"),
        ("mosogep", "https://www.trikolor.hu/Electrolux-moso-szaritogep"),
        ("szaritogep", "https://www.trikolor.hu/AEG-szaritogep"),
        ("szaritogep", "https://www.trikolor.hu/Bosch-szaritogep"),
        ("szaritogep", "https://www.trikolor.hu/Electrolux-szaritogep"),
        ("huto", "https://www.trikolor.hu/Szabadonallo-kombinalt-hutok"),
        ("huto", "https://www.trikolor.hu/Beepitheto-kombinalt-hutok"),
        ("huto", "https://www.trikolor.hu/Szabadonallo-Hutoszekrenyek"),
        ("huto", "https://www.trikolor.hu/Beepitheto-Hutoszekrenyek"),
        ("huto", "https://www.trikolor.hu/No-Frost-hutok"),
        ("fagyaszto", "https://www.trikolor.hu/Szabadonallo-Fagyasztok"),
        ("fagyaszto", "https://www.trikolor.hu/Beepitheto-Fagyasztok"),
        ("mosogatogep", "https://www.trikolor.hu/spl/456603/Mosogatogepek"),
        ("mosogatogep", "https://www.trikolor.hu/IKEA-METOD-kompatibilis-mosogatogepek"),
        ("fozolap", "https://www.trikolor.hu/AEG-fozolapok"),
        ("fozolap", "https://www.trikolor.hu/Bosch-fozolapok"),
        ("fozolap", "https://www.trikolor.hu/Electrolux-fozolapok"),
        ("fozolap", "https://www.trikolor.hu/60-cm-es-fozolapok"),
        ("tuzhely", "https://www.trikolor.hu/spl/719857/Kombinalt-tuzhely"),
        ("tuzhely", "https://www.trikolor.hu/spl/714086/Elektromos-tuzhely"),
        ("suto", "https://www.trikolor.hu/spl/155666/Kompakt-suto"),
        ("mikro", "https://www.trikolor.hu/Beepitheto-Mikro"),
        ("mikro", "https://www.trikolor.hu/Szabadonallo-Mikro"),
        ("paraelszivo", "https://www.trikolor.hu/Teleszkopos-paraelszivok"),
        ("paraelszivo", "https://www.trikolor.hu/Fali-kurtos-paraelszivo"),
        ("paraelszivo", "https://www.trikolor.hu/Felso-szekrenybe-epitheto-paraelszivo"),
        ("robotporszivo", "https://www.trikolor.hu/Robotporszivok"),
        ("porszivo", "https://www.trikolor.hu/Vezetek-nelkuli-porszivok"),
        ("porszivo", "https://www.trikolor.hu/Porzsak-nelkuli-porszivok"),
        ("porszivo", "https://www.trikolor.hu/Porzsakos-porszivok"),
        ("kavefozo", "https://www.trikolor.hu/beepitheto_kavefozo"),
        ("airfryer", "https://www.trikolor.hu/airfryer"),
    ]
    items = []
    seen = set()
    for cat, base_url in cats:
        for page in range(1, 5):
            url = base_url if page == 1 else f"{base_url}?page={page}"
            html = safe_get(s, url)
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select("article.js-product")
            if not cards:
                break
            added = 0
            for c in cards:
                sku = clean_text(c.get("data-sku", ""))
                links = [a for a in c.select("a[href]") if a.get_text(strip=True)]
                if not links:
                    continue
                # Pick product title link (usually has longest text)
                a = max(links, key=lambda x: len(x.get_text(strip=True)))
                purl = a["href"]
                if purl.startswith("/"):
                    purl = "https://www.trikolor.hu" + purl
                if purl in seen:
                    continue
                seen.add(purl)
                name = clean_text(a.get_text(" ", strip=True))
                # Price
                pr_el = c.select_one(".product__price-sale .price-gross-format, .price-gross-format")
                price = parse_price(pr_el.get_text(" ", strip=True) if pr_el else "", "HUF")
                if not price or not name:
                    continue
                old_el = c.select_one(".product__price-base .price-gross-format, .price-old")
                old_price = parse_price(old_el.get_text(" ", strip=True) if old_el else "", "HUF")
                if old_price and old_price <= price:
                    old_price = None
                txt = c.get_text(" ", strip=True)
                items.append({
                    "storeId": "trikolor_hu", "category": cat, "name": name,
                    "brand": detect_brand(name), "skuHint": sku,
                    "price": price, "oldPrice": old_price, "currency": "HUF", "url": purl,
                    "shipping": STORE_BY_ID["trikolor_hu"]["smallShipping"] if cat in SMALL_CATS else STORE_BY_ID["trikolor_hu"]["defaultShipping"],
                    "energy": extract_energy(txt),
                    "specsText": name,
                    "inStock": "raktáron" in txt.lower()
                })
                added += 1
            if added == 0 or f"?page={page + 1}" not in html:
                break
            time.sleep(0.12)
    return items


def collect_digitalko():
    """Digitalko.hu — .tf_thumb cards across all major & small appliance umbrellas."""
    s = make_session()
    cats = [
        ("mosogep", "https://www.digitalko.hu/haztartas-otthon-kulter/mosogep-szaritogep/?nr=1&ossz_alkat", 10),
        ("huto", "https://www.digitalko.hu/konyhai-termekek/huto-fagyaszto-szabadonallo-osszes/?nr=1&ossz_alkat", 10),
        ("huto", "https://www.digitalko.hu/konyhai-termekek/huto-fagyaszto-beepitheto-osszes/?nr=1&ossz_alkat", 5),
        ("mosogatogep", "https://www.digitalko.hu/konyhai-termekek/mosogatogep-osszes/?nr=1&ossz_alkat", 8),
        ("suto", "https://www.digitalko.hu/konyhai-termekek/suto-fozolap-tuzhely-beepitheto-osszes/?nr=1&ossz_alkat", 8),
        ("tuzhely", "https://www.digitalko.hu/konyhai-termekek/suto-fozolap-tuzhely-szabadonallo-osszes/?nr=1&ossz_alkat", 5),
        ("mikro", "https://www.digitalko.hu/konyhai-termekek/mikrohullamu-suto-osszes/?nr=1&ossz_alkat", 4),
        ("paraelszivo", "https://www.digitalko.hu/konyhai-termekek/paraelszivo-osszes/?nr=1&ossz_alkat", 4),
        ("kavefozo", "https://www.digitalko.hu/konyhai-termekek/kavefozo-kaveorlo-kiegeszito-osszes/?nr=1&ossz_alkat", 6),
        ("porszivo", "https://www.digitalko.hu/haztartas-otthon-kulter/porszivo-takaritogep-osszes/?nr=1&ossz_alkat", 6),
        ("lezernyomtato", "https://www.digitalko.hu/iroda-es-szamitastechnika-nyomtato-osszes/lezer-nyomtato/?nr=1", 6),
        ("lezernyomtato", "https://www.digitalko.hu/iroda-es-szamitastechnika-nyomtato-osszes/multifunkcios-lezer-nyomtato/?nr=1", 6),
    ]
    items = []
    seen = set()
    for base_cat, first_url, max_pages in cats:
        next_url = first_url
        kat_id = None
        for page in range(1, max_pages + 1):
            html = safe_get(s, next_url)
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
                name = clean_text(h3.get_text(" ", strip=True)) if h3 else ""
                a = c.select_one('a[href^="/"]')
                if not name or not a:
                    continue
                purl = "https://www.digitalko.hu" + a["href"]
                if purl in seen:
                    continue
                seen.add(purl)

                tfj = c.select_one(".tfj")
                price_txt = tfj.get_text(" ", strip=True) if tfj else c.get_text(" ", strip=True)
                all_ft = [parse_price(x, "HUF") for x in re.findall(r"\d[\d\s.]+\s*Ft", price_txt)]
                all_ft = [x for x in all_ft if x and x >= 5000]
                if not all_ft:
                    continue
                price = min(all_ft)
                old_price = max(all_ft) if len(all_ft) > 1 and max(all_ft) > price else None

                # Shipping cost from .raktaron
                rak_el = c.select_one(".raktaron")
                rak_txt = rak_el.get_text(" ", strip=True) if rak_el else ""
                m_ship = re.search(r"Szállítási díj:\s*([\d.\s]+)\s*Ft", rak_txt, re.I)
                ship = parse_price(m_ship.group(1), "HUF") if m_ship else None

                en_img = c.select_one(".energiaosztaly img[alt]")
                energy = ""
                if en_img:
                    em = re.search(r":\s*(A\+{1,3}|[A-G])\b", en_img.get("alt", ""), re.I)
                    if em:
                        energy = em.group(1).upper()

                # Refine sub-category accurately
                low = name.lower()
                cat = base_cat
                if base_cat == "mosogep" and ("szárítógép" in low and "mosó" not in low):
                    cat = "szaritogep"
                elif base_cat == "huto" and ("fagyasztószekrény" in low or "fagyasztóláda" in low or "mélyhűtő" in low):
                    cat = "fagyaszto"
                elif base_cat == "suto" and ("főzőlap" in low or "indukciós" in low or "gázfőzőlap" in low or "kerámialap" in low) and "sütő" not in low:
                    cat = "fozolap"
                elif base_cat == "porszivo" and "robot" in low:
                    cat = "robotporszivo"

                items.append({
                    "storeId": "digitalko_hu", "category": cat, "name": name,
                    "brand": detect_brand(name), "price": price, "oldPrice": old_price,
                    "currency": "HUF", "url": purl,
                    "shipping": ship if ship is not None else (STORE_BY_ID["digitalko_hu"]["smallShipping"] if cat in SMALL_CATS else STORE_BY_ID["digitalko_hu"]["defaultShipping"]),
                    "energy": energy,
                    "specsText": name,
                    "inStock": "raktáron" in rak_txt.lower()
                })
                added += 1
            if added == 0 or not kat_id or f"oldal={page + 1}" not in html:
                break
            next_url = f"https://www.digitalko.hu/index.php?kat={kat_id}&nr=1&ossz_alkat=&order=nepszeru&irany=asc&limit=25&oldal={page + 1}&epo=25"
            time.sleep(0.12)
    return items


def collect_4home(country="HU"):
    """4home.hu / 4home.sk — small appliances with clean HU & SK direct parity."""
    s = make_session()
    is_hu = country == "HU"
    host = "https://www.4home.hu" if is_hu else "https://www.4home.sk"
    store_id = "fourhome_hu" if is_hu else "fourhome_sk"
    curr = "HUF" if is_hu else "EUR"

    cats = [
        ("kavefozo", f"{host}/kavefozok-es-eszpresszok/" if is_hu else f"{host}/kavovary-espressa/", 4),
        ("robotporszivo", f"{host}/robot-porszivok-1/" if is_hu else f"{host}/roboticke-vysavace/", 3),
        ("porszivo", f"{host}/porszivok-1/" if is_hu else f"{host}/akumulatorove-vysavace/", 4),
        ("mikro", f"{host}/mikrohullamu-sutok/" if is_hu else f"{host}/mikrovlnne-rury/", 3),
        ("airfryer", f"{host}/forrolevegos-sutok/" if is_hu else f"{host}/fritezy/", 4),
    ]
    items = []
    seen = set()
    for cat, base_url, max_pages in cats:
        for page in range(1, max_pages + 1):
            url = base_url if page == 1 else f"{base_url}?page={page}"
            html = safe_get(s, url)
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select(".products-list-item.product-thumbnail")
            if not cards:
                break
            added = 0
            for c in cards:
                a = c.select_one("a[href]")
                if not a:
                    continue
                purl = urllib.parse.urljoin(host, a["href"])
                if purl in seen:
                    continue
                seen.add(purl)
                # Extract clean title
                t_el = c.select_one(".product-title, h2, h3, a[title]")
                name = clean_text((t_el.get("title") or t_el.get_text(" ", strip=True)) if t_el else "")
                if not name or len(name) < 6:
                    # fallback to longest link text
                    links = [x.get_text(" ", strip=True) for x in c.select("a") if len(x.get_text(strip=True)) > 6]
                    name = clean_text(links[0]) if links else ""
                if not name:
                    continue
                txt = c.get_text(" ", strip=True)
                pat = r"\d[\d\s\xa0]*Ft" if is_hu else r"\d[\d\s\xa0]*[,.]\d{2}\s*€|\d[\d\s\xa0]*€"
                prices = [parse_price(x, curr) for x in re.findall(pat, txt)]
                prices = [x for x in prices if x]
                if not prices:
                    continue
                price = min(prices)
                old_price = max(prices) if len(prices) > 1 and max(prices) > price else None
                free_ship = ("ingyen" in txt.lower()) or ("zadarmo" in txt.lower())
                items.append({
                    "storeId": store_id, "category": cat, "name": name,
                    "brand": detect_brand(name), "price": price, "oldPrice": old_price,
                    "currency": curr, "url": purl,
                    "shipping": 0 if free_ship else STORE_BY_ID[store_id]["smallShipping"],
                    "energy": extract_energy(txt),
                    "specsText": name,
                    "inStock": ("raktáron" in txt.lower()) or ("skladom" in txt.lower())
                })
                added += 1
            if added == 0 or f"page={page + 1}" not in html:
                break
            time.sleep(0.15)
    return items


def collect_andreashop():
    """AndreaShop.sk — massive SK catalog (Dunaszerdahely, 98% Heureka) + live coupon tags."""
    s = make_session()
    cats = [
        ("mosogep", "https://www.andreashop.sk/pracky-c20036", 12),
        ("mosogep", "https://www.andreashop.sk/pracky-so-susickou-c761", 4),
        ("szaritogep", "https://www.andreashop.sk/susicky-c760", 6),
        ("huto", "https://www.andreashop.sk/chladnicky-kombinovane-c757", 10),
        ("huto", "https://www.andreashop.sk/zabudovatelne-kombinovane-chladnicky-c2762", 5),
        ("huto", "https://www.andreashop.sk/chladnicky-americke-c756", 4),
        ("huto", "https://www.andreashop.sk/chladnicky-jednodverove-c2763", 4),
        ("fagyaszto", "https://www.andreashop.sk/mraznicky-c2777", 5),
        ("mosogatogep", "https://www.andreashop.sk/umyvacky-riadu-c20053", 6),
        ("mosogatogep", "https://www.andreashop.sk/zabudovatelne-umyvacky-riadu-c20056", 6),
        ("suto", "https://www.andreashop.sk/rury-na-pecenie-c2770", 8),
        ("fozolap", "https://www.andreashop.sk/varne-dosky-c2772", 7),
        ("tuzhely", "https://www.andreashop.sk/sporaky-c2778", 5),
        ("paraelszivo", "https://www.andreashop.sk/digestory-c2774", 5),
        ("mikro", "https://www.andreashop.sk/mikrovlnne-rury-volne-stojace-c19234", 5),
        ("mikro", "https://www.andreashop.sk/mikrovlnne-rury-zabudovatelne-c19236", 3),
        ("robotporszivo", "https://www.andreashop.sk/roboticke-vysavace-c20565", 6),
        ("porszivo", "https://www.andreashop.sk/akumulatorove-vysavace-c2867", 6),
        ("porszivo", "https://www.andreashop.sk/bezsackove-vysavace-c2866", 4),
        ("kavefozo", "https://www.andreashop.sk/automaticke-kavovary-c20768", 6),
        ("kavefozo", "https://www.andreashop.sk/pakove-kavovary-c20769", 4),
        ("airfryer", "https://www.andreashop.sk/fritezy-c2885", 5),
        ("lezernyomtato", "https://www.andreashop.sk/laserove-ciernobiele-tlaciarne-c19265", 4),
        ("lezernyomtato", "https://www.andreashop.sk/laserove-farebne-tlaciarne-c19264", 4),
    ]
    items = []
    seen = set()
    for cat, base_url, max_pages in cats:
        for page in range(1, max_pages + 1):
            url = base_url if page == 1 else f"{base_url}?page={page}"
            html = safe_get(s, url)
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

                raw_name = clean_text(a.get("title") or a.get_text(" ", strip=True))
                has_coupon_tag = "kupón" in raw_name.lower() or "kupon" in raw_name.lower()
                name = strip_promo_noise(raw_name)
                if not name:
                    continue

                pr_el = c.select_one(".products__price--actual, .products__price__value")
                price = parse_price(pr_el.get_text(" ", strip=True) if pr_el else "", "EUR")
                if not price:
                    continue
                old_el = c.select_one(".products__price--old, .products__price--before, del")
                old_price = parse_price(old_el.get_text(" ", strip=True) if old_el else "", "EUR")
                if old_price and old_price <= price:
                    old_price = None

                desc_el = c.select_one(".products__desc")
                desc = clean_text(desc_el.get_text(" ", strip=True)) if desc_el else ""
                en_el = c.select_one(".product-energy__label")
                energy = clean_text(en_el.get_text(strip=True)).upper() if en_el else extract_energy(desc)
                avail_el = c.select_one(".products__availability__title")
                in_stock = bool(avail_el and ("in_stock" in (avail_el.get("class") or []) or "skladom" in avail_el.get_text().lower()))

                items.append({
                    "storeId": "andreashop_sk", "category": cat, "name": name,
                    "brand": detect_brand(name), "price": price, "oldPrice": old_price,
                    "currency": "EUR", "url": purl,
                    "shipping": STORE_BY_ID["andreashop_sk"]["smallShipping"] if cat in SMALL_CATS else STORE_BY_ID["andreashop_sk"]["defaultShipping"],
                    "energy": energy if energy in {"A+++", "A++", "A+", "A", "B", "C", "D", "E", "F", "G"} else "",
                    "specsText": desc,
                    "storePromo": "+ kupóny na ďalší nákup" if has_coupon_tag else "",
                    "inStock": in_stock
                })
                added += 1
            if added == 0 or f"?page={page + 1}" not in html:
                break
            time.sleep(0.12)
    return items


def collect_espotrebice():
    """e-spotrebice.sk — 4.8★ (4207 Heureka reviews), dedicated Slovak appliance retailer."""
    s = make_session()
    cats = [
        ("mosogep", "https://www.e-spotrebice.sk/112-pracky-s-prednym-plnenim", 8),
        ("mosogep", "https://www.e-spotrebice.sk/113-pracky-s-hornym-plnenim", 3),
        ("mosogep", "https://www.e-spotrebice.sk/94-pracky-so-susickou", 3),
        ("szaritogep", "https://www.e-spotrebice.sk/57-susicky", 5),
        ("huto", "https://www.e-spotrebice.sk/59-kombinovane-chladnicky", 8),
        ("huto", "https://www.e-spotrebice.sk/61-americke-chladnicky", 4),
        ("huto", "https://www.e-spotrebice.sk/58-chladnicky", 4),
        ("fagyaszto", "https://www.e-spotrebice.sk/64-mraznicky-skrinove", 4),
        ("fagyaszto", "https://www.e-spotrebice.sk/65-vstavane-mraznicky", 2),
        ("mosogatogep", "https://www.e-spotrebice.sk/16-umyvacky-riadu", 8),
        ("suto", "https://www.e-spotrebice.sk/10-vstavane-rury", 8),
        ("fozolap", "https://www.e-spotrebice.sk/12-indukcne-varne-dosky", 6),
        ("fozolap", "https://www.e-spotrebice.sk/13-sklokeramicke-varne-dosky", 3),
        ("fozolap", "https://www.e-spotrebice.sk/14-plynove-varne-dosky", 3),
        ("tuzhely", "https://www.e-spotrebice.sk/116-kombinovane-sporaky", 3),
        ("tuzhely", "https://www.e-spotrebice.sk/117-elektricke-sporaky", 3),
        ("paraelszivo", "https://www.e-spotrebice.sk/17-odsavace-par", 6),
        ("mikro", "https://www.e-spotrebice.sk/20-mikrovlnne-rury", 5),
        ("kavefozo", "https://www.e-spotrebice.sk/22-kavovary", 4),
    ]
    items = []
    seen = set()
    for cat, base_url, max_pages in cats:
        for page in range(1, max_pages + 1):
            url = base_url if page == 1 else f"{base_url}?p={page}"
            html = safe_get(s, url)
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            cards = soup.select('[itemtype*="Product"]')
            if not cards:
                break
            added = 0
            for c in cards:
                u_el = c.select_one('meta[itemprop="url"]') or c.select_one('a[itemprop="url"]')
                purl = (u_el.get("content") or u_el.get("href")) if u_el else ""
                if not purl or purl in seen:
                    continue
                seen.add(purl)
                nm_el = c.select_one('h5[itemprop="name"], [itemprop="name"]')
                name = clean_text(nm_el.get_text(" ", strip=True)) if nm_el else ""
                pr_el = c.select_one('[itemprop="price"]')
                price = parse_price((pr_el.get("content") if pr_el else "") or (pr_el.get_text(" ", strip=True) if pr_el else ""), "EUR")
                if not name or not price:
                    continue
                desc_el = c.select_one('[itemprop="description"]')
                desc = clean_text(desc_el.get_text(" ", strip=True)) if desc_el else ""
                off_txt = c.select_one('[itemprop="offers"]').get_text(" ", strip=True).lower() if c.select_one('[itemprop="offers"]') else ""
                free_ship = "doprava zdarma" in off_txt or "zadarmo" in off_txt

                items.append({
                    "storeId": "espotrebice_sk", "category": cat, "name": name,
                    "brand": detect_brand(name), "price": price, "oldPrice": None,
                    "currency": "EUR", "url": purl,
                    "shipping": 0 if free_ship else (STORE_BY_ID["espotrebice_sk"]["smallShipping"] if cat in SMALL_CATS else STORE_BY_ID["espotrebice_sk"]["defaultShipping"]),
                    "energy": extract_energy(desc),
                    "specsText": desc,
                    "inStock": True
                })
                added += 1
            if added == 0 or f"?p={page + 1}" not in html:
                break
            time.sleep(0.12)
    return items


def collect_tekra():
    """Tekra.sk — Shoptet 4.7★ (2751 Heureka reviews), 30 items/page."""
    s = make_session()
    cats = [
        ("mosogep", "https://www.tekra.sk/pracky/", 8),
        ("szaritogep", "https://www.tekra.sk/susicky-pradla/", 5),
        ("huto", "https://www.tekra.sk/chladnicky/", 8),
        ("fagyaszto", "https://www.tekra.sk/mraznicky/", 4),
        ("mosogatogep", "https://www.tekra.sk/umyvacky-riadu/", 6),
        ("suto", "https://www.tekra.sk/vstavane-rury/", 6),
        ("fozolap", "https://www.tekra.sk/varne-dosky/", 5),
        ("tuzhely", "https://www.tekra.sk/sporaky/", 4),
        ("paraelszivo", "https://www.tekra.sk/digestory/", 5),
        ("mikro", "https://www.tekra.sk/mikrovlnne-rury/", 4),
        ("porszivo", "https://www.tekra.sk/vysavace/", 5),
        ("kavefozo", "https://www.tekra.sk/kavovary/", 4),
        ("airfryer", "https://www.tekra.sk/fritezy/", 3),
        ("lezernyomtato", "https://www.tekra.sk/laserove-tlaciarne/", 6),
        ("lezernyomtato", "https://www.tekra.sk/farebne-laserove-tlaciarne/", 5),
        ("lezernyomtato", "https://www.tekra.sk/laserove-multifunkcie/", 6),
        ("lezernyomtato", "https://www.tekra.sk/farebne-laserove-multifunkcie/", 5),
    ]
    items = []
    seen = set()
    for cat, base_url, max_pages in cats:
        for page in range(1, max_pages + 1):
            url = base_url if page == 1 else f"{base_url}strana-{page}/"
            html = safe_get(s, url)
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
                name = clean_text(nm_el.get_text(" ", strip=True)) if nm_el else ""
                pr_el = c.select_one('[data-micro="price"], .price-final')
                price = parse_price((pr_el.get("content") if pr_el else "") or (pr_el.get_text(" ", strip=True) if pr_el else ""), "EUR")
                if not name or not price:
                    continue
                old_el = c.select_one(".price-standard")
                old_price = parse_price(old_el.get_text(" ", strip=True) if old_el else "", "EUR")
                if old_price and old_price <= price:
                    old_price = None
                txt = c.get_text(" ", strip=True)
                actual_cat = "robotporszivo" if (cat == "porszivo" and "robot" in name.lower()) else cat
                items.append({
                    "storeId": "tekra_sk", "category": actual_cat, "name": name,
                    "brand": detect_brand(name), "price": price, "oldPrice": old_price,
                    "currency": "EUR", "url": purl,
                    "shipping": STORE_BY_ID["tekra_sk"]["smallShipping"] if actual_cat in SMALL_CATS else STORE_BY_ID["tekra_sk"]["defaultShipping"],
                    "energy": extract_energy(txt),
                    "specsText": name,
                    "inStock": "skladom" in txt.lower()
                })
                added += 1
            if added == 0 or f"strana-{page + 1}/" not in html:
                break
            time.sleep(0.12)
    return items


def collect_datacomp():
    """Datacomp.sk — Košice/Bratislava major Slovak retailer, 37 items/page."""
    s = make_session()
    cats = [
        ("mosogep", "https://www.datacomp.sk/elektro-a-tv-velke-spotrebice-pracky_c5507.html", 6),
        ("szaritogep", "https://www.datacomp.sk/elektro-a-tv-velke-spotrebice-susicky-pradla_c5596.html", 4),
        ("huto", "https://www.datacomp.sk/elektro-a-tv-velke-spotrebice-chladnicky_c5965.html", 6),
        ("fagyaszto", "https://www.datacomp.sk/elektro-a-tv-velke-spotrebice-mraznicky_c6157.html", 3),
        ("mosogatogep", "https://www.datacomp.sk/elektro-a-tv-velke-spotrebice-umyvacky-riadu_c5598.html", 5),
        ("suto", "https://www.datacomp.sk/elektro-a-tv-velke-spotrebice-rury-a-varne-dosky_c5964.html", 5),
        ("tuzhely", "https://www.datacomp.sk/elektro-a-tv-velke-spotrebice-sporaky_c6025.html", 3),
        ("paraelszivo", "https://www.datacomp.sk/elektro-a-tv-velke-spotrebice-odsavace-par-digestory_c5984.html", 4),
        ("mikro", "https://www.datacomp.sk/elektro-a-tv-velke-spotrebice-mikrovlnne-rury_c3915.html", 4),
        ("porszivo", "https://www.datacomp.sk/elektro-a-tv-male-spotrebice-vysavace_c1511.html", 6),
        ("lezernyomtato", "https://www.datacomp.sk/tlaciarne-a-tonery-laserove-tlaciarne-ciernobiele_c326.html", 6),
        ("lezernyomtato", "https://www.datacomp.sk/tlaciarne-a-tonery-laserove-tlaciarne-farebne_c327.html", 5),
        ("lezernyomtato", "https://www.datacomp.sk/tlaciarne-a-tonery-multifunkcne-tlaciarne-laserove-multifunkcne_c325.html", 6),
    ]
    items = []
    seen = set()
    for base_cat, base_url, max_pages in cats:
        for page in range(1, max_pages + 1):
            url = base_url if page == 1 else f"{base_url}?page={page}"
            html = safe_get(s, url, force_utf8=True)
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
                name = clean_text(a.get_text(" ", strip=True))
                txt = c.get_text(" ", strip=True)
                prices = [parse_price(x, "EUR") for x in re.findall(r"\d[\d\s\xa0]*,\d{2}\s*€", txt)]
                prices = [x for x in prices if x]
                if not name or not prices:
                    continue
                price = min(prices)
                cat = base_cat
                low = name.lower()
                if base_cat == "suto" and ("varná doska" in low or "indukčná" in low or "plynová doska" in low) and "rúra" not in low:
                    cat = "fozolap"
                elif base_cat == "porszivo" and "robot" in low:
                    cat = "robotporszivo"

                items.append({
                    "storeId": "datacomp_sk", "category": cat, "name": name,
                    "brand": detect_brand(name), "price": price, "oldPrice": None,
                    "currency": "EUR", "url": purl,
                    "shipping": STORE_BY_ID["datacomp_sk"]["smallShipping"] if cat in SMALL_CATS else STORE_BY_ID["datacomp_sk"]["defaultShipping"],
                    "energy": extract_energy(txt),
                    "specsText": name,
                    "inStock": "skladom" in txt.lower()
                })
                added += 1
            if added == 0 or f"?page={page + 1}" not in html:
                break
            time.sleep(0.12)
    return items


def run_all():
    t0 = time.time()
    collectors = {
        "euronics_hu": collect_euronics,
        "markabolt_hu": collect_markabolt,
        "trikolor_hu": collect_trikolor,
        "digitalko_hu": collect_digitalko,
        "fourhome_hu": lambda: collect_4home("HU"),
        "andreashop_sk": collect_andreashop,
        "espotrebice_sk": collect_espotrebice,
        "tekra_sk": collect_tekra,
        "datacomp_sk": collect_datacomp,
        "fourhome_sk": lambda: collect_4home("SK"),
    }

    import sys
    raw_path = os.path.join(OUT_DIR, "raw_offers.json")
    if "--from-raw" in sys.argv and os.path.exists(raw_path):
        with open(raw_path, "r", encoding="utf-8") as f:
            raw_offers = json.load(f)
        store_counts = {}
        for o in raw_offers:
            store_counts[o["storeId"]] = store_counts.get(o["storeId"], 0) + 1
        print(f"Loaded {len(raw_offers)} raw offers from {raw_path}")
    else:
        raw_offers = []
        store_counts = {}
        with ThreadPoolExecutor(max_workers=10) as ex:
            futs = {ex.submit(fn): sid for sid, fn in collectors.items()}
            for f in as_completed(futs):
                sid = futs[f]
                try:
                    res = f.result()
                    store_counts[sid] = len(res)
                    raw_offers.extend(res)
                    print(f"[OK] {sid:16s}: {len(res):5d} raw offers", flush=True)
                except Exception as e:
                    store_counts[sid] = 0
                    print(f"[ERR] {sid:16s}: {e}", flush=True)

        print(f"\nTotal raw offers collected in {time.time() - t0:.1f}s: {len(raw_offers)}")
        with open(raw_path, "w", encoding="utf-8") as f:
            json.dump(raw_offers, f, ensure_ascii=False)

    # =========================================================================
    # DEDUPLICATION, CLEANING & CROSS-STORE HU+SK PRODUCT MATCHING
    # =========================================================================
    _here = str(Path(__file__).resolve().parent)
    if _here not in sys.path:
        sys.path.insert(0, _here)
    import product_matcher as pm

    grouped = {}
    ean_to_key = {}
    skipped_junk = 0
    skipped_nompn = 0

    for o in raw_offers:
        price_huf = o["price"] * FX_EUR_HUF if o["currency"] == "EUR" else o["price"]
        if is_accessory_or_junk(o["name"], o["category"], price_huf):
            skipped_junk += 1
            continue

        brand = o["brand"] or detect_brand(o["name"])
        if not brand:
            skipped_nompn += 1
            continue

        ean = pm.normalize_ean(o.get("ean") or o.get("gtin") or "")
        mpn = extract_mpn(o["name"], brand, o.get("skuHint", ""))
        norm_m = pm.normalize_model(mpn, brand) if mpn else ""
        if not ean and (not norm_m or len(norm_m) < 4):
            skipped_nompn += 1
            continue

        # 1. Primary match: EAN / GTIN; 2. Secondary match: normalized model key
        model_key = f"{brand.lower()}::{o['category']}::{norm_m}" if norm_m else ""
        if ean and ean in ean_to_key:
            key = ean_to_key[ean]
        elif model_key and model_key in grouped:
            key = model_key
        else:
            key = model_key or f"ean::{ean}"

        if key not in grouped:
            disp_mpn = mpn or ean
            grouped[key] = {
                "id": re.sub(r"[^a-z0-9]+", "-", f"{o['category']}-{brand.lower()}-{(norm_m or disp_mpn).lower()}").strip("-"),
                "brand": brand,
                "mpn": disp_mpn,
                "nm": norm_m,
                "ean": ean,
                "category": o["category"],
                "group": "small" if o["category"] in SMALL_CATS else "large",
                "name": o["name"],
                "energy": o.get("energy", ""),
                "specs": set(),
                "warranty": o.get("warranty", ""),
                "rating": o.get("rating"),
                "reviews": o.get("reviews", 0),
                "offersByStore": {},
                "_huName": o["name"] if o["currency"] == "HUF" else "",
            }

        g = grouped[key]
        if ean:
            if not g["ean"]:
                g["ean"] = ean
            ean_to_key[ean] = key

        if o["currency"] == "HUF" and (not g["_huName"] or len(o["name"]) < len(g["_huName"])):
            g["_huName"] = o["name"]
            g["name"] = o["name"]
        elif not g["_huName"] and len(o["name"]) < len(g["name"]):
            g["name"] = o["name"]

        if not g["energy"] and o.get("energy"):
            g["energy"] = o["energy"]
        if not g["warranty"] and o.get("warranty"):
            g["warranty"] = o["warranty"]
        if o.get("rating") and (not g["rating"] or o.get("reviews", 0) > g["reviews"]):
            g["rating"] = o["rating"]
            g["reviews"] = o.get("reviews", 0)

        for chip in extract_specs_snippet(f"{o['name']} {o.get('specsText', '')}", g["category"]):
            g["specs"].add(chip)

        # Keep cheapest valid offer per store
        sid = o["storeId"]
        prev = g["offersByStore"].get(sid)
        w_years, w_eu = pm.parse_warranty_years(o.get("warrantyYears") or o.get("warranty"), o.get("storePromo", ""))
        if not prev or o["price"] < prev["p"]:
            offer_obj = {
                "s": sid,
                "p": o["price"],
                "op": o.get("oldPrice"),
                "sh": o.get("shipping", 0),
                "u": o["url"],
                "st": 1 if o.get("inStock") else 0,
                "pr": o.get("storePromo", ""),
            }
            if w_years:
                offer_obj["w"] = w_years
            if w_eu:
                offer_obj["wEu"] = True
            g["offersByStore"][sid] = offer_obj

    # Build final clean catalog list
    products = []
    multi_store = 0
    cross_border = 0
    cat_counts = {}

    for g in grouped.values():
        offers = list(g["offersByStore"].values())
        if len(offers) >= 2:
            huf_prices = sorted(
                (o["p"] * FX_EUR_HUF if STORE_BY_ID[o["s"]]["currency"] == "EUR" else o["p"])
                for o in offers
            )
            median_p = huf_prices[len(huf_prices) // 2]
            offers = [
                o for o in offers
                if 0.45 * median_p <= (o["p"] * FX_EUR_HUF if STORE_BY_ID[o["s"]]["currency"] == "EUR" else o["p"]) <= 2.2 * median_p
            ]
        if not offers:
            continue

        countries = {STORE_BY_ID[o["s"]]["country"] for o in offers}
        if len(offers) >= 2:
            multi_store += 1
        if "HU" in countries and "SK" in countries:
            cross_border += 1

        clean_title = g["name"]
        if clean_title.isupper() and len(clean_title) > 10:
            clean_title = f"{g['brand']} {g['mpn']}"

        cat_counts[g["category"]] = cat_counts.get(g["category"], 0) + 1

        prod_obj = {
            "id": g["id"],
            "b": g["brand"],
            "m": g["mpn"],
            "n": clean_title,
            "c": g["category"],
            "e": g["energy"],
            "sp": sorted(g["specs"])[:5],
            "r": g["rating"],
            "rc": g["reviews"],
            "o": offers,
        }
        if g.get("nm"):
            prod_obj["nm"] = g["nm"]
        if g.get("ean"):
            prod_obj["ean"] = g["ean"]
        products.append(prod_obj)

    products.sort(key=lambda x: (
        -len({STORE_BY_ID[o["s"]]["country"] for o in x["o"]}),
        -len(x["o"]),
        x["b"],
        x["m"]
    ))

    now_iso = datetime.now(timezone.utc).isoformat()
    summary = {
        "collectedAt": now_iso,
        "lastUpdated": now_iso,
        "fxEurHuf": FX_EUR_HUF,
        "totalRawOffers": len(raw_offers),
        "skippedJunk": skipped_junk,
        "skippedNoMpn": skipped_nompn,
        "totalUniqueProducts": len(products),
        "multiStoreProducts": multi_store,
        "crossBorderHuSkProducts": cross_border,
        "storeOfferCounts": store_counts,
        "categoryCounts": cat_counts,
    }

    catalog_path = os.path.join(OUT_DIR, "catalog.json")
    with open(catalog_path, "w", encoding="utf-8") as f:
        json.dump({"meta": summary, "stores": STORES, "products": products}, f, ensure_ascii=False)

    print("\n=== COLLECTION SUMMARY ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"Saved: {catalog_path} ({os.path.getsize(catalog_path) / 1024:.1f} KB)")


if __name__ == "__main__":
    run_all()
