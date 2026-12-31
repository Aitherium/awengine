"""Unit tests for awengine unified world engine."""

from __future__ import annotations

import json
import ssl
from unittest import mock

import pytest

from awengine import WorldEngineFacade
from awengine.cli import main
from awengine.engine import _http_json, _ssl_ctx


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


def test_ssl_ctx_only_relaxes_true_loopback_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AITHER_CA_BUNDLE", raising=False)
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    assert _ssl_ctx("http://127.0.0.1:8000") is None
    loopback = _ssl_ctx("https://127.0.0.1:8443/health")
    assert loopback is not None and loopback.verify_mode == ssl.CERT_NONE
    spoofed_query = _ssl_ctx("https://evil.example/?localhost")
    assert spoofed_query is not None and spoofed_query.verify_mode == ssl.CERT_REQUIRED
    spoofed_host = _ssl_ctx("https://127.0.0.1.evil.example/health")
    assert spoofed_host is not None and spoofed_host.verify_mode == ssl.CERT_REQUIRED


def test_http_json_rejects_non_http_scheme_and_non_object() -> None:
    with pytest.raises(ValueError, match="unsupported URL"):
        _http_json("GET", "file:///etc/passwd")

    class _FakeResp:
        def read(self) -> bytes:
            return b'["not-an-object"]'

        def __enter__(self) -> object:
            return self

        def __exit__(self, *args: object) -> None:
            return None

    with (
        mock.patch("urllib.request.urlopen", return_value=_FakeResp()),
        pytest.raises(TypeError, match="expected JSON object"),
    ):
        _http_json("GET", "http://127.0.0.1:9999/health")


def test_explicit_empty_urls_do_not_inherit_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AITHER_CNS_URL", "https://cns.example")
    monkeypatch.setenv("AITHER_PROMETHEUS_WORLD_URL", "https://prom.example")
    monkeypatch.setenv("AITHER_SAGA_URL", "https://saga.example")
    eng = WorldEngineFacade(cns_url="", prometheus_url="", saga_url="")
    assert eng.cns_url == ""
    assert eng.prometheus_url == ""
    assert eng.saga_url == ""


def test_tick_bool_is_entity_not_metric_and_state_is_copied() -> None:
    eng = WorldEngineFacade(cns_url="", prometheus_url="", saga_url="")
    res = eng.tick("w1", steps=2, action={"powered": True, "energy": 0.25})
    assert "powered" not in res.state["metrics"]
    assert res.state["entities"]["powered"]["value"] is True
    assert res.state["metrics"]["energy"] == 1.5
    # Mutating returned snapshot must not corrupt internal world state.
    res.state["entities"]["powered"]["value"] = False
    res2 = eng.tick("w1", steps=1)
    assert res2.state["entities"]["powered"]["value"] is True


def test_continuity_bidirectional_intrabatch_and_word_boundary() -> None:
    eng = WorldEngineFacade(cns_url="", prometheus_url="", saga_url="")
    # Invariant word-boundary: "not door" must not match "not doorknob"
    ok_word = eng.check_continuity("w", ["not doorknob"], invariants=["door"])
    assert ok_word.ok is True
    # Reverse contradiction: positive contradicts established negative
    rev = eng.check_continuity("w", ["doorknob"])
    assert rev.ok is False
    # Intra-batch contradiction
    batch = eng.check_continuity("w2", ["reactor stable", "not reactor stable"])
    assert batch.ok is False
    # Negative invariant violated by positive fact
    neg_inv = eng.check_continuity("w3", ["secret leaked"], invariants=["not secret leaked"])
    assert neg_inv.ok is False


def test_continuity_uses_remote_saga_when_configured() -> None:
    eng = WorldEngineFacade(cns_url="", prometheus_url="", saga_url="http://127.0.0.1:9998")
    with mock.patch(
        "awengine.engine._http_json",
        return_value={"ok": False, "violations": ["saga mismatch"]},
    ):
        rep = eng.check_continuity("w", ["fact"])
    assert rep.plane == "saga_http"
    assert rep.ok is False
    assert rep.violations == ["saga mismatch"]


def test_dream_clamps_horizon_and_cli_action(capsys: object) -> None:
    eng = WorldEngineFacade(cns_url="", prometheus_url="", saga_url="")
    res = eng.dream("zero horizon test", horizon=0)
    assert res.horizon == 1
    assert "1-step" in res.summary

    rc = main(["tick", "--world", "act", "--action", '{"energy": 2.0, "online": true}', "--json"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert out["state"]["metrics"]["energy"] == 3.0
    assert out["state"]["entities"]["online"]["value"] is True

    rc_bad = main(["tick", "--action", "[1,2]"])
    assert rc_bad == 2
