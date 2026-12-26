"""Original screen-printed alpine landscape and deterministic photographic fixtures."""

from pathlib import Path
import json
import cv2
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1] / "examples"


def artwork(seed=17):
    rng = np.random.default_rng(seed)
    w, h = 1200, 760
    im = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im)

    def poly(points, color):
        d.polygon(points, fill=color)

    for y in range(h):
        t = min(y / 430, 1)
        d.line(
            (0, y, w, y),
            fill=tuple(
                int(a * (1 - t) + b * t)
                for a, b in zip((111, 169, 179), (249, 215, 164))
            ),
        )
    d.ellipse((865, 82, 977, 194), fill="#f9db97")
    for x, y in [(80, 125), (540, 77), (788, 178), (980, 105)]:
        poly(
            [
                (x, y),
                (x + 28, y - 5),
                (x + 47, y - 12),
                (x + 68, y - 9),
                (x + 76, y - 5),
                (x + 120, y),
                (x + 93, y + 3),
                (x, y + 2),
            ],
            "#ece4c6",
        )
    for offset, base, amplitude, palette in [
        (0, 365, 145, ["#849ca5", "#738d99", "#b9c3ba"]),
        (25, 395, 255, ["#677e83", "#496b78", "#e9e0c9"]),
    ]:
        for x in range(-170 + offset, w, 150):
            px = x + int(rng.integers(75, 140))
            py = base - int(rng.integers(amplitude // 2, amplitude))
            poly([(x - 110, base), (px, py), (x + 280, base)], palette[0])
            poly(
                [
                    (px, py),
                    (px - 14, py + 51),
                    (px + 9, py + 73),
                    (px - 9, py + 92),
                    (px + 70, base),
                    (x + 280, base),
                ],
                palette[1],
            )
            poly(
                [
                    (px, py),
                    (px - 61, py + 55),
                    (px - 36, py + 40),
                    (px - 35, py + 47),
                    (px - 14, py + 32),
                    (px - 12, py + 44),
                    (px + 3, py + 20),
                    (px + 28, py + 36),
                ],
                palette[2],
            )
            for _ in range(15):
                dx = int(rng.integers(-75, 65))
                yy = py + abs(dx) + int(rng.integers(45, 100))
                d.line((px + dx, yy, px + dx - 12, yy + 19), fill=palette[1], width=2)
    poly(
        [
            (0, 340),
            (160, 311),
            (280, 350),
            (430, 362),
            (595, 338),
            (671, 359),
            (805, 321),
            (950, 296),
            (1200, 267),
            (1200, 465),
            (0, 465),
        ],
        "#698780",
    )
    poly(
        [
            (0, 360),
            (150, 345),
            (335, 390),
            (519, 371),
            (640, 393),
            (917, 332),
            (1200, 310),
            (1200, 470),
            (0, 470),
        ],
        "#456e64",
    )
    d.rectangle((0, 422, w, h), fill="#74a5a2")
    for _ in range(2300):
        x = int(rng.integers(w))
        y = int(rng.integers(422, h))
        l = int(rng.integers(3, 42))
        d.line(
            (x, y, x + l, y),
            fill=rng.choice(["#83afaa", "#639797", "#a4bfb0", "#92b4aa"]),
            width=int(rng.integers(1, 4)),
        )

    def fir(x, y, s, c):
        d.line((x, y, x, y - s), fill=c, width=max(1, int(s / 36)))
        for i in range(5):
            t = (i + 1) / 5
            poly(
                [
                    (x, y - s + s * 0.60 * i / 5),
                    (x - s * 0.19 * t, y - s + s * 0.95 * t),
                    (x + s * 0.18 * t, y - s + s * 0.91 * t),
                ],
                c,
            )

    poly(
        [
            (0, 373),
            (162, 347),
            (318, 397),
            (470, 402),
            (547, 430),
            (387, 443),
            (526, 450),
            (324, 467),
            (0, 463),
        ],
        "#8c9568",
    )
    for _ in range(190):
        x = int(rng.integers(450))
        y = int(380 + x * 0.10 + rng.integers(-8, 15))
        fir(x, y, int(rng.integers(11, 42)), "#406754")
    for x, y, s in [
        (154, 407, 29),
        (240, 416, 17),
        (287, 426, 25),
        (363, 426, 14),
        (92, 408, 19),
    ]:
        d.rectangle((x, y - s * 0.66, x + s, y), fill="#e5c59a")
        poly(
            [
                (x - 4, y - s * 0.62),
                (x + s * 0.26, y - s),
                (x + s * 0.84, y - s),
                (x + s + 4, y - s * 0.62),
            ],
            "#a2583e",
        )
        d.rectangle(
            (x + s * 0.18, y - s * 0.44, x + s * 0.32, y - s * 0.23), fill="#4d6260"
        )
    poly(
        [
            (0, 510),
            (105, 532),
            (180, 573),
            (248, 586),
            (334, 646),
            (480, 702),
            (694, 760),
            (0, 760),
        ],
        "#314f42",
    )
    poly(
        [
            (1200, 457),
            (1101, 460),
            (1022, 485),
            (920, 492),
            (869, 504),
            (995, 510),
            (1042, 522),
            (1200, 527),
        ],
        "#516e50",
    )
    for _ in range(130):
        x = int(rng.integers(867, 1200))
        y = int(505 - (x - 867) * 0.085 + rng.integers(-4, 6))
        fir(x, y, int(rng.integers(12, 60)), "#365b51")
    for _ in range(150):
        x = int(rng.integers(570))
        y = int(530 + 0.43 * x + rng.integers(5, 95))
        fir(
            x,
            y,
            int(rng.integers(20, 145)),
            rng.choice(["#24483f", "#375b46", "#4b6b4d"]),
        )
    for x, y, s in [(770, 569, 32), (685, 540, 19)]:
        poly([(x, y), (x, y - s), (x - s * 0.44, y)], "#f0d6a9")
        poly([(x + 3, y), (x + 3, y - s * 0.8), (x + s * 0.33, y)], "#c97c54")
        poly(
            [
                (x - s * 0.6, y + 2),
                (x + s * 0.45, y + 2),
                (x + s * 0.27, y + 5),
                (x - s * 0.46, y + 5),
            ],
            "#435958",
        )
    arr = np.array(im).astype(float) + rng.normal(0, 2, (h, w, 1))
    return cv2.cvtColor(np.uint8(np.clip(arr, 0, 255)), cv2.COLOR_RGB2BGR)


def generate():
    ROOT.mkdir(exist_ok=True)
    ref = artwork()
    cv2.imwrite(str(ROOT / "alpine-lake.jpg"), ref)
    photo = np.full((330, 560, 3), (209, 200, 214), np.uint8)
    truth = []
    labels = np.zeros(photo.shape[:2], np.uint8)
    rng = np.random.default_rng(29)
    for i, (x, y) in enumerate(
        [(290, 418), (770, 562), (459, 239), (149, 391), (930, 147), (178, 580)]
    ):
        n = 85
        mask = np.zeros((n, n), np.uint8)
        a = np.linspace(0, 2 * np.pi, 170)
        radius = 31 + 5 * np.sin(3 * a + i) + 4 * np.cos(5 * a - i) + 3 * np.sin(8 * a)
        cv2.fillPoly(
            mask,
            [np.int32(np.c_[42 + radius * np.cos(a), 42 + radius * np.sin(a)])],
            255,
        )
        angle = float(rng.uniform(-180, 180))
        scale = float(rng.uniform(1.05, 1.33))
        M = cv2.getRotationMatrix2D((42, 42), angle, scale)
        cx = 92 + (i % 3) * 183
        cy = 83 + (i // 3) * 160
        M[:, 2] += [cx - 42, cy - 42]
        H = np.vstack([M, [0.00008, -0.00006, 1]])
        m = cv2.warpPerspective(mask, H, (560, 330), flags=cv2.INTER_NEAREST) > 0
        color = cv2.warpPerspective(
            ref[y - 42 : y + 43, x - 42 : x + 43], H, (560, 330)
        )
        photo[m] = np.clip(color[m] * 0.96 + 4, 0, 255)
        labels[m] = i + 1
        truth.append(dict(x=x, y=y, angle=-angle, scale=1 / scale))
    for _ in range(50):
        x, y = rng.integers([0, 0], [560, 330])
        if not labels[y, x]:
            cv2.circle(photo, (int(x), int(y)), 1, (130, 135, 147), -1)
    photo = np.uint8(
        np.clip(
            cv2.GaussianBlur(photo, (3, 3), 0.55) + rng.normal(0, 1.6, photo.shape),
            0,
            255,
        )
    )
    cv2.imwrite(str(ROOT / "loose.jpg"), photo)
    cv2.imwrite(str(ROOT / "labels.png"), labels)
    (ROOT / "truth.json").write_text(json.dumps(truth, indent=2))


if __name__ == "__main__":
    generate()
