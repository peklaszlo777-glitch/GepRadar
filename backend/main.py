#!/usr/bin/env python3
"""
GépRadar HU·SK — FastAPI Backend
Serves the real multi-store HU & SK appliance catalog, coupon registry,
live FX rate, XML/JSON feed ingestion, and scheduled/on-demand collector refresh.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
CATALOG_FILE = DATA_DIR / "catalog.json"
COUPONS_FILE = DATA_DIR / "coupons.json"
DOCS_INDEX = ROOT / "docs" / "index.html"

app = FastAPI(title="GépRadar HU·SK API", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def load_catalog():
    if not CATALOG_FILE.exists():
        return {"meta": {}, "stores": [], "products": []}
    return json.loads(CATALOG_FILE.read_text(encoding="utf-8"))


def load_coupons():
    if not COUPONS_FILE.exists():
        return []
    return json.loads(COUPONS_FILE.read_text(encoding="utf-8"))


class CouponCreate(BaseModel):
    storeId: str
    code: str
    title: str
    type: str = "percent"
    value: float
    minOrder: float = 0
    categories: list[str] = ["ALL"]
    brands: list[str] = []
    expires: str = "2027-03-31"
    stackable: bool = False
    kind: str = "coupon"


@app.get("/")
def serve_frontend():
    if DOCS_INDEX.exists():
        return FileResponse(DOCS_INDEX)
    return {"status": "ok", "service": "GépRadar HU·SK API"}


@app.get("/api/health")
def health():
    cat = load_catalog()
    return {
        "status": "ok",
        "products": len(cat.get("products", [])),
        "stores": len(cat.get("stores", [])),
        "collectedAt": cat.get("meta", {}).get("collectedAt"),
    }


@app.get("/api/catalog")
def get_catalog(
    q: Optional[str] = None,
    category: Optional[str] = None,
    brand: Optional[str] = None,
    country: Optional[str] = None,
    only_multi: bool = False,
    limit: int = 100,
    offset: int = 0,
):
    data = load_catalog()
    stores_by_id = {s["id"]: s for s in data.get("stores", [])}
    items = data.get("products", [])

    if category and category != "ALL":
        items = [p for p in items if p["c"] == category]
    if brand and brand != "ALL":
        items = [p for p in items if p["b"].lower() == brand.lower()]
    if country in ("HU", "SK"):
        items = [p for p in items if any(stores_by_id.get(o["s"], {}).get("country") == country for o in p["o"])]
    if only_multi:
        items = [p for p in items if len(p["o"]) >= 2]
    if q:
        ql = q.lower().strip()
        items = [
            p for p in items
            if ql in p["n"].lower() or ql in p["b"].lower() or ql in p["m"].lower() or ql in " ".join(p.get("sp", [])).lower()
        ]

    total = len(items)
    return {
        "meta": data.get("meta", {}),
        "stores": data.get("stores", []),
        "coupons": load_coupons(),
        "total": total,
        "products": items[offset : offset + min(limit, 500)],
    }


@app.get("/api/product/{product_id}")
def get_product(product_id: str):
    data = load_catalog()
    for p in data.get("products", []):
        if p["id"] == product_id:
            return {"product": p, "stores": data.get("stores", []), "coupons": load_coupons()}
    raise HTTPException(status_code=404, detail="Készülék nem található")


@app.get("/api/coupons")
def get_coupons():
    return {"coupons": load_coupons()}


@app.post("/api/coupons")
def add_coupon(payload: CouponCreate):
    coupons = load_coupons()
    item = payload.model_dump()
    item["id"] = f"custom-{len(coupons) + 1}"
    item["code"] = item["code"].strip().upper()
    item["source"] = "Felhasználói kupon"
    item["active"] = True
    coupons.insert(0, item)
    COUPONS_FILE.write_text(json.dumps(coupons, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"coupon": item}


@app.post("/api/refresh")
def trigger_refresh(background_tasks: BackgroundTasks):
    def _run():
        subprocess.run([sys.executable, str(ROOT / "collector" / "collect_all.py")], check=False)
        if (ROOT / "build_bundle.py").exists():
            subprocess.run([sys.executable, str(ROOT / "build_bundle.py")], check=False)

    background_tasks.add_task(_run)
    return {"status": "started", "message": "Élő HU + SK bolti adatgyűjtés elindítva a háttérben."}
