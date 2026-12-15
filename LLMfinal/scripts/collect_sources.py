"""Finalize locally captured official-page sources without any model/API calls.

Capture: set EYES_NODE_MODULES and run capture_official_pages.cjs with bundled Node.
Finalize after visual inspection: python scripts/collect_sources.py --visually-reviewed
The source images remain local; this script does not grant redistribution rights.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse

import requests
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def file_info(path: Path) -> dict:
    content = path.read_bytes()
    result = {"sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)}
    with Image.open(path) as image:
        image.verify()
    with Image.open(path) as image:
        result["pixels"] = list(image.size)
        result["format"] = image.format
    return result


def summary_fields(text: str) -> dict:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    result = {"product_name": lines[0]}
    for label, key in [("중량", "weight_text"), ("칼로리", "energy_text"), ("소비기한", "shelf_life_text"), ("알러지 성분", "contains_text")]:
        result[key] = lines[lines.index(label) + 1] if label in lines and lines.index(label) + 1 < len(lines) else None
    raw = result["contains_text"]
    # Only transcribe positive listed entries. Empty/absent summaries are unknown.
    contains = [part.strip() for part in raw.replace(" 함유", "").split(",")] if raw and raw not in ("-", "없음", "해당없음") else None
    result["allergens"] = {"contains": contains, "may_contain": None, "contains_text": raw, "may_contain_text": None, "scope": "visible_official_summary_only", "complete_package_label_verified": False}
    if raw and "오리지널 :" in raw and "어니언 :" in raw:
        # One visible field describes two variants; do not invent a shared list.
        result["allergens"]["contains"] = None
        result["allergens"]["status"] = "variant_ambiguous"
        result["allergens"]["contains_by_variant"] = {"오리지널": ["우유", "대두", "쇠고기"], "어니언": ["밀", "우유", "대두"]}
    else:
        result["allergens"]["status"] = "visible_list" if contains else "unknown_not_visible"
    result["variant_note"] = "치즈맛 기준" if "*치즈맛 기준" in text else "공식 페이지 기본 요약; 앞면에 함께 표시된 모든 맛에 일반화하지 않음"
    result["sugar"] = {"g": None, "basis": None, "evidence_text": None, "status": "unknown_not_visible"}
    result["ingredients"] = {"text": None, "status": "unknown_not_visible"}
    result["visible_text"] = text
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--visually-reviewed", action="store_true", help="Use only after personally inspecting all captured images.")
    args = parser.parse_args()
    probes = json.loads((ROOT / "data/manifests/page_capture_probe.json").read_text(encoding="utf-8"))
    if len(probes) != 12:
        raise ValueError(f"Expected 12 captures; found {len(probes)}")
    entries = []
    for i, row in enumerate(probes):
        full = ROOT / row["image_path"]
        partial = ROOT / row["partial_image_path"]
        bounds, partial_bounds = row["bounds"], row["partial_bounds"]
        crop_box = [round(partial_bounds["x"] - bounds["x"]), round(partial_bounds["y"] - bounds["y"]), round(partial_bounds["width"]), round(partial_bounds["height"])]
        # Preserve the independently captured browser thumbnail, then derive the
        # inference partial losslessly from the full image to avoid subpixel drift.
        browser_thumb = partial.with_name(f"{row['id']}_thumb_browser.png")
        if not browser_thumb.exists() and partial.exists():
            browser_thumb.write_bytes(partial.read_bytes())
        with Image.open(full) as captured:
            x, y, w, h = crop_box
            captured.crop((x, y, x+w, y+h)).save(partial)
        reference = summary_fields(row["visible_text"])
        original_assets = []
        for index, url in enumerate(row["image_sources"]):
            suffix = Path(urlparse(url).path).suffix.lower() or ".bin"
            asset = full.parent / f"{row['id']}_asset{index + 1}{suffix}"
            if not asset.exists():
                response = requests.get(url, timeout=40)
                response.raise_for_status()
                asset.write_bytes(response.content)
            original_assets.append({"source_url": url, "image_path": asset.relative_to(ROOT).as_posix(), **file_info(asset)})
        entries.append({
            "id": row["id"], "name": reference["product_name"], "manufacturer": row["manufacturer"],
            "family": row["product_family"], "split": "development" if i < 4 else "evaluation",
            "source_type": "official_page_capture", "source_url": row["source_url"],
            "image_path": row["image_path"], "partial_image_path": row["partial_image_path"],
            "retrieved_at": row["retrieved_at"], "image_metadata": file_info(full),
            "partial_image_metadata": file_info(partial), "official_image_assets": original_assets,
            "source_html": {"path": row["html_path"], "sha256": hashlib.sha256((ROOT / row["html_path"]).read_bytes()).hexdigest()},
            "capture": {"method": "Chromium screenshot of unchanged live manufacturer page DOM", "viewport": [1440,1200], "device_scale_factor": 1, "selector": ".brand-detail (first visible/default panel)", "page_bounds": bounds, "selected_variant": "page_default_panel", "variant_warning": "Front thumbnail may display several flavours; this record transcribes only the visible default summary. It is not a separate label for every pictured flavour."},
            "derivation": {"partial_parent_id": row["id"], "partial_method": "lossless pixel crop of the full screenshot at the original .thumb bounds; product front image only; allergen summary excluded", "partial_box_in_full": crop_box, "independent_browser_thumbnail_path": browser_thumb.relative_to(ROOT).as_posix()},
            "visible_reference": reference,
            "partial_visible_reference": {"product_name": reference["product_name"], "allergens": {"contains": None, "may_contain": None, "contains_text": None, "may_contain_text": None, "scope": "unknown_front_only"}, "sugar": {"g": None, "basis": None, "evidence_text": None, "status": "unknown_not_visible"}, "ingredients": {"text": None, "status": "unknown_not_visible"}},
            "review_status": "assistant_visual_review" if args.visually_reviewed else "assistant_draft", "user_review_status": "pending", "human_gold": False,
            "copyright": "COPYRIGHT ORION CORP. ALL RIGHT RESERVED. Manufacturer assets retained locally for source review.", "redistribution_rights": "not_verified", "model_input_policy": "Only image bytes and opaque image IDs; exclude catalog, source URLs, paths, reference fields, and HTML from inference inputs.",
        })
        if row["id"] == "S012":
            entries[-1]["partial_visible_reference"]["allergens"].update({"contains": ["땅콩"], "contains_text": "고소한땅콩 30% 함유", "scope": "front_positive_claim_only_incomplete_list", "complete_package_label_verified": False})
            entries[-1]["partial_visible_reference"].update({"weight_text": "167g", "energy_text": "770kcal"})
            entries[-1]["source_consistency_note"] = "Visible front thumbnail states 167g/770kcal while the same page's summary states 80g/373kcal. Transcribe each input's own visible field; do not merge them into one package label."
            entries[-1]["visible_reference"].update({"weight_text": None, "energy_text": None, "weight_by_region": {"summary": "80g", "front_thumbnail": "167g"}, "energy_by_region": {"summary": "373kcal", "front_thumbnail": "770kcal"}, "numeric_scope_status": "conflicting_package_sizes_on_same_page"})
    catalog_path = ROOT / "data/manifests/catalog.json"
    catalog_path.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {catalog_path}: {len(entries)} families, development=4, evaluation=8; user review pending")
    for entry in entries:
        print(entry["id"], entry["family"], entry["image_metadata"]["pixels"], entry["visible_reference"]["allergens"]["contains_text"])


if __name__ == "__main__":
    main()
