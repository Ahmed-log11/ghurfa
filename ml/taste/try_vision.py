"""
try_vision.py

Owner: Ahmed
Purpose: Manual check of the vision model on real inspiration images (not a test: it calls the
paid API). Reads every image in a folder, prints each reading, then the combined summary.

Run from the repo root:
    python -m ml.taste.try_vision path/to/folder
Uses GHURFA_VISION_MODEL and ANTHROPIC_API_KEY from .env.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp"}


def main(folder: str) -> None:
    load_dotenv(REPO_ROOT / ".env", override=False)
    from ml.taste.style_dna import describe_image, get_vision_model, prepare_image, summarize

    llm = get_vision_model()
    if llm is None:
        sys.exit("GHURFA_VISION_MODEL is not set in .env")

    try:  # describe_image hides provider errors, so check the key and model name once first
        llm.invoke("Reply with OK.")
    except Exception as e:
        sys.exit(f"Vision model call failed: {type(e).__name__}: {e}")

    images = sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in IMAGE_TYPES)
    if not images:
        sys.exit(f"No images in {folder}")

    readings = []
    for path in images:
        start = time.perf_counter()
        try:
            reading = describe_image(llm, prepare_image(path.read_bytes()))
        except Exception as e:  # show the real error: describe_image hides provider errors
            print(f"{path.name}: ERROR {type(e).__name__}: {e}")
            continue
        took = time.perf_counter() - start
        if reading is None:
            print(f"{path.name}: no usable answer after retries ({took:.1f}s)")
        else:
            print(f"{path.name} ({took:.1f}s): styles={reading.styles} colors={reading.colors} "
                  f"materials={reading.materials} density={reading.density}")
        readings.append(reading)

    print("\nSummary:", summarize(readings).model_dump())


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m ml.taste.try_vision path/to/folder")
    main(sys.argv[1])
