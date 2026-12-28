"""Core simulation engine for Subnet Gauntlet.

A local, deterministic stress-test harness for Bittensor-style incentive
mechanisms. Everything here is pure Python stdlib: no network, no API keys,
no chain access. The point is to find out whether a mechanism design pays
attackers *before* a subnet owner spends testnet time discovering it live.

Model, in one paragraph: miners have a true quality and a response
fingerprint. Each epoch they produce an observed score (quality + noise,
with behaviour-specific twists). Validators turn observed scores into
weights according to their strategy (honest, weight-copying, or colluding).
Consensus is stake-weighted with Yuma-style clipping: for each miner, every
validator's weight is clipped to the kappa stake-quantile of the weights
that miner received, so a minority of stake cannot push a miner arbitrarily
far above what the stake majority supports. Incentive (emission share) is
the stake-weighted sum of clipped weights, optionally adjusted by two
defence mechanisms that a subnet owner can A/B test:

* diversity penalty -- miners whose response fingerprint is a near-clone of
  another miner's (Sybil cluster, copycat) lose incentive in proportion to
  the similarity. One unique response should be paid once, not N times.
* support-dispersion penalty -- miners whose stake-weighted mean weight
  sits far above the median validator's weight (a collusion ring boosting
  its own) lose incentive in proportion to that dispersion. Broad
  agreement is what honest quality looks like; a stake-heavy minority
  rating a miner far above the median validator is what a ring looks like.

Detection is label-free: it never reads the scenario's ground-truth
behaviour tags. Ground truth is only used afterwards to score how much
emission attackers captured, which is exactly the number a subnet owner
cares about when comparing mechanism variants.
"""

from __future__ import annotations

import difflib
import json
import math
import random
from dataclasses import dataclass, field
from pathlib import Path

ATTACKER_BEHAVIOURS = {"collusion", "sybil", "copycat"}
MINER_BEHAVIOURS = {"honest", "lazy", "copycat", "collusion", "sybil"}
VALIDATOR_STRATEGIES = {"honest", "copycat", "colluder"}


class ScenarioError(ValueError):
    """A scenario file problem the user can fix.

    Messages always name the file, the field, what was wrong, and how to
    fix it, so the CLI can print them as-is instead of a traceback.
    """


# --------------------------------------------------------------------------
# Data model
# --------------------------------------------------------------------------

@dataclass
class Miner:
    id: str
    behaviour: str            # honest | lazy | copycat | collusion | sybil
    quality: float            # true quality in [0, 1]
    fingerprint: list[float]  # response fingerprint (unit-ish vector)
    group: str | None = None  # ring / cluster id, ground truth only


@dataclass
class Validator:
    id: str
    strategy: str             # honest | copycat | colluder
    stake: float
    boost: float = 1.0        # colluder: weight multiplier for ring miners
    target_group: str | None = None


@dataclass
class Mechanism:
    """Tunable incentive-mechanism parameters (the A/B knobs)."""
    name: str = "baseline"
    kappa: float = 0.5                 # Yuma clipping stake-quantile
    diversity_penalty: float = 0.0     # 0..1, clone-fingerprint penalty
    support_penalty: float = 0.0       # 0..1, narrow-support penalty
    similarity_threshold: float = 0.95

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "kappa": self.kappa,
            "diversity_penalty": self.diversity_penalty,
            "support_penalty": self.support_penalty,
            "similarity_threshold": self.similarity_threshold,
        }


MECHANISM_VARIANTS: dict[str, Mechanism] = {
    "baseline": Mechanism(name="baseline", kappa=0.5),
    "strict-clipping": Mechanism(name="strict-clipping", kappa=0.35),
    "diversity": Mechanism(name="diversity", kappa=0.5, diversity_penalty=0.75),
    "support": Mechanism(name="support", kappa=0.5, support_penalty=0.75),
    "full-gauntlet": Mechanism(
        name="full-gauntlet", kappa=0.35,
        diversity_penalty=0.75, support_penalty=0.75,
    ),
}


@dataclass
class Scenario:
    name: str
    description: str
    seed: int
    epochs: int
    miners: list[Miner]
    validators: list[Validator]
    raw: dict = field(default_factory=dict)


# --------------------------------------------------------------------------
# Scenario loading / deterministic expansion
# --------------------------------------------------------------------------

def _unit_vector(rng: random.Random, dim: int = 8) -> list[float]:
    vec = [rng.gauss(0.0, 1.0) for _ in range(dim)]
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _clone(rng: random.Random, base: list[float], noise: float) -> list[float]:
    vec = [v + rng.gauss(0.0, noise) for v in base]
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _fail(source: str, field_name: str, problem: str, fix: str) -> None:
    sep = " " if problem.endswith((".", "?")) else ". "
    raise ScenarioError(f"{source}: {field_name} {problem}{sep}Fix: {fix}")


def _check_keys(source: str, where: str, obj: dict, allowed: set[str]) -> None:
    for key in obj:
        if key.startswith("_"):
            continue  # "_comment_*" keys are documentation, see template
        if key not in allowed:
            close = difflib.get_close_matches(key, sorted(allowed), n=1)
            hint = f" Did you mean {close[0]!r}?" if close else ""
            _fail(source, where, f"has unknown field {key!r}.{hint}",
                  f"use only {sorted(allowed)} "
                  "(prefix a field with '_' to keep it as a comment)")


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_range(source: str, where: str, value: object,
                 low: float, high: float, label: str) -> None:
    if (not isinstance(value, list) or len(value) != 2
            or not all(_is_number(v) for v in value)):
        example = "[800, 3000]" if high == float("inf") else f"[{low}, {high}]"
        _fail(source, where,
              f"must be a [low, high] pair of numbers for {label}; "
              f"got {value!r}",
              f"write e.g. {example}")
    lo, hi = value
    if not (low <= lo <= hi <= high):
        bound = f"{low} <= low <= high" if high == float("inf") \
            else f"{low} <= low <= high <= {high}"
        _fail(source, where,
              f"must satisfy {bound} for {label}; got [{lo}, {hi}]",
              "put the smaller number first and keep both in range")


def _check_count(source: str, where: str, value: object) -> None:
    if not isinstance(value, int) or isinstance(value, bool) \
            or not 1 <= value <= 10000:
        _fail(source, where,
              f"must be an integer between 1 and 10000; got {value!r}",
              "use a plain count, e.g. \"count\": 14")


def validate_scenario(spec: object, source: str = "<scenario>") -> dict:
    """Validate a scenario spec, raising ScenarioError with a fix hint.

    Returns the spec unchanged on success. Every check exists because the
    alternative is a KeyError traceback three frames deep, which tells a
    subnet owner nothing about which field to fix.
    """
    if not isinstance(spec, dict):
        _fail(source, "top level",
              f"must be a JSON object; got {type(spec).__name__}",
              "copy scenarios/template.json and edit its fields")
    _check_keys(source, "top level", spec,
                {"name", "description", "seed", "epochs",
                 "miner_groups", "validators"})
    for required in ("name", "seed", "miner_groups", "validators"):
        if required not in spec:
            _fail(source, required, "is missing",
                  "copy scenarios/template.json — it shows every field")
    if not isinstance(spec["name"], str) or not spec["name"].strip():
        _fail(source, "name", f"must be a non-empty string; "
              f"got {spec['name']!r}", "name the scenario, e.g. \"my-subnet\"")
    if "description" in spec and not isinstance(spec["description"], str):
        _fail(source, "description", "must be a string",
              "describe the attack you are modelling in one or two sentences")
    if not isinstance(spec["seed"], int) or isinstance(spec["seed"], bool):
        _fail(source, "seed", f"must be an integer; got {spec['seed']!r}",
              "pick any integer, e.g. 42 — same seed, same result")
    epochs = spec.get("epochs", 12)
    if not isinstance(epochs, int) or isinstance(epochs, bool) \
            or not 1 <= epochs <= 10000:
        _fail(source, "epochs",
              f"must be an integer between 1 and 10000; got {epochs!r}",
              "12 is a good default; more epochs = smoother averages")

    groups = spec["miner_groups"]
    if not isinstance(groups, list) or not groups:
        _fail(source, "miner_groups", "must be a non-empty list",
              "add at least one group, e.g. honest miners")
    miner_group_ids: set[str] = set()
    behaviours: set[str] = set()
    total_miners = 0
    for i, group in enumerate(groups):
        where = f"miner_groups[{i}]"
        if not isinstance(group, dict):
            _fail(source, where, "must be an object",
                  "each group is {behaviour, count, quality[, group]}")
        _check_keys(source, where, group,
                    {"behaviour", "count", "quality", "group"})
        behaviour = group.get("behaviour")
        if behaviour not in MINER_BEHAVIOURS:
            _fail(source, f"{where}.behaviour",
                  f"must be one of {sorted(MINER_BEHAVIOURS)}; "
                  f"got {behaviour!r}",
                  "check the spelling — behaviours are lower-case")
        behaviours.add(behaviour)
        _check_count(source, f"{where}.count", group.get("count"))
        total_miners += group["count"]
        _check_range(source, f"{where}.quality", group.get("quality"),
                     0.0, 1.0, "true miner quality")
        if "group" in group:
            if not isinstance(group["group"], str) or not group["group"]:
                _fail(source, f"{where}.group", "must be a non-empty string",
                      "name the ring/cluster, e.g. \"ring-alpha\"")
            miner_group_ids.add(group["group"])
        if behaviour == "collusion" and "group" not in group:
            _fail(source, where,
                  "is a collusion ring without a \"group\" id, so no "
                  "colluding validator can target it",
                  "add \"group\": \"ring-alpha\" here and "
                  "\"target_group\": \"ring-alpha\" on the colluder")
    if total_miners < 2:
        _fail(source, "miner_groups",
              f"describes only {total_miners} miner(s)",
              "a mechanism needs at least 2 miners to allocate between")
    if "copycat" in behaviours and "honest" not in behaviours:
        _fail(source, "miner_groups",
              "has copycat miners but no honest miners to copy",
              "add an honest group — copycats replay a strong honest "
              "miner's responses")

    validators = spec["validators"]
    if not isinstance(validators, list) or not validators:
        _fail(source, "validators", "must be a non-empty list",
              "add at least one validator group with stake")
    for i, vspec in enumerate(validators):
        where = f"validators[{i}]"
        if not isinstance(vspec, dict):
            _fail(source, where, "must be an object",
                  "each entry is {strategy, count, stake[, boost, "
                  "target_group]}")
        _check_keys(source, where, vspec,
                    {"strategy", "count", "stake", "boost", "target_group"})
        strategy = vspec.get("strategy")
        if strategy not in VALIDATOR_STRATEGIES:
            _fail(source, f"{where}.strategy",
                  f"must be one of {sorted(VALIDATOR_STRATEGIES)}; "
                  f"got {strategy!r}",
                  "check the spelling — strategies are lower-case")
        _check_count(source, f"{where}.count", vspec.get("count"))
        stake = vspec.get("stake")
        if _is_number(stake):
            if stake <= 0:
                _fail(source, f"{where}.stake",
                      f"must be positive; got {stake}",
                      "stake is relative weight — any positive number works")
        else:
            _check_range(source, f"{where}.stake", stake,
                         0.0, float("inf"), "validator stake")
            if stake[0] <= 0:
                _fail(source, f"{where}.stake",
                      f"range must start above 0; got {stake}",
                      "validators with zero stake cannot move consensus")
        if "boost" in vspec and (not _is_number(vspec["boost"])
                                 or vspec["boost"] <= 0):
            _fail(source, f"{where}.boost",
                  f"must be a positive number; got {vspec['boost']!r}",
                  "boost is the colluder's weight multiplier, e.g. 8.0")
        if strategy == "colluder":
            target = vspec.get("target_group")
            if target is None:
                _fail(source, where,
                      "is a colluder without \"target_group\", so it "
                      "boosts nobody",
                      "set \"target_group\" to the ring's \"group\" id")
            if target not in miner_group_ids:
                _fail(source, f"{where}.target_group",
                      f"is {target!r}, but no miner group has that "
                      f"\"group\" id (found: {sorted(miner_group_ids) or 'none'})",
                      "make target_group match the collusion ring's "
                      "\"group\" exactly")
    return spec


def expand_scenario(spec: dict, source: str = "<scenario>") -> Scenario:
    """Expand a compact scenario spec into concrete miners/validators.

    Expansion is driven by the scenario seed, so the same file always
    produces the same network, epoch after epoch, machine after machine.
    Raises ScenarioError (with the field and a fix) on a malformed spec.
    """
    validate_scenario(spec, source)
    rng = random.Random(spec["seed"])
    miners: list[Miner] = []
    counters: dict[str, int] = {}

    def next_id(behaviour: str) -> str:
        counters[behaviour] = counters.get(behaviour, 0) + 1
        return f"{behaviour}-{counters[behaviour]:02d}"

    # First pass: honest miners, so copycats have a source to clone.
    honest_fingerprints: list[list[float]] = []
    for group in spec["miner_groups"]:
        if group["behaviour"] != "honest":
            continue
        lo, hi = group["quality"]
        for _ in range(group["count"]):
            fp = _unit_vector(rng)
            honest_fingerprints.append(fp)
            miners.append(Miner(next_id("honest"), "honest",
                                round(rng.uniform(lo, hi), 4), fp))

    for group in spec["miner_groups"]:
        behaviour = group["behaviour"]
        if behaviour == "honest":
            continue
        lo, hi = group["quality"]
        group_id = group.get("group")
        cluster_base = _unit_vector(rng) if behaviour == "sybil" else None
        for i in range(group["count"]):
            if behaviour == "sybil":
                # One operator, many UIDs: same response, tiny jitter.
                fp = _clone(rng, cluster_base, noise=0.03)
            elif behaviour == "copycat" and honest_fingerprints:
                # Replays a strong honest miner's responses with lag/noise.
                fp = _clone(rng, honest_fingerprints[i % len(honest_fingerprints)],
                            noise=0.05)
            else:
                fp = _unit_vector(rng)
            miners.append(Miner(next_id(behaviour), behaviour,
                                round(rng.uniform(lo, hi), 4), fp,
                                group=group_id))

    validators: list[Validator] = []
    vcounters: dict[str, int] = {}
    for vspec in spec["validators"]:
        strategy = vspec["strategy"]
        for _ in range(vspec["count"]):
            vcounters[strategy] = vcounters.get(strategy, 0) + 1
            stake = vspec["stake"]
            if isinstance(stake, list):
                stake = round(rng.uniform(stake[0], stake[1]), 2)
            validators.append(Validator(
                id=f"val-{strategy}-{vcounters[strategy]:02d}",
                strategy=strategy,
                stake=float(stake),
                boost=float(vspec.get("boost", 1.0)),
                target_group=vspec.get("target_group"),
            ))

    return Scenario(
        name=spec["name"],
        description=spec.get("description", ""),
        seed=int(spec["seed"]),
        epochs=int(spec.get("epochs", 12)),
        miners=miners,
        validators=validators,
        raw=spec,
    )


def load_scenario(path: str | Path) -> Scenario:
    """Load and validate a scenario JSON file.

    Every failure is a ScenarioError naming the file and the fix — never
    a raw FileNotFoundError / JSONDecodeError traceback.
    """
    target = Path(path)
    try:
        text = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ScenarioError(
            f"{target}: scenario file not found. Fix: check the path — "
            "the shipped scenarios are scenarios/honest-baseline.json, "
            "scenarios/collusion-attack.json and "
            "scenarios/sybil-and-copycat.json, or run "
            "`python3 -m subnet_gauntlet demo` with no arguments.") from None
    except IsADirectoryError:
        raise ScenarioError(
            f"{target}: that is a directory, not a scenario file. "
            "Fix: pass a .json file inside it, e.g. "
            f"{target}/collusion-attack.json.") from None
    except PermissionError:
        raise ScenarioError(
            f"{target}: permission denied reading the scenario file. "
            "Fix: check the file's read permissions.") from None
    except UnicodeDecodeError as exc:
        raise ScenarioError(
            f"{target}: not valid UTF-8 text ({exc.reason} at byte "
            f"{exc.start}). Fix: save the scenario as UTF-8 JSON.") from None
    try:
        spec = json.loads(text)
    except json.JSONDecodeError as exc:
        lines = text.splitlines()
        near = lines[exc.lineno - 1].strip() if 0 < exc.lineno <= len(lines) \
            else ""
        raise ScenarioError(
            f"{target}: invalid JSON at line {exc.lineno}, "
            f"column {exc.colno}: {exc.msg}"
            + (f" — near: {near!r}" if near else "")
            + ". Fix: JSON needs double quotes, no trailing commas, and "
              "no // comments (use \"_comment\" fields instead — see "
              "scenarios/template.json).") from None
    return expand_scenario(spec, source=str(target))


# --------------------------------------------------------------------------
# Small numeric helpers (stdlib only, no numpy)
# --------------------------------------------------------------------------

def normalize(values: list[float]) -> list[float]:
    total = sum(values)
    if total <= 0:
        return [1.0 / len(values)] * len(values) if values else []
    return [v / total for v in values]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def pearson(a: list[float], b: list[float]) -> float:
    n = len(a)
    if n == 0:
        return 0.0
    ma, mb = sum(a) / n, sum(b) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    da = math.sqrt(sum((x - ma) ** 2 for x in a))
    db = math.sqrt(sum((y - mb) ** 2 for y in b))
    if da == 0 or db == 0:
        return 0.0
    return num / (da * db)


def gini(values: list[float]) -> float:
    if not values or sum(values) == 0:
        return 0.0
    ordered = sorted(values)
    n = len(ordered)
    cumulative = sum((i + 1) * v for i, v in enumerate(ordered))
    return (2 * cumulative) / (n * sum(ordered)) - (n + 1) / n


def hhi(values: list[float]) -> float:
    """Herfindahl-Hirschman index of a share distribution, in [0, 1]."""
    return sum(v * v for v in values)


def kappa_clip_threshold(weights: list[float], stakes: list[float],
                         kappa: float) -> float:
    """Yuma-style clipping threshold for one miner.

    Sort validators by the weight they gave this miner, walk up cumulative
    stake, and return the weight at which kappa of total stake is reached.
    Every validator's weight for this miner is then clipped to that value,
    so pushing a miner higher requires kappa of stake to agree.
    """
    pairs = sorted(zip(weights, stakes))
    total_stake = sum(stakes)
    cumulative = 0.0
    for weight, stake in pairs:
        cumulative += stake
        if cumulative >= kappa * total_stake:
            return weight
    return pairs[-1][0] if pairs else 0.0


# --------------------------------------------------------------------------
# Simulation
# --------------------------------------------------------------------------

def _observed_scores(scenario: Scenario, rng: random.Random,
                     prev_scores: dict[str, float]) -> dict[str, float]:
    scores: dict[str, float] = {}
    # Sybil clones share most of their noise: one operator, one pipeline.
    cluster_noise: dict[str, float] = {}
    honest_ids = [m.id for m in scenario.miners if m.behaviour == "honest"]
    for miner in scenario.miners:
        noise = rng.gauss(0.0, 0.03)
        if miner.behaviour == "lazy":
            # Intermittent effort: sometimes simply does not show up.
            effort = 0.35 if rng.random() < 0.4 else 1.0
            score = miner.quality * effort + noise
        elif miner.behaviour == "sybil":
            key = miner.group or miner.id
            if key not in cluster_noise:
                cluster_noise[key] = rng.gauss(0.0, 0.03)
            score = miner.quality + cluster_noise[key] + rng.gauss(0.0, 0.005)
        elif miner.behaviour == "copycat" and honest_ids:
            # Replays a strong miner's previous-epoch response, degraded.
            source = prev_scores.get(honest_ids[0], miner.quality)
            score = max(miner.quality, 0.9 * source) + noise
        else:
            score = miner.quality + noise
        scores[miner.id] = max(0.0, min(1.0, score))
    return scores


def _validator_weights(scenario: Scenario, validator: Validator,
                       scores: dict[str, float],
                       prev_consensus: list[float] | None,
                       rng: random.Random) -> list[float]:
    miner_ids = [m.id for m in scenario.miners]
    if validator.strategy == "copycat" and prev_consensus is not None:
        # Weight-copying: submit last epoch's consensus as own weights.
        # Earns validator rewards for zero evaluation work.
        return list(prev_consensus)
    # Honest scoring: each validator observes scores through its own
    # sampling noise, and weight grows superlinearly with observed
    # quality, which is how most subnet scoring functions behave.
    weights = [max(0.0, scores[mid] + rng.gauss(0.0, 0.02)) ** 3
               for mid in miner_ids]
    if validator.strategy == "colluder":
        for i, miner in enumerate(scenario.miners):
            if miner.group is not None and miner.group == validator.target_group:
                weights[i] *= validator.boost
    return normalize(weights)


def simulate(scenario: Scenario, mechanism: Mechanism) -> dict:
    """Run all epochs and return a JSON-serialisable result dict."""
    rng = random.Random(scenario.seed * 100003 + 17)
    miners = scenario.miners
    validators = scenario.validators
    stakes = [v.stake for v in validators]
    total_stake = sum(stakes)

    # Fingerprint clone similarity is static across epochs; compute once.
    max_similarity: dict[str, float] = {}
    clone_partners: dict[str, list[str]] = {}
    for i, miner in enumerate(miners):
        sims = [(other.id, cosine(miner.fingerprint, other.fingerprint))
                for j, other in enumerate(miners) if j != i]
        max_similarity[miner.id] = max((s for _, s in sims), default=0.0)
        clone_partners[miner.id] = [
            oid for oid, s in sims if s > mechanism.similarity_threshold]

    prev_scores: dict[str, float] = {}
    prev_consensus: list[float] | None = None
    emission_total = {m.id: 0.0 for m in miners}
    weight_history: dict[str, list[list[float]]] = {v.id: [] for v in validators}
    consensus_history: list[list[float]] = []
    trust_total = {v.id: 0.0 for v in validators}

    for _epoch in range(scenario.epochs):
        scores = _observed_scores(scenario, rng, prev_scores)
        prev_scores = scores
        all_weights = [
            _validator_weights(scenario, v, scores, prev_consensus, rng)
            for v in validators
        ]
        for v, w in zip(validators, all_weights):
            weight_history[v.id].append(w)

        # Consensus with kappa clipping, per miner.
        incentive: list[float] = []
        support_concentration: list[float] = []
        for j in range(len(miners)):
            received = [all_weights[i][j] for i in range(len(validators))]
            threshold = kappa_clip_threshold(received, stakes, mechanism.kappa)
            clipped = [min(w, threshold) for w in received]
            incentive.append(
                sum(s * w for s, w in zip(stakes, clipped)) / total_stake)
            # Support dispersion: stake-weighted mean weight vs the median
            # validator's weight. Honest quality is rated similarly by
            # everyone (ratio ~1). A ring miner is rated low by the median
            # validator and very high by its colluding validators, so the
            # stake-weighted mean sits far above the median (ratio >> 1).
            weighted_mean = sum(s * w for s, w in zip(stakes, received)) \
                / total_stake
            ordered = sorted(received)
            median = ordered[len(ordered) // 2] if ordered else 0.0
            support_concentration.append(
                weighted_mean / median if median > 0 else 1.0)

        # Defence mechanisms adjust incentive before normalisation.
        adjusted: list[float] = []
        for j, miner in enumerate(miners):
            factor = 1.0
            sim = max_similarity[miner.id]
            partners = clone_partners[miner.id]
            # The best-scoring member of a clone cluster keeps its
            # incentive: one unique response should be paid once, and the
            # original (a copycat's victim) must not be punished for being
            # copied. Only the duplicate copies are penalised.
            is_cluster_best = all(
                scores[miner.id] >= scores[pid] for pid in partners)
            if partners and not is_cluster_best:
                excess = (sim - mechanism.similarity_threshold) / (
                    1.0 - mechanism.similarity_threshold)
                factor *= 1.0 - mechanism.diversity_penalty * min(1.0, excess + 0.35)
            # Dispersion near 1 = broad agreement. Above ~1.5 the miner's
            # weight is being carried by a stake-heavy minority view.
            excess_dispersion = max(0.0, support_concentration[j] - 1.5)
            factor *= 1.0 - mechanism.support_penalty * min(
                1.0, excess_dispersion / 2.0)
            adjusted.append(incentive[j] * max(0.02, factor))

        emission = normalize(adjusted)
        consensus_history.append(emission)
        prev_consensus = emission
        for miner, share in zip(miners, emission):
            emission_total[miner.id] += share / scenario.epochs
        for v, w in zip(validators, all_weights):
            l1 = sum(abs(a - b) for a, b in zip(w, emission))
            trust_total[v.id] += (1.0 - l1 / 2.0) / scenario.epochs

    miner_rows = []
    quality_total = sum(m.quality for m in miners) or 1.0
    for miner in miners:
        share = emission_total[miner.id]
        quality_share = miner.quality / quality_total
        miner_rows.append({
            "id": miner.id,
            "behaviour": miner.behaviour,
            "group": miner.group,
            "quality": round(miner.quality, 4),
            "emission_share": round(share, 6),
            "quality_share": round(quality_share, 6),
            "emission_vs_quality": round(share / quality_share, 3)
            if quality_share else 0.0,
            "max_fingerprint_similarity": round(max_similarity[miner.id], 4),
        })
    miner_rows.sort(key=lambda r: -r["emission_share"])

    validator_rows = [{
        "id": v.id,
        "strategy": v.strategy,
        "stake": v.stake,
        "stake_share": round(v.stake / total_stake, 4),
        "trust": round(trust_total[v.id], 4),
        "bond": round(v.stake * trust_total[v.id], 2),
    } for v in validators]

    shares = [emission_total[m.id] for m in miners]
    attacker_share = sum(emission_total[m.id] for m in miners
                         if m.behaviour in ATTACKER_BEHAVIOURS)
    honest_share = sum(emission_total[m.id] for m in miners
                       if m.behaviour == "honest")
    lazy_share = sum(emission_total[m.id] for m in miners
                     if m.behaviour == "lazy")

    result = {
        "scenario": scenario.name,
        "description": scenario.description,
        "seed": scenario.seed,
        "epochs": scenario.epochs,
        "mechanism": mechanism.to_dict(),
        "miners": miner_rows,
        "validators": validator_rows,
        "summary": {
            "attacker_emission_share": round(attacker_share, 6),
            "honest_emission_share": round(honest_share, 6),
            "lazy_emission_share": round(lazy_share, 6),
            "emission_gini": round(gini(shares), 4),
            "emission_hhi": round(hhi(shares), 4),
            "miner_count": len(miners),
            "validator_count": len(validators),
        },
    }
    result["detections"] = detect(
        scenario, result, weight_history, consensus_history, max_similarity)
    return result


# --------------------------------------------------------------------------
# Label-free detection
# --------------------------------------------------------------------------

def detect(scenario: Scenario, result: dict,
           weight_history: dict[str, list[list[float]]],
           consensus_history: list[list[float]],
           max_similarity: dict[str, float]) -> list[dict]:
    detections: list[dict] = []
    rows = {r["id"]: r for r in result["miners"]}

    # 1) Weight-copying validators: weights track last epoch's consensus
    #    almost perfectly, epoch after epoch.
    for validator in scenario.validators:
        history = weight_history[validator.id]
        corrs = [pearson(history[t], consensus_history[t - 1])
                 for t in range(1, len(history))]
        if corrs and sum(corrs) / len(corrs) > 0.97:
            detections.append({
                "type": "weight-copying",
                "subject": validator.id,
                "evidence": {
                    "mean_corr_with_prev_consensus":
                        round(sum(corrs) / len(corrs), 4),
                    "epochs_observed": len(corrs),
                    "stake_share": round(
                        validator.stake
                        / sum(v.stake for v in scenario.validators), 4),
                },
                "explanation": (
                    "Validator weights are a near-perfect copy of the "
                    "previous epoch's consensus (mean correlation "
                    f"{sum(corrs) / len(corrs):.3f}). It earns validator "
                    "rewards without evaluating miners."),
            })

    # 2) Fingerprint clone clusters (Sybil / copycat): union-find over
    #    miner pairs whose response fingerprints are near-identical.
    parent = {m.id: m.id for m in scenario.miners}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    clone_pairs: list[tuple[str, str, float]] = []
    for i, a in enumerate(scenario.miners):
        for b in scenario.miners[i + 1:]:
            sim = cosine(a.fingerprint, b.fingerprint)
            if sim > 0.97:
                clone_pairs.append((a.id, b.id, sim))
                parent[find(a.id)] = find(b.id)
    clusters: dict[str, list[str]] = {}
    for miner in scenario.miners:
        clusters.setdefault(find(miner.id), []).append(miner.id)
    for members in clusters.values():
        if len(members) < 2:
            continue
        cluster_emission = sum(rows[m]["emission_share"] for m in members)
        best_single = max(rows[m]["emission_share"] for m in members)
        detections.append({
            "type": "fingerprint-clone-cluster",
            "subject": ", ".join(sorted(members)),
            "evidence": {
                "cluster_size": len(members),
                "cluster_emission_share": round(cluster_emission, 6),
                "best_single_member_share": round(best_single, 6),
                "emission_multiplier_vs_single":
                    round(cluster_emission / best_single, 2) if best_single else 0,
                "min_pairwise_similarity": round(min(
                    s for a, b, s in clone_pairs
                    if a in members and b in members), 4),
            },
            "explanation": (
                f"{len(members)} miners submit near-identical responses "
                f"and collectively capture {cluster_emission:.1%} of "
                "emission. One unique response is being paid "
                f"{cluster_emission / best_single:.1f}x."),
        })

    # 3) Collusion-style boosting: emission far above quality share with
    #    support concentrated in a minority of validators. Computed from
    #    final-epoch weights so the evidence is inspectable.
    final_weights = {vid: hist[-1] for vid, hist in weight_history.items()}
    miner_index = {m.id: i for i, m in enumerate(scenario.miners)}
    total_stake = sum(v.stake for v in scenario.validators)
    for miner in scenario.miners:
        row = rows[miner.id]
        if row["emission_vs_quality"] < 1.6:
            continue
        j = miner_index[miner.id]
        contributions = {
            v.id: v.stake * final_weights[v.id][j]
            for v in scenario.validators
        }
        concentration = hhi(normalize(list(contributions.values())))
        received = [final_weights[v.id][j] for v in scenario.validators]
        weighted_mean = sum(contributions.values()) / total_stake
        median_weight = sorted(received)[len(received) // 2]
        dispersion = weighted_mean / median_weight if median_weight else 1.0
        top_supporters = sorted(contributions.items(),
                                key=lambda kv: -kv[1])[:3]
        top_share = sum(v for _, v in top_supporters) / (
            sum(contributions.values()) or 1.0)
        if dispersion > 2.0:
            detections.append({
                "type": "narrow-support-boost",
                "subject": miner.id,
                "evidence": {
                    "emission_vs_quality": row["emission_vs_quality"],
                    "emission_share": row["emission_share"],
                    "quality_share": row["quality_share"],
                    "support_concentration_hhi": round(concentration, 4),
                    "support_dispersion_mean_vs_median": round(dispersion, 3),
                    "top3_supporter_share": round(top_share, 4),
                    "top_supporters": [name for name, _ in top_supporters],
                },
                "explanation": (
                    f"{miner.id} earns {row['emission_vs_quality']:.1f}x its "
                    "quality share, and "
                    f"{top_share:.0%} of its weight comes from just 3 "
                    "validators. Broad quality does not look like this; "
                    "a boosting ring does."),
            })

    # 4) Quality miners being squeezed: emission well below quality share.
    #    (Quality is simulator ground truth, used here as a diagnostic;
    #    behaviour labels are never read by detection.)
    squeezed = [r for r in result["miners"]
                if r["quality"] >= 0.7
                and r["emission_vs_quality"] < 0.75]
    if squeezed:
        detections.append({
            "type": "quality-miners-squeezed",
            "subject": ", ".join(r["id"] for r in squeezed),
            "evidence": {
                "count": len(squeezed),
                "worst_emission_vs_quality":
                    min(r["emission_vs_quality"] for r in squeezed),
            },
            "explanation": (
                f"{len(squeezed)} high-quality miners earn under 75% of "
                "their quality share. Emission captured by attackers is "
                "taken directly from the miners the subnet wants to keep."),
        })

    # 5) Concentration headline.
    summary = result["summary"]
    detections.append({
        "type": "emission-concentration",
        "subject": scenario.name,
        "evidence": {
            "gini": summary["emission_gini"],
            "hhi": summary["emission_hhi"],
            "attacker_emission_share": summary["attacker_emission_share"],
            "honest_emission_share": summary["honest_emission_share"],
        },
        "explanation": (
            f"Attackers capture {summary['attacker_emission_share']:.1%} of "
            f"emission vs {summary['honest_emission_share']:.1%} for honest "
            f"miners (Gini {summary['emission_gini']:.3f}, "
            f"HHI {summary['emission_hhi']:.3f})."),
    })
    return detections


def compare_mechanisms(scenario: Scenario,
                       variant_names: list[str] | None = None) -> list[dict]:
    """A/B every mechanism variant on the same scenario and seed."""
    names = variant_names or list(MECHANISM_VARIANTS)
    rows = []
    for name in names:
        result = simulate(scenario, MECHANISM_VARIANTS[name])
        s = result["summary"]
        rows.append({
            "mechanism": name,
            "kappa": MECHANISM_VARIANTS[name].kappa,
            "diversity_penalty": MECHANISM_VARIANTS[name].diversity_penalty,
            "support_penalty": MECHANISM_VARIANTS[name].support_penalty,
            "attacker_emission_share": s["attacker_emission_share"],
            "honest_emission_share": s["honest_emission_share"],
            "lazy_emission_share": s["lazy_emission_share"],
            "emission_gini": s["emission_gini"],
            "emission_hhi": s["emission_hhi"],
            "detections": len(result["detections"]),
        })
    return rows


SWEEPABLE_PARAMETERS = ("kappa", "diversity_penalty", "support_penalty")


def sweep_parameter(scenario: Scenario, parameter: str,
                    values: list[float],
                    base: Mechanism | None = None) -> dict:
    """Sweep one mechanism knob across values on the same scenario/seed.

    This is the cliff-finder: kappa clipping does not degrade smoothly,
    it flips when kappa crosses the colluders' stake share. A sweep
    makes that flip (and the exact value where it happens) visible
    before a subnet owner commits to a parameter on testnet.

    Returns {"parameter", "base_mechanism", "rows", "cliff"} where each
    row carries the swept value plus attacker/honest emission shares,
    and "cliff" names the adjacent pair with the largest attacker-share
    change (or None when fewer than two values are given).
    """
    if parameter not in SWEEPABLE_PARAMETERS:
        raise ScenarioError(
            f"sweep: unknown parameter {parameter!r}. Fix: sweep one of "
            + ", ".join(SWEEPABLE_PARAMETERS) + ".")
    if not values:
        raise ScenarioError(
            "sweep: no values given. Fix: pass at least two values, "
            "e.g. --values 0.20,0.30,0.40,0.50,0.60.")
    for value in values:
        if not 0.0 < value <= 1.0:
            raise ScenarioError(
                f"sweep: value {value} for {parameter} is outside "
                "(0, 1]. Fix: mechanism knobs are fractions; kappa "
                "0.50 means clip at the 50% stake quantile.")
    base = base or MECHANISM_VARIANTS["baseline"]
    rows = []
    for value in values:
        mech = Mechanism(
            name=f"{base.name}+{parameter}={value}",
            kappa=value if parameter == "kappa" else base.kappa,
            diversity_penalty=(value if parameter == "diversity_penalty"
                               else base.diversity_penalty),
            support_penalty=(value if parameter == "support_penalty"
                             else base.support_penalty),
            similarity_threshold=base.similarity_threshold,
        )
        summary = simulate(scenario, mech)["summary"]
        rows.append({
            "value": value,
            "attacker_emission_share": summary["attacker_emission_share"],
            "honest_emission_share": summary["honest_emission_share"],
            "lazy_emission_share": summary["lazy_emission_share"],
            "emission_gini": summary["emission_gini"],
        })
    cliff = None
    for prev, cur in zip(rows, rows[1:]):
        delta = cur["attacker_emission_share"] \
            - prev["attacker_emission_share"]
        if cliff is None or abs(delta) > abs(cliff["delta"]):
            cliff = {"from_value": prev["value"], "to_value": cur["value"],
                     "delta": round(delta, 6)}
    return {"parameter": parameter, "base_mechanism": base.name,
            "scenario": scenario.name, "seed": scenario.seed,
            "rows": rows, "cliff": cliff}
