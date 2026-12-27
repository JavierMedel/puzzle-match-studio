import cv2 as cv
import numpy as np
from backend import vision
from benchmark import evaluate


def test_benchmark():
    result = evaluate()
    assert len(result["pieces"]) == 6
    assert result["top5"] >= 0.66
    assert min(row["mask_iou"] for row in result["pieces"]) > 0.8


def test_low_texture_and_wrong_reference():
    piece = np.full((36, 36, 4), 200, np.uint8)
    piece[:, :, 3] = 0
    yy, xx = np.indices((36, 36))
    piece[:, :, 3] = np.uint8((xx - 18) ** 2 + (yy - 18) ** 2 <= 225) * 255
    for brightness in (200, 15):
        ref = vision.Reference(np.full((170, 190, 3), brightness, np.uint8), 36)
        matches = vision.match(ref, piece)
        assert vision.classify(matches, piece) != "matched"
        assert len(matches) >= 2


def test_overlapping_components_and_manual_split():
    im = np.full((200, 340, 3), 225, np.uint8)
    for x in [40, 110, 190, 220, 250]:
        cv.circle(im, (x, 100), 21, (25, 60, 85), -1)
    pieces = list(vision.segment(im))
    assert len(pieces) == 3 and any(p[2] for p in pieces)
    mask = np.uint8(im[:, :, 0] < 100) * 255
    mask[:, 204:207] = 0
    mask[:, 234:237] = 0
    assert len(list(vision.segment(im, mask))) == 5


def test_perspective_crop():
    image = np.zeros((260, 400, 3), np.uint8)
    points = np.int32([[30, 20], [350, 35], [369, 232], [14, 216]])
    cv.fillPoly(image, [points], (220, 180, 150))
    predicted = vision.corners(image)
    assert np.max(np.linalg.norm(points - predicted, axis=1)) < 6
    assert vision.rectify(image, predicted).mean() > 150


def test_expected_count_prioritizes_complete_pieces():
    image = np.full((240, 320, 3), 225, np.uint8)
    cv.rectangle(image, (0, 10), (45, 100), (25, 60, 85), -1)
    cv.circle(image, (160, 120), 24, (25, 60, 85), -1)
    cv.circle(image, (235, 160), 7, (25, 60, 85), -1)

    assert len(list(vision.segment(image))) == 3
    [(_, box, _)] = list(vision.segment(image, expected_count=1))
    x, y, width, height = box
    assert x < 160 < x + width and y < 120 < y + height
    assert len(list(vision.segment(image, expected_count=3))) == 2
