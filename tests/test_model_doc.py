"""The model documentation cannot drift from the code (engine/deathstrain/model_doc.py). Claude-written, 13 Dec 2026."""
import re
from pathlib import Path

from deathstrain import model_doc, shareholders
from deathstrain.game_state import ProfitCriterion
from loaders.world import load_world_inputs

ROOT = Path(__file__).resolve().parents[1]
TAG = re.compile(r"A-[A-Z0-9]+(?:-[A-Z0-9]+)*")


def test_every_tag_in_the_engine_is_in_the_register():
    in_code = set()
    for f in (ROOT / "engine" / "deathstrain").glob("*.py"):
        if f.name != "model_doc.py":
            in_code |= set(TAG.findall(f.read_text(encoding="utf-8")))
    registered = {r["tag"] for r in model_doc.registry()}
    assert in_code - model_doc.NOT_TAGS - registered == set()


def test_every_tag_has_a_status_and_none_is_stale():
    reg = model_doc.registry()
    assert all(r["status"] in model_doc.STATUS_LEGEND for r in reg), [r["tag"] for r in reg if r["status"] not in model_doc.STATUS_LEGEND]
    assert set(model_doc.STATUS) - {r["tag"] for r in reg} == set()


def test_prose_claims_that_two_constants_agree():
    assert shareholders.COST_OF_EQUITY == ProfitCriterion().rdr  # "the cost of equity = the profit test's RDR"


def test_model_md_is_up_to_date():
    expected = model_doc.render_markdown(load_world_inputs())
    assert (ROOT / "docs" / "model.md").read_text(encoding="utf-8") == expected, "run scripts/build_model_doc.py"


def test_json_has_all_sections():
    import json
    d = json.loads(model_doc.as_json())
    assert [s["id"] for s in d["sections"]] == [i for i, _, _ in model_doc.SECTIONS]
    assert len(d["registry"]) > 100
