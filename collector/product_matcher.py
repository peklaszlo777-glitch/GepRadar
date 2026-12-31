#!/usr/bin/env python3
"""
GépRadar HU·SK — EAN/GTIN + Manufacturer Model Normalization & Matching Module.

Zero third-party dependencies (Python stdlib only).
Used by:
- scripts/update_prices.py (GitHub Actions automated XML/JSON feed updater)
- collector/collect_all.py (live HU/SK scraper deduplication)
- Standalone catalog re-matching

Matching priority:
1. Primary match: Validated EAN / GTIN (EAN-8, UPC-A -> EAN-13, EAN-13, GTIN-14).
2. Secondary match (when EAN is absent or unmatched): Normalized manufacturer
   model code (lowercased, separators stripped, regional market/panel suffixes
   normalized for Bosch/Siemens, Electrolux/AEG, Whirlpool/Indesit/Hotpoint,
   Samsung, LG, and Philips).
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

KNOWN_BRANDS: List[Tuple[str, List[str]]] = [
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
    ("Hotpoint", ["hotpoint"]),
    ("Nespresso", ["nespresso"]),
    ("Tchibo", ["tchibo"]),
    ("Russell Hobbs", ["russell hobbs"]),
    ("Kenwood", ["kenwood"]),
    ("KitchenAid", ["kitchenaid"]),
    ("Braun", ["braun"]),
    ("Hausmeister", ["hausmeister"]),
    ("Orion", ["orion"]),
    ("Vestfrost", ["vestfrost"]),
    ("Fagor", ["fagor"]),
    ("Lord", ["lord"]),
    ("Eufy", ["eufy"]),
    ("Tapo", ["tapo"]),
    ("Bissell", ["bissell"]),
    ("Jimmy", ["jimmy"]),
    ("Tineco", ["tineco"]),
    ("Zelmer", ["zelmer"]),
    ("Gaggia", ["gaggia"]),
    ("Narwal", ["narwal"]),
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

_BRAND_LOOKUP: List[Tuple[str, str]] = sorted(
    [(alias, canon) for canon, aliases in KNOWN_BRANDS for alias in aliases],
    key=lambda x: -len(x[0]),
)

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
    # Printer specs / non-model tokens
    "A3", "A4", "A5", "USB", "USB2", "USB3", "LAN", "ADF", "MFP", "SFP", "PCL", "PCL6", "PS3",
    "RAM", "DPI", "PPM", "1GB", "2GB", "4GB", "64MB", "128MB", "256MB", "512MB", "1024MB",
    "600DPI", "1200DPI", "2400DPI", "1200X1200", "600X600", "2400X600",
    "DUPLEX", "MONO", "COLOR", "COLOUR", "LASER", "LASERJET", "ISENSYS", "ECOSYS",
    "VERSALINK", "WORKCENTRE", "PHASER", "BIZHUB", "XPRESS", "AIRPRINT", "ALLINONE",
    "1000STR", "1500STR", "2000STR", "3000STR", "5000STR",
}

SMALL_CATS = {"mikro", "robotporszivo", "porszivo", "kavefozo", "airfryer", "lezernyomtato"}

PRINTER_BRANDS = {
    "HP", "Brother", "Canon", "Xerox", "Kyocera", "Pantum",
    "Lexmark", "Epson", "OKI", "Ricoh", "Konica Minolta",
}


def is_valid_gtin_checksum(digits: str) -> bool:
    """Validate standard GS1 GTIN (EAN-8, UPC-A, EAN-13, GTIN-14) modulo-10 check digit."""
    if not digits or not digits.isdigit() or len(digits) not in (8, 12, 13, 14):
        return False
    if set(digits) == {"0"}:
        return False
    body = digits[:-1]
    check = int(digits[-1])
    total = 0
    for idx, ch in enumerate(reversed(body)):
        weight = 3 if idx % 2 == 0 else 1
        total += int(ch) * weight
    expected = (10 - (total % 10)) % 10
    return expected == check


def normalize_ean(raw: Any) -> str:
    """Normalize and validate an EAN / GTIN code. Returns canonical digits or '' if invalid."""
    if raw is None:
        return ""
    digits = re.sub(r"\D+", "", str(raw).strip())
    if len(digits) not in (8, 12, 13, 14):
        return ""
    if not is_valid_gtin_checksum(digits):
        return ""
    # Normalize UPC-A (12) -> EAN-13 with leading zero
    if len(digits) == 12:
        return "0" + digits
    # Normalize GTIN-14 with leading zero -> EAN-13
    if len(digits) == 14 and digits.startswith("0"):
        return digits[1:]
    return digits


def detect_brand(title: str, hint_brand: str = "") -> str:
    """Detect canonical appliance or laser printer brand from hint or product title."""
    if hint_brand:
        hb = hint_brand.strip().lower()
        for alias, canon in _BRAND_LOOKUP:
            if hb == alias:
                return canon
            if len(alias) <= 3:
                if re.search(r"(?:^|[\s\-/,(])" + re.escape(alias) + r"(?:$|[\s\-/,)])", " " + hb + " "):
                    return canon
            elif alias in hb:
                return canon
    low = " " + (title or "").lower() + " "
    for alias, canon in _BRAND_LOOKUP:
        if re.search(r"(?:^|[\s\-/,(])" + re.escape(alias) + r"(?:$|[\s\-/,)])", low):
            return canon
    return hint_brand.strip() if hint_brand else ""


def detect_category(title: str, hint_cat: str = "") -> str:
    """Detect canonical GépRadar category from hint or HU/SK title."""
    known = {
        "mosogep", "szaritogep", "huto", "fagyaszto", "mosogatogep", "suto",
        "fozolap", "tuzhely", "paraelszivo", "mikro", "robotporszivo",
        "porszivo", "kavefozo", "airfryer", "lezernyomtato",
    }
    hc = (hint_cat or "").strip().lower()
    if hc in known:
        return hc
    low = f"{hc} {(title or '').lower()}"
    if any(k in low for k in (
        "lézernyomtató", "lezernyomtato", "lézer nyomtató", "lezer nyomtato",
        "laserová tlačiareň", "laserova tlaciaren", "laserové tlačiarne", "laserove tlaciarne",
        "laserová tiskárna", "laserova tiskarna", "laserová multifunk", "laserova multifunk",
        "laserové multifunk", "laserove multifunk", "laserjet", "i-sensys", "isensys",
        "ecosys", "versalink", "bizhub", "pantum",
    )) or (
        any(k in low for k in ("nyomtató", "nyomtato", "tlačiareň", "tlaciaren", "tiskárna", "tiskarna", "printer"))
        and any(k in low for k in ("lézer", "lezer", "laser", "hl-l", "dcp-l", "mfc-l", "hl-1", "dcp-1", "lbp"))
    ):
        return "lezernyomtato"
    if any(k in low for k in ("robotporszív", "robotporsziv", "robotický vysávač", "roboticky vysavac", "roborock", "roomba", "deebot")):
        return "robotporszivo"
    if any(k in low for k in ("porszív", "porsziv", "vysávač", "vysavac", "tyčový", "állóporszívó")):
        return "porszivo"
    if any(k in low for k in ("szárítógép", "szaritogep", "sušička", "susicka")) and not any(k in low for k in ("mosó-szárító", "moso-szarito", "práčka so sušičkou")):
        return "szaritogep"
    if any(k in low for k in ("mosógép", "mosogep", "mosó-szárító", "práčka", "pracka")):
        return "mosogep"
    if any(k in low for k in ("mosogatógép", "mosogatogep", "umývačka", "umyvacka", "myčka")):
        return "mosogatogep"
    if any(k in low for k in ("fagyasztószekrény", "fagyasztóláda", "fagyaszto", "mraznička", "mraznicka", "mrazák")):
        return "fagyaszto"
    if any(k in low for k in ("hűtő", "huto", "chladnička", "chladnicka", "side by side", "nofrost")):
        return "huto"
    if any(k in low for k in ("mikrohullám", "mikrohullam", "mikrovlnn", "mikró")):
        return "mikro"
    if any(k in low for k in ("air fryer", "airfryer", "forrólevegős", "horkovzdušn", "fritéza", "friteza")):
        return "airfryer"
    if any(k in low for k in ("kávéfőző", "kavefozo", "kávovar", "kavovar", "espresso", "espresszó")):
        return "kavefozo"
    if any(k in low for k in ("páraelszívó", "paraelszivo", "odsávač", "odsavac", "digestor")):
        return "paraelszivo"
    if any(k in low for k in ("főzőlap", "fozolap", "varná doska", "varna doska", "indukciós lap")):
        return "fozolap"
    if any(k in low for k in ("tűzhely", "tuzhely", "sporák", "sporak")):
        return "tuzhely"
    if any(k in low for k in ("sütő", "suto", "rúra", "rura", "trouba")):
        return "suto"
    return "mosogep"


def normalize_model(raw_model: str, brand: str = "") -> str:
    """
    Normalize a manufacturer model code (MPN) into a canonical lowercase match key.
    - Lowercases and strips whitespace, hyphens, slashes, dots, underscores
    - Handles common HU/SK regional suffixes for:
      Bosch (+Siemens), Electrolux (+AEG), Whirlpool (+Indesit/Hotpoint),
      Samsung, LG, and Philips.
    """
    raw = str(raw_model or "").strip()
    if not raw:
        return ""

    b = (brand or "").strip().lower()

    # Handle explicit slash/dot regional markers before stripping separators
    raw_clean = raw
    if b in ("bosch", "siemens"):
        # Strip BSH E-Nr technical revision suffix like /01, /02, /12
        raw_clean = re.sub(r"/\d{2}$", "", raw_clean)
    elif b == "lg":
        # Strip LG dot regional sales suffixes like .AEEQ, .ABWQEFS, .AEUQ, .CZ, .EU
        raw_clean = re.sub(r"\.[a-z0-9]{2,10}$", "", raw_clean, flags=re.I)
    elif b == "samsung":
        # Strip explicit slash regional code like /EO, /EF, /LE, /EH, /U4, /XEH
        raw_clean = re.sub(
            r"/(?:xeh|xeo|xeg|xeu|xec|eo|ef|le|eh|eu|u[234]|ee|cs|sk|hu|pl)$",
            "",
            raw_clean,
            flags=re.I,
        )
    elif b in ("whirlpool", "indesit", "hotpoint"):
        # Strip trailing "/N", " EU/N", " EU" etc.
        raw_clean = re.sub(r"\s*/\s*(?:n|1|2|eu|ee|cs|hu|sk)$", "", raw_clean, flags=re.I)
    elif b == "hp":
        # Strip HP region/localization hash code like #B19, #B13, #629, #670, #ABT
        raw_clean = re.sub(r"#[a-z0-9]{2,5}$", "", raw_clean, flags=re.I)

    # Generic explicit slash-region tag (e.g. "/HU", "/SK", "/EU", "/CS", "/EE")
    raw_clean = re.sub(r"/(?:eu|hu|sk|cz|cs|ee|pl|de)$", "", raw_clean, flags=re.I)

    # Strip all separators (spaces, hyphens, slashes, dots, underscores) and lowercase
    m = re.sub(r"[\s\-/_.,()]+", "", raw_clean).lower()
    if len(m) < 4:
        return m

    # Brand-specific regional suffix normalization (preserving color/capacity/feature codes)
    if b in ("bosch", "siemens"):
        # BSH 2-letter country/market suffix on >=9 char codes (e.g. WGG244Z2BY vs WGG244Z2CS -> wgg244z2)
        if len(m) >= 9:
            m2 = re.sub(r"(?:by|cs|eu|oe|de|pl|sk|hu|ee|ua|ch|gb|it|fr|es|nl|be|at)$", "", m)
            if len(m2) >= 7:
                m = m2

    elif b in ("electrolux", "aeg"):
        # Explicit 2-letter regional suffixes (keep 'de' because EW7WY2657DE != EW7WY2657E)
        if len(m) >= 9:
            m2 = re.sub(r"(?:eu|ee|hu|sk|cs|pl)$", "", m)
            if len(m2) >= 7:
                m = m2
        # Electrolux EW* laundry/dryer panel-language suffix: EW6F3494E (HU) vs EW6F3494C (SK),
        # EW8D394ME vs EW8D394MC, EWS6347DE vs EWS6347DC, EW7D394UE vs EW7D394UC
        if b == "electrolux" and re.match(r"^ew[0-9a-z]{6,}[ce]$", m) and not m.endswith(("cc", "ee", "ce")):
            m = m[:-1]

    elif b in ("whirlpool", "indesit", "hotpoint"):
        # Whirlpool regional panel suffixes: TDLR6040LEU -> tdlr6040l, TW622DSFCEE/TW622DSFCCS -> tw622dsfc
        m2 = re.sub(r"(?:eun|eu1|eu2|eu|ee|cs|sk|hu|pl|de|it|fr|uk)$", "", m)
        if len(m2) >= 6:
            m = m2

    elif b == "samsung":
        # Strip AT MOST ONE Samsung regional suffix when base remains >= 8 chars
        # (e.g. MS23K3513AKEO -> ms23k3513ak, NZ64B7799GKU2 -> nz64b7799gk, RB38C600CS9EF -> rb38c600cs9)
        if len(m) >= 10:
            m2 = re.sub(
                r"(?:xeh|xeo|xeg|xeu|xec|eo|ef|le|eh|eu|u4|u3|u2|ee|cs|sk|hu|pl)$",
                "",
                m,
            )
            if len(m2) >= 8:
                m = m2

    elif b == "lg":
        # Strip LG sales-region suffixes while preserving color codes (ep, sw, wh, wk, lb, tb, tw)
        if len(m) >= 10:
            m2 = re.sub(
                r"(?:abwqefs|aesqefs|aeeqpl|abwqpl|aeeq|aeuq|aepq|abwq|eu|ee|cs|hu|sk|cz|pl)$",
                "",
                m,
            )
            if len(m2) >= 7:
                m = m2

    elif b == "philips":
        # Philips packaging suffix 00 (e.g. EP0824/00 -> ep0824, NA352/00 -> na352)
        if len(m) >= 7 and m.endswith("00") and re.match(r"^(?:na|hd|fc|xc|ri|ep)", m):
            m = m[:-2]

    elif b == "brother":
        # Strip Brother regional/pack suffix (YJ1, RF1, CE1, RE1, EU1, ZZ1, U1)
        # while strictly preserving hardware codes (DW, DN, DWE, CDW, FDW, E, W)
        if re.match(r"^(?:hl|dcp|mfc|fax)", m) and len(m) >= 8:
            m2 = re.sub(r"(?:yj1|rf1|ce1|re1|eu1|zz1|u1)$", "", m)
            if len(m2) >= 5:
                m = m2

    elif b == "xerox":
        # Normalize Xerox V_ order infix/suffix (e.g. 3025V_BI -> 3025bi, B225V_DNI / B230dw -> b225 / b230)
        if re.match(r"^[bc](?:225|230|235|305|310|315)", m):
            m2 = re.sub(r"(?:vdni|vdnw|vdn|vdw|dni|dnw|dw|dn|v)$", "", m)
            if len(m2) >= 4:
                m = m2
        elif re.match(r"^(?:[bc]\d{3}|\d{4})", m):
            m = re.sub(r"v(?=(?:bi|ni|dni|dn|dw)$)", "", m)
            m = re.sub(r"(?:vdni|vdn|v)$", "", m)

    elif b == "canon":
        # Strip trailing regional 'eur' only on Canon laser codes (keep B/DW/CDW/II)
        if re.match(r"^(?:lbp|mf)\d", m) and m.endswith("eur") and len(m) >= 9:
            m = m[:-3]

    return m


def _extract_printer_model(title: str, brand: str = "") -> str:
    """Extract canonical marketing model code for laser printers across HU & SK titles."""
    t = re.sub(
        r"\+\s*(?:kupón|kupon|ajándék|ajandek|darček|darcek|doprava|extra|cashback|garancia).*$",
        "",
        title or "",
        flags=re.I,
    )
    b = (brand or "").strip().lower()

    if b == "brother":
        mb = re.search(r"\b(HL|DCP|MFC|FAX)[\s-]*([LB]?\d{3,4}[A-Z0-9]{0,7})\b", t, re.I)
        if mb:
            code = f"{mb.group(1).upper()}-{mb.group(2).upper()}"
            # Strip pure Brother packaging suffix for clean display too (e.g. DCP-L1632WYJ1 -> DCP-L1632W)
            code = re.sub(r"(?:YJ1|RF1|CE1|RE1|EU1|ZZ1|U1)$", "", code)
            return code

    elif b == "hp":
        # Prefer LaserJet marketing model over parenthetical HP part number like (7MD66F)
        m_lj = re.search(
            r"\b(?:Color\s+)?LaserJet(?:\s+(?:Pro|Enterprise|Managed|Tank|Ultra))?(?:\s+MFP)?\s+(M?\d{3,4}[A-Za-z]{0,4})\b",
            t,
            re.I,
        )
        if m_lj:
            return m_lj.group(1).upper()
        # Handle typo "LaseJet 150nw" or direct "HP MFP 4102fdw" / "HP M110w"
        m_alt = re.search(
            r"\b(?:LaseJet|MFP|HP)\s+(?:Pro\s+)?(?:MFP\s+)?(M?\d{3,4}[A-Za-z]{1,4})\b",
            t,
            re.I,
        )
        if m_alt:
            cand = m_alt.group(1).upper()
            if cand not in STOP_TOKENS:
                return cand

    elif b == "canon":
        mc = re.search(
            r"\b(LBP|MF)[\s-]*(\d{3,4}[A-Za-z]{0,4})(?:\s*/\s*([A-Za-z]))?(?:\s+(II|III))?\b",
            t,
            re.I,
        )
        if mc:
            base = f"{mc.group(1).upper()}{mc.group(2).upper()}"
            if mc.group(3):
                base += mc.group(3).upper()
            if mc.group(4):
                base += mc.group(4).upper()
            return base

    elif b == "xerox":
        mx_series = re.search(
            r"\b(?:VersaLink|WorkCentre|Phaser)\s*([BC]?\d{3,4}(?:V_?[A-Z]{1,3}|[A-Z]{0,4})?)\b",
            t,
            re.I,
        )
        if mx_series:
            cand = mx_series.group(1).upper()
            cand = re.sub(r"V_?(?=(?:BI|NI|DNI|DN|DW)$)", "", cand)
            cand = re.sub(r"V$", "", cand)
            return cand
        mx = re.search(
            r"\b([BC]\d{3,4}(?:V_?DNI|V_?DN|V|DNI|DNW|DN|DW|N|W)?)\b",
            t,
            re.I,
        )
        if mx:
            cand = mx.group(1).upper()
            if cand not in STOP_TOKENS:
                return re.sub(r"(?:V_?DNI|V_?DN|V)$", "", cand)

    elif b == "kyocera":
        mk = re.search(
            r"\b((?:PA|MA|FS|TASKalfa|P|M)[\s-]?\d{4}[A-Za-z]{0,5})\b",
            t,
            re.I,
        )
        if mk:
            return re.sub(r"[\s-]+", "", mk.group(1).upper())

    elif b == "pantum":
        mp = re.search(r"\b((?:BP|BM|CP|CM|P|M)\d{4}[A-Za-z]{0,4})\b", t, re.I)
        if mp:
            return mp.group(1).upper()

    elif b == "lexmark":
        ml = re.search(r"\b((?:MB|MC|MS|MX|CS|CX|B|C)\d{3,4}[A-Za-z]{0,5})\b", t, re.I)
        if ml:
            return ml.group(1).upper()

    elif b == "oki":
        mo = re.search(r"\b((?:MB|MC|ES|B|C)\d{3,4}[A-Za-z]{0,4})\b", t, re.I)
        if mo:
            return mo.group(1).upper()

    elif b == "ricoh":
        mr = re.search(r"\b((?:SP|MP|IM|P|M)[\s-]?C?\d{3,4}[A-Za-z]{0,4})\b", t, re.I)
        if mr:
            return re.sub(r"[\s-]+", "", mr.group(1).upper())

    elif b == "konica minolta":
        mkm = re.search(r"\bbizhub\s*([C]?\d{3,4}[A-Za-z]{0,3})\b", t, re.I)
        if mkm:
            return "BIZHUB" + mkm.group(1).upper()

    elif b == "samsung" and re.search(r"laser|lézer|lezer|xpress|proxpress|nyomtat|tlač", t, re.I):
        ms = re.search(r"\b(?:SL-)?([MC]\d{4}[A-Za-z]{0,3})\b", t, re.I)
        if ms:
            return ms.group(1).upper()

    return ""


def extract_model_code(title: str, brand: str = "", sku_hint: str = "") -> str:
    """
    Extract a displayable uppercase model code (MPN) from sku_hint or title.
    Use normalize_model() on the result to obtain the canonical cross-border match key.
    """
    # For laser printers, prefer the canonical marketing model code from the title
    # (e.g. HP M110W over regional SKU 7MD66F, Canon LBP6030B over 8468B006, Brother HL-L2442DW over YJ1 SKU)
    if brand in PRINTER_BRANDS or (
        brand == "Samsung" and re.search(r"laser|lézer|lezer|xpress|nyomtat|tlač", title or "", re.I)
    ):
        pm_code = _extract_printer_model(title, brand)
        if pm_code:
            return pm_code

    if sku_hint:
        cleaned = re.sub(r"[^A-Za-z0-9/.\-]", "", str(sku_hint).strip()).upper()
        alnum = re.sub(r"[^A-Z0-9]", "", cleaned)
        if len(alnum) >= 5 and re.search(r"[A-Z]", alnum) and re.search(r"\d", alnum):
            return cleaned

    t = re.sub(
        r"\+\s*(?:kupón|kupon|ajándék|ajandek|darček|darcek|doprava|extra|cashback|garancia).*$",
        "",
        title or "",
        flags=re.I,
    )

    if brand == "Whirlpool":
        mw = re.search(
            r"\b(WHC\d{2}|WHK\d{2}|WL|WS|WB|WVH|WBO|WIO|WIC|WFO|WSIO|FFB|TDLR|FFT|AKZ9?|OMR\d{2}|WOI\d{2}|TW\d{2,4})\s*([A-Z0-9]{3,8})(?:\s*(EU/N|EU|EE|CS|HU|SK))?\b",
            t,
            re.I,
        )
        if mw:
            code = re.sub(r"[^A-Z0-9]", "", "".join(p for p in mw.groups() if p).upper())
            if len(code) >= 6:
                return code

    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9./-]{3,24}", t)
    candidates: List[Tuple[int, str]] = []
    for tok in tokens:
        norm = re.sub(r"[^A-Z0-9]", "", tok.upper())
        if len(norm) < 5 or norm in STOP_TOKENS:
            continue
        if not (re.search(r"[A-Z]", norm) and re.search(r"\d", norm)):
            continue
        if re.match(r"^\d+(?:KG|CM|MM|DB|RPM|KW|KWH|W|L|ML|BAR|V|HZ|MIN|PA|AW|TER|PPM|DPI|MB|GB|STR)$", norm):
            continue
        if re.match(r"^(?:SERIE|SERIES|CLASS|OSZTALY|MODEL|GEN|TYPE|VER)\d+$", norm):
            continue
        score = len(norm) + (3 if len(re.findall(r"\d", norm)) >= 2 else 0) + (2 if len(re.findall(r"[A-Z]", norm)) >= 2 else 0)
        candidates.append((score, tok.upper().strip(".-/")))

    if candidates:
        candidates.sort(key=lambda x: -x[0])
        return candidates[0][1]
    return ""


def parse_warranty_years(raw_warranty: Any = None, promo_text: str = "") -> Tuple[Optional[int], bool]:
    """
    Parse custom/extended warranty years from explicit field or promo/description text.
    Returns (years_or_none, is_eu_manufacturer_warranty).
    """
    if isinstance(raw_warranty, (int, float)) and raw_warranty > 0:
        yrs = int(round(raw_warranty))
        if yrs >= 12:
            yrs = max(1, round(yrs / 12))
        if 1 <= yrs <= 15:
            return yrs, False

    combined = f"{raw_warranty or ''} {promo_text or ''}".strip().lower()
    if not combined:
        return None, False

    is_eu = any(k in combined for k in ("eu", "gyártói", "gyartoi", "výrobc", "vyrobc", "manufacturer", "márkaszerviz"))

    # Match "5 év", "3+2 év", "60 hó", "36 hónap", "5 rokov", "60 mesiacov", "5 years"
    m_plus = re.search(r"(\d)\s*\+\s*(\d)\s*(?:év|ev|rok|rokov|let|year)", combined)
    if m_plus:
        yrs = int(m_plus.group(1)) + int(m_plus.group(2))
        if 1 <= yrs <= 15:
            return yrs, is_eu or True

    m_yr = re.search(r"\b(\d{1,2})\s*(?:év|ev|éves|eves|rok|roky|rokov|let|year|years)\b", combined)
    if m_yr:
        yrs = int(m_yr.group(1))
        if 1 <= yrs <= 15:
            return yrs, is_eu

    m_mo = re.search(r"\b(\d{2,3})\s*(?:hó|ho|hónap|honap|mes|mesiac|mesiacov|měsíc|month)\b", combined)
    if m_mo:
        mo = int(m_mo.group(1))
        if 12 <= mo <= 180:
            return max(1, round(mo / 12)), is_eu

    return None, False


def build_match_keys(brand: str, category: str, model: str, ean: Any = "") -> Dict[str, str]:
    """Build primary (EAN) and secondary (normalized brand+category+model) matching keys."""
    canon_ean = normalize_ean(ean)
    norm_m = normalize_model(model, brand)
    model_key = f"{brand.strip().lower()}::{category.strip().lower()}::{norm_m}" if (brand and norm_m and len(norm_m) >= 4) else ""
    return {
        "ean": canon_ean,
        "normalizedModel": norm_m,
        "modelKey": model_key,
    }


def _price_huf(offer: Dict[str, Any], store_by_id: Dict[str, Dict[str, Any]], fx_eur_huf: float) -> float:
    st = store_by_id.get(offer["s"], {})
    return float(offer["p"]) * fx_eur_huf if st.get("currency") == "EUR" else float(offer["p"])


def rematch_catalog(catalog: Dict[str, Any], fx_eur_huf: Optional[float] = None) -> Tuple[Dict[str, Any], Dict[str, int]]:
    """
    Re-run EAN (primary) + normalized MPN (secondary) deduplication across an existing catalog.
    Preserves images (`im`), specs (`sp`), ratings (`r`/`rc`), EAN (`ean`), and offer warranty fields (`w`/`wEu`).
    """
    stores = catalog.get("stores", [])
    store_by_id = {s["id"]: s for s in stores}
    fx = float(fx_eur_huf or catalog.get("meta", {}).get("fxEurHuf") or 365.58)

    merged_products: List[Dict[str, Any]] = []
    by_ean: Dict[str, int] = {}
    by_model_key: Dict[str, int] = {}
    by_brand_model: Dict[str, int] = {}

    stats = {
        "inputProducts": len(catalog.get("products", [])),
        "mergedByEan": 0,
        "mergedByModel": 0,
        "outputProducts": 0,
    }

    def _price_compatible(cand_idx: int, prod_offers: List[Dict[str, Any]]) -> bool:
        existing = merged_products[cand_idx]
        ex_prices = [_price_huf(o, store_by_id, fx) for o in existing["o"] if o["s"] in store_by_id]
        new_prices = [_price_huf(o, store_by_id, fx) for o in prod_offers if o["s"] in store_by_id]
        if not ex_prices or not new_prices:
            return True
        ex_med = sorted(ex_prices)[len(ex_prices) // 2]
        new_med = sorted(new_prices)[len(new_prices) // 2]
        ratio = new_med / max(1.0, ex_med)
        return 0.45 <= ratio <= 2.2

    for prod in catalog.get("products", []):
        brand = prod.get("b") or detect_brand(prod.get("n", ""))
        cat = prod.get("c") or detect_category(prod.get("n", ""))
        model = prod.get("m") or extract_model_code(prod.get("n", ""), brand)
        keys = build_match_keys(brand, cat, model, prod.get("ean", ""))
        bm_key = (
            f"{brand.strip().lower()}::{keys['normalizedModel']}"
            if (
                brand
                and len(keys["normalizedModel"]) >= 6
                and re.search(r"[a-z]", keys["normalizedModel"])
                and re.search(r"\d", keys["normalizedModel"])
            )
            else ""
        )

        target_idx: Optional[int] = None
        match_type = ""

        # 1. Primary match: EAN / GTIN
        if keys["ean"] and keys["ean"] in by_ean:
            target_idx = by_ean[keys["ean"]]
            match_type = "ean"
        # 2a. Secondary match: brand + category + normalized manufacturer model code
        elif keys["modelKey"] and keys["modelKey"] in by_model_key:
            cand_idx = by_model_key[keys["modelKey"]]
            if _price_compatible(cand_idx, prod.get("o", [])):
                target_idx = cand_idx
                match_type = "model"
        # 2b. Secondary fallback: brand + normalized model (>=6 alnum) when HU/SK categories differ (e.g. fagyaszto vs huto, fozolap vs suto)
        elif bm_key and bm_key in by_brand_model:
            cand_idx = by_brand_model[bm_key]
            if _price_compatible(cand_idx, prod.get("o", [])):
                target_idx = cand_idx
                match_type = "model"

        if target_idx is None:
            new_prod = {
                "id": prod["id"],
                "b": brand,
                "m": model,
                "n": prod.get("n", f"{brand} {model}").strip(),
                "c": cat,
                "e": prod.get("e", ""),
                "sp": list(prod.get("sp") or []),
                "r": prod.get("r"),
                "rc": prod.get("rc", 0),
                "o": [dict(o) for o in prod.get("o", [])],
            }
            if prod.get("im"):
                new_prod["im"] = prod["im"]
            if keys["ean"]:
                new_prod["ean"] = keys["ean"]
            if keys["normalizedModel"]:
                new_prod["nm"] = keys["normalizedModel"]

            idx = len(merged_products)
            merged_products.append(new_prod)
            if keys["ean"]:
                by_ean[keys["ean"]] = idx
            if keys["modelKey"]:
                by_model_key[keys["modelKey"]] = idx
            if bm_key and bm_key not in by_brand_model:
                by_brand_model[bm_key] = idx
        else:
            if match_type == "ean":
                stats["mergedByEan"] += 1
            else:
                stats["mergedByModel"] += 1
            dest = merged_products[target_idx]

            # Prefer Hungarian name when available (shorter/cleaner)
            dest_has_hu = any(store_by_id.get(o["s"], {}).get("country") == "HU" for o in dest["o"])
            prod_has_hu = any(store_by_id.get(o["s"], {}).get("country") == "HU" for o in prod.get("o", []))
            if prod_has_hu and not dest_has_hu and prod.get("n"):
                dest["n"] = prod["n"]
            if not dest.get("im") and prod.get("im"):
                dest["im"] = prod["im"]
            if not dest.get("e") and prod.get("e"):
                dest["e"] = prod["e"]
            if not dest.get("ean") and keys["ean"]:
                dest["ean"] = keys["ean"]
                by_ean[keys["ean"]] = target_idx
            if keys["modelKey"] and keys["modelKey"] not in by_model_key:
                by_model_key[keys["modelKey"]] = target_idx
            if bm_key and bm_key not in by_brand_model:
                by_brand_model[bm_key] = target_idx

            # Merge specs (preserve order, cap at 5)
            sp_set = list(dest.get("sp") or [])
            for chip in prod.get("sp") or []:
                if chip not in sp_set and len(sp_set) < 5:
                    sp_set.append(chip)
            dest["sp"] = sp_set

            if prod.get("r") and (not dest.get("r") or (prod.get("rc", 0) > dest.get("rc", 0))):
                dest["r"] = prod["r"]
                dest["rc"] = prod.get("rc", 0)

            # Merge offers per store (keep cheapest valid offer per storeId)
            by_store = {o["s"]: o for o in dest["o"]}
            for o in prod.get("o", []):
                sid = o["s"]
                prev = by_store.get(sid)
                if not prev or o["p"] < prev["p"]:
                    by_store[sid] = dict(o)
                elif prev and o.get("w") and not prev.get("w"):
                    prev["w"] = o["w"]
                    if o.get("wEu"):
                        prev["wEu"] = o["wEu"]
            dest["o"] = list(by_store.values())

    # Recompute catalog summary metrics
    multi_store = 0
    cross_border = 0
    cat_counts: Dict[str, int] = {}
    store_offer_counts: Dict[str, int] = {}
    with_images = 0

    for p in merged_products:
        valid_offers = [o for o in p["o"] if o["s"] in store_by_id]
        p["o"] = valid_offers
        countries = {store_by_id[o["s"]]["country"] for o in valid_offers}
        if len(valid_offers) >= 2:
            multi_store += 1
        if "HU" in countries and "SK" in countries:
            cross_border += 1
        cat_counts[p["c"]] = cat_counts.get(p["c"], 0) + 1
        if p.get("im"):
            with_images += 1
        for o in valid_offers:
            store_offer_counts[o["s"]] = store_offer_counts.get(o["s"], 0) + 1

    merged_products.sort(
        key=lambda x: (
            -len({store_by_id[o["s"]]["country"] for o in x["o"] if o["s"] in store_by_id}),
            -len(x["o"]),
            x["b"],
            x["m"],
        )
    )

    stats["outputProducts"] = len(merged_products)
    meta = dict(catalog.get("meta", {}))
    meta.update(
        {
            "fxEurHuf": fx,
            "totalUniqueProducts": len(merged_products),
            "multiStoreProducts": multi_store,
            "crossBorderHuSkProducts": cross_border,
            "categoryCounts": cat_counts,
            "storeOfferCounts": store_offer_counts,
            "productsWithImages": with_images,
        }
    )

    return {"meta": meta, "stores": stores, "products": merged_products}, stats
