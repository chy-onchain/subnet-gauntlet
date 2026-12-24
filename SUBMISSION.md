# HackQuest submission draft — Subnet Gauntlet

Field-by-field draft for the HackQuest Project Submission form,
2026 Bittensor Global Hackathon, Track 2. Copy each block as-is;
replace the two placeholders (GitHub URL once pushed, demo video URL
once recorded). Numbers are from running the shipped scenarios.

---

## Project Name

Subnet Gauntlet

## Project Description (≤1000 characters)

Subnet Gauntlet is a local, deterministic stress-test simulator for Bittensor incentive mechanisms. Subnet owners model miners (honest, lazy, copycat, collusion ring, Sybil cluster), validators with real stake distribution, and Yuma-style kappa clipping in a JSON scenario, then A/B mechanism variants before testnet. Key finding: kappa clipping is a cliff, not a slope — a 5-miner ring boosted by validators holding just over half of stake steals 20.50% of emission at kappa 0.50; tighter kappa plus a support-dispersion penalty cuts it to 3.09%. A diversity penalty cuts Sybil/copycat take from 20.27% to 6.42%, while honest miners keep 98% in the control scenario. Label-free detection, zero dependencies, one demo command, and an inline-documented scenario template whose validation errors name the field and the fix.

## Project Logo

`assets/logo.png` (512×512, original artwork; source `assets/logo.svg`).

## Track

Developer Tools & Infrastructure

## Sector

Developer Tools / Infrastructure — it is tooling for subnet owners and
validator developers, not a subnet or an end-user app. If the dropdown
offers a Bittensor-ecosystem or AI-infrastructure option instead, prefer
the one naming developer tooling; the track already says Bittensor.

## Project GitHub URL

https://github.com/chy-onchain/subnet-gauntlet *(placeholder — confirm
after push; repo must be public with README, scenarios, and tests)*

## Project Demo Video URL

*(placeholder — YouTube/Loom link once recorded from the 2–3 minute
script in PITCH.md: demo command, collusion cliff, Sybil detection,
honest control, HTML report, tests)*

## Live Demo URL (optional)

Leave blank. Gauntlet is a local CLI/library by design — no server, no
API keys, no network — so a hosted demo would misrepresent how it is
used. The demo video plus `python3 -m subnet_gauntlet demo` from a
fresh clone is the live experience, and it runs in about a second.

## Tech Stack

Python (stdlib only — no dependencies). If multi-select offers more:
add JSON / CLI / simulation only if present; do not claim frameworks
the repo does not use. HTML reports are generated strings with inline
CSS, not a web framework.

## Team Members

Solo entry (Chy Crypto, GitHub @chy-onchain). No invites.

## Acknowledgement

Tick: submitted information is accurate and the project was created
during the hackathon. True as written: new code, no pre-existing
project, all figures reproducible from the shipped scenarios and seed.

---

## Written pitch (go-to-market summary)

**Problem.** Every subnet is an incentive mechanism exposed to
adversarial miners and validators from day one, yet mechanism design is
tested live or not at all. A validator ring boosts its own mediocre
miners, one operator registers eight UIDs submitting the same response
and gets paid eight times, a validator copies last epoch's consensus
weights and earns rewards for zero evaluation work. By the time these
are visible on-chain, emission has flowed to attackers and honest
miners have left.

**Solution.** Subnet Gauntlet makes mechanism defence an A/B test you
run in seconds, locally and deterministically. Miners (honest, lazy,
copycat, collusion ring, Sybil cluster), validators (honest,
weight-copying, colluding, with real stake distribution), and
Yuma-style stake-weighted consensus with kappa clipping are modelled in
pure Python stdlib. Scenarios are compact JSON with a seed; detection
is label-free (weight-copying correlation, fingerprint clone clusters,
narrow-support boosts, Gini/HHI concentration) with numeric evidence.

**Findings.** Kappa clipping is a cliff at the colluders' stake share:
20.50% attacker take at kappa 0.50, 3.09% with tighter kappa plus a
support-dispersion penalty, honest share 78.48% → 95.73%. Diversity
penalty cuts Sybil/copycat take 20.27% → 6.42% while exempting the
copied honest miner. In the honest control scenario, honest share stays
98.01–98.02% under every variant — the defences are specific, not a tax
on honest miners.

**Why Bittensor.** Bittensor's value proposition — distributed
competition plus incentive mechanisms beating a central provider —
lives or dies on mechanism robustness. Gauntlet is infrastructure for
the exact design step Bittensor makes necessary, speaking its language
natively: stake-weighted consensus, kappa, trust/bond, emission shares,
UIDs.

**Go-to-market.** Users: subnet owners pre-launch and validator
developers tuning scoring/weight logic; secondarily existing subnets
auditing parameter changes. Adoption is copy-paste: zero dependencies,
an inline-documented scenario template, one demo command, and an
importable API so mechanism regression tests run in a subnet's CI.
Monetisation: MIT open-source core for adoption; paid hosted scenario
library, metagraph-replay audits, and mechanism-design consulting for
teams approaching mainnet registration, where one prevented emission
leak is worth far more than the audit.

**Roadmap.** Metagraph snapshot import and replay; adaptive attackers
and parameter sweeps; CI assertion mode with attacker-take budgets;
response-similarity adapters for common task types.

**Limitations, honestly.** Design-time simulation, not a chain client;
fingerprints are synthetic (real subnets derive similarity from their
own outputs); attackers are stylised, not adaptive. It complements
testnet deployment; it does not replace it.
