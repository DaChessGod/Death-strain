# Claude-written. Runs the placeholder benchmark (web/py/bench_step.py) under
# native CPython, so browser numbers can be compared with native ones.
# Usage:  python scripts/bench_native.py [500000 1000000 ...]
import json
import platform
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web" / "py"))
from bench_step import run_benchmark  # noqa: E402

sizes = [int(a) for a in sys.argv[1:] if not a.startswith("--")] or [500_000, 1_000_000]
print(f"Python {platform.python_version()} on {platform.platform()}")
for n in sizes:
    r = run_benchmark(n)
    mb = 1024 * 1024
    print(
        f"N={n:>9,}  setup {r['setup_s']:.3f}s  step median {r['step_median_s']:.3f}s "
        f"(first {r['step_first_s']:.3f}s)  resident {r['resident_bytes']/mb:.1f} MB "
        f"({r['bytes_per_life_resident']:.0f} B/life)  peak {r['peak_bytes_step']/mb:.1f} MB "
        f"({r['bytes_per_life_peak']:.0f} B/life)"
    )
    if "--json" in sys.argv:
        print(json.dumps(r, indent=2))
