# awengine

The unified Aither World Engine — one door for tick-based world simulation (`tick`), narrative and invariant continuity checking (`continuity`), sensory dreaming (`dream`), and latent imagination.

Connects to live fleet services (CNS/Prospector, Prometheus, Saga) when reachable and falls back cleanly to an embedded local deterministic world simulator backed by `awmodel` and `awpredict` — zero external dependencies required for local runs.

## Install

```bash
# Core stdlib CLI + embedded deterministic simulator
pip install awengine

# With JEPA world-model & neuron swarm integration
pip install 'awengine[all]'
```

## Quickstart

```bash
# Inspect live fleet + embedded world-engine readiness
awengine status

# Advance a named world by N simulation ticks
awengine tick --world demo --steps 3

# Roll sensory state forward into an imagined trajectory
awengine dream --query "forecast GPU stall risk over next 5 minutes"

# Check proposed world facts against invariants
awengine continuity
```

## How It Fits the `aw*` Stack

- **`awmodel` / `awpredict`:** Supplies latent JEPA rollouts and CVaR risk estimates during `dream` and `tick`.
- **`awneuron`:** Fires pre-action world-state neurons in parallel so planners see simulated risks before mutating live systems.
- **`awharness`:** Bundles `awengine` in `pip install 'awharness[all]'`.

## Links

- Repository: https://github.com/Aitherium/awengine
- Stack integration guide: https://developer.aitherium.com/developers/aw-stack-integration

License: Apache-2.0
