"""The baseline scenario ledger must account for every ticket gate."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_scenario_ledger_has_exact_required_gates_and_references() -> None:
    path = ROOT / "docs" / "audits" / "issue155" / "scenarios.json"
    ledger = json.loads(path.read_text(encoding="utf-8"))
    assert ledger["schema"] == "concord.issue155.scenarios/1"
    assert ledger["baseline"] == "2920fdf317883aad43895e36497aa159fe9c69b5"
    assert ledger["baseline_tree"] == "b52bcac5c6ce47a79c26f761242bdab13c10254d"
    assert ledger["core_versions"] == ["0.6.6", "0.6.7"]
    assert [item["students"] for item in ledger["classes"]] == [29, 30]
    assert [item["cluster_sizes"] for item in ledger["classes"]] == [
        [5, 5, 5, 5, 4, 5],
        [6, 5, 5, 3, 6, 5],
    ]
    rows = ledger["scenarios"]
    assert [row["id"] for row in rows] == [
        "A1", "A2", "B1", "B2", "C1", "C2", "D1", "D2",
        "E1", "E2", "F1", "F2", "G1", "G2",
    ]
    for row in rows:
        for field in ("requirement", "menu_route", "prior_evidence", "gap", "owner"):
            assert row[field]
        # This is the frozen initial inventory, not a mutable pass certificate.
        assert row["status"] == "NOT_RUN"
        assert row["references"]
        for reference in row["references"]:
            assert (ROOT / reference).is_file(), reference
