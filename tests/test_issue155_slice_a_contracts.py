"""#155: frozen route anchors and installed Core capability boundary."""

from __future__ import annotations

import csv
import importlib
import importlib.metadata
import importlib.util
import json
import os
import re
from pathlib import Path

from scripts.verify_core_wheel import CORE_RELEASES, verify_installed_wheel

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "docs" / "audits" / "issue155"


def test_frozen_route_anchors_resolve_without_semantic_qualification() -> None:
    anchors = json.loads((AUDIT / "route_anchors.json").read_text(encoding="utf-8"))
    with (ROOT / anchors["frozen_matrix"]).open(encoding="utf-8", newline="") as f:
        ids = [row["operation_id"] for row in csv.DictReader(f)]
    assert len(ids) == len(set(ids)) == anchors["frozen_operations"] == 3685
    ledger = json.loads((AUDIT / "scenarios.json").read_text(encoding="utf-8"))
    rows = anchors["scenarios"]
    assert [row["id"] for row in rows] == [row["id"] for row in ledger["scenarios"]]
    for row in rows:
        mapped = row["frozen_operation_ids"]
        assert len(mapped) == len(set(mapped))
        assert set(mapped) <= set(ids)
        assert row["current_route_status"] == "NOT_RUN"
        assert row["disposition"] == (
            "HISTORICAL_ANCHOR_ONLY" if mapped else "NON_MENU_GATE"
        )


def test_release_input_inventory_matches_core_verifier() -> None:
    inventory = json.loads((AUDIT / "release_inputs.json").read_text(encoding="utf-8"))
    assets = inventory["assets"]
    assert len(assets) == 5
    for asset in assets:
        assert re.fullmatch("[0-9a-f]{64}", asset["sha256"])
    core = {
        asset["filename"]: (asset["tag"].removeprefix("v"), asset["sha256"])
        for asset in assets
        if asset["repo"] == "pds-core"
    }
    assert core == CORE_RELEASES
    meridian, suite = assets[-2:]
    assert meridian["reader_contract"] == "concord_academic_result_reader_v1"
    assert meridian["disposition"] == "CANDIDATE_FOR_REAL_INSTALLED_SMOKE"
    assert suite["disposition"] == "BLOCKED_EXTERNAL_CURRENT_COMPOSITION"


def test_actual_core_capabilities_match_admitted_release() -> None:
    version = importlib.metadata.version("pds-core")
    inventory = json.loads((AUDIT / "release_inputs.json").read_text(encoding="utf-8"))
    assets = [
        asset for asset in inventory["assets"] if asset["repo"] == "pds-core"
    ]
    expected = next(asset for asset in assets if asset["tag"] == f"v{version}")
    # CI provides the exact authenticated downloaded wheel. Local source
    # execution without this variable is only a capability observation.
    wheel = os.environ.get("PDS_CORE_WHEEL")
    if wheel:
        assert verify_installed_wheel(Path(wheel)) == version
    spec = importlib.util.find_spec("pds_core.teacher_experience")
    if version == "0.6.6":
        assert spec is None
        assert expected["expected_capabilities"] == []
    else:
        assert version == "0.6.7"
        assert spec is not None
        contract = importlib.import_module("pds_core.teacher_experience")
        assert contract.TEACHER_EXPERIENCE_CONTRACT_VERSION == "1"
        actual = contract.get_teacher_experience_capabilities()
        assert type(actual) is frozenset
        assert sorted(actual) == expected["expected_capabilities"]
        assert "notes.portability.v1" not in actual
