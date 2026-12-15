"""Run one bounded image-to-JSON request and preserve its research trace."""

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image, ImageOps
from pydantic import ValidationError

from eyes.gemini import GeminiError, generate_observation
from eyes.schemas import ProductObservation


def write_json(path: Path, value: dict):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--source-type", choices=["official_detail_image", "package_label_photo", "official_page_capture", "unclassified"], default="unclassified")
    args = parser.parse_args()
    image_path = args.image.resolve()
    original = image_path.read_bytes()
    if len(original) > 12 * 1024 * 1024:
        parser.error("Choose a source image under 12 MiB.")
    with Image.open(io.BytesIO(original)) as image:
        if image.width * image.height > 25_000_000:
            parser.error("Choose a source image under 25 megapixels.")
        image = ImageOps.exif_transpose(image).convert("RGB")
        original_size = list(image.size)
        image.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=92)
        input_size = list(image.size)
    image_bytes = buffer.getvalue()
    prompt = (ROOT / "prompts/extract_product_v1.txt").read_text(encoding="utf-8")
    schema = ProductObservation.model_json_schema()
    runs_root = ROOT / "experiments/vlm_smoke"
    runs_root.mkdir(parents=True, exist_ok=True)
    # Reserve 100 KRW before each attempt; keep it reserved after ambiguous failures.
    # This local guard applies to this smoke runner, not other programs or accounts.
    reserved = sum(
        json.loads(path.read_text(encoding="utf-8")).get("reserved_cost_krw", 0)
        for path in runs_root.glob("*/run.json")
    )
    if reserved + 100 > 8000:
        parser.error("Local API budget guard reached. Reconcile provider usage first.")
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    run_dir = runs_root / run_id
    run_dir.mkdir()
    (run_dir / "input.jpg").write_bytes(image_bytes)
    (run_dir / "prompt.txt").write_text(prompt, encoding="utf-8")
    write_json(run_dir / "schema.json", schema)
    metadata = {
        "run_id": run_id,
        "model": "gemini-3.1-flash-lite",
        "method": "VLM_ONLY_SMOKE_NOT_P1",
        "source_type": args.source_type,
        "source_image": str(image_path.relative_to(ROOT)) if image_path.is_relative_to(ROOT) else image_path.name,
        "source_sha256": hashlib.sha256(original).hexdigest(),
        "input_sha256": hashlib.sha256(image_bytes).hexdigest(),
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "schema_sha256": hashlib.sha256(json.dumps(schema, sort_keys=True).encode()).hexdigest(),
        "source_size": original_size,
        "input_size": input_size,
        "preprocessing": "EXIF transpose, RGB, longest side <=2048, JPEG quality 92",
        "temperature": 0,
        "max_output_tokens": 2048,
        "reserved_cost_krw": 100,
        "status": "request_pending",
        "ocr_verified": False,
    }
    write_json(run_dir / "run.json", metadata)
    started = time.perf_counter()
    exit_code = 0
    try:
        response = generate_observation(
            metadata["model"], base64.b64encode(image_bytes).decode("ascii"), prompt, schema
        )
        write_json(run_dir / "response.json", response)
        metadata["usage"] = response.get("usageMetadata", {})
        metadata["returned_model_version"] = response.get("modelVersion")
        candidates = response.get("candidates", [])
        if not candidates or candidates[0].get("finishReason") != "STOP":
            raise ValueError("The model did not complete an observation.")
        parts = candidates[0].get("content", {}).get("parts", [])
        raw_text = "".join(part.get("text", "") for part in parts if not part.get("thought"))
        observation = ProductObservation.model_validate_json(raw_text)
        write_json(run_dir / "observation.json", observation.model_dump())
        metadata["status"] = "success"
        usage = metadata["usage"]
        input_tokens = usage.get("promptTokenCount", 0)
        output_tokens = usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0)
        metadata["paid_price_reference_usd"] = round((input_tokens * 0.25 + output_tokens * 1.50) / 1_000_000, 8)
        metadata["pricing_reference"] = "https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite"
        metadata["billing_note"] = "Paid-price token estimate in USD, not a confirmed invoice. Free tier may apply."
    except GeminiError as error:
        metadata.update(status="provider_error", http_status=error.status_code, error=str(error))
        exit_code = 1
    except (ValueError, ValidationError) as error:
        metadata.update(status="invalid_model_output", error_type=type(error).__name__)
        exit_code = 1
    finally:
        metadata["latency_seconds"] = round(time.perf_counter() - started, 3)
        write_json(run_dir / "run.json", metadata)
        print(json.dumps({"run_directory": str(run_dir), **metadata}, ensure_ascii=False, indent=2))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
