"""awengine — unified Aither World Engine behind one door."""

from __future__ import annotations

from awengine.engine import (
    ContinuityReport,
    DreamResult,
    EngineStatus,
    TickResult,
    WorldEngineFacade,
    WorldState,
)

__version__ = "0.1.0"

__all__ = [
    "ContinuityReport",
    "DreamResult",
    "EngineStatus",
    "TickResult",
    "WorldEngineFacade",
    "WorldState",
    "__version__",
]
