"""Compare an extracted puzzle piece with a candidate using local Muse Glimmer."""

import base64
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import cv2 as cv
import numpy as np


class MuseVerdictError(ValueError):
    """The model responded without a usable verdict."""


def validate(piece, reference, candidate):
    height, width = piece.shape[:2]
    x, y = candidate["x"], candidate["y"]
    scale = candidate["scale"]
    # Both panels show the same extent, orientation, and scale.
    side = max(16, np.hypot(width, height) * scale * 1.12)
    size = 320
    zoom = size / side
    moments = cv.moments(piece[:, :, 3], binaryImage=True)
    center = (moments["m10"] / moments["m00"], moments["m01"] / moments["m00"])
    rotation = cv.getRotationMatrix2D(
        center, candidate["angle"], scale * zoom
    )
    rotation[:, 2] += [size / 2 - center[0], size / 2 - center[1]]
    rotated = cv.warpAffine(piece, rotation, (size, size))
    alpha = rotated[:, :, 3:4] / 255
    cutout = np.uint8(rotated[:, :, :3] * alpha + 235 * (1 - alpha))
    crop = cv.warpAffine(
        reference,
        np.float32([[zoom, 0, size / 2 - x * zoom], [0, zoom, size / 2 - y * zoom]]),
        (size, size),
        borderValue=(235, 235, 235),
    )
    panels = np.full((size + 30, 2 * size + 12, 3), 255, np.uint8)
    panels[30:, :size] = cutout
    panels[30:, size + 12:] = crop
    for index, label in enumerate(("Extracted piece", "Proposed reference crop")):
        cv.putText(panels, label, (8 + index * (size + 12), 22),
                   cv.FONT_HERSHEY_SIMPLEX, 0.57, (30, 30, 30), 1, cv.LINE_AA)
    ok, encoded = cv.imencode(".png", panels)
    if not ok:
        raise ValueError("Could not prepare the images for Muse Glimmer.")
    image_url = "data:image/png;base64," + base64.b64encode(encoded).decode("ascii")
    prompt = (
        "Validate this exact jigsaw placement. The left panel is the extracted piece "
        "rotated to the candidate angle. The right panel is the unobstructed reference "
        "crop at the same scale, with corresponding locations in both panels. Compare "
        "printed colors, shapes and texture under the piece. Ignore the neutral "
        "background and possible mask artifacts. Reply with MATCH, MISMATCH, or "
        "UNCERTAIN, followed by a comma and one sentence of visible evidence."
    )
    body = {
        "temperature": 0,
        "max_tokens": 512,
        "reasoning_effort": "low",
        "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": image_url}},
            {"type": "text", "text": prompt},
        ]}],
    }
    url = os.getenv("PUZZLE_MUSE_URL", "http://127.0.0.1:18001").rstrip("/")
    request = Request(url + "/v1/chat/completions", data=json.dumps(body).encode(),
                      headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=300) as response:
            answer = json.load(response)["choices"][0]["message"]["content"] or ""
    except HTTPError as exc:
        raise ValueError(f"Muse Glimmer rejected the image comparison (HTTP {exc.code}).") from exc
    except (OSError, URLError) as exc:
        raise ValueError("Could not complete the request to the local Muse Glimmer vision server.") from exc
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise MuseVerdictError("Muse Glimmer returned an unreadable response.") from exc
    match = re.fullmatch(r"\s*(MATCH|MISMATCH|UNCERTAIN)[\s,:.\-–]+(.+)", answer, re.DOTALL)
    if not match:
        raise MuseVerdictError("Muse Glimmer did not return a usable verdict.")
    verdict, reason = match.groups()
    status = {"MATCH": "valid", "MISMATCH": "invalid", "UNCERTAIN": "uncertain"}[verdict]
    return {"status": status, "reason": " ".join(reason.split())[:400]}
