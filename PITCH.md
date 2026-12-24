# Subnet Gauntlet — pitch & submission pack

Track: **Track 2 — Tools & Infrastructure**, 2026 Bittensor Global
Hackathon (HackQuest). Everything below is ready to paste into the
submission form. All numbers are from running the scenarios in this repo
(same seed → same result).

---

## Project name

Subnet Gauntlet

## One-line description

A local, deterministic stress-test simulator that shows subnet owners how
much emission collusion rings, Sybil clusters, and weight-copying
validators capture from their incentive mechanism — and which mechanism
change actually stops them — before testnet.

## Problem

Subnet owners design a scoring function and incentive mechanism, then
discover its failure modes live: a validator ring boosts its own mediocre
miners, one operator registers eight UIDs submitting the same response and
gets paid eight times, a validator copies last epoch's consensus weights
and earns rewards for zero evaluation work. By the time these are visible
on-chain, emission has flowed to attackers and honest miners have left.
There is no standard way to A/B test a mechanism defence at design time
and measure both attacker take and the cost to honest miners.

## Solution

Subnet Gauntlet models miners (honest, lazy, copycat, collusion ring,
Sybil cluster), validators (honest, weight-copying, colluding, with real
stake distribution), and Yuma-style stake-weighted consensus with kappa
clipping, in pure Python stdlib — no dependencies, no API keys, no network.
Scenarios are compact JSON with a seed, so results are reproducible and
shareable. Label-free detection flags weight-copying (correlation with
lagged consensus), fingerprint clone clusters, narrow-support boosts, and
emission concentration (Gini/HHI), each with numeric evidence. The core
workflow is mechanism A/B: same scenario, same seed, only the mechanism
parameters change (kappa, diversity penalty, support-dispersion penalty).

Developer experience is a feature, not packaging: one zero-argument
`demo` command from a fresh clone (nothing to install — stdlib only), a
`scenarios/template.json` that documents every field inline, a
`validate` command that catches ring/colluder wiring mistakes before
simulation, and errors that name the file, the field, and the fix
instead of dumping a traceback.

Findings from the shipped scenarios:

- **Kappa clipping is a cliff, not a slope.** In `collusion-attack`, a
  5-miner ring boosted by validators holding just over half of stake
  steals 20.50% of emission at kappa 0.50. Lowering kappa to 0.35 cuts
  attacker take 62.1%; a support-dispersion penalty cuts it 57.3%;
  combined, attacker take falls to 3.09% and honest share rises from
  78.48% to 95.73%.
- **One response, paid 6.4 times.** In `sybil-and-copycat`, an 8-UID Sybil
  cluster captures 10.4% of emission for one unique response; total
  attacker take is 20.27%. A diversity penalty that pays a clone cluster
  roughly once — while exempting the best-scoring member so a copied
  honest miner is not punished — cuts attacker take to 6.42% (−68.3%).
  Both weight-copying validators are detected at correlation 1.000 with
  previous consensus.
- **Defences cost honest miners nothing.** In the `honest-baseline`
  control scenario, honest emission share is 98.01–98.02% across all five
  mechanism variants. Each defence is also specific: diversity penalty
  does nothing against collusion, support penalty does nothing against
  Sybil — the A/B table tells owners which knob addresses which attack.

## Against the Track 2 criteria

- **Developer Experience & Usability (30%)** — `demo` with no arguments,
  zero install, inline-documented scenario template, `validate` with
  actionable errors, `--help` with examples on every subcommand.
- **Technical Quality & Reliability (25%)** — deterministic seeded
  simulation, 29 tests including the kappa cliff and defence
  specificity, label-free detection.
- **Ecosystem Impact & Adoption Potential (20%)** — every subnet faces
  this design step; scenario JSON + importable API + CI embedding make
  adoption a copy-paste, not a migration.
- **Innovation & Differentiation (15%)** — mechanism A/B with a control
  group, and a finding (the kappa cliff) owners can act on before
  launch, not another monitoring dashboard.
- **Open-Source & Community Readiness (10%)** — MIT, CONTRIBUTING with
  recipes for new behaviours/detectors/scenarios, original logo,
  numbers in docs generated from real runs.

## Why Bittensor

Bittensor's whole value proposition is that distributed competition plus
incentive mechanisms produce a better commodity than a central provider.
That proposition lives or dies on mechanism robustness: every subnet is an
incentive mechanism exposed to adversarial miners and validators from day
one. Gauntlet is infrastructure for the exact design step Bittensor makes
necessary — testing whether your mechanism pays for quality or pays for
gaming — and it speaks Bittensor's language natively: stake-weighted
consensus, kappa clipping, trust/bond, emission shares, UIDs.

## Go-to-market

- **Users:** subnet owners pre-launch and validator developers tuning
  scoring/weight logic; secondarily, existing subnets auditing whether a
  parameter change re-opens an attack.
- **Adoption path:** zero-dependency and scenario files in JSON mean a
  subnet team can model its own network in minutes and commit the scenario
  to its repo. The importable library API (`load_scenario`, `simulate`,
  `compare_mechanisms`) lets teams embed mechanism regression tests in CI:
  a change that lets a ring capture more than X% fails the build.
- **Monetisation:** open-source core (MIT) for adoption; paid hosted
  scenario library, metagraph-replay audits, and mechanism-design
  consulting for subnet teams approaching mainnet registration, where a
  single prevented emission leak is worth far more than the audit.

## Roadmap

1. Import real metagraph snapshots (stake/weight matrices) as scenarios —
   replay a live subnet against attack injections.
2. Adaptive attackers (threshold-probing Sybils, rotating rings) and
   parameter sweeps with sensitivity tables.
3. CI assertion mode with attacker-take budgets across a scenario suite.
4. Response-similarity adapters for common task types (text embeddings,
   image hashes, prediction overlap).

## Honest limitations

Design-time simulation, not a chain client: it models incentive mechanics,
not full Yuma consensus, tempo, registration costs, or alpha/TAO
economics. Fingerprints are synthetic; real subnets derive similarity
from their own task outputs. Attackers are stylised, not adaptive — the
scenario format exists so owners can model the adaptive variant they fear.
It complements testnet deployment; it does not replace it.

## Disclosure

New code written during the hackathon. No pre-existing project. Python 3
stdlib only.

---

## Demo video script (2–3 minutes)

Record a terminal (large font) plus the HTML report in a browser tab.
No editing tricks needed; every command runs in about a second.

**0:00–0:20 — The problem.**
On screen: repo README title and logo. Say: "Every subnet is an incentive
mechanism exposed to attackers from day one. Subnet Gauntlet lets owners
find out how much emission a collusion ring or a Sybil cluster steals —
locally, before testnet. One command, nothing to install:"
```bash
python3 -m subnet_gauntlet demo
```
(let it start scrolling; narrate over it, or pre-run and scroll back)

**0:20–0:55 — Collusion A/B.**
Point at section 1 of the demo output (or re-run cleanly):
```bash
python3 -m subnet_gauntlet compare scenarios/collusion-attack.json
```
Point at the baseline row: "A five-miner ring, boosted by validators
holding just over half the stake, steals 20.5% of emission. Kappa clipping
is a cliff: cross the stake threshold and the boost stops being clipped."
Point at full-gauntlet: "Tighter kappa plus a support-dispersion penalty
cuts that to 3.1%. And note the diversity row — it does nothing here.
Each defence is specific, and the table proves it."

**0:55–1:35 — Sybil + weight-copying detection.**
Run:
```bash
python3 -m subnet_gauntlet run scenarios/sybil-and-copycat.json \
    --html results/sybil.html
```
Point at detections: "Two validators copying last epoch's consensus —
correlation 1.000. Eight Sybil UIDs, one unique response, paid 6.4 times,
10.4% of emission." Then:
```bash
python3 -m subnet_gauntlet compare scenarios/sybil-and-copycat.json
```
"Diversity penalty: attacker take 20.3% down to 6.4%, and the honest miner
being copied is exempt — we don't punish the victim."

**1:35–2:05 — The control group.**
Run:
```bash
python3 -m subnet_gauntlet compare scenarios/honest-baseline.json
```
"With no attackers, honest share is 98% under every variant. The defences
cost honest miners nothing."

**2:05–2:35 — Report, template, tests.**
Open `results/demo-sybil-and-copycat.html` (written by `demo`): show
emission bars, detection cards, A/B table. Flash
`scenarios/template.json`: "Copy this, model your subnet, validate —
errors tell you the field and the fix, not a traceback." Then run:
```bash
python3 -m unittest discover -s tests -v
```
"Twenty-nine tests, including determinism — same seed, same result —
the kappa cliff itself, and every error path. Zero dependencies, pure
Python stdlib. Scenarios are JSON, so any subnet team can model its own
network and put mechanism regression tests in CI."

**2:35–2:45 — Close.**
"Subnet Gauntlet: find out whether your mechanism pays for quality or
pays for gaming — before the attackers do."
