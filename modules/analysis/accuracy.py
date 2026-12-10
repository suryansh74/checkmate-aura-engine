"""Win-percentage based accuracy (Lichess-style). Mates are clamped, so they can no longer wreck the average.

    win%  = 50 + 50 * (2 / (1 + exp(-0.00368208 * cp)) - 1)
    loss  = max(0, win%(best) - win%(played))          (mover's point of view)
    move accuracy = 103.1668 * exp(-0.04354 * loss) - 3.1669, clipped to 0..100
    game accuracy = mean of the side's move accuracies
"""

import math

MATE_CP = 10000


def clamp_cp(cp: float) -> float:
    return max(-MATE_CP, min(MATE_CP, cp))


def win_pct(cp: float) -> float:
    cp = clamp_cp(cp)
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def win_loss(best_cp: float, played_cp: float) -> float:
    return max(0.0, win_pct(best_cp) - win_pct(played_cp))


def move_accuracy(loss: float) -> float:
    return max(0.0, min(100.0, 103.1668 * math.exp(-0.04354 * loss) - 3.1669))


def game_accuracy(accs: list[float]) -> float | None:
    return round(sum(accs) / len(accs), 1) if accs else None
