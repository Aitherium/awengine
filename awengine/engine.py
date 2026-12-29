"""Unified World Engine facade: tick simulation, continuity, dreaming, and imagination."""

from __future__ import annotations

import json
import logging
import os
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Sequence

logger = logging.getLogger("awengine.engine")


def _ssl_ctx(url: str) -> ssl.SSLContext | None:
    if not url.startswith("https://"):
        return None
    ca = (os.environ.get("AITHER_CA_BUNDLE") or os.environ.get("SSL_CERT_FILE") or "").strip()
    if ca and os.path.isfile(ca):
        return ssl.create_default_context(cafile=ca)
    ctx = ssl.create_default_context()
    if "127.0.0.1" in url or "localhost" in url:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _http_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    timeout: float = 1.5,
) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout, context=_ssl_ctx(url)) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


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
            "entities": self.entities,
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
        self.cns_url = (cns_url or os.environ.get("AITHER_CNS_URL") or "").strip().rstrip("/")
        self.prometheus_url = (
            prometheus_url or os.environ.get("AITHER_PROMETHEUS_WORLD_URL") or ""
        ).strip().rstrip("/")
        self.saga_url = (saga_url or os.environ.get("AITHER_SAGA_URL") or "").strip().rstrip("/")
        self.timeout_s = float(timeout_s)
        self._worlds: dict[str, WorldState] = {}

    def _get_world(self, world_id: str) -> WorldState:
        ws = self._worlds.get(world_id)
        if ws is None:
            ws = WorldState(world_id=world_id, tick=0, metrics={"energy": 1.0, "stability": 1.0})
            self._worlds[world_id] = ws
        return ws

    def _probe_url(self, base_url: str) -> bool:
        if not base_url:
            return False
        try:
            res = _http_json("GET", f"{base_url}/health", timeout=self.timeout_s)
            return bool(res.get("ok", True))
        except (OSError, ValueError, urllib.error.URLError) as exc:
            logger.debug("Engine probe skipped (%s): %s", base_url, exc)
            return False

    def status(self) -> EngineStatus:
        model_ok = False
        try:
            from awmodel import UnifiedWorldModel  # type: ignore[import-not-found]

            model_ok = UnifiedWorldModel(timeout_s=self.timeout_s).status().ok
        except Exception as exc:  # noqa: BLE001 - optional peer package
            logger.debug("awmodel status probe skipped: %s", exc)
        return EngineStatus(
            ok=True,
            cns_ok=self._probe_url(self.cns_url),
            prometheus_ok=self._probe_url(self.prometheus_url),
            saga_ok=self._probe_url(self.saga_url),
            model_ok=model_ok,
            active_worlds=len(self._worlds),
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
            except (OSError, ValueError, urllib.error.URLError) as exc:
                logger.debug("Remote Prometheus tick skipped: %s", exc)

        ws = self._get_world(world_id)
        for _ in range(n_steps):
            ws.tick += 1
            if action:
                for key, val in action.items():
                    if isinstance(val, (int, float)):
                        ws.metrics[key] = float(ws.metrics.get(key, 0.0)) + float(val)
                    else:
                        ws.entities[str(key)] = {"value": val, "updated_tick": ws.tick}
        return TickResult(
            ok=True,
            plane="embedded_sim",
            world_id=world_id,
            tick=ws.tick,
            steps_advanced=n_steps,
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            state=ws.to_dict(),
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
        ws = self._get_world(world_id)
        violations: list[str] = []
        established = {f.strip().lower() for f in ws.facts}
        for raw_fact in proposed_facts:
            low = raw_fact.strip().lower()
            if not low:
                continue
            if low.startswith("not ") and low[4:].strip() in established:
                violations.append(f"contradicts established fact: {raw_fact}")
            for inv in invariants:
                inv_low = inv.strip().lower()
                if inv_low and f"not {inv_low}" in low:
                    violations.append(f"violates invariant '{inv}': {raw_fact}")
        if not violations:
            ws.facts.extend([f.strip() for f in proposed_facts if f.strip()])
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
        if self.cns_url:
            try:
                raw = _http_json(
                    "POST",
                    f"{self.cns_url}/imagine",
                    payload={"query": query, "horizon": max(1, int(horizon))},
                    timeout=self.timeout_s,
                )
                return DreamResult(
                    ok=True,
                    plane="cns_http",
                    query=query,
                    horizon=max(1, int(horizon)),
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
                state_vec, candidates, horizon=max(1, int(horizon))
            )
            best = res.best_idx or 0
            cvar = res.cvar_scores[best] if res.cvar_scores else 0.0
            return DreamResult(
                ok=res.ok,
                plane=f"awmodel:{res.plane}",
                query=query,
                horizon=max(1, int(horizon)),
                cvar_score=cvar,
                summary=f"Imagined {horizon}-step rollout (best_idx={best}, cvar={cvar:.3f})",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                details=res.to_dict(),
            )
        except Exception as exc:  # noqa: BLE001 - standalone local fallback
            logger.debug("awmodel dream fallback: %s", exc)
            return DreamResult(
                ok=True,
                plane="embedded_dream",
                query=query,
                horizon=max(1, int(horizon)),
                cvar_score=round(seed - 0.25, 4),
                summary=f"Embedded {horizon}-step dream rollout for '{query[:60]}'",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
            )
