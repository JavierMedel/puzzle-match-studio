import io
from copy import deepcopy
import json
import os
import sqlite3
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from functools import lru_cache
from pathlib import Path

import cv2 as cv
import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field
from scipy.optimize import milp, Bounds, LinearConstraint
from scipy.sparse import lil_matrix

from . import example, ideogram, muse, vision

DATA = Path(os.getenv("PUZZLE_DATA", "data")).resolve()
DATA.mkdir(exist_ok=True, parents=True)
ASSETS = DATA / "images"
ASSETS.mkdir(exist_ok=True)
DB = DATA / "projects.db"
pool = ThreadPoolExecutor(max_workers=1)
lock = threading.RLock()
muse_lock = threading.Lock()
jobs = {}
analyses = {}
source_images = {}
source_fields = ("photos", "pieces", "serial")


def connect():
    return sqlite3.connect(DB, timeout=15)


def save(p):
    stored = {key: value for key, value in p.items() if key not in source_fields}
    with closing(connect()) as db, db:
        db.execute(
            "INSERT OR REPLACE INTO projects VALUES (?,?)", (p["id"], json.dumps(stored))
        )


def get(pid):
    with closing(connect()) as db:
        row = db.execute("SELECT doc FROM projects WHERE id=?", (pid,)).fetchone()
    if not row:
        raise HTTPException(404, "Project not found")
    p = json.loads(row[0])
    p.update(deepcopy(analyses.get(pid, {"photos": [], "pieces": [], "serial": 0})))
    return p


def publish_analysis(p, images=None):
    pid = p["id"]
    if images is not None:
        live = {entry["image"] for entry in p["photos"] + p["pieces"]}
        previous = analyses.get(pid, {})
        for entry in previous.get("photos", []) + previous.get("pieces", []):
            if entry["image"] not in live:
                source_images.pop(entry["image"], None)
        source_images.update(images)
    analyses[pid] = {key: p.get(key, 0) for key in source_fields}


def source_asset(image, images):
    ok, encoded = cv.imencode(".png", image)
    if not ok:
        raise RuntimeError("Could not encode source image")
    url = "/source-images/" + uuid.uuid4().hex
    images[url] = encoded.tobytes()
    return url


def asset(im, ext=".png"):
    name = uuid.uuid4().hex + ext
    if not cv.imwrite(str(ASSETS / name), im):
        raise RuntimeError("Could not save image")
    return "/images/" + name


def read(url, mode=cv.IMREAD_COLOR):
    if url.startswith("/source-images/"):
        return cv.imdecode(np.frombuffer(source_images[url], np.uint8), mode)
    return cv.imread(str(ASSETS / Path(url).name), mode)


def decode(data):
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.width * im.height > 25_000_000 or min(im.size) < 16:
                raise ValueError(
                    "Use an image between 16 pixels per side and 25 megapixels."
                )
            return cv.cvtColor(
                np.array(ImageOps.exif_transpose(im).convert("RGB")), cv.COLOR_RGB2BGR
            )
    except (
        ValueError,
        UnidentifiedImageError,
        OSError,
        Image.DecompressionBombError,
    ) as exc:
        raise HTTPException(422, str(exc))


def project(name, count, width, height):
    return dict(
        id=uuid.uuid4().hex,
        name=name,
        count=count,
        width=width,
        height=height,
        pieces=[],
        photos=[],
        board=None,
    )


def reference(p, image, pts):
    corrected = vision.rectify(image, pts)
    # Limited gray-world gains preserve the original palette in strongly colored scenes.
    means = corrected.reshape(-1, 3).mean(axis=0)
    gains = np.clip(means.mean() / np.maximum(1, means), 0.95, 1.05)
    lut = np.uint8(np.clip(np.arange(256)[:, None] * gains, 0, 255)).reshape(256, 1, 3)
    corrected = cv.LUT(corrected, lut)
    p.update(reference=asset(corrected), corners=pts, size=list(corrected.shape[1::-1]))


@lru_cache(2)
def descriptor(url, count):
    return vision.Reference(read(url), count)


def exclusive(pid):
    if jobs.get(pid, {}).get("active"):
        raise HTTPException(409, "A batch is processing. Wait for it to finish.")


def assign(p):
    # Binary candidate assignment with pairwise contour conflicts.
    free = [q for q in p["pieces"] if q["status"] != "confirmed"]
    options = [
        (q, i, c)
        for q in free
        for i, c in enumerate(q["candidates"])
        if c["score"] >= 0.47 and c.get("validation", {}).get("status") != "invalid"
    ]
    if not options:
        return
    fixed = [
        q["candidates"][q["selected"]]
        for q in p["pieces"]
        if q["status"] == "confirmed"
    ]

    def overlaps(a, b):
        A = np.int32(a["contour"])
        B = np.int32(b["contour"])
        x, y, w, h = cv.boundingRect(A)
        u, v, s, t = cv.boundingRect(B)
        if x + w <= u or u + s <= x or y + h <= v or v + t <= y:
            return False
        origin = np.minimum([x, y], [u, v])
        shape = (max(y + h, v + t) - origin[1], max(x + w, u + s) - origin[0])
        m = np.zeros(shape, np.uint8)
        n = m.copy()
        cv.fillPoly(m, [A - origin], 1)
        cv.fillPoly(n, [B - origin], 1)
        return (m & n).sum() > 0.18 * min(m.sum(), n.sum())

    groups = [
        [j for j, (piece, _, _) in enumerate(options) if piece is q] for q in free
    ]
    ub = np.ones(len(options))
    for j, (q, _, c) in enumerate(options):
        if any(overlaps(c, f) for f in fixed):
            ub[j] = 0
    boxes = [cv.boundingRect(np.int32(c["contour"])) for _, _, c in options]
    active = []
    for j in sorted(range(len(options)), key=lambda i: boxes[i][0]):
        x, y, w, h = boxes[j]
        active = [k for k in active if boxes[k][0] + boxes[k][2] > x]
        for k in active:
            u, v, s, t = boxes[k]
            if (
                y < v + t
                and v < y + h
                and options[j][0] is not options[k][0]
                and overlaps(options[j][2], options[k][2])
            ):
                groups.append([j, k])
        active.append(j)
    mat = lil_matrix((len(groups), len(options)))
    for i, g in enumerate(groups):
        mat[i, g] = 1
    sol = milp(
        -np.array([c["score"] - 0.46 for _, _, c in options]),
        integrality=np.ones(len(options)),
        bounds=Bounds(0, ub),
        constraints=LinearConstraint(mat.tocsr(), 0, 1),
        options={"time_limit": 4},
    )
    if sol.x is None:
        return
    for q in free:
        chosen = next(
            (i for j, (r, i, _) in enumerate(options) if r is q and sol.x[j] > 0.5),
            None,
        )
        q["selected"] = chosen or 0
        if chosen != 0 and q["candidates"] and q["status"] != "unmatched":
            q["status"] = "uncertain"


def prioritize(candidates, filled):
    for candidate in candidates:
        candidate.setdefault("visual_score", candidate["score"])
        penalty = 0
        if filled is not None:
            y = int(np.clip(candidate["y"], 0, filled.shape[0] - 1))
            x = int(np.clip(candidate["x"], 0, filled.shape[1] - 1))
            penalty = 0.09 if filled[y, x] else 0
        candidate["score"] = round(candidate["visual_score"] - penalty, 5)
    candidates.sort(key=lambda item: -item["score"])


def batch(p, image, photo, images, manual=None, review=False):
    extracted = list(vision.segment(image, manual))
    if len(extracted) > 50:
        raise ValueError(
            "More than 50 components found. Correct the mask or divide the photograph."
        )
    ref = None if review else descriptor(p["reference"], p["count"])
    occupied = read(p["filled"], cv.IMREAD_GRAYSCALE) if p.get("filled") else None
    for i, (piece, box, warning) in enumerate(extracted):
        jobs[p["id"]].update(
            message=f"{'Preparing' if review else 'Matching'} piece {i + 1} of {len(extracted)}",
            done=i,
            total=len(extracted),
        )
        candidates = [] if review else vision.match(ref, piece)
        prioritize(candidates, occupied)
        mask = piece[:, :, 3] > 0
        hue, sat, val = np.median(
            cv.cvtColor(piece[:, :, :3], cv.COLOR_BGR2HSV)[mask], axis=0
        )
        color = (
            "Neutral"
            if sat < 38
            else ["Red", "Orange", "Yellow", "Green", "Teal", "Blue", "Violet", "Red"][
                np.searchsorted([8, 21, 35, 78, 99, 134, 165], hue)
            ]
        )
        contour = max(
            cv.findContours(piece[:, :, 3], cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)[
                0
            ],
            key=cv.contourArea,
        )
        points = cv.approxPolyDP(contour, 1.2, True)[:, 0]
        edge = bool(
            np.max(np.linalg.norm(points - np.roll(points, 1, axis=0), axis=1))
            > 0.53 * max(mask.shape)
        )
        p["serial"] = p.get("serial", 0) + 1
        p["pieces"].append(
            dict(
                id=p["serial"],
                photo=photo["id"],
                image=source_asset(piece, images),
                box=box,
                warning=warning,
                color=color,
                edge=edge,
                texture="Smooth"
                if np.std(cv.cvtColor(piece[:, :, :3], cv.COLOR_BGR2GRAY)[mask]) < 14
                else "Detailed",
                status=vision.classify(candidates, piece),
                candidates=candidates,
                selected=0,
            )
        )
    assign(p)


def launch(p, fn):
    pid = p["id"]
    exclusive(pid)
    jobs[pid] = dict(active=True, message="Preparing images", done=0, total=0)

    def run():
        try:
            images = {}
            fn(images)
            with lock:
                publish_analysis(p, images)
            jobs[pid].update(active=False, message="Ready", done=jobs[pid]["total"])
        except Exception as e:
            jobs[pid].update(active=False, message=str(e), error=True)

    pool.submit(run)


def stage_photo(p, image, images):
    photo = dict(id=uuid.uuid4().hex, image=source_asset(image, images))
    p["photos"] = [photo]
    p["pieces"] = []
    return photo


def newphoto(p, image, images):
    batch(p, image, stage_photo(p, image, images), images)


@asynccontextmanager
async def lifespan(app):
    with closing(connect()) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, doc TEXT NOT NULL)"
        )
        empty = not db.execute("SELECT 1 FROM projects LIMIT 1").fetchone()
    if empty:
        if not (example.ROOT / "loose.jpg").exists():
            example.generate()
        image = cv.imread(str(example.ROOT / "alpine-lake.jpg"))
        p = project("Alpine Lake", 220, 68, 48)
        p["original"] = asset(image)
        reference(p, image, vision.corners(image))
        save(p)
        launch(p, lambda images: newphoto(p, cv.imread(str(example.ROOT / "loose.jpg")), images))
    yield


app = FastAPI(title="Piecework Studio", lifespan=lifespan)
app.mount("/images", StaticFiles(directory=ASSETS), name="images")


@app.get("/api/projects")
def projects():
    with closing(connect()) as db:
        return [
            dict(id=id, name=json.loads(doc)["name"])
            for id, doc in db.execute("SELECT id,doc FROM projects ORDER BY rowid DESC")
        ]


@app.get("/api/projects/{pid}")
def detail(pid: str):
    with lock:
        return dict(**get(pid), job=jobs.get(pid, dict(active=False, message="Ready")))


@app.get("/source-images/{name}")
def current_source_image(name: str):
    content = source_images.get("/source-images/" + name)
    if content is None:
        raise HTTPException(404, "Source image is no longer available.")
    return Response(content, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.post("/api/projects")
def create(
    name: str = Form(min_length=1, max_length=100),
    count: int = Form(ge=1, le=10000),
    width: float = Form(gt=0),
    height: float = Form(gt=0),
    file: UploadFile = File(),
):
    image = decode(file.file.read())
    p = project(name, count, width, height)
    p["original"] = asset(image)
    reference(p, image, vision.corners(image))
    save(p)
    return {"id": p["id"]}


@app.post("/api/projects/{pid}/reference")
def replace_reference(pid: str):
    get(pid)
    raise HTTPException(409, "Artwork is locked when the project is created.")


class Corners(BaseModel):
    points: list[tuple[float, float]] = Field(min_length=4, max_length=4)


@app.put("/api/projects/{pid}/corners")
def crop(pid: str, body: Corners):
    with lock:
        exclusive(pid)
        p = get(pid)
        if p["pieces"] or p["board"]:
            raise HTTPException(
                409, "Adjust the reference before adding pieces or a board."
            )
        try:
            reference(p, read(p["original"]), body.points)
        except (ValueError, cv.error) as e:
            raise HTTPException(422, str(e))
        save(p)


@app.post("/api/projects/{pid}/photos", status_code=202)
def upload(pid: str, file: UploadFile = File()):
    image = decode(file.file.read())
    with lock:
        p = get(pid)
        launch(p, lambda images: stage_photo(p, image, images))


@app.post("/api/projects/{pid}/source/segment", status_code=202)
def segment_source(pid: str, method: str = Form(...)):
    if method not in {"opencv", "ideogram"}:
        raise HTTPException(422, "Unknown segmentation method.")
    with lock:
        exclusive(pid)
        p = get(pid)
        if not p["photos"]:
            raise HTTPException(409, "Upload a source image first.")
        photo = p["photos"][0]

        def work(images):
            image = read(photo["image"])
            jobs[pid].update(message=f"Segmenting with {'Ideogram 4.6' if method == 'ideogram' else 'OpenCV'}")
            mask = ideogram.segment(image) if method == "ideogram" else None
            p["pieces"] = []
            batch(p, image, photo, images, manual=mask, review=True)
            photo["pending_match"] = bool(p["pieces"])

        launch(p, work)


@app.post("/api/projects/{pid}/source/match", status_code=202)
def match_source(pid: str):
    with lock:
        p = get(pid)
        photo = next((item for item in p["photos"] if item.get("pending_match")), None)
        if photo is None or not p["pieces"]:
            raise HTTPException(409, "Upload and review a segmented source image first.")

        def work(_images):
            ref = descriptor(p["reference"], p["count"])
            filled = read(p["filled"], cv.IMREAD_GRAYSCALE) if p.get("filled") else None
            for index, piece in enumerate(p["pieces"]):
                jobs[pid].update(message=f"Matching piece {index + 1} of {len(p['pieces'])}",
                                 done=index, total=len(p["pieces"]))
                cutout = read(piece["image"], cv.IMREAD_UNCHANGED)
                candidates = vision.match(ref, cutout)
                prioritize(candidates, filled)
                piece.update(candidates=candidates, status=vision.classify(candidates, cutout))
            assign(p)
            photo["pending_match"] = False

        launch(p, work)


@app.put("/api/projects/{pid}/photos/{photoid}/mask", status_code=202)
def remask(pid: str, photoid: str, file: UploadFile = File()):
    mask = cv.cvtColor(decode(file.file.read()), cv.COLOR_BGR2GRAY)
    with lock:
        p = get(pid)
        photo = next((v for v in p["photos"] if v["id"] == photoid), None)
        if not photo:
            raise HTTPException(404, "Photo not found")
        image = read(photo["image"])
        if mask.shape != image.shape[:2]:
            raise HTTPException(422, "Mask dimensions must match photograph.")

        def work(images):
            p["pieces"] = [q for q in p["pieces"] if q["photo"] != photoid]
            batch(p, image, photo, images, np.uint8(mask > 127) * 255, review=photo.get("pending_match", False))

        launch(p, work)


@app.post("/api/projects/{pid}/board")
def board(pid: str, file: UploadFile = File()):
    im = decode(file.file.read())
    with lock:
        exclusive(pid)
        p = get(pid)
        ref = descriptor(p["reference"], p["count"])
        k = min(1, 2400 / max(im.shape[:2]))
        small = cv.resize(im, None, fx=k, fy=k)
        kp, d = ref.sift.detectAndCompute(vision.gray(small), None)
        if d is None or ref.desc is None or len(ref.desc) < 2:
            raise HTTPException(422, "Insufficient artwork detail for alignment.")
        good = [
            a
            for a, b in cv.BFMatcher().knnMatch(d, ref.desc, k=2)
            if a.distance < 0.72 * b.distance
        ]
        if len(good) < 8:
            raise HTTPException(422, "Include more assembled artwork for alignment.")
        H, valid = cv.findHomography(
            np.float32([kp[m.queryIdx].pt for m in good]) / k,
            np.float32([ref.kp[m.trainIdx].pt for m in good]) / ref.feature_ratio,
            cv.RANSAC,
            4,
        )
        if H is None or valid.sum() < 8:
            raise HTTPException(422, "Board alignment failed.")
        warped = cv.warpPerspective(im, H, tuple(p["size"]))
        diff = np.mean(
            cv.absdiff(
                cv.GaussianBlur(warped, (7, 7), 0),
                cv.GaussianBlur(ref.image, (7, 7), 0),
            ),
            axis=2,
        )
        filled = np.uint8((diff < 30) & (warped.max(axis=2) > 0)) * 255
        p.update(board=asset(warped), filled=asset(filled))
        for piece in p["pieces"]:
            if piece["status"] == "confirmed":
                continue
            prioritize(piece["candidates"], filled)
            piece["status"] = vision.classify(
                piece["candidates"], read(piece["image"], cv.IMREAD_UNCHANGED)
            )
            piece["selected"] = 0
        assign(p)
        publish_analysis(p)
        save(p)


class Decision(BaseModel):
    action: str
    index: int = Field(ge=0)
    x: float | None = None
    y: float | None = None
    angle: float | None = None


@app.post("/api/projects/{pid}/validate", status_code=202)
def validate_tray(pid: str):
    with lock:
        exclusive(pid)
        p = get(pid)
        pieces = [q for q in p["pieces"] if q["candidates"] and q["status"] != "confirmed"]
        if not pieces:
            raise HTTPException(409, "The tray has no unconfirmed candidates to validate.")
        if not muse_lock.acquire(blocking=False):
            raise HTTPException(409, "Muse Glimmer is already validating candidates.")
        job = dict(kind="validation", active=True, message="Starting AI validation",
                   done=0, total=len(pieces))
        jobs[pid] = job

    def run():
        try:
            reference = read(p["reference"])
            for number, piece in enumerate(pieces, start=1):
                with lock:
                    job["message"] = f"Validating piece {piece['id']:03d} ({number}/{len(pieces)})"
                    image = read(piece["image"], cv.IMREAD_UNCHANGED)
                candidate = piece["candidates"][0]
                try:
                    result = muse.validate(image, reference, candidate)
                except muse.MuseVerdictError as exc:
                    result = {"status": "uncertain", "reason": str(exc)}
                with lock:
                    candidate["validation"] = result
                    publish_analysis(p)
                    job["done"] = number
            with lock:
                invalid = sum(q["candidates"][0]["validation"]["status"] == "invalid" for q in pieces)
                job.update(active=False, message=f"AI checked {len(pieces)} pieces. {invalid} invalid.")
        except Exception as exc:
            with lock:
                job.update(active=False, error=True,
                           message=f"AI validation stopped after {job['done']}/{job['total']} pieces. {exc}")
        finally:
            muse_lock.release()

    pool.submit(run)
    return {"total": len(pieces)}


@app.post("/api/projects/{pid}/pieces/{number}/validate")
def validate_candidate(pid: str, number: int):
    if not muse_lock.acquire(blocking=False):
        raise HTTPException(409, "Muse Glimmer is already validating a candidate.")
    try:
        with lock:
            exclusive(pid)
            p = get(pid)
            piece = next((q for q in p["pieces"] if q["id"] == number), None)
            if not piece or not piece["candidates"]:
                raise HTTPException(404, "Candidate missing")
            if piece["status"] == "confirmed":
                raise HTTPException(409, "This piece is already confirmed.")
            candidate = piece["candidates"][0]
            image = read(piece["image"], cv.IMREAD_UNCHANGED)
            reference = read(p["reference"])
        try:
            result = muse.validate(image, reference, candidate)
        except ValueError as exc:
            raise HTTPException(502, str(exc)) from exc
        with lock:
            exclusive(pid)
            latest = get(pid)
            current = next((q for q in latest["pieces"] if q["id"] == number), None)
            if (latest["reference"] != p["reference"] or not current
                    or current["image"] != piece["image"] or current["status"] == "confirmed"
                    or not current["candidates"] or current["candidates"][0] != candidate):
                raise HTTPException(409, "Candidate changed during validation. Run validation again.")
            current["candidates"][0]["validation"] = result
            publish_analysis(latest)
        return result
    finally:
        muse_lock.release()


@app.patch("/api/projects/{pid}/pieces/{number}")
def decide(pid: str, number: int, body: Decision):
    with lock:
        exclusive(pid)
        p = get(pid)
        q = next((q for q in p["pieces"] if q["id"] == number), None)
        if not q or body.index >= len(q["candidates"]):
            raise HTTPException(404, "Candidate missing")
        c = q["candidates"][body.index]
        if body.action == "reject":
            q["candidates"].pop(body.index)
            q["selected"] = 0
            q["status"] = "uncertain" if q["candidates"] else "unmatched"
        elif body.action == "confirm":
            x = body.x if body.x is not None else c["x"]
            y = body.y if body.y is not None else c["y"]
            if not 0 <= x < p["size"][0] or not 0 <= y < p["size"][1]:
                raise HTTPException(422, "Center must be inside the artwork.")
            angle = body.angle if body.angle is not None else c["angle"]
            changed = (x, y, angle % 360) != (c["x"], c["y"], c["angle"])
            if not changed and c.get("validation", {}).get("status") == "invalid":
                raise HTTPException(409, "Muse Glimmer marked this placement invalid.")
            M = cv.getRotationMatrix2D((c["x"], c["y"]), angle - c["angle"], 1)
            pts = (
                np.float32(c["contour"]) @ M[:, :2].T
                + M[:, 2]
                + [x - c["x"], y - c["y"]]
            )
            c.update(x=x, y=y, angle=angle % 360, contour=pts.tolist())
            if changed:
                c.pop("validation", None)
            q.update(selected=body.index, status="confirmed")
        else:
            raise HTTPException(422, "Choose confirm or reject")
        assign(p)
        publish_analysis(p)


dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if dist.exists():
    app.mount("/", StaticFiles(directory=dist, html=True), name="studio")
