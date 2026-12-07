"""Additive evidence ledger integrity; not a substitute for execution receipts."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "docs" / "audits" / "issue155"


def test_additive_evidence_ledger_preserves_scope_and_open_gates() -> None:
    ledger = json.loads((AUDIT / "evidence_ledger.json").read_text(encoding="utf-8"))
    baseline = json.loads((AUDIT / "scenarios.json").read_text(encoding="utf-8"))
    assert ledger["schema"] == "concord.issue155.evidence/1"
    assert ledger["baseline"] == baseline["baseline"]
    assert ledger["qualified_tree"] == ledger["ci"]["pr_merge_tree"]
    assert [row["id"] for row in ledger["gates"]] == [
        row["id"] for row in baseline["scenarios"]
    ]
    assert all(row["status"] == "NOT_RUN" for row in baseline["scenarios"])
    assert ledger["ci"]["source_jobs_pass"] == 16
    lanes = ledger["ci"]["installed_lanes"]
    assert {(row["os"], row["python"], row["core"]) for row in lanes} == {
        (os, python, core)
        for os, python in (("ubuntu-latest", "3.11"), ("windows-latest", "3.14"))
        for core in ("0.6.6", "0.6.7")
    }
    assert sum(row["installed_pass"] for row in lanes) == 112
    assert all(row["installed_skip"] == 0 for row in lanes)
    assert len({row["job"] for row in lanes}) == len(lanes) == 4
    assert len({row["artifact"] for row in lanes}) == len(lanes)
    for row in ledger["gates"]:
        assert row["scope"] and row["limitation"] and row["owner"]
        if row["status"] == "PASS":
            assert row["references"]
        for path in row["references"]:
            assert (ROOT / path).is_file(), path
    outstanding = ledger["outstanding"]
    assert len({row["id"] for row in outstanding}) == len(outstanding)
    assert all(row["owner"] and row["consequence"] for row in outstanding)
    assert all(row["status"] in {
        "NOT_RUN", "BLOCKED_EXTERNAL", "NOT_APPLICABLE",
    } for row in outstanding)
    assert any(row["id"] == "F2.suite_release" and row["status"] == "BLOCKED_EXTERNAL"
               for row in outstanding)
