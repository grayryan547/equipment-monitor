"""Alert decisions, kept free of database and web code so they are easy to test."""

from collections.abc import Sequence
from statistics import fmean, pstdev

BASELINE_SIZE = 30  # readings used to learn what "normal" looks like
MIN_BASELINE = 10  # do not call anything an anomaly with less history than this


def is_breach(condition: str, threshold: float, value: float, baseline: Sequence[float]) -> bool:
    """Return True when `value` breaks the rule.

    For "anomaly", threshold is how many standard deviations from the baseline
    average a value may be before it counts as unusual.
    """
    if condition == "above":
        return value > threshold
    if condition == "below":
        return value < threshold
    if condition == "anomaly":
        if len(baseline) < MIN_BASELINE:
            return False
        spread = pstdev(baseline)
        if spread == 0:
            return value != baseline[0]
        return abs(value - fmean(baseline)) / spread > threshold
    raise ValueError(f"unknown condition: {condition}")


def decide(
    condition: str, threshold: float, consecutive: int, history: Sequence[float], is_open: bool
) -> str | None:
    """Return "open", "resolve" or None for the newest value in `history` (oldest first).

    An alert opens only after `consecutive` breaches in a row, and resolves only after
    the same number of normal readings. Without that, a value hovering around the
    limit would open and close alerts constantly.
    """
    if len(history) < consecutive:
        return None
    recent = history[-consecutive:]
    # The values being judged are left out of the baseline, so a fault
    # cannot make itself look normal.
    baseline = history[:-consecutive][-BASELINE_SIZE:]
    breaches = [is_breach(condition, threshold, value, baseline) for value in recent]
    if not is_open and all(breaches):
        return "open"
    if is_open and not any(breaches):
        return "resolve"
    return None


def describe(condition: str, metric: str, threshold: float, value: float) -> str:
    if condition == "anomaly":
        return f"{metric} is {value:g}, more than {threshold:g} standard deviations from normal"
    return f"{metric} is {value:g}, {condition} the limit of {threshold:g}"
