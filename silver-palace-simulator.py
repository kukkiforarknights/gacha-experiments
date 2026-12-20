"""Silver Palace Revelation simulator.

Requires Python 3.10+ and NumPy. See --help for options.
Exact conditional and session probabilities under documented model assumptions.
Source: https://silverpalace.elementagames.com/en-us/newsDetail?id=376
"""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Banner:
    title: str
    in_game_name: str
    hard: int
    last_soft: float
    published_any5: float
    published_target: float
    limited: bool = False

    @property
    def base_target(self):
        return 0.004 if self.limited else 0.008


BANNERS = {
    "limited-character": Banner("Limited character", "Limited-Time Repertoire", 100, 0.30, 0.0163, 0.014, True),
    "limited-motive": Banner("Limited Motive", "Limited-Time Monologue", 80, 0.144, 0.0175, 0.015, True),
    "standard-character": Banner("Standard character", "Standard Repertoire", 80, 0.358, 0.018, 0.018),
    "standard-motive": Banner("Standard Motive", "Standard Monologue", 80, 0.358, 0.018, 0.018),
}

BASE4, PUBLISHED4 = 0.06, 0.12
SOFT_START, FOUR_PLUS_DEADLINE, FEATURED4_DEADLINE = 66, 10, 20
METRICS = ("any5", "target5", "four", "three", "four_plus")
METRIC_LABELS = ("Any 5★", "Target 5★", "Exactly 4★", "3★ Motive", "4★ or higher")
OUTCOMES = ("target5", "off5", "featured4", "other4", "three")
OUTCOME_METRICS = np.array([
    [1, 1, 0, 0, 1],  # Featured 5★ on limited, any 5★ on standard
    [1, 0, 0, 0, 1],  # Off-banner 5★
    [0, 0, 1, 0, 1],  # Featured 4★ on limited banners
    [0, 0, 1, 0, 1],  # Other 4★
    [0, 0, 0, 1, 0],  # 3★ Motive on all four banners
], dtype=bool)


def renewal_rate(hazard):
    """Long-run hits per pull when a hit restarts the same cycle."""
    survival_before_pull = np.r_[1.0, np.cumprod(1.0 - hazard[:-1])]
    return 1.0 / survival_before_pull.sum()


def soft_schedule(banner, shape):
    """Generate one documented-endpoint schedule, fitting the target average if requested."""
    x = np.arange(1, banner.hard - SOFT_START + 1) / (banner.hard - SOFT_START)
    base = np.full(SOFT_START - 1, banner.base_target)

    def schedule(parameter):
        if shape == "power":
            fraction = x ** parameter
        elif shape == "exponential":
            fraction = np.expm1(parameter * x) / np.expm1(parameter) if parameter else x
        elif shape == "linear":
            fraction = x
        else:
            raise ValueError(f"Unknown schedule {shape}")
        return np.r_[base, banner.base_target + (banner.last_soft - banner.base_target) * fraction, 1.0]

    if shape == "linear":
        return schedule(1.0)

    low, high = (0.001, 80.0) if shape == "power" else (-80.0, 80.0)
    if not renewal_rate(schedule(high)) <= banner.published_target <= renewal_rate(schedule(low)):
        raise ValueError("Published target rate is outside the calibration bracket.")
    for _ in range(60):
        middle = (low + high) / 2
        if renewal_rate(schedule(middle)) > banner.published_target:
            low = middle
        else:
            high = middle
    return schedule((low + high) / 2)


def endpoint_envelope(banner):
    """Outer bounds from the base, monotonicity, penultimate rate and hard pity."""
    lower = np.full(banner.hard, banner.base_target)
    upper = lower.copy()
    upper[SOFT_START - 1 : -1] = banner.last_soft
    lower[-2] = banner.last_soft
    lower[-1] = upper[-1] = 1.0
    return lower, upper


def outcome_probabilities(banner, hazard, age5, misses4, misses_featured4, upgrade):
    """Mutually exclusive probabilities conditional on the known pre-pull state."""
    target = hazard[age5]
    off_banner = np.where(age5 < banner.hard - 1, 0.004 if banner.limited else 0.0, 0.0)
    remaining = 1.0 - target - off_banner
    featured_due = (misses_featured4 >= FEATURED4_DEADLINE - 1) & upgrade
    four_plus_due = misses4 >= FOUR_PLUS_DEADLINE - 1
    four = np.where(four_plus_due | featured_due, remaining, np.minimum(BASE4, remaining))
    featured4 = np.where(featured_due, four, four * 0.5) if banner.limited else np.zeros_like(four)
    return np.stack((target, off_banner, featured4, four - featured4, remaining - four))


def start_state(banner, upgrade, start):
    age5, misses4, misses_featured4 = start
    limits = (banner.hard, FOUR_PLUS_DEADLINE, FEATURED4_DEADLINE if upgrade else 1)
    if any(not isinstance(value, (int, np.integer)) or not 0 <= value < limit
           for value, limit in zip(start, limits, strict=True)):
        raise ValueError(f"Starting counters must be integers in [0, limit) with limits {limits}.")
    if age5 < misses4 or (upgrade and misses_featured4 < misses4):
        raise ValueError("The 3-star streak cannot exceed either active target streak.")
    return limits, (age5, misses4, misses_featured4)


def next_pull(banner, hazard, start=(0, 0, 0), upgrade=False):
    """Return the distribution of the next pull after a known history."""
    upgrade = upgrade and banner.limited
    _, state = start_state(banner, upgrade, start)
    return outcome_probabilities(banner, hazard, *state, upgrade) @ OUTCOME_METRICS


def transition_table(banner, hazard, start, upgrade):
    upgrade = upgrade and banner.limited
    dimensions, start = start_state(banner, upgrade, start)
    age5, misses4, misses_featured4 = np.indices(dimensions).reshape(3, -1)
    next_age = np.minimum(age5 + 1, banner.hard - 1)
    next_featured = np.minimum(misses_featured4 + 1, dimensions[2] - 1)
    next_misses = np.minimum(misses4 + 1, FOUR_PLUS_DEADLINE - 1)
    zero = np.zeros_like(age5)
    destinations = np.array([
        np.ravel_multi_index((zero, zero, next_featured), dimensions),
        np.ravel_multi_index((next_age, zero, next_featured), dimensions),
        np.ravel_multi_index((next_age, zero, zero), dimensions),
        np.ravel_multi_index((next_age, zero, next_featured), dimensions),
        np.ravel_multi_index((next_age, next_misses, next_featured), dimensions),
    ])
    probabilities = outcome_probabilities(banner, hazard, age5, misses4, misses_featured4, upgrade)
    return probabilities, destinations, np.ravel_multi_index(start, dimensions)


def exact_probabilities(banner, hazard, pulls=100, upgrade=False, start=(0, 0, 0)):
    """Propagate full and target-avoiding mass over future pulls."""
    probabilities, destinations, initial = transition_table(banner, hazard, start, upgrade)
    state_count = probabilities.shape[1]
    mass = np.zeros((1 + len(METRICS), state_count))
    mass[:, initial] = 1.0
    cumulative = np.zeros((pulls + 1, len(METRICS)))
    per_pull = np.zeros((pulls, len(METRICS)))
    for pull in range(pulls):
        per_pull[pull] = (probabilities @ mass[0]) @ OUTCOME_METRICS
        moved = np.zeros_like(mass)
        for probability, destination, matches in zip(probabilities, destinations, OUTCOME_METRICS, strict=True):
            for row in np.flatnonzero(np.r_[True, ~matches]):
                moved[row] += np.bincount(destination, mass[row] * probability, minlength=state_count)
        mass = moved
        cumulative[pull + 1] = 1.0 - mass[1:].sum(axis=1)
    return np.clip(cumulative, 0, 1), per_pull


def count_distribution(banner, hazard, pulls=100, metric="four", upgrade=False, start=(0, 0, 0)):
    """Return P(K = k), where K counts this outcome over the pull budget."""
    probabilities, destinations, initial = transition_table(banner, hazard, start, upgrade)
    states = probabilities.shape[1]
    hits = OUTCOME_METRICS[:, METRICS.index(metric)]
    mass = np.zeros(states)
    mass[initial] = 1.0
    for step in range(pulls):
        active = np.flatnonzero(mass)
        index = active % states
        offset = active - index
        next_mass = np.zeros((step + 2) * states)
        for weights, target, hit in zip(probabilities, destinations, hits, strict=True):
            next_mass += np.bincount(
                offset + target[index] + int(hit) * states,
                mass[active] * weights[index], minlength=next_mass.size,
            )
        mass = next_mass
    return mass.reshape(pulls + 1, states).sum(axis=1)


def long_run_rates(banner, hazard, upgrade=False):
    """Solve the stationary rates numerically, with a checked residual."""
    probabilities, destinations, initial = transition_table(banner, hazard, (0, 0, 0), upgrade)
    states = probabilities.shape[1]
    mass = np.zeros(states)
    mass[initial] = 1.0
    for _ in range(20_000):
        next_mass = np.zeros_like(mass)
        for weight, target in zip(probabilities, destinations, strict=True):
            next_mass += np.bincount(target, weight * mass, minlength=states)
        if np.abs(next_mass - mass).sum() < 1e-12:
            return (probabilities @ next_mass) @ OUTCOME_METRICS
        mass = next_mass
    raise ArithmeticError("The stationary distribution did not converge.")


def simulate(banner, hazard, pulls=100, samples=60_000, seed=20261219, upgrade=False,
             start=(0, 0, 0), return_counts=False):
    """Sample individual histories with a single categorical outcome per pull."""
    upgrade = upgrade and banner.limited
    dimensions, start = start_state(banner, upgrade, start)
    rng = np.random.default_rng(seed)
    age5, misses4, misses_featured4 = (np.full(samples, count, dtype=np.int16) for count in start)
    seen = np.zeros((samples, len(METRICS)), dtype=bool)
    totals = np.zeros(seen.shape, dtype=np.int64) if return_counts else None
    result = np.zeros((pulls + 1, len(METRICS)))
    for pull in range(1, pulls + 1):
        cutoffs = np.cumsum(outcome_probabilities(banner, hazard, age5, misses4, misses_featured4, upgrade), axis=0)
        outcome = (rng.random(samples) >= cutoffs[:-1]).sum(axis=0)
        hits = OUTCOME_METRICS[outcome]
        seen |= hits
        if totals is not None:
            totals += hits
        age5 = np.where(outcome == 0, 0, np.minimum(age5 + 1, banner.hard - 1))
        misses4 = np.where(outcome == 4, np.minimum(misses4 + 1, FOUR_PLUS_DEADLINE - 1), 0)
        misses_featured4 = np.where(outcome == 2, 0, np.minimum(misses_featured4 + 1, dimensions[2] - 1))
        result[pull] = seen.mean(axis=0)
    return (result, totals) if return_counts else result


def main(argv=None):
    """Run a Silver Palace banner experiment from a terminal."""
    import argparse
    import csv
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Silver Palace exact probabilities and pull simulation")
    parser.add_argument("banner", choices=BANNERS)
    parser.add_argument("--pulls", type=int, default=100)
    parser.add_argument("--curve", choices=("power", "exponential", "linear"), default="power")
    parser.add_argument("--pity", type=int, help="Pulls since the target 5-star; defaults to the 3-star streak")
    parser.add_argument("--4plus-misses", dest="misses_four", type=int, default=0,
                        help="Current consecutive 3-star pulls")
    parser.add_argument("--featured-4-misses", type=int,
                        help="Pulls since a featured 4-star, for the optional upgrade scenario")
    parser.add_argument("--featured-4-upgrade", action="store_true")
    parser.add_argument("--count", choices=METRICS, help="Calculate the exact count distribution for this outcome")
    parser.add_argument("--at-least", type=int, default=10, help="Threshold to report with --count")
    parser.add_argument("--samples", type=int, default=0, help="Run this many Monte Carlo histories")
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--csv", type=Path, help="Write cumulative and on-pull odds as probabilities")
    args = parser.parse_args(argv)

    banner = BANNERS[args.banner]
    if args.pulls < 1 or min(args.samples, args.at_least) < 0:
        parser.error("Pulls must be positive. Samples and the count threshold must be nonnegative.")
    if args.featured_4_upgrade and not banner.limited:
        parser.error("The featured four-star upgrade scenario requires a limited banner.")
    featured_misses = args.featured_4_misses
    if featured_misses is None:
        featured_misses = args.misses_four if args.featured_4_upgrade else 0
    pity = args.misses_four if args.pity is None else args.pity
    start = (pity, args.misses_four, featured_misses)
    try:
        start_state(banner, args.featured_4_upgrade, start)
    except ValueError as exc:
        parser.error(str(exc))
    hazard = soft_schedule(banner, args.curve)
    cumulative, per_pull = exact_probabilities(
        banner, hazard, args.pulls, upgrade=args.featured_4_upgrade, start=start
    )
    active = [0, 1, 2, 3, 4] if banner.limited else [0, 2, 3, 4]
    names = ("Any 5-star", "Featured 5-star", "Exactly 4-star", "3-star Motive", "4-star or higher")
    floor = (args.pulls + args.misses_four) // FOUR_PLUS_DEADLINE
    target_guaranteed = args.pulls >= banner.hard - pity
    pull_label = "pull" if args.pulls == 1 else "pulls"
    print(f"{banner.title} | {args.curve} soft-pity scenario | {args.pulls} {pull_label}")
    next_odds = next_pull(banner, hazard, start=start, upgrade=args.featured_4_upgrade)
    print(f"{'Outcome':20} {'Next pull':>12} {'At least one':>13} {'On final pull':>15} {'Mean count':>12}")
    for i in active:
        guaranteed = (i in (0, 1) and target_guaranteed) or (i == 4 and floor >= 1)
        value = cumulative[-1, i]
        first_hit = f"{value:.4%}" if guaranteed or value < 0.9999995 else ">99.9999%"
        print(f"{names[i]:20} {next_odds[i]:12.4%} {first_hit:>13} "
              f"{per_pull[-1, i]:15.4%} {per_pull[:, i].sum():12.3f}")
    print(f"4-star or higher floor: {floor}")
    count = None
    if args.count:
        count = count_distribution(banner, hazard, args.pulls, metric=args.count,
                                   upgrade=args.featured_4_upgrade, start=start)
        label = names[METRICS.index(args.count)]
        if args.count == "target5" and not banner.limited:
            label = "Any 5-star"
        print(f"P(at least {args.at_least} {label}): {count[args.at_least:].sum():.4%}")
    if args.samples:
        estimates = simulate(banner, hazard, args.pulls, args.samples, args.seed,
                             upgrade=args.featured_4_upgrade, start=start)
        error = np.max(np.abs(estimates - cumulative))
        print(f"{args.samples:,} simulation trials | max. CDF deviation {error:.4%}")
    if args.csv:
        with args.csv.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["view", "pull", *(METRICS[i] for i in active)])
            for view, rows, first in (("cumulative", cumulative, 0), ("on_pull", per_pull, 1)):
                for pull, values in enumerate(rows, first):
                    writer.writerow([view, pull, *(values[i] for i in active)])
            if count is not None:
                writer.writerow([])
                writer.writerow(["count", f"p_{args.count}"])
                writer.writerows(enumerate(count))


if __name__ == "__main__":
    main()
