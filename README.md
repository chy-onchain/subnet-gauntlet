<p align="center">
  <img src="assets/logo.svg" alt="Subnet Gauntlet logo — a subnet hexagon with the kappa cliff inside" width="160">
</p>

# Subnet Gauntlet

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](pyproject.toml)
[![Dependencies: none](https://img.shields.io/badge/dependencies-none-brightgreen)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)](LICENSE)

**Stress-test your Bittensor incentive mechanism locally — before a collusion
ring, a Sybil cluster, or a weight-copying validator does it for you on
testnet.**

Subnet Gauntlet is a deterministic, zero-dependency simulator for subnet
owners and validator developers. You describe a network (miners, validators,
stake, attacker behaviour) in a JSON scenario, run it through a
Yuma-style stake-weighted consensus with kappa clipping, and get back the
only number that matters first: **what share of emission do attackers
capture, and which mechanism change actually stops them?**

Every number in this README comes from running the scenarios in this repo.
Reproduce them yourself with the commands below — same seed, same result,
every machine.

## Run it in one command

Requires Python 3.10+. No dependencies, no API keys, no network, nothing
to install.

```bash
git clone <this-repo> && cd subnet-gauntlet
python3 -m subnet_gauntlet demo
```

That runs the whole story — collusion A/B, Sybil/copycat detection, the
honest control group — and writes standalone HTML + JSON reports to
`results/` (single file, inline CSS, no server). Then model your own
subnet:

```bash
cp scenarios/template.json scenarios/my-subnet.json   # edit: your miners, stake, attack
python3 -m subnet_gauntlet validate scenarios/my-subnet.json
python3 -m subnet_gauntlet compare scenarios/my-subnet.json
```

`scenarios/template.json` documents every field inline (JSON has no
comments, so the docs live in `_comment` fields Gauntlet ignores).
Mistype something and you get one line naming the file, the field, and
the fix — never a traceback:

```
$ python3 -m subnet_gauntlet validate scenarios/my-subnet.json
error: scenarios/my-subnet.json: top level has unknown field 'epoch'. Did you mean 'epochs'? Fix: use only ['description', 'epochs', 'miner_groups', 'name', 'seed', 'validators'] (prefix a field with '_' to keep it as a comment)
```

Run the test suite with:

```bash
python3 -m unittest discover -s tests -v   # 29 tests
```

## The problem this solves

A subnet owner designs a scoring function and an incentive mechanism, then
discovers its failure modes live: a validator ring boosts its own mediocre
miners, one operator registers eight UIDs that submit the same response and
gets paid eight times, a validator copies last epoch's consensus weights
and earns rewards for zero evaluation work. By then, emission has already
flowed to attackers and honest miners have already left.

The expensive part is not detecting these attacks after the fact. It is
knowing, *at design time*, whether a proposed defence — tighter kappa
clipping, a diversity penalty, a support-dispersion penalty — actually
reduces attacker take, and what it costs honest miners. Subnet Gauntlet
makes that an A/B test you run in seconds.

## What the A/B tests show (real output)

### Collusion: kappa clipping has a cliff

Scenario `collusion-attack`: 14 honest miners, a 5-miner ring of mediocre
quality (0.35–0.52) boosted 8× by 3 colluding validators who together hold
just over half of validator stake.

```
mechanism          kappa   div   sup  attacker   honest    lazy   gini
baseline            0.50  0.00  0.00    20.50%   78.48%   1.02%  0.259
strict-clipping     0.35  0.00  0.00     7.77%   91.11%   1.13%  0.362  attacker -62.1% vs baseline
diversity           0.50  0.75  0.00    20.50%   78.48%   1.02%  0.259  attacker +0.0% vs baseline
support             0.50  0.00  0.75     8.75%   90.09%   1.16%  0.352  attacker -57.3% vs baseline
full-gauntlet       0.35  0.75  0.75     3.09%   95.73%   1.18%  0.404  attacker -84.9% vs baseline
```

The `sweep` command finds exactly where your cliff is, on your own
stake distribution:

```
$ python3 -m subnet_gauntlet sweep scenarios/collusion-attack.json
Sweep kappa on 'collusion-attack' (base: baseline, seed 1337)
     kappa   attacker    honest  attacker take
      0.20     7.45%   91.43%  #######
      0.35     7.77%   91.11%  ########
      0.45     8.09%   90.74%  ########
      0.50    20.50%   78.48%  #####################
      0.60    18.73%   80.31%  ###################

Cliff: kappa 0.45 -> 0.50 moves attacker take by +12.41% in one step.
```

The finding worth knowing before launch: **kappa clipping is a cliff, not
a slope.** While colluders hold less than kappa of stake, their boost is
clipped away almost entirely. The moment their stake share crosses kappa,
the clipping threshold lands inside their own weights and the ring steals
20.50% of emission. Lowering kappa to 0.35 moves the cliff (attacker take
−62.1%). A support-dispersion penalty — penalising miners whose
stake-weighted mean weight sits far above the median validator's weight —
independently cuts the take by 57.3%. Combined: **20.50% → 3.09%**, honest
share 78.48% → 95.73%. The diversity penalty does nothing here, correctly:
the ring's responses are not clones. Each defence is specific, and the
table proves which knob addresses which attack.

### Sybil + copycat: one response, paid 6.4 times

Scenario `sybil-and-copycat`: 12 honest miners, 8 Sybil UIDs submitting
near-identical responses, 2 copycat miners replaying a top honest miner,
2 validators copying last epoch's consensus weights.

```
mechanism          kappa   div   sup  attacker   honest    lazy   gini
baseline            0.50  0.00  0.00    20.27%   78.21%   1.52%  0.391
strict-clipping     0.35  0.00  0.00    20.13%   78.41%   1.46%  0.393  attacker -0.7% vs baseline
diversity           0.50  0.75  0.00     6.42%   91.81%   1.77%  0.504  attacker -68.3% vs baseline
support             0.50  0.00  0.75    20.28%   78.24%   1.49%  0.391  attacker +0.0% vs baseline
```

Detection (label-free — it never reads the scenario's ground-truth tags)
finds both weight-copying validators (mean correlation with previous
consensus: 1.000), the 8-miner clone cluster capturing 10.4% of emission
for one unique response, and both copycat/honest clone pairs. The diversity
penalty pays a clone cluster roughly once instead of N times — and
deliberately exempts the best-scoring member of each cluster, so the honest
miner being copied is not punished for being copied. Attacker take:
**20.27% → 6.42%**.

### The control group matters

Scenario `honest-baseline` (no attackers) is the guard rail: a defence
that "works" by taxing honest miners is a bad defence. Across all five
mechanism variants, honest emission share stays at 98.01–98.02%. The
defences cost honest miners nothing when nobody is attacking.

## How it works

- **Miners** have true quality and a response fingerprint. Behaviours:
  `honest`, `lazy` (intermittent effort), `copycat` (replays a strong
  miner's previous response, degraded), `collusion` (ring member),
  `sybil` (cluster of near-identical fingerprints, correlated noise).
- **Validators** have stake and a strategy: `honest` (score through own
  sampling noise, superlinear weight), `copycat` (submits last epoch's
  consensus as weights), `colluder` (multiplies ring miners' weights).
- **Consensus** is stake-weighted with Yuma-style kappa clipping: for each
  miner, every validator's weight is clipped to the kappa stake-quantile
  of the weights that miner received. Incentive is the stake-weighted sum
  of clipped weights, normalised to emission shares. Validator trust and
  bond are tracked against consensus.
- **Defence mechanisms** (the A/B knobs): `kappa`, `diversity_penalty`
  (clone-fingerprint penalty, best cluster member exempt),
  `support_penalty` (support-dispersion penalty). Five named variants ship
  in `subnet_gauntlet/core.py`; `python3 -m subnet_gauntlet mechanisms`
  lists them.
- **Detection** is label-free and evidence-based: weight-copying
  (correlation with lagged consensus), fingerprint clone clusters
  (union-find over cosine similarity > 0.97, with emission multiplier),
  narrow-support boosts (emission vs quality share + support dispersion +
  top supporters), squeezed quality miners, and emission concentration
  (Gini + HHI). Ground-truth behaviour tags are used only afterwards, to
  score attacker take.
- **Scenarios** are compact JSON (counts, quality ranges, stake ranges,
  seed) expanded deterministically. Start from `scenarios/template.json`
  — every field documented inline — and model your subnet's miner count,
  your validator stake distribution, and the attack you fear. The stake
  distribution is the field to get right: the collusion cliff lives in
  the stake shares, and `validate` prints colluders' stake share against
  both kappa values before you even simulate.

## CLI

Every subcommand has `--help` with examples. The six commands:

```bash
# The whole story, no arguments: 3 scenarios + HTML/JSON reports
python3 -m subnet_gauntlet demo

# Check a scenario file (fields, ranges, ring/colluder wiring)
python3 -m subnet_gauntlet validate scenarios/template.json

# One scenario, one mechanism, terminal + JSON + HTML report
python3 -m subnet_gauntlet run scenarios/collusion-attack.json \
    --mechanism full-gauntlet --out results/run.json --html results/run.html

# A/B all mechanism variants on the same scenario and seed
python3 -m subnet_gauntlet compare scenarios/collusion-attack.json \
    --html results/compare.html

# Sweep one knob across values and name the cliff step
python3 -m subnet_gauntlet sweep scenarios/collusion-attack.json
python3 -m subnet_gauntlet sweep scenarios/sybil-and-copycat.json \
    --parameter diversity_penalty --values 0.25,0.50,0.75,0.90

# List mechanism variants and what each defence does
python3 -m subnet_gauntlet mechanisms
```

Sensible defaults throughout: `demo` needs no arguments, `run` defaults
to the baseline mechanism, output directories are created for you.
Also installable: `pip install .` provides the `subnet-gauntlet` command.
The library API (`load_scenario`, `validate_scenario`, `simulate`,
`compare_mechanisms`, `sweep_parameter`) is importable for embedding in a subnet's own test
suite or CI, so a mechanism change that re-opens an attack fails a test
instead of reaching testnet. Malformed scenarios raise `ScenarioError`
with the field and the fix, in the library exactly as in the CLI.

## Honest limitations

- This is a design-time simulation, not a chain client. It models
  incentive mechanics, not Bittensor's full Yuma consensus, tempo,
  registration costs, or alpha/TAO economics. It complements testnet
  deployment; it does not replace it.
- Fingerprints are synthetic vectors. A real subnet must derive response
  similarity from its own task outputs (embeddings, hashes, overlap
  metrics) — Gauntlet shows what to do with that signal, and the
  similarity threshold is a parameter to tune, not a universal constant.
- Attackers here are stylised. Adaptive attackers who probe the penalty
  thresholds will do better than these fixed strategies; the scenario
  format exists so you can model the adaptive variant you fear and check
  whether your parameters still hold.
- Quality is simulator ground truth used for diagnostics (emission vs
  quality share). Detection of copying, clones, and narrow support uses
  only weights, fingerprints, and emission — signals a real subnet has.

## Roadmap

1. Import real metagraph snapshots (stake/weight matrices) as scenarios,
   so owners can replay their live subnet against attack injections.
2. Adaptive attacker strategies (threshold-probing Sybils, rotating rings).
   (Parameter sweeps shipped in 0.3.0: `sweep` finds the kappa cliff.)
3. CI mode: assert attacker take below a budget across a scenario suite,
   for subnet repos that want mechanism regression tests.
4. Response-similarity adapters for common task types (text embeddings,
   image hashes, prediction overlap).

## How this maps to Track 2 judging

Built for the 2026 Bittensor Global Hackathon (HackQuest), Track 2 —
Developer Tools & Infrastructure. Against the official criteria:

- **Developer Experience & Usability (30%)** — one zero-argument
  `demo` command from a fresh clone; nothing to install (stdlib only);
  `scenarios/template.json` documents every field inline; `validate`
  catches wiring mistakes (a colluder targeting a ring that does not
  exist) before simulation; every error names the file, the field, and
  the fix; `--help` on every subcommand carries runnable examples.
- **Technical Quality & Reliability (25%)** — deterministic seeded
  expansion and simulation (same seed, same result, asserted in tests);
  29 tests covering determinism, the kappa cliff itself, detection,
  defence specificity, validation errors, and the CLI; label-free
  detection so results mean something outside the simulator.
- **Ecosystem Impact & Adoption Potential (20%)** — every subnet is an
  incentive mechanism exposed to adversarial miners and validators from
  day one, and mechanism design is currently tested live or not at all.
  Scenario JSON + an importable API mean a subnet team models its own
  network in minutes and can gate mechanism changes in CI.
- **Innovation & Differentiation (15%)** — mechanism A/B as a
  first-class workflow, with findings a dashboard cannot give you:
  kappa clipping is a cliff at the colluders' stake share, each defence
  is specific to one attack, and the honest control group proves the
  defences are not a tax on honest miners.
- **Open-Source & Community Readiness (10%)** — MIT licence,
  [CONTRIBUTING.md](CONTRIBUTING.md) with concrete recipes for adding
  behaviours, strategies, detectors, scenarios, and variants, and the
  ground rules that keep the tool trustworthy (stdlib only,
  deterministic, label-free detection, numbers from real runs).

New code written during the hackathon; no pre-existing project.
MIT licensed — see `LICENSE`.
