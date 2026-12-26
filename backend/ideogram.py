"""Local ComfyUI adapter for the Ideogram 4.6 mask workflow."""

import json
import os
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import cv2 as cv
import numpy as np

from .vision import refine_silhouette


def segment(image):
    root = Path(os.getenv("PUZZLE_COMFY_ROOT", r"C:\ComfyUI_windows_portable\ComfyUI"))
    url = "http://127.0.0.1:8188"
    workflow = root / "user/default/workflows/AcademiaSD_Ideogram-4.6_Edit_Masked.json"
    if not workflow.is_file():
        raise ValueError("Install the Ideogram 4.6 masked workflow or set PUZZLE_COMFY_ROOT.")

    def request(path, payload=None):
        try:
            req = Request(url + path, data=None if payload is None else json.dumps(payload).encode(),
                          headers={"Content-Type": "application/json"})
            with urlopen(req, timeout=20) as response:
                return response.read()
        except HTTPError as exc:
            error = json.loads(exc.read())
            raise ValueError(f"ComfyUI rejected the Ideogram workflow: {error.get('node_errors') or error.get('error')}") from exc
        except (URLError, TimeoutError) as exc:
            raise ValueError("Could not reach local ComfyUI on port 8188.") from exc

    def node(kind, **inputs):
        return {"class_type": kind, "inputs": inputs}

    template = json.loads(workflow.read_text(encoding="utf-8-sig"))
    graph = {key: template[key] for key in ("1", "2", "3", "5", "6", "7", "8", "9", "10", "11", "15")}
    height, width = image.shape[:2]
    scale = min(1, 1408 / max(width, height))
    dimensions = dict(width=max(16, round(width * scale / 16) * 16),
                      height=max(16, round(height * scale / 16) * 16))
    source = root / "input" / f"puzzle-source-{uuid.uuid4().hex}.png"
    graph["100"] = node("LoadImage", image=source.name)
    graph["24"] = node(
        "CLIPTextEncode", clip=["2", 0],
        text="Edit image 1 into a precise binary segmentation mask. Keep the exact original framing, positions and silhouettes. Make every physical jigsaw puzzle piece pure white, including all tabs, and make the entire table background, gaps and cast shadows pure black. No outlines, texture, artwork, labels or gray areas. Preserve every separate piece and its exact outline.",
    )
    graph["15"]["inputs"] = dict(official_prompt_format=True, conditioning=["24", 0],
                                 vae=["3", 0], image_1=["100", 0])
    graph["5"]["inputs"]["model"] = ["1", 0]
    graph["6"]["inputs"]["noise_seed"] = 381247
    graph["8"]["inputs"].update(dimensions, steps=12)
    graph["9"]["inputs"].update(dimensions)
    graph["105"] = node("PreviewImage", images=["11", 0])
    request("/system_stats")
    if not cv.imwrite(str(source), image):
        raise ValueError("Could not stage the source image for ComfyUI.")
    try:
        job = json.loads(request("/prompt", {"prompt": graph}))["prompt_id"]
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            result = json.loads(request("/history/" + job)).get(job)
            if result is not None:
                break
            time.sleep(2)
        else:
            raise ValueError("Ideogram did not finish within 10 minutes.")
        if "105" not in result.get("outputs", {}):
            raise ValueError("Ideogram segmentation failed. Check the local ComfyUI job log.")
        output = result["outputs"]["105"]["images"][0]
        encoded = request("/view?" + urlencode(output))
    finally:
        source.unlink(missing_ok=True)

    generated = cv.imdecode(np.frombuffer(encoded, np.uint8), cv.IMREAD_GRAYSCALE)
    if generated is None:
        raise ValueError("Could not decode the Ideogram mask.")
    mask = np.uint8(cv.resize(generated, (width, height)) >= 128)
    count, labels, stats, _ = cv.connectedComponentsWithStats(mask)
    refined = np.zeros_like(mask)
    for number in range(1, count):
        x, y, w, h, area = stats[number]
        if area < max(60, width * height * 0.00018):
            continue
        roi = np.s_[max(0, y - 28):min(height, y + h + 28), max(0, x - 28):min(width, x + w + 28)]
        refined[roi] |= refine_silhouette(image[roi], labels[roi], number)
    return refined * 255
