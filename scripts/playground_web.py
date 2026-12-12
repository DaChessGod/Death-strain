"""The playground as a local website: the real Python engine behind a page in your browser.

Claude-assisted (12 Dec 2026): written at Devon's request, in the "Build mortality.py"
thread. Not part of the engine. Run from the repo root:

    uv run python scripts/playground_web.py

It opens http://127.0.0.1:8765 . Stop it with Ctrl+C. It uses only Python's standard
library, and only listens on your own computer.
"""

import json
import sys
import threading
import webbrowser
from dataclasses import fields, replace
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent))
from playground import AGE_BAND_NAMES, GROUPS, Game  # noqa: E402  (also puts engine on the path)

from deathstrain.mortality import MortalityAssumptions  # noqa: E402

PORT = 8765
PAGE = Path(__file__).with_name("playground_web.html")
LOCK = threading.Lock()


class Session:
    """The current game and the settings it was made from."""

    def __init__(self):
        self.cfg = {"n": 100_000, "seed": 1, "dt": 0.25, "frailty_variance": 0.1, "ma": MortalityAssumptions(), "progression": True}
        self.game = Game(**self.cfg)

    def new(self, body: dict) -> None:
        cfg = dict(self.cfg)
        for key, cast in (("n", int), ("seed", int), ("dt", float), ("frailty_variance", float)):
            if key in body:
                cfg[key] = cast(body[key])
        if "progression" in body:
            cfg["progression"] = bool(body["progression"])
        if not 1_000 <= cfg["n"] <= 500_000:
            raise ValueError("Number of people must be from 1,000 to 500,000")
        if cfg["dt"] not in (1.0, 0.25):
            raise ValueError("Step must be 1 (yearly) or 0.25 (quarterly)")
        if "ma" in body:
            cfg["ma"] = replace(
                cfg["ma"],
                **{k: (tuple(v) if isinstance(v, list) else v) for k, v in body["ma"].items()},
            )
        self.game = Game(**cfg)  # raises ValueError on a bad value, leaving the old game in place
        self.cfg = cfg

    def snapshot(self) -> dict:
        g = self.game
        p, t = g.people, g.t
        alive, age = p.alive, p.age(t)
        lows = list(range(18, 99, 5))
        pyramid = [
            [int((alive & (p.sex == s) & (age >= lo) & (age < (lo + 5 if lo < 98 else 200))).sum()) for s in (0, 1)]
            for lo in lows
        ]
        total_d, total_e = g.stats["sex"][0].sum(), g.stats["sex"][1].sum()
        overall = total_d / total_e if total_e else 0.0
        groups = {}
        for name, (_, cats) in GROUPS.items():
            d, e = g.stats[name]
            groups[name] = [
                {"name": c, "deaths": int(di), "years": float(ei), "rate": float(di / ei * 1000) if ei else None}
                for c, di, ei in zip(cats, d, e)
            ]
        per_year = {}
        for step_t, n in g.deaths_by_year:
            per_year[int(step_t + 1e-9)] = per_year.get(int(step_t + 1e-9), 0) + n
        return {
            "year": t,
            "alive": int(alive.sum()),
            "dead": int((~alive).sum()),
            "mean_age": float(age[alive].mean()),
            "province": list(g.province),
            "lows": lows,
            "pyramid": pyramid,
            "overall_rate": float(overall * 1000),
            "total_deaths": int(total_d),
            "groups": groups,
            "deaths_by_year": [[y, n] for y, n in sorted(per_year.items())],
            "cfg": {k: self.cfg[k] for k in ("n", "seed", "dt", "frailty_variance", "progression")},
            "ma": {f.name: getattr(self.cfg["ma"], f.name) for f in fields(MortalityAssumptions)},
        }


SESSION = Session()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep the terminal quiet
        pass

    def reply(self, status: int, body: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def reply_json(self, status: int, data: dict) -> None:
        self.reply(status, json.dumps(data).encode(), "application/json")

    def do_GET(self):
        if self.path == "/":
            self.reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/api/state":
            with LOCK:
                self.reply_json(200, SESSION.snapshot())
        else:
            self.reply(404, b"not found", "text/plain")

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            with LOCK:
                if self.path == "/api/new":
                    SESSION.new(body)
                elif self.path == "/api/run":
                    years = int(body.get("years", 1))
                    if not 1 <= years <= 40:
                        raise ValueError("Years must be from 1 to 40")
                    SESSION.game.run_years(years)
                else:
                    self.reply(404, b"not found", "text/plain")
                    return
                self.reply_json(200, SESSION.snapshot())
        except (ValueError, TypeError, KeyError) as e:
            self.reply_json(400, {"error": str(e)})


def main() -> None:
    server = HTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}"
    print(f"Death Strain playground running at {url}  (Ctrl+C to stop)")
    threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
