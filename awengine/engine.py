"""Unified World Engine facade: tick simulation, continuity, dreaming, and imagination."""

from __future__ import annotations

import copy
import json
import logging
import math
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("awengine.engine")

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _ssl_ctx(url: str) -> ssl.SSLContext | None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() != "https":
        return None
    ca = (os.environ.get("AITHER_CA_BUNDLE") or os.environ.get("SSL_CERT_FILE") or "").strip()
    if ca and os.path.isfile(ca):
        return ssl.create_default_context(cafile=ca)
    ctx = ssl.create_default_context()
    if (parsed.hostname or "").lower() in _LOOPBACK_HOSTS:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _http_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    timeout: float = 1.5,
) -> dict[str, Any]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"unsupported URL scheme or host: {url!r}")
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout, context=_ssl_ctx(url)) as resp:
        decoded = json.loads(resp.read().decode("utf-8", errors="replace"))
    if not isinstance(decoded, dict):
        raise TypeError(f"expected JSON object from {url}, got {type(decoded).__name__}")
    return decoded


@dataclass
class WorldState:
    """In-memory snapshot of an active simulated world."""

    world_id: str
    tick: int = 0
    entities: dict[str, dict[str, Any]] = field(default_factory=dict)
    facts: list[str] = field(default_factory=list)
    metrics: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "world_id": self.world_id,
            "tick": self.tick,
            "entities": copy.deepcopy(self.entities),
            "facts": list(self.facts),
            "metrics": dict(self.metrics),
        }


@dataclass
class TickResult:
    """Outcome of advancing a world by one or more simulation ticks."""

    ok: bool
    plane: str
    world_id: str
    tick: int
    steps_advanced: int
    latency_ms: float
    state: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "plane": self.plane,
            "world_id": self.world_id,
            "tick": self.tick,
            "steps_advanced": self.steps_advanced,
            "latency_ms": round(float(self.latency_ms), 3),
            "state": self.state,
        }


@dataclass
class ContinuityReport:
    """Result of verifying a proposed world turn against established invariants."""

    ok: bool
    plane: str
    world_id: str
    violations: list[str] = field(default_factory=list)
    latency_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "plane": self.plane,
            "world_id": self.world_id,
            "violations": list(self.violations),
            "latency_ms": round(float(self.latency_ms), 3),
        }


@dataclass
class DreamResult:
    """Result of rolling sensory state forward into an imagined trajectory."""

    ok: bool
    plane: str
    query: str
    horizon: int
    cvar_score: float
    summary: str
    latency_ms: float
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "plane": self.plane,
            "query": self.query,
            "horizon": self.horizon,
            "cvar_score": round(float(self.cvar_score), 6),
            "summary": self.summary,
            "latency_ms": round(float(self.latency_ms), 3),
            "details": self.details,
        }


@dataclass
class EngineStatus:
    """Health of remote engine planes plus embedded local engine."""

    ok: bool
    cns_ok: bool
    prometheus_ok: bool
    saga_ok: bool
    model_ok: bool
    active_worlds: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "cns_ok": self.cns_ok,
            "prometheus_ok": self.prometheus_ok,
            "saga_ok": self.saga_ok,
            "model_ok": self.model_ok,
            "active_worlds": self.active_worlds,
        }


def _resolve_url(explicit: str | None, env_var: str) -> str:
    raw = os.environ.get(env_var) if explicit is None else explicit
    return (raw or "").strip().rstrip("/")


def _negated_phrase(text: str) -> str | None:
    m = re.match(r"^not\s+(.+)$", text)
    return m.group(1).strip() if m else None


class WorldEngineFacade:
    """Single door uniting simulation ticks, continuity checks, CNS dreaming, and imagination."""

    def __init__(
        self,
        *,
        cns_url: str | None = None,
        prometheus_url: str | None = None,
        saga_url: str | None = None,
        timeout_s: float = 1.5,
    ) -> None:
        self.cns_url = _resolve_url(cns_url, "AITHER_CNS_URL")
        self.prometheus_url = _resolve_url(prometheus_url, "AITHER_PROMETHEUS_WORLD_URL")
        self.saga_url = _resolve_url(saga_url, "AITHER_SAGA_URL")
        self.timeout_s = max(0.05, float(timeout_s))
        self._worlds: dict[str, WorldState] = {}
        self._lock = threading.RLock()

    def _get_world(self, world_id: str) -> WorldState:
        with self._lock:
            ws = self._worlds.get(world_id)
            if ws is None:
                ws = WorldState(
                    world_id=world_id, tick=0, metrics={"energy": 1.0, "stability": 1.0}
                )
                self._worlds[world_id] = ws
            return ws

    def _probe_url(self, base_url: str) -> bool:
        if not base_url:
            return False
        try:
            res = _http_json("GET", f"{base_url}/health", timeout=self.timeout_s)
            return bool(res.get("ok", True))
        except (OSError, TypeError, ValueError, urllib.error.URLError) as exc:
            logger.debug("Engine probe skipped (%s): %s", base_url, exc)
            return False

    def status(self) -> EngineStatus:
        model_ok = False
        try:
            from awmodel import UnifiedWorldModel  # type: ignore[import-not-found]

            model_ok = UnifiedWorldModel(timeout_s=self.timeout_s).status().ok
        except Exception as exc:  # noqa: BLE001 - optional peer package
            logger.debug("awmodel status probe skipped: %s", exc)
        with self._lock:
            active_worlds = len(self._worlds)
        return EngineStatus(
            ok=True,
            cns_ok=self._probe_url(self.cns_url),
            prometheus_ok=self._probe_url(self.prometheus_url),
            saga_ok=self._probe_url(self.saga_url),
            model_ok=model_ok,
            active_worlds=active_worlds,
        )

    def tick(
        self,
        world_id: str,
        *,
        steps: int = 1,
        action: dict[str, Any] | None = None,
    ) -> TickResult:
        """Advance a world by ``steps`` ticks (remote Prometheus if configured, else embedded)."""
        t0 = time.perf_counter()
        n_steps = max(1, int(steps))
        if self.prometheus_url:
            try:
                raw = _http_json(
                    "POST",
                    f"{self.prometheus_url}/tick",
                    payload={"world_id": world_id, "steps": n_steps, "action": action or {}},
                    timeout=self.timeout_s,
                )
                return TickResult(
                    ok=True,
                    plane="prometheus_http",
                    world_id=world_id,
                    tick=int(raw.get("tick", n_steps)),
                    steps_advanced=n_steps,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    state=raw,
                )
            except (OSError, TypeError, ValueError, urllib.error.URLError) as exc:
                logger.debug("Remote Prometheus tick skipped: %s", exc)

        with self._lock:
            ws = self._get_world(world_id)
            for _ in range(n_steps):
                ws.tick += 1
                if action:
                    for key, val in action.items():
                        if (
                            isinstance(val, (int, float))
                            and not isinstance(val, bool)
                            and math.isfinite(float(val))
                        ):
                            ws.metrics[key] = float(ws.metrics.get(key, 0.0)) + float(val)
                        else:
                            ws.entities[str(key)] = {"value": val, "updated_tick": ws.tick}
            snapshot = ws.to_dict()
            cur_tick = ws.tick
        return TickResult(
            ok=True,
            plane="embedded_sim",
            world_id=world_id,
            tick=cur_tick,
            steps_advanced=n_steps,
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            state=snapshot,
        )

    def check_continuity(
        self,
        world_id: str,
        proposed_facts: Sequence[str],
        *,
        invariants: Sequence[str] = (),
    ) -> ContinuityReport:
        """Verify proposed facts against established world invariants and contradictions."""
        t0 = time.perf_counter()
        if self.saga_url:
            try:
                raw = _http_json(
                    "POST",
                    f"{self.saga_url}/continuity",
                    payload={
                        "world_id": world_id,
                        "proposed_facts": list(proposed_facts),
                        "invariants": list(invariants),
                    },
                    timeout=self.timeout_s,
                )
                raw_violations = raw.get("violations")
                violations_remote = (
                    [str(v) for v in raw_violations] if isinstance(raw_violations, list) else []
                )
                return ContinuityReport(
                    ok=bool(raw.get("ok", len(violations_remote) == 0)),
                    plane="saga_http",
                    world_id=world_id,
                    violations=violations_remote,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                )
            except (OSError, TypeError, ValueError, urllib.error.URLError) as exc:
                logger.debug("Remote Saga continuity skipped: %s", exc)

        with self._lock:
            ws = self._get_world(world_id)
            violations: list[str] = []
            established = {re.sub(r"\s+", " ", f.strip().lower()) for f in ws.facts}
            seen_batch: set[str] = set()
            cleaned_facts: list[str] = []
            for raw_fact in proposed_facts:
                stripped = raw_fact.strip()
                low = re.sub(r"\s+", " ", stripped.lower())
                if not low:
                    continue
                cleaned_facts.append(stripped)
                neg = _negated_phrase(low)
                if neg is not None:
                    if neg in established or neg in seen_batch:
                        violations.append(f"contradicts established fact: {raw_fact}")
                elif f"not {low}" in established or f"not {low}" in seen_batch:
                    violations.append(f"contradicts established fact: {raw_fact}")
                for inv in invariants:
                    inv_low = re.sub(r"\s+", " ", inv.strip().lower())
                    if not inv_low:
                        continue
                    inv_neg = _negated_phrase(inv_low)
                    if inv_neg is not None:
                        if low == inv_neg:
                            violations.append(f"violates invariant '{inv}': {raw_fact}")
                    elif re.search(rf"(?:^|\b)not\s+{re.escape(inv_low)}(?:\b|$)", low):
                        violations.append(f"violates invariant '{inv}': {raw_fact}")
                seen_batch.add(low)
            if not violations:
                existing_set = set(established)
                for fact in cleaned_facts:
                    norm = re.sub(r"\s+", " ", fact.lower())
                    if norm not in existing_set:
                        ws.facts.append(fact)
                        existing_set.add(norm)
        return ContinuityReport(
            ok=len(violations) == 0,
            plane="embedded_continuity",
            world_id=world_id,
            violations=violations,
            latency_ms=(time.perf_counter() - t0) * 1000.0,
        )

    def dream(self, query: str, *, horizon: int = 4) -> DreamResult:
        """Roll sensory state forward via remote CNS or unified awmodel imagination."""
        t0 = time.perf_counter()
        n_horizon = max(1, int(horizon))
        if self.cns_url:
            try:
                raw = _http_json(
                    "POST",
                    f"{self.cns_url}/imagine",
                    payload={"query": query, "horizon": n_horizon},
                    timeout=self.timeout_s,
                )
                return DreamResult(
                    ok=True,
                    plane="cns_http",
                    query=query,
                    horizon=n_horizon,
                    cvar_score=float(raw.get("cvar_score", 0.0)),
                    summary=str(raw.get("summary") or "CNS dream completed"),
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    details=raw,
                )
            except (OSError, ValueError, urllib.error.URLError) as exc:
                logger.debug("Remote CNS dream skipped: %s", exc)

        # Delegate to awmodel if available; otherwise deterministic bounded rollout.
        seed = (sum(ord(c) for c in query) % 50) / 50.0
        state_vec = [seed, 1.0 - seed, 0.25, 0.5]
        candidates = [[0.8, 0.2, 0.1, 0.0], [-0.5, 0.5, 0.0, 0.2]]
        try:
            from awmodel import UnifiedWorldModel  # type: ignore[import-not-found]

            res = UnifiedWorldModel(timeout_s=self.timeout_s).imagine(
                state_vec, candidates, horizon=n_horizon
            )
            best = int(res.best_idx or 0)
            scores = res.cvar_scores or []
            cvar = float(scores[best]) if 0 <= best < len(scores) else 0.0
            return DreamResult(
                ok=res.ok,
                plane=f"awmodel:{res.plane}",
                query=query,
                horizon=n_horizon,
                cvar_score=cvar,
                summary=f"Imagined {n_horizon}-step rollout (best_idx={best}, cvar={cvar:.3f})",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                details=res.to_dict(),
            )
        except Exception as exc:  # noqa: BLE001 - standalone local fallback
            logger.debug("awmodel dream fallback: %s", exc)
            return DreamResult(
                ok=True,
                plane="embedded_dream",
                query=query,
                horizon=n_horizon,
                cvar_score=round(seed - 0.25, 4),
                summary=f"Embedded {n_horizon}-step dream rollout for '{query[:60]}'",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
            )
