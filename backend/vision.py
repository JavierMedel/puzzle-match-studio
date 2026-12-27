"""All coordinates refer to the rectified reference. Positive angles turn counterclockwise."""

from functools import lru_cache
import math
import cv2 as cv
import numpy as np

cv.setNumThreads(2)


def corners(image):
    h, w = image.shape[:2]
    k = min(1, 1000 / max(h, w))
    small = cv.resize(image, None, fx=k, fy=k)
    edges = cv.Canny(cv.GaussianBlur(small, (5, 5), 0), 45, 130)
    for c in sorted(
        cv.findContours(edges, cv.RETR_LIST, cv.CHAIN_APPROX_SIMPLE)[0],
        key=cv.contourArea,
        reverse=True,
    ):
        p = cv.approxPolyDP(c, 0.02 * cv.arcLength(c, True), True)
        if (
            len(p) == 4
            and cv.isContourConvex(p)
            and cv.contourArea(p) > 0.25 * h * w * k * k
        ):
            pts = p[:, 0].astype(float) / k
            pts = np.roll(pts, -np.argmin(pts.sum(axis=1)), axis=0)
            if pts[1, 0] < pts[-1, 0]:
                pts = pts[[0, 3, 2, 1]]
            return pts.tolist()
    return [[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]]


def rectify(image, pts):
    p = np.float32(pts)
    if (
        p.shape != (4, 2)
        or not cv.isContourConvex(p.astype(np.int32))
        or cv.contourArea(p) < 100
    ):
        raise ValueError("Choose four corners in clockwise order.")
    w, h = [
        1 + round(max(np.linalg.norm(p[a] - p[b]) for a, b in pairs))
        for pairs in [[(0, 1), (2, 3)], [(1, 2), (3, 0)]]
    ]
    if w * h > 26_000_000:
        raise ValueError("Rectified image exceeds 26 megapixels.")
    return cv.warpPerspective(
        image,
        cv.getPerspectiveTransform(
            p, np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
        ),
        (w, h),
    )


def refine_silhouette(image, labels, component):
    seed = np.uint8(labels == component)
    radius = max(2, min(12, round(np.sqrt(seed.sum()) * 0.045)))
    kernel = cv.getStructuringElement(cv.MORPH_ELLIPSE, (2 * radius + 1,) * 2)
    core = cv.erode(seed, kernel, borderType=cv.BORDER_CONSTANT, borderValue=0)
    contour = max(cv.findContours(seed, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)[0], key=cv.contourArea)
    hull = np.zeros_like(seed)
    cv.fillConvexPoly(hull, cv.convexHull(contour), 1)
    allowed = (labels == 0) | (seed > 0)
    possible = (cv.dilate(hull, kernel) > 0) & allowed
    if core.sum() < 5 or np.count_nonzero(~possible) < 5:
        return seed

    mask = np.full(seed.shape, cv.GC_BGD, np.uint8)
    mask[possible] = cv.GC_PR_BGD
    mask[(hull > 0) & allowed] = cv.GC_PR_FGD
    mask[core > 0] = cv.GC_FGD
    cv.grabCut(image, mask, None, np.zeros((1, 65)), np.zeros((1, 65)), 3, cv.GC_INIT_WITH_MASK)
    foreground = np.uint8((mask == cv.GC_FGD) | (mask == cv.GC_PR_FGD))
    _, groups = cv.connectedComponents(foreground)
    # Keep only foreground connected to the original interior.
    refined = np.uint8(np.isin(groups, np.unique(groups[core > 0])))
    ratio = refined.sum() / seed.sum()
    if not 0.68 <= ratio <= 1.65 or (refined & seed).sum() < 0.65 * seed.sum():
        return seed
    return refined


def recover_outline_seeds(image, mask, join_fragments=False):
    """Use closed edges to recover pale regions attached to a detected piece."""
    gray = cv.GaussianBlur(cv.cvtColor(image, cv.COLOR_BGR2GRAY), (3, 3), 0.7)
    kernel = cv.getStructuringElement(cv.MORPH_ELLIPSE, (3, 3))
    _, labels, stats, _ = cv.connectedComponentsWithStats(mask)
    output = mask.copy()
    for low, high in ((18, 48), (8, 23), (30, 75)):
        edges = cv.morphologyEx(cv.Canny(gray, low, high), cv.MORPH_CLOSE, kernel)
        for contour in cv.findContours(edges, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)[0]:
            x, y, w, h = cv.boundingRect(contour)
            area = cv.contourArea(contour)
            if area < 60 or min(x, y, gray.shape[1] - x - w, gray.shape[0] - y - h) < 2:
                continue
            region = np.s_[y:y+h, x:x+w]
            enclosed = np.zeros((h, w), np.uint8)
            cv.fillPoly(enclosed, [contour - (x, y)], 1)
            covered = labels[region][enclosed > 0]
            ids, counts = np.unique(covered[covered > 0], return_counts=True)
            if not len(ids) or (len(ids) != 1 and not join_fragments):
                continue
            seed_areas = stats[ids, cv.CC_STAT_AREA]
            if (
                0.9 * seed_areas.sum() <= area <= 1.65 * seed_areas.sum()
                and np.all(counts >= 0.75 * seed_areas)
            ):
                output[region][enclosed > 0] = 255
    return output


def segment(image, manual=None, expected_count=None):
    h, w = image.shape[:2]
    lab = cv.cvtColor(cv.GaussianBlur(image, (5, 5), 0), cv.COLOR_BGR2LAB).astype(
        np.float32
    )
    border = np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])
    dist = np.linalg.norm(lab - np.median(border, axis=0), axis=2)
    mask = (
        np.uint8(
            dist
            > max(
                12,
                np.percentile(
                    np.linalg.norm(border - np.median(border, axis=0), axis=1), 85
                )
                + 5,
            )
        )
        * 255
    )
    if manual is not None:
        mask = manual
    else:
        mask = cv.morphologyEx(mask, cv.MORPH_OPEN, np.ones((3, 3), np.uint8))
        mask = recover_outline_seeds(image, mask, join_fragments=expected_count == 1)
    n, labels, stats, _ = cv.connectedComponentsWithStats(mask)
    ids = [i for i in range(1, n) if stats[i, 4] >= max(60, h * w * 0.00018)]
    if manual is None and expected_count is not None:
        ranked = []
        for i in ids:
            x, y, width, height, area = map(int, stats[i])
            if min(x, y, w - x - width, h - y - height) == 0:
                continue
            component = np.uint8(labels[y:y + height, x:x + width] == i)
            contours, _ = cv.findContours(component, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
            hull_area = cv.contourArea(cv.convexHull(max(contours, key=cv.contourArea)))
            solidity = min(1, area / max(1, hull_area))
            ranked.append((area * solidity ** 2, i))
        ids = sorted(i for _, i in sorted(ranked, reverse=True)[:expected_count])
    median = np.median(stats[ids, 4]) if ids else 0
    for i in ids:
        x, y, b, d, area = map(int, stats[i])
        if manual is None:
            padding = 28
            left, top = max(0, x - padding), max(0, y - padding)
            right, bottom = min(w, x + b + padding), min(h, y + d + padding)
            region = np.s_[top:bottom, left:right]
            refined = refine_silhouette(image[region], labels[region], i)
            dx, dy, b, d = cv.boundingRect(refined)
            x, y = left + dx, top + dy
            m = refined[dy : dy + d, dx : dx + b] * 255
        else:
            m = np.uint8(labels[y : y + d, x : x + b] == i) * 255
        contour = max(
            cv.findContours(m, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)[0],
            key=cv.contourArea,
        )
        solidity = cv.countNonZero(m) / max(1, cv.contourArea(cv.convexHull(contour)))
        yield (
            cv.merge((*cv.split(image[y : y + d, x : x + b]), m)),
            [x, y, b, d],
            bool(area > 1.65 * median or solidity < 0.65),
        )


def gray(im):
    g = cv.cvtColor(im, cv.COLOR_BGR2GRAY)
    return cv.createCLAHE(1.6, (8, 8)).apply(g)


class Reference:
    def __init__(self, image, count):
        self.image = image
        self.unit = math.sqrt(image.shape[0] * image.shape[1] / count)
        self.ratio = min(1, 680 / max(image.shape[:2]), 20 / self.unit)
        self.small = cv.resize(
            image, None, fx=self.ratio, fy=self.ratio, interpolation=cv.INTER_AREA
        )
        self.sift = cv.SIFT_create(nfeatures=16000, contrastThreshold=0.012)
        self.feature_ratio = min(1, 2400 / max(image.shape[:2]))
        f = cv.resize(image, None, fx=self.feature_ratio, fy=self.feature_ratio)
        self.kp, self.desc = self.sift.detectAndCompute(gray(f), None)


def match(ref, piece, occupied=None):
    color = piece[:, :, :3].copy()
    mask = piece[:, :, 3].copy()
    ys, xs = np.where(mask > 0)
    center = np.float32([xs.mean(), ys.mean()])
    init = ref.unit / math.sqrt(len(xs))
    contour = max(
        cv.findContours(mask, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)[0],
        key=cv.contourArea,
    )
    contour = cv.approxPolyDP(contour, 0.8, True).reshape(-1, 2)
    color[mask == 0] = np.median(color[mask > 0], axis=0)
    proposals = []

    def propose(x, y, a, s):
        if 0.15 * init < s < 6 * init:
            proposals.append((float(x), float(y), float(a), float(s)))

    kp, desc = ref.sift.detectAndCompute(gray(color), mask)
    if desc is not None and ref.desc is not None and len(ref.desc) >= 2:
        good = [
            m
            for m, n in cv.BFMatcher().knnMatch(desc, ref.desc, k=2)
            if m.distance < 0.8 * n.distance
        ]
        if len(good) >= 3:
            src = np.float32([kp[m.queryIdx].pt for m in good])
            dst = np.float32([ref.kp[m.trainIdx].pt for m in good]) / ref.feature_ratio
            M, inliers = cv.estimateAffinePartial2D(
                src, dst, ransacReprojThreshold=3 / ref.feature_ratio
            )
            if M is not None and inliers.sum() >= 3:
                propose(
                    *(M[:, :2] @ center + M[:, 2]),
                    math.degrees(math.atan2(M[0, 1], M[0, 0])),
                    np.linalg.norm(M[0, :2]),
                )

    @lru_cache(240)
    def template(angle, scale):
        M = cv.getRotationMatrix2D(tuple(map(float, center)), angle, scale)
        points = contour @ M[:, :2].T + M[:, 2]
        lo = np.floor(points.min(axis=0)) - 1
        hi = np.ceil(points.max(axis=0)) + 2
        M[:, 2] -= lo
        size = tuple((hi - lo).astype(int))
        t = cv.warpAffine(color, M, size)
        m = cv.warpAffine(mask, M, size)
        return t, np.uint8(m > 180) * 255, center - lo

    small = ref.small
    ratio = ref.ratio

    def surface(img, t, m):
        # Masked color SSD and locally mean-centered normalized correlation.
        err = cv.matchTemplate(img, t, cv.TM_SQDIFF, mask=m)
        lum = cv.cvtColor(img, cv.COLOR_BGR2GRAY)
        g = cv.cvtColor(t, cv.COLOR_BGR2GRAY)
        corr = cv.matchTemplate(lum, g, cv.TM_CCOEFF_NORMED, mask=m)
        return 0.48 * np.nan_to_num(corr, nan=0, posinf=0, neginf=0).clip(
            -1, 1
        ) + 0.52 * np.exp(
            -np.maximum(0, err) / (max(1, cv.countNonZero(m)) * 3 * 32**2)
        )

    coarse = []
    for a in range(0, 360, 30):
        for factor in (0.72, 1, 1.38):
            s = init * factor
            t, m, offset = template(a, s * ratio)
            if min(m.shape) < 4 or any(i > j for i, j in zip(m.shape, small.shape)):
                continue
            scores = surface(small, t, m)
            for _ in range(2):
                _, v, _, (x, y) = cv.minMaxLoc(scores)
                coarse.append(
                    (v, (x + offset[0]) / ratio, (y + offset[1]) / ratio, a, s)
                )
                cv.circle(scores, (x, y), max(4, int(ref.unit * ratio * 0.65)), -2, -1)
    for _, x, y, a, s in sorted(coarse, reverse=True):
        if all(math.hypot(x - u, y - v) > ref.unit * 0.45 for u, v, _, _ in proposals):
            propose(x, y, a, s)
        if len(proposals) >= 8:
            break
    results = []
    for x, y, a, s in proposals:
        best = None
        for step, factors, radius in [
            (10, (0.88, 1, 1.13), max(4, int(3 / ratio))),
            (3, (0.97, 1, 1.03), 3),
        ]:
            for ang in [a - step, a, a + step]:
                for f in factors:
                    sc = s * f
                    t, m, offset = template(ang, sc)
                    hh, ww = m.shape
                    H, W = ref.image.shape[:2]
                    left, top = np.rint([x, y] - offset).astype(int)
                    x0 = max(0, left - radius)
                    y0 = max(0, top - radius)
                    roi = ref.image[
                        y0 : min(H, top + hh + radius), x0 : min(W, left + ww + radius)
                    ]
                    if roi.shape[0] < hh or roi.shape[1] < ww:
                        continue
                    scores = surface(roi, t, m)
                    _, v, _, (dx, dy) = cv.minMaxLoc(scores)
                    patch = roi[dy : dy + hh, dx : dx + ww]
                    labdiff = cv.absdiff(
                        cv.cvtColor(patch, cv.COLOR_BGR2LAB),
                        cv.cvtColor(t, cv.COLOR_BGR2LAB),
                    )
                    delta = np.mean(cv.mean(labdiff, mask=m)[:3])

                    def grad(im):
                        g = cv.cvtColor(im, cv.COLOR_BGR2GRAY)
                        fine = cv.Sobel(g, cv.CV_32F, 1, 0) + cv.Sobel(
                            g, cv.CV_32F, 0, 1
                        )
                        return fine + 0.6 * cv.GaussianBlur(fine, (5, 5), 1.2)

                    gm = cv.erode(m, np.ones((3, 3), np.uint8)) > 0
                    gg, gt = grad(patch)[gm], grad(t)[gm]
                    texture = float(
                        np.dot(gg, gt) / (np.linalg.norm(gg) * np.linalg.norm(gt) + 1)
                    )
                    score = 0.70 * v + 0.20 * math.exp(-delta / 21) + 0.10 * texture
                    px, py = np.array([x0 + dx, y0 + dy]) + offset
                    if (
                        occupied is not None
                        and occupied[min(H - 1, int(py)), min(W - 1, int(px))]
                    ):
                        score -= 0.09
                    if best is None or score > best[0]:
                        best = (score, px, py, ang, sc)
            if best:
                _, x, y, a, s = best
        if best:
            M = cv.getRotationMatrix2D(tuple(map(float, center)), a, s)
            pts = (contour - center) @ M[:, :2].T + [x, y]
            results.append(
                dict(
                    x=float(x),
                    y=float(y),
                    angle=float(a % 360),
                    scale=float(s),
                    score=round(float(best[0]), 5),
                    contour=np.round(pts, 1).tolist(),
                )
            )
    out = []
    for r in sorted(results, key=lambda z: -z["score"]):
        if all(
            math.hypot(r["x"] - q["x"], r["y"] - q["y"]) > ref.unit * 0.4 for q in out
        ):
            out.append(r)
    return out[:5]


def classify(candidates, piece):
    if not candidates or candidates[0]["score"] < 0.47:
        return "unmatched"
    texture = cv.cvtColor(piece[:, :, :3], cv.COLOR_BGR2GRAY)[piece[:, :, 3] > 0].std()
    if (
        texture < 9
        or candidates[0]["score"] < 0.72
        or (
            len(candidates) > 1
            and candidates[0]["score"] - candidates[1]["score"] < 0.075
        )
    ):
        return "uncertain"
    return "matched"
