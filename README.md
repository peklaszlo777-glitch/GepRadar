# GépRadar HU·SK

**Egységes magyar és szlovák háztartási gép ár-érték, szállítás, garancia és kupon-összehasonlító webes alkalmazás** — letisztult, Apple-stílusú világoszöld–fehér–fekete felülettel.

🌐 **Élő webes felület (GitHub Pages / telepíthető PWA):**  
👉 **https://peklaszlo777-glitch.github.io/GepRadar/**

---

## Miért jött létre? (A HU + SK piaci rés)

Bár a magyar **Árukereső.hu** és a szlovák **Heureka.sk** ugyanannak a cégcsoportnak (Heureka Group) a része, nincs közös HU+SK összehasonlító felületük. A GépRadar ezt a rést tölti ki:

- **5 461 valós háztartási gép** 14 kategóriában (hűtő, mosógép, szárítógép, mosogatógép, sütő, főzőlap, tűzhely, páraelszívó, mikró, robotporszívó, porszívó, kávéfőző, air fryer, fagyasztó)
- **13 élő HU & SK forrás:**
  - **Magyar boltok (6):** Euronics.hu, Digitalko.hu, Preciz.hu, Márkabolt.hu, Trikolor.hu, 4home.hu
  - **Szlovák boltok (5):** e-spotrebice.sk, AndreaShop.sk, Tekra.sk, Datacomp.sk, 4home.sk
  - **Élő árösszehasonlítók (2):** Pricemania.sk és Olcsóbbat.hu
- **932 határon átnyúló HU + SK egyezés** pontos gyártói típusszám (MPN) alapján
- **Valósághű határon átnyúló kalkulátor:**
  - **Átvétel / Szállítás:** `Normál szállítás` · `Határ menti átvétel` (szerkeszthető SK útiköltséggel Ft-ban) · `SK→HU futárral` (+3 900 Ft kisgép / +14 900 Ft nagygép)
  - **EUR váltás:** `EKB közép` · `Revolut / Wise` · `HU bankkártya (+2,2%)` + egyéni árfolyam
- **Garancia-összehasonlítás:** magyar sávos kötelező jótállás (10–250e Ft: 2 év, 250e Ft felett: 3 év) vs. 24 hónapos szlovák/EU jótállás és EU márkaszerviz tudnivalók
- **16 ellenőrzött HU & SK kupon és gyári cashback** iOS-stílusú kapcsolókkal és 1 kattintásos kódmásolással
- **Közvetlen gyors-ellenőrzés** minden modell adatlapján előtöltött típusszámmal: Árukereső.hu, ÁrGép.hu, Heureka.sk, Pricemania.sk, valamint Alza HU/SK, MediaMarkt, NAY és Planeo + saját Heureka/Árukereső XML-feed importáló

---

## Projektfelépítés

```text
├── docs/                  # Önálló GitHub Pages webes felület & PWA (index.html, manifest.json, sw.js, vendor/)
├── data/                  # Összegyűjtött valós HU+SK katalógus, kuponok és napi árelőzmény pillanatképek
├── collector/             # Élő HU & SK adatgyűjtő és MPN-párosító szkriptek (collect_all.py, enrich_and_merge.py)
├── backend/               # Opcionális FastAPI REST API (main.py)
├── template.html          # Apple-stílusú világoszöld felület forrása
├── build_bundle.py        # A docs/index.html (GitHub Pages) generáló szkript
└── .github/workflows/     # Automatikus GitHub Pages publikálás és napi árfrissítés
```

## Helyi futtatás / Árak frissítése

```bash
# 1. Élő HU & SK árak frissítése
pip install -r collector/requirements.txt
python3 collector/collect_all.py
python3 collector/enrich_and_merge.py

# 2. Webes felület újraépítése (docs/index.html)
python3 build_bundle.py

# 3. Opcionális FastAPI backend indítása
pip install -r backend/requirements.txt
uvicorn backend.main:app --reload
```
