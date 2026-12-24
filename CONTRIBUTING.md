# Contributing to Subnet Gauntlet

Gauntlet is a design-time tool: its value is that a subnet owner can trust
the number it prints. Contributions that keep that trust — new attacker
models, new detectors with evidence, scenarios from real subnets — are
the most welcome kind.

## Ground rules

- **Pure Python stdlib, always.** No dependencies, no network, no API
  keys. If a feature needs numpy, it needs a different design.
- **Deterministic.** Same scenario + same seed = same result on every
  machine. Anything random goes through the seeded `random.Random`
  instances in `core.py`; never the global RNG, never dict-order luck,
  never wall-clock time.
- **Detection stays label-free.** Detectors may use weights,
  fingerprints, stake, and emission — signals a real subnet has. They
  must never read ground-truth `behaviour`/`group` tags; those exist
  only to score attacker take afterwards. A detector that peeks is a
  detector that proves nothing.
- **Numbers in docs come from runs.** If you change the engine, re-run
  the scenarios and update README/PITCH figures in the same commit.
  Never hand-edit a number into existence.
- **Errors teach.** Malformed input raises `ScenarioError` naming the
  file, the field, and the fix (see `validate_scenario` in
  `subnet_gauntlet/core.py`). No tracebacks for user mistakes.

## Run the tests

```bash
python3 -m unittest discover -s tests -v
python3 -m subnet_gauntlet demo --out-dir /tmp/gauntlet-demo
```

Both must pass from a clean checkout with nothing installed. New
behaviour needs a test; new error paths need a test asserting the
message names the field and the fix.

## Add a miner behaviour

1. Add the name to `MINER_BEHAVIOURS` in `subnet_gauntlet/core.py`
   (and to `ATTACKER_BEHAVIOURS` if it should count as attacker take).
2. Teach `expand_scenario` how its fingerprint is generated (honest
   miners expand first, so copycat-style behaviours can clone them).
3. Teach `_observed_scores` how its per-epoch score is produced.
   Correlated noise (one operator, many UIDs) is modelled there — see
   the Sybil branch.
4. Document it in `scenarios/template.json` (the `_comment` fields) and
   in the README's "How it works".
5. Add a scenario or extend one, plus a test proving the behaviour
   actually captures (or fails to capture) emission. An attacker model
   that cannot steal anything in baseline proves nothing about a
   defence.

## Add a validator strategy

Same shape: name in `VALIDATOR_STRATEGIES`, weight logic in
`_validator_weights`, validation for any new fields in
`validate_scenario` (unknown fields are rejected, so new fields must be
allow-listed there), template + README documentation, and a test.

## Add a detector

Detectors live in `detect()` in `core.py` and return dicts with
`type`, `subject`, `evidence` (numbers, not adjectives), and a plain
`explanation` a subnet owner can act on. Bar for acceptance:

- Fires on the attack scenario it targets, with evidence values a test
  can assert on.
- Does **not** fire on `scenarios/honest-baseline.json`. False positives
  on the control group kill trust in every other detection.
- Thresholds are named constants or mechanism parameters, not magic
  numbers buried in arithmetic.

## Add a scenario

Copy `scenarios/template.json`. A good scenario asks one question
("can X steal more than Y%?"), states it in `description`, uses a stake
distribution you can defend, and is small enough to run in a second.
Validate before committing:

```bash
python3 -m subnet_gauntlet validate scenarios/your-scenario.json
python3 -m subnet_gauntlet compare scenarios/your-scenario.json
```

If the scenario demonstrates a new finding, add its real output to the
README — and check the honest-baseline control still holds.

## Add a mechanism variant

Variants are `Mechanism` entries in `MECHANISM_VARIANTS` plus a blurb
in `MECHANISM_BLURBS` (`cli.py`) explaining what defence it turns on.
A variant earns its place by changing an A/B outcome on a shipped
scenario; a knob that moves nothing is documentation debt. If you add
a new *parameter* to `Mechanism`, wire it through `to_dict()`, the
`mechanisms` command, and a test showing it is specific (helps its
target attack, does not magically fix the others — see
`test_each_defence_is_specific`).

## Style

Match the existing code: type hints, docstrings that explain *why*,
comments at the mechanism-design decisions (clipping, penalties,
detection thresholds), not at the syntax. Keep functions in `core.py`
pure and importable — the library API (`load_scenario`, `simulate`,
`compare_mechanisms`, `validate_scenario`) is a feature, subnet teams
embed it in their own CI.

## Licence

MIT, same as the project. By contributing you agree your work ships
under it. The logo (`assets/`) is original project artwork under the
same licence; regenerate the PNG with `python3 assets/make_logo.py`
(Pillow, dev-only).
