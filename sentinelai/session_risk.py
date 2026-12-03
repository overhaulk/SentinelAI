"""Novelty score for one actor's trailing five minutes of proposed tool calls."""
from dataclasses import asdict, dataclass
from functools import lru_cache
from random import Random

import numpy as np
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import StandardScaler


@dataclass(frozen=True)
class Window:
    calls: int
    orders: int
    blocked: int

    def features(self):
        return [np.log1p(self.calls), np.log1p(self.orders), self.blocked / self.calls]


def routine_windows(seed, size):
    """Synthetic support workload for development; independent seeds for fit/calibration."""
    rng = Random(seed)
    for _ in range(size):
        # Batch reconciliation revisits a small order set many times in five minutes.
        if rng.random() < 0.20:
            yield Window(rng.randint(30, 240), rng.randint(2, 8), 0)
            continue
        calls = rng.randint(1, 20)
        yield Window(calls, rng.randint(1, min(6, calls)), int(rng.random() < 0.12))


class SessionDetector:
    def __init__(self, training, calibration):
        train = [window.features() for window in training]
        self.scaler = StandardScaler().fit(train)
        self.model = NearestNeighbors(n_neighbors=5, algorithm="kd_tree").fit(self.scaler.transform(train))
        self.threshold = float(np.quantile(self.distances(calibration), 0.98))

    def distances(self, windows):
        samples = self.scaler.transform([window.features() for window in windows])
        distances, _ = self.model.kneighbors(samples)
        return distances.mean(axis=1)

    def score(self, window):
        distance = float(self.distances([window])[0])
        return {"flagged": distance > self.threshold, "distance": distance,
                "threshold": self.threshold, "window_seconds": 300, **asdict(window)}


@lru_cache(maxsize=1)
def demo_detector():
    return SessionDetector(routine_windows(17, 700), routine_windows(41, 250))
