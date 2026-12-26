"""Measure localization on generated photographs using mask-to-truth association."""

import argparse
import json
import platform
import time
import cv2 as cv
import numpy as np
from backend import example, vision


def evaluate():
    example.generate()
    load = lambda name: cv.imread(str(example.ROOT / name))
    ref = vision.Reference(load("alpine-lake.jpg"), 220)
    photo = load("loose.jpg")
    labels = cv.imread(str(example.ROOT / "labels.png"), 0)
    truth = json.loads((example.ROOT / "truth.json").read_text())
    entries = []
    for piece, (x, y, w, h), warning in vision.segment(photo):
        mask = piece[:, :, 3] > 0
        ids = np.bincount(labels[y : y + h, x : x + w][mask], minlength=len(truth) + 1)
        index = int(np.argmax(ids[1:])) + 1
        target = truth[index - 1]
        start = time.perf_counter()
        matches = vision.match(ref, piece)
        elapsed = time.perf_counter() - start
        errors = [
            float(np.hypot(m["x"] - target["x"], m["y"] - target["y"])) for m in matches
        ]
        first = matches[0] if matches else None
        entries.append(
            dict(
                target=index,
                seconds=round(elapsed, 3),
                position_error_px=round(errors[0], 2) if errors else None,
                rotation_error_deg=round(
                    abs((first["angle"] - target["angle"] + 180) % 360 - 180), 2
                )
                if first
                else None,
                top1=bool(errors and errors[0] <= 20),
                top5=any(v <= 20 for v in errors),
                mask_iou=round(
                    float(
                        ids[index] / (mask.sum() + (labels == index).sum() - ids[index])
                    ),
                    4,
                ),
            )
        )
    return dict(
        cpu=platform.processor(),
        python=platform.python_version(),
        opencv=cv.__version__,
        reference_px=[1200, 760],
        tolerance_px=20,
        top1=len({v["target"] for v in entries if v["top1"]}) / len(truth),
        top5=len({v["target"] for v in entries if v["top5"]}) / len(truth),
        mean_seconds=float(np.mean([v["seconds"] for v in entries])),
        pieces=entries,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output")
    args = parser.parse_args()
    result = json.dumps(evaluate(), indent=2)
    print(result)
    if args.output:
        from pathlib import Path

        Path(args.output).write_text(result)
