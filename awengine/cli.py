"""CLI for awengine — unified Aither World Engine."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

from awengine import WorldEngineFacade, __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="awengine",
        description="Unified Aither World Engine CLI (tick, continuity, dream, status).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    for name, help_text in (
        ("status", "Check live status of CNS, Prometheus, Saga, and awmodel planes"),
        ("doctor", "Verify local and remote world-engine readiness"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--json", action="store_true", dest="as_json")

    p_tick = sub.add_parser("tick", help="Advance a world by N simulation ticks")
    p_tick.add_argument("--world", default="default", help="World identifier")
    p_tick.add_argument("--steps", type=int, default=1)
    p_tick.add_argument("--action", default="", help="Optional JSON object describing tick action")
    p_tick.add_argument("--json", action="store_true", dest="as_json")

    p_dream = sub.add_parser("dream", help="Roll sensory state forward into an imagined trajectory")
    p_dream.add_argument("--query", required=True, help="Scenario or forecast query")
    p_dream.add_argument("--horizon", type=int, default=4)
    p_dream.add_argument("--json", action="store_true", dest="as_json")

    p_cont = sub.add_parser("continuity", help="Check proposed world facts against invariants")
    p_cont.add_argument("--world", default="default")
    p_cont.add_argument("--fact", action="append", default=[], help="Proposed fact (repeatable)")
    p_cont.add_argument("--invariant", action="append", default=[], help="Invariant (repeatable)")
    p_cont.add_argument("--json", action="store_true", dest="as_json")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    eng = WorldEngineFacade()

    if args.command in ("status", "doctor"):
        st = eng.status()
        if args.as_json:
            print(json.dumps(st.to_dict(), indent=2))
        else:
            print(
                f"awengine {__version__}: ok={st.ok} cns={st.cns_ok} "
                f"prometheus={st.prometheus_ok} saga={st.saga_ok} model={st.model_ok}"
            )
        return 0

    if args.command == "tick":
        action = None
        if args.action:
            try:
                parsed_action = json.loads(args.action)
            except ValueError as exc:
                print(f"awengine: invalid --action JSON: {exc}", file=sys.stderr)
                return 2
            if not isinstance(parsed_action, dict):
                print("awengine: --action must be a JSON object", file=sys.stderr)
                return 2
            action = parsed_action
        res = eng.tick(args.world, steps=args.steps, action=action)
        print(json.dumps(res.to_dict(), indent=2) if args.as_json else json.dumps(res.to_dict()))
        return 0 if res.ok else 1

    if args.command == "dream":
        res = eng.dream(args.query, horizon=args.horizon)
        if args.as_json:
            print(json.dumps(res.to_dict(), indent=2))
        else:
            print(f"[{res.plane}] {res.summary} ({res.latency_ms:.2f} ms)")
        return 0 if res.ok else 1

    if args.command == "continuity":
        res = eng.check_continuity(args.world, args.fact, invariants=args.invariant)
        print(json.dumps(res.to_dict(), indent=2) if args.as_json else json.dumps(res.to_dict()))
        return 0 if res.ok else 1

    return 2


if __name__ == "__main__":
    sys.exit(main())
