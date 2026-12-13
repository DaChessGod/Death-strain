"""Writes docs/model.md from the engine (deathstrain.model_doc). Claude-written (13 Dec 2026).

Run:  uv run python scripts/build_model_doc.py        (or: PYTHONPATH=engine:. python scripts/build_model_doc.py)
Add --check to fail instead of writing when docs/model.md is out of date (CI and tests use the same function).
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "engine"), str(ROOT)]

from deathstrain.model_doc import render_markdown  # noqa: E402
from loaders.world import load_world_inputs  # noqa: E402

OUT = ROOT / "docs" / "model.md"


def main() -> int:
    text = render_markdown(load_world_inputs())
    if "--check" in sys.argv:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            print("docs/model.md is out of date: run scripts/build_model_doc.py")
            return 1
        return 0
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(text):,} characters)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
