"""Small local models for track windows and dashcam frames.

Weights are trained on synthetic examples and stored with the package.
They are review aids. A GPU is used when torch can see one. Otherwise the
same forward pass runs in numpy on the CPU. No model is downloaded and no
frame is sent off the machine.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from .device import ComputeDevice, select_device

WEIGHTS = Path(__file__).resolve().parent / "weights"

SEQUENCE_LABELS = ("cruise", "accel", "brake", "turn", "stop")
VISION_LABELS = ("road", "low_light", "obstructed", "glare")

SEQ_WINDOW = 8
SEQ_FEATURES = 6
VISION_SIZE = 32


def sequence_features(window: np.ndarray) -> np.ndarray:
    """window columns: speed, accel, yaw_rate, lateral, heading_delta, dt."""
    if window.shape != (SEQ_WINDOW, SEQ_FEATURES):
        raise ValueError("sequence window has the wrong shape")
    speed = window[:, 0]
    accel = window[:, 1]
    yaw = window[:, 2]
    lateral = window[:, 3]
    return np.array(
        [
            speed.mean(),
            speed.std(),
            speed[-1] - speed[0],
            accel.mean(),
            accel.min(),
            accel.max(),
            np.abs(yaw).mean(),
            np.abs(lateral).max(),
            np.abs(window[:, 4]).sum(),
            float(np.mean(speed < 1.0)),
        ],
        dtype=np.float32,
    )


class LocalModels:
    def __init__(self, device: ComputeDevice | None = None):
        self.device = device or select_device()
        self.sequence = _load_mlp(WEIGHTS / "sequence.npz")
        self.vision = _load_mlp(WEIGHTS / "vision.npz")
        self._torch_sequence = None
        self._torch_vision = None
        if self.device.backend in {"cuda", "mps"}:
            self._torch_sequence = _torch_mlp(self.sequence, self.device.backend)
            self._torch_vision = _torch_mlp(self.vision, self.device.backend)

    def classify_sequence(self, feature_rows: np.ndarray) -> list[dict]:
        if feature_rows.size == 0:
            return []
        probs = self._predict(feature_rows, self.sequence, self._torch_sequence)
        return [_label(row, SEQUENCE_LABELS) for row in probs]

    def classify_frames(self, frames: list[np.ndarray]) -> list[dict]:
        if not frames:
            return []
        rows = np.stack([frame_features(frame) for frame in frames])
        probs = self._predict(rows, self.vision, self._torch_vision)
        labeled = [_label(row, VISION_LABELS) for row in probs]
        for item, frame in zip(labeled, frames):
            item["signals"] = frame_signals(frame)
        return labeled

    def _predict(self, rows: np.ndarray, weights: dict, torch_model) -> np.ndarray:
        scaled = (rows - weights["mean"]) / weights["std"]
        if torch_model is not None:
            return _torch_forward(torch_model, scaled, self.device.backend)
        return _numpy_forward(weights, scaled)


def frame_signals(frame: np.ndarray) -> dict:
    gray = frame.astype(np.float32).mean(axis=2)
    brightness = float(gray.mean())
    contrast = float(gray.std())
    # Laplacian-like sharpness on the small frame.
    sharp = float(np.mean(np.abs(gray[1:, 1:] - gray[:-1, :-1])))
    glare = float(np.mean(gray > 245))
    dark = float(np.mean(gray < 18))
    return {
        "brightness": round(brightness, 2),
        "contrast": round(contrast, 2),
        "sharpness": round(sharp, 2),
        "glare_fraction": round(glare, 3),
        "dark_fraction": round(dark, 3),
    }


def frame_features(frame: np.ndarray) -> np.ndarray:
    small = _resize(frame, VISION_SIZE)
    gray = small.astype(np.float32).mean(axis=2) / 255.0
    signals = frame_signals(small)
    hist, _ = np.histogram(gray, bins=8, range=(0.0, 1.0), density=True)
    return np.concatenate(
        [
            gray.reshape(-1),
            hist.astype(np.float32),
            np.array(
                [
                    signals["brightness"] / 255.0,
                    signals["contrast"] / 128.0,
                    signals["sharpness"] / 64.0,
                    signals["glare_fraction"],
                    signals["dark_fraction"],
                ],
                dtype=np.float32,
            ),
        ]
    ).astype(np.float32)


def _resize(frame: np.ndarray, size: int) -> np.ndarray:
    height, width = frame.shape[:2]
    ys = (np.linspace(0, height - 1, size)).astype(int)
    xs = (np.linspace(0, width - 1, size)).astype(int)
    return frame[ys][:, xs]


def _load_mlp(path: Path) -> dict:
    if not path.is_file():
        raise FileNotFoundError(f"missing model weights: {path}")
    data = np.load(path)
    return {key: data[key] for key in data.files}


def _numpy_forward(weights: dict, rows: np.ndarray) -> np.ndarray:
    hidden = np.maximum(rows @ weights["w1"] + weights["b1"], 0.0)
    logits = hidden @ weights["w2"] + weights["b2"]
    logits = logits - logits.max(axis=1, keepdims=True)
    exp = np.exp(logits)
    return exp / exp.sum(axis=1, keepdims=True)


def _torch_mlp(weights: dict, backend: str):
    import torch

    device = torch.device(backend)
    model = {
        "w1": torch.tensor(weights["w1"], device=device),
        "b1": torch.tensor(weights["b1"], device=device),
        "w2": torch.tensor(weights["w2"], device=device),
        "b2": torch.tensor(weights["b2"], device=device),
    }
    return model


def _torch_forward(model: dict, rows: np.ndarray, backend: str) -> np.ndarray:
    import torch

    tensor = torch.tensor(rows, dtype=torch.float32, device=torch.device(backend))
    hidden = torch.relu(tensor @ model["w1"] + model["b1"])
    logits = hidden @ model["w2"] + model["b2"]
    probs = torch.softmax(logits, dim=1)
    return probs.detach().cpu().numpy()


def _label(probs: np.ndarray, labels: tuple[str, ...]) -> dict:
    index = int(np.argmax(probs))
    return {
        "label": labels[index],
        "confidence": round(float(probs[index]), 3),
        "scores": {label: round(float(probs[i]), 3) for i, label in enumerate(labels)},
    }
