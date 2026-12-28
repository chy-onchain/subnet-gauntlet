"""Tests for Subnet Gauntlet. Run: python3 -m unittest discover -s tests -v"""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from subnet_gauntlet.cli import main as cli_main
from subnet_gauntlet.core import (
    MECHANISM_VARIANTS,
    ScenarioError,
    compare_mechanisms,
    expand_scenario,
    kappa_clip_threshold,
    load_scenario,
    simulate,
    sweep_parameter,
    validate_scenario,
)

ROOT = Path(__file__).resolve().parent.parent
SCENARIOS = ROOT / "scenarios"


def load(name):
    return load_scenario(SCENARIOS / f"{name}.json")


class TestDeterminism(unittest.TestCase):
    def test_same_seed_same_result(self):
        scenario = load("collusion-attack")
        first = simulate(scenario, MECHANISM_VARIANTS["baseline"])
        second = simulate(scenario, MECHANISM_VARIANTS["baseline"])
        self.assertEqual(json.dumps(first, sort_keys=True),
                         json.dumps(second, sort_keys=True))

    def test_scenario_expansion_is_deterministic(self):
        spec = json.loads((SCENARIOS / "sybil-and-copycat.json").read_text())
        a = expand_scenario(spec)
        b = expand_scenario(spec)
        self.assertEqual([m.quality for m in a.miners],
                         [m.quality for m in b.miners])
        self.assertEqual([v.stake for v in a.validators],
                         [v.stake for v in b.validators])

    def test_emission_shares_sum_to_one(self):
        result = simulate(load("sybil-and-copycat"),
                          MECHANISM_VARIANTS["full-gauntlet"])
        total = sum(r["emission_share"] for r in result["miners"])
        self.assertAlmostEqual(total, 1.0, places=4)


class TestKappaClipping(unittest.TestCase):
    def test_minority_boost_is_clipped(self):
        # 3 honest validators (stake 100 each) rate a miner 0.01;
        # 1 colluder (stake 100) rates it 0.50. At kappa=0.5 the
        # threshold is reached inside the honest group, so the boost
        # is clipped down to the honest level.
        threshold = kappa_clip_threshold(
            weights=[0.01, 0.01, 0.01, 0.50],
            stakes=[100, 100, 100, 100], kappa=0.5)
        self.assertEqual(threshold, 0.01)

    def test_majority_boost_passes_at_kappa_half(self):
        # Colluders hold 60% of stake: the kappa=0.5 threshold lands in
        # their weights and the boost survives. This cliff is the exact
        # failure the collusion scenario demonstrates.
        threshold = kappa_clip_threshold(
            weights=[0.01, 0.01, 0.50, 0.50],
            stakes=[100, 100, 150, 150], kappa=0.5)
        self.assertEqual(threshold, 0.50)
        # Lowering kappa to 0.35 moves the cliff: honest stake (40%)
        # now reaches the threshold first.
        threshold_strict = kappa_clip_threshold(
            weights=[0.01, 0.01, 0.50, 0.50],
            stakes=[100, 100, 150, 150], kappa=0.35)
        self.assertEqual(threshold_strict, 0.01)


class TestDetection(unittest.TestCase):
    def test_weight_copying_detected(self):
        result = simulate(load("sybil-and-copycat"),
                          MECHANISM_VARIANTS["baseline"])
        copying = [d for d in result["detections"]
                   if d["type"] == "weight-copying"]
        self.assertEqual(len(copying), 2)
        for det in copying:
            self.assertGreater(
                det["evidence"]["mean_corr_with_prev_consensus"], 0.97)

    def test_sybil_cluster_detected(self):
        result = simulate(load("sybil-and-copycat"),
                          MECHANISM_VARIANTS["baseline"])
        clusters = [d for d in result["detections"]
                    if d["type"] == "fingerprint-clone-cluster"
                    and d["evidence"]["cluster_size"] >= 8]
        self.assertEqual(len(clusters), 1)
        self.assertGreater(
            clusters[0]["evidence"]["emission_multiplier_vs_single"], 3)

    def test_collusion_boost_detected(self):
        result = simulate(load("collusion-attack"),
                          MECHANISM_VARIANTS["baseline"])
        boosts = [d for d in result["detections"]
                  if d["type"] == "narrow-support-boost"]
        self.assertTrue(boosts, "expected at least one ring miner flagged")
        for det in boosts:
            self.assertTrue(det["subject"].startswith("collusion-"))
            self.assertGreater(
                det["evidence"]["support_dispersion_mean_vs_median"], 2.0)

    def test_honest_baseline_has_no_attack_detections(self):
        result = simulate(load("honest-baseline"),
                          MECHANISM_VARIANTS["baseline"])
        attack_types = {"weight-copying", "fingerprint-clone-cluster",
                        "narrow-support-boost"}
        found = {d["type"] for d in result["detections"]} & attack_types
        self.assertEqual(found, set())
        self.assertEqual(result["summary"]["attacker_emission_share"], 0.0)


class TestMechanismAB(unittest.TestCase):
    def test_full_gauntlet_cuts_collusion_take(self):
        rows = {r["mechanism"]: r
                for r in compare_mechanisms(load("collusion-attack"))}
        baseline = rows["baseline"]["attacker_emission_share"]
        full = rows["full-gauntlet"]["attacker_emission_share"]
        self.assertGreater(baseline, 0.15)          # attack really bites
        self.assertLess(full, baseline * 0.35)      # defence really works
        self.assertGreater(rows["full-gauntlet"]["honest_emission_share"],
                           rows["baseline"]["honest_emission_share"])

    def test_diversity_penalty_cuts_sybil_take(self):
        rows = {r["mechanism"]: r
                for r in compare_mechanisms(load("sybil-and-copycat"))}
        baseline = rows["baseline"]["attacker_emission_share"]
        diversity = rows["diversity"]["attacker_emission_share"]
        self.assertGreater(baseline, 0.15)
        self.assertLess(diversity, baseline * 0.5)

    def test_defences_do_not_hurt_honest_baseline(self):
        rows = compare_mechanisms(load("honest-baseline"))
        honest = [r["honest_emission_share"] for r in rows]
        self.assertLess(max(honest) - min(honest), 0.01)

    def test_each_defence_is_specific(self):
        # Diversity penalty alone must not fix collusion, and support
        # penalty alone must not fix Sybil: the A/B table is evidence
        # about which knob addresses which attack, not a magic dial.
        collusion = {r["mechanism"]: r
                     for r in compare_mechanisms(load("collusion-attack"))}
        self.assertAlmostEqual(
            collusion["diversity"]["attacker_emission_share"],
            collusion["baseline"]["attacker_emission_share"], places=3)
        sybil = {r["mechanism"]: r
                 for r in compare_mechanisms(load("sybil-and-copycat"))}
        self.assertAlmostEqual(
            sybil["support"]["attacker_emission_share"],
            sybil["baseline"]["attacker_emission_share"], places=3)


def minimal_spec():
    return {
        "name": "test-subnet",
        "seed": 7,
        "miner_groups": [
            {"behaviour": "honest", "count": 5, "quality": [0.7, 0.9]},
        ],
        "validators": [
            {"strategy": "honest", "count": 3, "stake": [800, 3000]},
        ],
    }


class TestScenarioValidation(unittest.TestCase):
    """DX: every malformed scenario names the field and the fix."""

    def assert_scenario_error(self, spec, *needles):
        with self.assertRaises(ScenarioError) as ctx:
            validate_scenario(spec, source="mine.json")
        message = str(ctx.exception)
        self.assertIn("mine.json", message)
        self.assertIn("Fix:", message)
        for needle in needles:
            self.assertIn(needle, message)

    def test_minimal_and_template_specs_are_valid(self):
        validate_scenario(minimal_spec())
        template = json.loads((SCENARIOS / "template.json").read_text())
        validate_scenario(template)  # _comment fields are ignored
        scenario = load_scenario(SCENARIOS / "template.json")
        self.assertEqual(scenario.name, "my-subnet")

    def test_missing_file_names_path_and_shipped_scenarios(self):
        with self.assertRaises(ScenarioError) as ctx:
            load_scenario(SCENARIOS / "does-not-exist.json")
        self.assertIn("does-not-exist.json", str(ctx.exception))
        self.assertIn("collusion-attack.json", str(ctx.exception))

    def test_directory_instead_of_file(self):
        with self.assertRaises(ScenarioError) as ctx:
            load_scenario(SCENARIOS)
        self.assertIn("directory", str(ctx.exception))

    def test_broken_json_reports_line_and_column(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text('{\n  "name": "x",\n  "seed": 42,\n}\n')
            with self.assertRaises(ScenarioError) as ctx:
                load_scenario(bad)
        message = str(ctx.exception)
        self.assertIn("invalid JSON", message)
        self.assertIn("line", message)
        self.assertIn("trailing commas", message)

    def test_unknown_field_suggests_the_typo_fix(self):
        spec = minimal_spec()
        spec["epoch"] = 12
        self.assert_scenario_error(spec, "'epoch'", "Did you mean 'epochs'?")

    def test_missing_required_field(self):
        spec = minimal_spec()
        del spec["seed"]
        self.assert_scenario_error(spec, "seed", "missing", "template.json")

    def test_bad_quality_range(self):
        spec = minimal_spec()
        spec["miner_groups"][0]["quality"] = [0.9, 0.2]
        self.assert_scenario_error(
            spec, "miner_groups[0].quality", "smaller number first")
        spec = minimal_spec()
        spec["miner_groups"][0]["quality"] = 0.8
        self.assert_scenario_error(spec, "[low, high]")

    def test_unknown_behaviour_and_strategy(self):
        spec = minimal_spec()
        spec["miner_groups"][0]["behaviour"] = "Honest"
        self.assert_scenario_error(spec, "behaviour", "lower-case")
        spec = minimal_spec()
        spec["validators"][0]["strategy"] = "lazy"
        self.assert_scenario_error(spec, "strategy", "colluder")

    def test_collusion_ring_needs_group_and_matching_colluder(self):
        spec = minimal_spec()
        spec["miner_groups"].append(
            {"behaviour": "collusion", "count": 3, "quality": [0.3, 0.5]})
        self.assert_scenario_error(spec, "group", "target_group")
        spec["miner_groups"][1]["group"] = "ring-alpha"
        spec["validators"].append(
            {"strategy": "colluder", "count": 1, "stake": 5000,
             "boost": 8.0, "target_group": "ring-beta"})
        self.assert_scenario_error(spec, "ring-beta", "ring-alpha")

    def test_copycat_needs_honest_miners_to_copy(self):
        spec = minimal_spec()
        spec["miner_groups"] = [
            {"behaviour": "copycat", "count": 3, "quality": [0.4, 0.6]}]
        self.assert_scenario_error(spec, "copycat", "honest")

    def test_bad_counts_seed_and_stake(self):
        spec = minimal_spec()
        spec["miner_groups"][0]["count"] = 0
        self.assert_scenario_error(spec, "count")
        spec = minimal_spec()
        spec["seed"] = "42"
        self.assert_scenario_error(spec, "seed", "integer")
        spec = minimal_spec()
        spec["validators"][0]["stake"] = [0, 3000]
        self.assert_scenario_error(spec, "stake", "above 0")


class TestCLI(unittest.TestCase):
    def run_cli(self, argv):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(stderr):
            code = cli_main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_demo_needs_no_arguments_and_writes_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = self.run_cli(["demo", "--out-dir", tmp])
            self.assertEqual(code, 0, err)
            self.assertIn("20.50%", out)       # collusion baseline
            self.assertIn("3.09%", out)        # full-gauntlet
            self.assertIn("98.01%", out)       # honest control
            for name in ("demo-collusion-attack.html",
                         "demo-collusion-attack.json",
                         "demo-sybil-and-copycat.html",
                         "demo-sybil-and-copycat.json"):
                self.assertTrue((Path(tmp) / name).is_file(), name)

    def test_validate_ok_and_bad_file_exit_codes(self):
        code, out, _ = self.run_cli(
            ["validate", str(SCENARIOS / "template.json")])
        self.assertEqual(code, 0)
        self.assertIn("OK", out)
        self.assertIn("colluders hold", out)
        code, _, err = self.run_cli(["validate", "scenarios/nope.json"])
        self.assertEqual(code, 2)
        self.assertIn("error:", err)
        self.assertNotIn("Traceback", err)

    def test_run_missing_file_is_one_actionable_line(self):
        code, _, err = self.run_cli(["run", "nope.json"])
        self.assertEqual(code, 2)
        self.assertIn("Fix:", err)
        self.assertNotIn("Traceback", err)

    def test_help_for_every_subcommand(self):
        for argv in (["--help"], ["demo", "--help"], ["run", "--help"],
                     ["compare", "--help"], ["validate", "--help"],
                     ["sweep", "--help"],
                     ["mechanisms", "--help"]):
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout), \
                    self.assertRaises(SystemExit) as ctx:
                cli_main(argv)
            self.assertEqual(ctx.exception.code, 0, argv)
            self.assertIn("usage:", stdout.getvalue())

    def test_sweep_finds_the_kappa_cliff(self):
        result = sweep_parameter(load("collusion-attack"), "kappa",
                                 [0.35, 0.45, 0.50, 0.60])
        rows = {r["value"]: r for r in result["rows"]}
        self.assertLess(rows[0.45]["attacker_emission_share"], 0.10)
        self.assertGreater(rows[0.50]["attacker_emission_share"], 0.18)
        self.assertEqual(result["cliff"]["from_value"], 0.45)
        self.assertEqual(result["cliff"]["to_value"], 0.50)
        self.assertGreater(result["cliff"]["delta"], 0.10)

    def test_sweep_rejects_bad_parameter_and_values(self):
        scenario = load("collusion-attack")
        with self.assertRaises(ScenarioError):
            sweep_parameter(scenario, "tempo", [0.5])
        with self.assertRaises(ScenarioError):
            sweep_parameter(scenario, "kappa", [])
        with self.assertRaises(ScenarioError):
            sweep_parameter(scenario, "kappa", [1.5])

    def test_sweep_cli_prints_cliff(self):
        code, out, _ = self.run_cli(
            ["sweep", str(SCENARIOS / "collusion-attack.json")])
        self.assertEqual(code, 0)
        self.assertIn("Cliff: kappa 0.45 -> 0.50", out)
        self.assertIn("20.50%", out)

    def test_mechanisms_explains_each_variant(self):
        code, out, _ = self.run_cli(["mechanisms"])
        self.assertEqual(code, 0)
        for name in MECHANISM_VARIANTS:
            self.assertIn(name, out)
        self.assertIn("cliff", out)


if __name__ == "__main__":
    unittest.main()
