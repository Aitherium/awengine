"""Unit tests for awengine unified world engine."""

from __future__ import annotations

import json

from awengine import WorldEngineFacade
from awengine.cli import main


def test_embedded_tick_and_continuity() -> None:
    eng = WorldEngineFacade(cns_url="", prometheus_url="", saga_url="")
    t1 = eng.tick("demo", steps=3, action={"energy": 0.5, "hero": "awake"})
    assert t1.ok is True
    assert t1.tick == 3
    assert t1.state["metrics"]["energy"] == 2.5

    ok_rep = eng.check_continuity("demo", ["bridge intact"], invariants=["bridge intact"])
    assert ok_rep.ok is True
    bad_rep = eng.check_continuity("demo", ["not bridge intact"], invariants=["bridge intact"])
    assert bad_rep.ok is False
    assert len(bad_rep.violations) >= 1


def test_dream_runs_cleanly_standalone() -> None:
    eng = WorldEngineFacade(cns_url="", prometheus_url="", saga_url="")
    res = eng.dream("check gpu memory headroom", horizon=4)
    assert res.ok is True
    assert res.horizon == 4


def test_cli_tick_json(capsys: object) -> None:
    rc = main(["tick", "--world", "cli-test", "--steps", "2", "--json"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert out["ok"] is True
    assert out["tick"] == 2
