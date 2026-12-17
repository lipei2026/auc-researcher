"""Exact ranking tools. Uppercase is positive; order is high to low, no ties."""
from fractions import Fraction
from itertools import combinations
from math import comb

MAX_SCAN = 20
MAX_ENUM = 10  # C(20, 10) shuffles at the largest audited size.
MAX_M = 512
MODES = ("equal", "free", "band")


def scores(order):
    """Count positive-before-negative pairs, split by same/different group."""
    if set(order) != set("AaBb"):
        raise ValueError("Both groups must contain both classes (AaBb).")
    positives = {"a": 0, "b": 0}
    wins = local_wins = 0
    for symbol in order:
        if symbol.isupper():
            positives[symbol.lower()] += 1
        else:
            wins += positives["a"] + positives["b"]
            local_wins += positives[symbol]
    n_pos = sum(positives.values())
    total = n_pos * (len(order) - n_pos)
    local = sum(positives[g] * order.count(g) for g in "ab")
    return {
        "global": str(Fraction(wins, total)),
        "within": str(Fraction(local_wins, local)),
        "between": str(Fraction(wins - local_wins, total - local)),
        "pairs": total, "wins": wins, "within_pairs": local,
        "within_wins": local_wins, "between_pairs": total - local,
        "between_wins": wins - local_wins,
    }


def _validate(n, a, b):
    if not (1 <= a < n and 1 <= b < n):
        raise ValueError("Each positive count must lie in [1, n-1].")


def best_shuffle(n, a, b):
    """DP over prefixes. No block-order formula or chosen winner is assumed."""
    _validate(n, a, b)
    neg_a, neg_b = n - a, n - b
    dp = [[0] * (n + 1) for _ in range(n + 1)]
    last = [[""] * (n + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        for j in range(n + 1):
            # Appending an A-negative wins for each earlier B-positive.
            # Appending a positive never creates a new winning pair yet.
            if i:
                gain = max(0, j - neg_b) if i <= neg_a else 0
                dp[i][j] = dp[i - 1][j] + gain
                last[i][j] = "a" if i <= neg_a else "A"
            if j:
                gain = max(0, i - neg_a) if j <= neg_b else 0
                value = dp[i][j - 1] + gain
                if not i or value > dp[i][j]:
                    dp[i][j] = value
                    last[i][j] = "b" if j <= neg_b else "B"
    i = j = n
    path = []
    while i or j:
        letter = last[i][j]
        path.append(letter)
        if letter.lower() == "a":
            i -= 1
        else:
            j -= 1
    order = "".join(reversed(path))
    stats = scores(order)
    if stats["wins"] != dp[n][n] or stats["within_wins"] != 0:
        raise ArithmeticError("DP and direct ranking check disagree.")
    return {"n": n, "a": a, "b": b, "order": order, **stats}


def scan(n, mode, band):
    """Search all ordered positive-count pairs in a single equal-size design."""
    if mode not in MODES or not 2 <= n <= MAX_SCAN:
        raise ValueError("Unsupported scan.")
    counts = range(1, n)
    if mode == "band":
        counts = [i for i in counts if band <= Fraction(i, n) <= 1 - band]
    best, checked = None, 0
    for a in reversed(counts):
        for b in counts:
            if mode == "equal" and a != b:
                continue
            case = best_shuffle(n, a, b)
            checked += 1
            if best is None or Fraction(case["global"]) > Fraction(best["global"]):
                best = case
    return {"mode": mode, "n": n, "splits": checked, "best": best}


def challenge(mode, upper, max_n, band):
    """Falsify a proposed upper bound. A pass covers a finite grid only."""
    if not 2 <= max_n <= MAX_SCAN or not 0 <= band <= Fraction(1, 2):
        raise ValueError("Unsupported grid.")
    tested, witness, skipped = 0, None, []
    for n in range(2, max_n + 1):
        result = scan(n, mode, band)
        tested += result["splits"]
        case = result["best"]
        if not case:
            skipped.append(n)
            continue
        if not witness or Fraction(case["global"]) > Fraction(witness["global"]):
            witness = case
        if Fraction(case["global"]) > upper:
            break
    return {"verdict": "refuted" if Fraction(witness["global"]) > upper
            else "not_refuted_on_grid", "through_n": n, "splits": tested,
            "skipped_n": skipped, "witness": witness}


def locate(target):
    """Inner search: original A- A+^m B-^m B+ candidate family."""
    if not 0 < target < 1:
        raise ValueError("Target must lie between zero and one.")
    low, high, trace = 0, None, []
    while high is None or high - low > 1:
        m = max(1, 2 * low) if high is None else (low + high) // 2
        if m > MAX_M:
            raise ValueError("Target beyond search budget.")
        order = "a" + "A" * m + "b" * m + "B"
        stats = scores(order)
        if Fraction(stats["global"]) >= target:
            high = m
        else:
            low = m
        decision = "expand" if high is None else ("stop" if high == low + 1 else "bisect")
        trace.append(dict(m=m, global_auc=stats["global"], within_auc=stats["within"],
                          low=low, high=high, next_action=decision))
    witness = "a" + "A" * high + "b" * high + "B"
    return {"minimum_m": high, "trace": trace, "order": witness}


def enumerate_shuffles(n, a, b):
    """Independent enumeration: count wins from positive positions alone."""
    _validate(n, a, b)
    if n > MAX_ENUM:
        raise ValueError("Enumeration budget exceeded.")
    x = "a" * (n - a) + "A" * a
    y = "b" * (n - b) + "B" * b
    size = 2 * n
    # For a positive at position p (0-based), size-1-p symbols follow.
    # Remove every positive-positive pair exactly once.
    fixed = comb(a + b, 2)
    peak, count = -1, 0
    for slots in combinations(range(size), n):
        it = iter(y)
        row = [None] * size
        for k, idx in enumerate(slots):
            row[idx] = x[k]
        wins = -fixed
        for idx, symbol in enumerate(row):
            if (symbol or next(it)).isupper():
                wins += size - idx - 1
        if wins > peak:
            peak = wins
        count += 1
    return {"rankings": count, "maximum": str(Fraction(peak, (a + b) * (size - a - b)))}


def audit(target, minimum_m):
    """Verify the two adjacent sizes. Skip enumeration explicitly when too large."""
    results = {}
    for m in (minimum_m - 1, minimum_m):
        if not m:
            continue
        n = m + 1
        best = best_shuffle(n, m, 1)
        if (Fraction(best["global"]) >= target) != (m == minimum_m):
            raise ArithmeticError("Wrong threshold bracket.")
        enum = enumerate_shuffles(n, m, 1) if n <= MAX_ENUM else None
        if enum and (enum["maximum"] != best["global"] or enum["rankings"] != comb(2*n, n)):
            raise ArithmeticError("Enumeration does not agree with the DP.")
        results[str(m)] = {"dp": best["global"], "enumeration": enum}
    return results
