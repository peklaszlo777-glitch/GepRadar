#!/usr/bin/env python3
"""Inject real collected HU/SK catalog + coupons into GitHub Pages (docs/index.html) and optional local preview artifact."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DOCS_DIR = ROOT / "docs"
DOCS_INDEX = DOCS_DIR / "index.html"
DOCS_404 = DOCS_DIR / "404.html"
DEFAULT_ARTIFACT = Path(
    os.environ.get(
        "GEPRADAR_ARTIFACT_PATH",
        "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/fb2e2ba6-eb3e-429b-a208-2a41f3da1451/gepradar-husk.html",
    )
)

REMOTE_TW = '<script src="https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js"></script>'
LOCAL_TW = '<script src="./vendor/tailwindcss.min.js"></script>'
PWA_HEAD_EXTRAS = (
    '  <link rel="manifest" href="./manifest.json" />\n'
    '  <link rel="apple-touch-icon" href="./icon-192.png" />\n'
)
SW_REG_SCRIPT = (
    "    if ('serviceWorker' in navigator && location.protocol.startsWith('http')) {\n"
    "      window.addEventListener('load', () => navigator.serviceWorker.register('./sw.js').catch(() => {}));\n"
    "    }\n"
    "    renderAll();"
)


def build():
    catalog = json.loads((ROOT / "data" / "catalog.json").read_text(encoding="utf-8"))
    coupons = json.loads((ROOT / "data" / "coupons.json").read_text(encoding="utf-8"))
    template = (ROOT / "template.html").read_text(encoding="utf-8")
    matcher_js = (ROOT / "matcher.js").read_text(encoding="utf-8").replace("</script>", "<\\/script>")

    meta = dict(catalog.get("meta", {}))
    if not meta.get("lastUpdated"):
        meta["lastUpdated"] = meta.get("collectedAt", "")
    catalog["meta"] = meta

    bundle = {
        "meta": meta,
        "stores": catalog["stores"],
        "coupons": coupons,
        "products": catalog["products"],
    }
    payload = json.dumps(bundle, ensure_ascii=False, separators=(",", ":")).replace("</script>", "<\\/script>")
    base_html = template.replace("__GEPRADAR_MATCHER_JS__", matcher_js).replace("__GEPRADAR_DATA_JSON__", payload)

    # 1. Self-contained GitHub Pages Web PWA build (zero external CDN dependencies)
    pages_html = base_html.replace(REMOTE_TW, LOCAL_TW)
    pages_html = pages_html.replace('  <link rel="manifest" href="./manifest.json" />\n', PWA_HEAD_EXTRAS)
    pages_html = pages_html.replace("    renderAll();", SW_REG_SCRIPT, 1)

    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_INDEX.write_text(pages_html, encoding="utf-8")
    DOCS_404.write_text(pages_html, encoding="utf-8")
    (DOCS_DIR / ".nojekyll").write_text("", encoding="utf-8")

    # Sync static JSON for GitHub Pages runtime hydration
    docs_data_dir = DOCS_DIR / "data"
    docs_data_dir.mkdir(parents=True, exist_ok=True)
    static_catalog_path = docs_data_dir / "catalog.json"
    static_catalog_payload = {
        "lastUpdated": meta.get("lastUpdated", ""),
        "meta": meta,
        "stores": catalog["stores"],
        "products": catalog["products"],
    }
    static_catalog_path.write_text(
        json.dumps(static_catalog_payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    print(f"Built {DOCS_INDEX} ({DOCS_INDEX.stat().st_size / 1024:.1f} KB)")
    print(f"Synced {static_catalog_path} ({static_catalog_path.stat().st_size / 1024:.1f} KB)")

    # 2. Optional standalone single-file preview artifact (only when running in workspace with artifact dir)
    if DEFAULT_ARTIFACT.parent.exists():
        standalone_html = base_html.replace('  <link rel="manifest" href="./manifest.json" />\n', "")
        DEFAULT_ARTIFACT.write_text(standalone_html, encoding="utf-8")
        print(f"Built {DEFAULT_ARTIFACT} ({DEFAULT_ARTIFACT.stat().st_size / 1024:.1f} KB)")

    print(
        f"Products: {len(catalog['products'])} | "
        f"Multi-store: {meta.get('multiStoreProducts', 0)} | "
        f"Cross-border HU+SK: {meta.get('crossBorderHuSkProducts', 0)} | "
        f"lastUpdated: {meta.get('lastUpdated', '')}"
    )


if __name__ == "__main__":
    build()
