"""Command-line interface for Subnet Gauntlet.

    python3 -m subnet_gauntlet demo
    python3 -m subnet_gauntlet compare scenarios/collusion-attack.json
    python3 -m subnet_gauntlet run scenarios/sybil-and-copycat.json \
        --out results/sybil.json --html results/sybil.html
    python3 -m subnet_gauntlet sweep scenarios/collusion-attack.json
    python3 -m subnet_gauntlet validate scenarios/template.json
    python3 -m subnet_gauntlet mechanisms

Design rule: a subnet owner who mistypes a path or a scenario field gets
one line naming the file, the field, and the fix — never a traceback.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .core import (
    MECHANISM_VARIANTS,
    ScenarioError,
    compare_mechanisms,
    load_scenario,
    simulate,
    sweep_parameter,
)
from .report import html_report, terminal_compare, terminal_report

MECHANISM_BLURBS = {
    "baseline": "Yuma-style kappa clipping at 0.50, no extra defences. "
                "This is roughly what ships by default.",
    "strict-clipping": "kappa lowered to 0.35. Moves the collusion cliff: "
                       "a boosting ring now needs only 35% of stake "
                       "against it to be clipped, instead of 50%.",
    "diversity": "Clone-fingerprint penalty 0.75. Pays a Sybil/copycat "
                 "cluster roughly once; best cluster member exempt so "
                 "the copied honest miner is not punished.",
    "support": "Support-dispersion penalty 0.75. Penalises miners whose "
               "stake-weighted mean weight sits far above the median "
               "validator's — the signature of a boosting ring.",
    "full-gauntlet": "All three defences together: kappa 0.35 + diversity "
                     "0.75 + support 0.75.",
}

DEMO_SCENARIOS = ("collusion-attack", "sybil-and-copycat", "honest-baseline")


def _write(path: str | Path, content: str) -> Path:
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    except OSError as exc:
        raise ScenarioError(
            f"{target}: cannot write output file ({exc.strerror or exc}). "
            "Fix: pick a path in a directory you can write to.") from None
    print(f"wrote {target}")
    return target


def _find_scenarios_dir() -> Path:
    """Locate the shipped scenarios/ directory.

    Works from a repo checkout regardless of the caller's cwd: first
    ./scenarios, then the scenarios/ next to the package (repo root).
    """
    candidates = [Path.cwd() / "scenarios",
                  Path(__file__).resolve().parent.parent / "scenarios"]
    for candidate in candidates:
        if all((candidate / f"{name}.json").is_file()
               for name in DEMO_SCENARIOS):
            return candidate
    raise ScenarioError(
        "demo: cannot find the shipped scenarios/ directory "
        f"(looked in {candidates[0]} and {candidates[1]}). Fix: run demo "
        "from the repo root, or point run/compare at your own scenario "
        "file, e.g. `python3 -m subnet_gauntlet compare "
        "path/to/scenario.json`.")


def _cmd_demo(out_dir: str) -> int:
    """One command, no arguments: the whole story, with files to open."""
    scenarios_dir = _find_scenarios_dir()
    out = Path(out_dir)
    print("Subnet Gauntlet demo — three scenarios, same seed each time, "
          "only the mechanism changes.\n")

    collusion = load_scenario(scenarios_dir / "collusion-attack.json")
    rows = compare_mechanisms(collusion)
    print("1) Collusion ring boosted by validators holding just over "
          "half of stake.")
    print("   Kappa clipping is a cliff: cross the colluders' stake "
          "share and the boost stops being clipped.\n")
    print(terminal_compare(collusion.name, rows))
    baseline = simulate(collusion, MECHANISM_VARIANTS["baseline"])
    _write(out / "demo-collusion-attack.html", html_report(baseline, rows))
    _write(out / "demo-collusion-attack.json",
           json.dumps({"scenario": collusion.name, "seed": collusion.seed,
                       "variants": rows}, indent=2) + "\n")

    sybil = load_scenario(scenarios_dir / "sybil-and-copycat.json")
    result = simulate(sybil, MECHANISM_VARIANTS["baseline"])
    print("\n2) Sybil cluster + copycat miners + weight-copying "
          "validators, baseline mechanism.")
    print("   Detection is label-free: weights, fingerprints and "
          "emission only.\n")
    print(terminal_report(result))
    sybil_rows = compare_mechanisms(sybil)
    print(terminal_compare(sybil.name, sybil_rows))
    _write(out / "demo-sybil-and-copycat.html",
           html_report(result, sybil_rows))
    _write(out / "demo-sybil-and-copycat.json",
           json.dumps(result, indent=2) + "\n")

    honest = load_scenario(scenarios_dir / "honest-baseline.json")
    print("\n3) Control group — no attackers. A defence that taxes "
          "honest miners is a bad defence.\n")
    print(terminal_compare(honest.name, compare_mechanisms(honest)))

    print(f"\nOpen {out / 'demo-collusion-attack.html'} or "
          f"{out / 'demo-sybil-and-copycat.html'} for the standalone "
          "reports (single file, no server).")
    print("Next: copy scenarios/template.json, model your own subnet, "
          "then `python3 -m subnet_gauntlet validate <file>` and "
          "`python3 -m subnet_gauntlet compare <file>`.")
    return 0


def _cmd_validate(path: str) -> int:
    scenario = load_scenario(path)
    behaviours: dict[str, int] = {}
    for miner in scenario.miners:
        behaviours[miner.behaviour] = behaviours.get(miner.behaviour, 0) + 1
    strategies: dict[str, int] = {}
    for validator in scenario.validators:
        strategies[validator.strategy] = \
            strategies.get(validator.strategy, 0) + 1
    total_stake = sum(v.stake for v in scenario.validators)
    print(f"{path}: OK — scenario {scenario.name!r}, seed {scenario.seed}, "
          f"{scenario.epochs} epochs")
    print("  miners:     " + ", ".join(
        f"{count} {name}" for name, count in sorted(behaviours.items())))
    print("  validators: " + ", ".join(
        f"{count} {name}" for name, count in sorted(strategies.items()))
        + f" (total stake {total_stake:,.0f})")
    colluder_stake = sum(v.stake for v in scenario.validators
                         if v.strategy == "colluder")
    if colluder_stake:
        print(f"  colluders hold {colluder_stake / total_stake:.1%} of "
              "stake — compare with kappa 0.50 (baseline) / 0.35 "
              "(strict-clipping): above kappa, clipping stops "
              "protecting you.")
    print("  run it:     python3 -m subnet_gauntlet compare " + path)
    return 0


def _cmd_mechanisms() -> int:
    for mech in MECHANISM_VARIANTS.values():
        print(f"{mech.name}")
        print(f"  kappa={mech.kappa}  "
              f"diversity_penalty={mech.diversity_penalty}  "
              f"support_penalty={mech.support_penalty}")
        print(f"  {MECHANISM_BLURBS[mech.name]}")
    print("\nA/B them on a scenario: python3 -m subnet_gauntlet compare "
          "scenarios/collusion-attack.json")
    return 0


def _cmd_sweep(scenario_path: str, parameter: str, values_text: str,
               mechanism: str, out: str | None) -> int:
    scenario = load_scenario(scenario_path)
    try:
        values = [float(v) for v in values_text.split(",") if v.strip()]
    except ValueError:
        raise ScenarioError(
            f"sweep: --values {values_text!r} is not a comma-separated "
            "list of numbers. Fix: e.g. --values 0.20,0.30,0.40,0.50."
        ) from None
    result = sweep_parameter(scenario, parameter, values,
                             MECHANISM_VARIANTS[mechanism])
    print(f"Sweep {parameter} on {scenario.name!r} "
          f"(base: {mechanism}, seed {scenario.seed})")
    print(f"{parameter:>10}  {'attacker':>9}  {'honest':>8}  attacker take")
    for row in result["rows"]:
        bar = "#" * round(row["attacker_emission_share"] * 100)
        print(f"{row['value']:>10.2f}  "
              f"{row['attacker_emission_share']:>8.2%}  "
              f"{row['honest_emission_share']:>7.2%}  {bar}")
    cliff = result["cliff"]
    if cliff and abs(cliff["delta"]) >= 0.02:
        print(f"\nCliff: {parameter} {cliff['from_value']:.2f} -> "
              f"{cliff['to_value']:.2f} moves attacker take by "
              f"{cliff['delta']:+.2%} in one step. That is the flip "
              "point: on the wrong side of it, clipping stops "
              "protecting you.")
    if out:
        _write(out, json.dumps(result, indent=2) + "\n")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="subnet-gauntlet",
        description="Stress-test a Bittensor subnet incentive mechanism "
                    "locally, before testnet: how much emission do "
                    "collusion rings, Sybil clusters and weight-copying "
                    "validators capture, and which mechanism change "
                    "actually stops them?",
        epilog="Start here:  python3 -m subnet_gauntlet demo\n"
               "Your subnet: copy scenarios/template.json, then "
               "validate + compare it.\n"
               "No dependencies, no API keys, no network. Same seed, "
               "same result, every machine.",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version",
                        version=f"subnet-gauntlet {__version__}")
    sub = parser.add_subparsers(dest="command", required=True,
                                metavar="command")

    demo = sub.add_parser(
        "demo",
        help="run the whole story in one command (no arguments needed)",
        description="Run all three shipped scenarios: collusion A/B, "
                    "Sybil/copycat detection, and the honest control "
                    "group. Writes standalone HTML + JSON reports.",
        epilog="Example:\n"
               "  python3 -m subnet_gauntlet demo\n"
               "  python3 -m subnet_gauntlet demo --out-dir /tmp/reports",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    demo.add_argument("--out-dir", default="results",
                      help="where to write demo reports "
                           "(default: results/)")

    run = sub.add_parser(
        "run", help="run one scenario under one mechanism",
        description="Run one scenario under one mechanism variant and "
                    "print the terminal report: emission shares, "
                    "label-free detections with evidence, concentration.",
        epilog="Examples:\n"
               "  python3 -m subnet_gauntlet run "
               "scenarios/sybil-and-copycat.json\n"
               "  python3 -m subnet_gauntlet run "
               "scenarios/collusion-attack.json \\\n"
               "      --mechanism full-gauntlet --html results/run.html",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    run.add_argument("scenario", help="path to a scenario JSON file "
                                      "(see scenarios/template.json)")
    run.add_argument("--mechanism", default="baseline",
                     choices=sorted(MECHANISM_VARIANTS),
                     help="mechanism variant (default: baseline; "
                          "see `mechanisms` for what each does)")
    run.add_argument("--out", help="write full JSON result to this path")
    run.add_argument("--html",
                     help="write standalone HTML report to this path")

    compare = sub.add_parser(
        "compare", help="A/B all mechanism variants on one scenario",
        description="A/B every mechanism variant on the same scenario "
                    "and seed, so the only thing that changes is the "
                    "mechanism. This is the design-time question: which "
                    "knob cuts attacker take, and what does it cost "
                    "honest miners?",
        epilog="Example:\n"
               "  python3 -m subnet_gauntlet compare "
               "scenarios/collusion-attack.json --html results/cmp.html",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    compare.add_argument("scenario", help="path to a scenario JSON file "
                                          "(see scenarios/template.json)")
    compare.add_argument("--out", help="write comparison JSON to this path")
    compare.add_argument("--html",
                         help="write HTML report (baseline + A/B table) "
                              "to this path")

    sweep = sub.add_parser(
        "sweep", help="sweep one mechanism knob and find the cliff",
        description="Sweep one mechanism parameter (kappa, "
                    "diversity_penalty, support_penalty) across values "
                    "on the same scenario and seed, and name the cliff: "
                    "the step where attacker take flips. Kappa clipping "
                    "is a cliff at the colluders' stake share, not a "
                    "slope; this finds exactly where yours is.",
        epilog="Examples:\n"
               "  python3 -m subnet_gauntlet sweep "
               "scenarios/collusion-attack.json\n"
               "  python3 -m subnet_gauntlet sweep "
               "scenarios/sybil-and-copycat.json \\\n"
               "      --parameter diversity_penalty "
               "--values 0.25,0.50,0.75,0.90",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sweep.add_argument("scenario", help="path to a scenario JSON file")
    sweep.add_argument("--parameter", default="kappa",
                       choices=["kappa", "diversity_penalty",
                                "support_penalty"],
                       help="knob to sweep (default: kappa)")
    sweep.add_argument("--values",
                       default="0.20,0.30,0.35,0.40,0.45,0.50,0.55,0.60,0.70",
                       help="comma-separated values in (0, 1] "
                            "(default: a kappa grid around 0.50)")
    sweep.add_argument("--mechanism", default="baseline",
                       choices=sorted(MECHANISM_VARIANTS),
                       help="base variant the sweep starts from "
                            "(default: baseline)")
    sweep.add_argument("--out", help="write sweep JSON to this path")

    validate = sub.add_parser(
        "validate", help="check a scenario file and summarise it",
        description="Validate a scenario file without simulating: "
                    "field names, ranges, ring/colluder wiring. Errors "
                    "name the file, the field, and the fix.",
        epilog="Example:\n"
               "  python3 -m subnet_gauntlet validate "
               "scenarios/template.json",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    validate.add_argument("scenario", help="path to a scenario JSON file")

    sub.add_parser(
        "mechanisms", help="list mechanism variants and what each does",
        description="The five named mechanism variants and the defence "
                    "each one turns on.",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "demo":
            return _cmd_demo(args.out_dir)
        if args.command == "validate":
            return _cmd_validate(args.scenario)
        if args.command == "mechanisms":
            return _cmd_mechanisms()
        if args.command == "sweep":
            return _cmd_sweep(args.scenario, args.parameter,
                              args.values, args.mechanism, args.out)

        scenario = load_scenario(args.scenario)
        if args.command == "run":
            result = simulate(scenario, MECHANISM_VARIANTS[args.mechanism])
            print(terminal_report(result))
            if args.out:
                _write(args.out, json.dumps(result, indent=2) + "\n")
            if args.html:
                _write(args.html,
                       html_report(result, compare_mechanisms(scenario)))
            return 0
        if args.command == "compare":
            rows = compare_mechanisms(scenario)
            print(terminal_compare(scenario.name, rows))
            if args.out:
                _write(args.out, json.dumps(
                    {"scenario": scenario.name, "seed": scenario.seed,
                     "variants": rows}, indent=2) + "\n")
            if args.html:
                baseline = simulate(scenario, MECHANISM_VARIANTS["baseline"])
                _write(args.html, html_report(baseline, rows))
            return 0
    except ScenarioError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
