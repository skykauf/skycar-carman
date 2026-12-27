"""Train the bundled review models on synthetic examples.

Run from the repository root:

    PYTHONPATH=analysis python3 -m skycar_analysis.train_weights
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from .models_ml import SEQUENCE_LABELS, VISION_LABELS, frame_features, sequence_features

OUT = Path(__file__).resolve().parent / "weights"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(7)
    seq_x, seq_y = _sequence_set(rng)
    vis_x, vis_y = _vision_set(rng)
    np.savez(OUT / "sequence.npz", **_train(seq_x, seq_y, len(SEQUENCE_LABELS), rng))
    np.savez(OUT / "vision.npz", **_train(vis_x, vis_y, len(VISION_LABELS), rng))
    print(f"wrote {OUT / 'sequence.npz'} and {OUT / 'vision.npz'}")


def _sequence_set(rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    rows = []
    labels = []
    makers = (_cruise, _accel, _brake, _turn, _stop)
    for label, maker in enumerate(makers):
        for _ in range(240):
            rows.append(sequence_features(maker(rng)))
            labels.append(label)
    return np.stack(rows), np.array(labels)


def _cruise(rng):
    speed = np.clip(rng.normal(16, 1.2, size=8), 8, 28)
    return _window(speed, rng, yaw=0.4)


def _accel(rng):
    speed = np.linspace(rng.uniform(1, 4), rng.uniform(12, 20), 8)
    return _window(speed, rng, yaw=0.3)


def _brake(rng):
    speed = np.linspace(rng.uniform(14, 22), rng.uniform(0, 3), 8)
    return _window(speed, rng, yaw=0.4)


def _turn(rng):
    speed = np.clip(rng.normal(9, 1.0, size=8), 5, 14)
    window = _window(speed, rng, yaw=8.0)
    window[:, 2] = rng.normal(12, 2, size=8) * rng.choice([-1.0, 1.0])
    window[:, 3] = speed * np.radians(window[:, 2])
    window[:, 4] = window[:, 2]
    return window


def _stop(rng):
    speed = np.clip(rng.normal(0.2, 0.15, size=8), 0, 0.7)
    return _window(speed, rng, yaw=0.2)


def _window(speed: np.ndarray, rng: np.random.Generator, yaw: float) -> np.ndarray:
    dt = np.ones(8)
    accel = np.gradient(speed)
    yaw_rate = rng.normal(0, yaw, size=8)
    lateral = speed * np.radians(yaw_rate)
    heading = np.cumsum(yaw_rate)
    return np.stack([speed, accel, yaw_rate, lateral, np.diff(heading, prepend=heading[0]), dt], axis=1).astype(
        np.float32
    )


def _vision_set(rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    rows = []
    labels = []
    for label in range(len(VISION_LABELS)):
        for _ in range(80):
            rows.append(frame_features(_synth_frame(label, rng)))
            labels.append(label)
    return np.stack(rows), np.array(labels)


def _synth_frame(label: int, rng: np.random.Generator) -> np.ndarray:
    frame = np.zeros((90, 160, 3), dtype=np.uint8)
    if label == 0:  # road: gray lower half, brighter sky
        frame[:40] = rng.integers(140, 200, size=(40, 160, 3), dtype=np.uint8)
        frame[40:] = rng.integers(60, 110, size=(50, 160, 3), dtype=np.uint8)
        frame[60:64, 70:90] = 220
    elif label == 1:  # low light
        frame[:] = rng.integers(0, 28, size=(90, 160, 3), dtype=np.uint8)
    elif label == 2:  # obstructed: mostly dark, little contrast
        frame[:] = rng.integers(8, 22, size=(90, 160, 3), dtype=np.uint8)
        frame[:, :20] = rng.integers(30, 50, size=(90, 20, 3), dtype=np.uint8)
    else:  # glare
        frame[:] = rng.integers(40, 90, size=(90, 160, 3), dtype=np.uint8)
        frame[10:40, 50:120] = 255
    noise = rng.integers(-6, 7, size=frame.shape, dtype=np.int16)
    return np.clip(frame.astype(np.int16) + noise, 0, 255).astype(np.uint8)


def _train(features: np.ndarray, labels: np.ndarray, classes: int, rng: np.random.Generator) -> dict:
    mean = features.mean(axis=0)
    std = features.std(axis=0)
    std[std < 1e-4] = 1.0
    x = (features - mean) / std
    n, dim = x.shape
    hidden = 32
    w1 = rng.normal(0, 0.15, size=(dim, hidden)).astype(np.float32)
    b1 = np.zeros(hidden, dtype=np.float32)
    w2 = rng.normal(0, 0.15, size=(hidden, classes)).astype(np.float32)
    b2 = np.zeros(classes, dtype=np.float32)
    y = np.eye(classes, dtype=np.float32)[labels]
    lr = 0.08
    for _ in range(250):
        hidden_raw = x @ w1 + b1
        hidden_act = np.maximum(hidden_raw, 0.0)
        logits = hidden_act @ w2 + b2
        logits = logits - logits.max(axis=1, keepdims=True)
        exp = np.exp(logits)
        probs = exp / exp.sum(axis=1, keepdims=True)
        grad_logits = (probs - y) / n
        grad_w2 = hidden_act.T @ grad_logits
        grad_b2 = grad_logits.sum(axis=0)
        grad_hidden = grad_logits @ w2.T
        grad_hidden[hidden_raw <= 0] = 0
        grad_w1 = x.T @ grad_hidden
        grad_b1 = grad_hidden.sum(axis=0)
        w1 -= lr * grad_w1
        b1 -= lr * grad_b1
        w2 -= lr * grad_w2
        b2 -= lr * grad_b2
    return {
        "mean": mean.astype(np.float32),
        "std": std.astype(np.float32),
        "w1": w1.astype(np.float32),
        "b1": b1.astype(np.float32),
        "w2": w2.astype(np.float32),
        "b2": b2.astype(np.float32),
    }


if __name__ == "__main__":
    main()
