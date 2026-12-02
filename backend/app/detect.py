"""Finds the cards in a photo with OpenCV and cuts each one out.

Works best when the cards lie flat, don't overlap, and sit on a plain
background that contrasts with them. Each card's outline is found, checked
for a card's shape (63 x 88 mm, so about 1.4 times taller than wide), then
straightened and cropped so it can be identified on its own.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

CARD_RATIO = 88 / 63
RATIO_RANGE = (1.2, 1.6)  # allows for photos taken a little off straight-on
MIN_AREA = 0.002  # smallest card, as a share of the photo
MAX_AREA = 0.9
SINGLE_MAX_AREA = 0.98  # a photo of one card can be almost all card
# Photos are resized so the longest side is this, up or down, before finding outlines.
# Big enough that the 1-2 pixel steps between fanned cards in a deck builder screenshot still show.
DETECT_SIZE = 2000
SMALL_DETECT_SIZE = 1200  # images smaller than this are brought up to it, not to DETECT_SIZE
CROP_SIZE = (630, 880)  # width, height of each cropped card
MAX_CARDS = 60


@dataclass
class FoundCard:
    jpeg: bytes
    # Corners in the original photo, as fractions of its width and height
    # (top-left, top-right, bottom-right, bottom-left of the card as cropped).
    corners: list[list[float]]


class BadImage(ValueError):
    pass


def decode(image: bytes) -> np.ndarray:
    # IMREAD_COLOR also applies the photo's EXIF rotation, so phone photos come out upright.
    img = cv2.imdecode(np.frombuffer(image, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise BadImage("That file isn't an image we can read.")
    return img


# Edge settings tried on every photo: (gap-closing size, Canny low, Canny high).
# Cards packed tightly need little gap closing; faint or busy photos need more.
VARIANTS = [(0, 50, 150), (3, 50, 150), (3, 30, 100), (5, 50, 150), (5, 30, 100)]


def find_outlines(img: np.ndarray, single: bool = False) -> list[np.ndarray]:
    """Returns each card's four corners (in `img` pixels), in reading order.

    Edge detection is run with a few settings and the one that finds the most
    cards of a similar size wins, since no single setting suits every photo. On
    a tie the larger boxes win, since a faint outer edge loses to the card's
    inner frame with some settings. The card size those outlines give is then
    checked against the photo's card-sized rectangles (see check_card_size), and
    the rectangle search finds the cards whose outlines didn't close.

    With `single`, the photo holds one card: the biggest card-shaped outline is
    returned on its own, and it may fill nearly the whole photo.
    """
    h, w = img.shape[:2]
    # A fixed working size keeps edge widths and gaps between cards comparable for any photo.
    # A small image is only brought up to SMALL_DETECT_SIZE: blown up further, its edges blur
    # too much to find.
    scale = (DETECT_SIZE if max(h, w) >= SMALL_DETECT_SIZE else SMALL_DETECT_SIZE) / max(h, w)
    interpolation = cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC
    small = cv2.resize(img, (round(w * scale), round(h * scale)), interpolation=interpolation)
    blur = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)

    max_area = SINGLE_MAX_AREA if single else MAX_AREA
    best: list[np.ndarray] = []
    best_key = (0, 0.0)
    every: list[np.ndarray] = []  # every variant's boxes
    for close, low, high in VARIANTS:
        boxes = card_shapes(blur, close, low, high, max_area)
        every += boxes
        if single:
            boxes = sorted(boxes, key=cv2.contourArea)[-1:]
        else:
            boxes = similar_size(drop_nested(boxes))
        key = (len(boxes), sum(cv2.contourArea(b) for b in boxes))
        if key > best_key:
            best, best_key = boxes, key
    if not single:
        best, seeds = check_card_size(blur, best, every)
        best = best + card_sized_rectangles(blur, best, seeds)
        # Fanned stacks whose cards touch, on a busy mat, in a photo taken at a slant, can
        # leave too few outlines (or the wrong ones) for the above. The rectangles alone,
        # on the photo straightened, then find more. That takes about a second, so it is
        # only tried when few cards were found; most photos don't need it.
        if len(best) < STRAIGHTEN_BELOW:
            on_their_own = straightened_rectangles(blur)
            if len(on_their_own) > len(best):
                best = on_their_own
    return reading_order([box / scale for box in best])[:MAX_CARDS]


# The rectangle search (see card_sized_rectangles).
SEARCH_SCALES = (0.9, 0.95, 1.0, 1.05, 1.1)  # card sizes tried, relative to the cards already found
SEED_SCALES = (0.88, 0.92, 0.96, 1.0, 1.04, 1.08, 1.12)  # widths and heights tried, relative to seeds
SIDE_EDGE = 5  # pixels (at DETECT_SIZE): how far an edge may be off a rectangle's side and still back it
MIN_SIDE = 0.5  # share of every side that must lie on an edge
MIN_SIDES = 0.7  # share of all four sides, together, that must lie on edges
MAX_INNER_LINE = 0.85  # an edge running this much of a card's height inside it is another card's side
# With seeds (see check_card_size): an edge running nearly all the way across a card inside it is
# the top or bottom of the card above or below. Looser than MAX_INNER_LINE: a card's text box has
# lines running most of the way across.
MAX_INNER_ROW = 0.95
STANDS_OUT = 0.25  # how much more of each side must be edge than of the lines running across the inside
OVERLAP = 0.3  # a rectangle overlapping a card already found by this share of the smaller is the same card


def card_sized_rectangles(gray: np.ndarray, found: list[np.ndarray], seeds: list[np.ndarray] = ()) -> list[np.ndarray]:
    """More cards, found as rectangles of the size of those already found.

    Outlines break up when a photo is dim or sleeves catch the light, so some
    cards never give a closed outline. Their sides still show as straight edges, though, and
    every card in the photo is about the same size. So every place a rectangle of
    that size could sit is scored by how much of its four sides lies on edges
    running the same way (vertical for the left and right sides, horizontal for
    the top and bottom), the best-scoring places are kept, and any overlapping a
    card already found is dropped. A rectangle with an edge running down its
    middle straddles two cards, so it is dropped too, as is one whose sides
    don't stand out from its inside (a busy surface, with edges everywhere).

    Needs two cards found already, to know the size and where the deck lies; a
    rectangle more than a card's size away from every card found is something
    else in the photo. `seeds` (see check_card_size), when given, set the size
    and count towards where the deck lies instead. Cards are taken to be upright.
    """
    if seeds:
        width, height = card_size(seeds)
    elif len(found) >= 2:
        width, height = card_size(found)
    else:
        return []
    vertical, horizontal = side_edges(gray)
    candidates = []
    # Seeds come from a photo whose outlines failed: a busy one, often taken at an angle, so
    # cards' shapes vary across it. Their widths and heights are then tried separately, and
    # with that much leeway a rectangle can slip half onto the card above or below, so one
    # with another card's top or bottom running across it is dropped.
    for across, down in [(a, d) for a in SEED_SCALES for d in SEED_SCALES] if seeds else zip(SEARCH_SCALES, SEARCH_SCALES):
        candidates += rectangles(
            vertical, horizontal, round(width * across), round(height * down), MAX_INNER_ROW if seeds else 1.0
        )

    taken = [cv2.boundingRect(b.astype(np.float32)) for b in found]
    candidates.sort(reverse=True)
    added: list[np.ndarray] = []
    while True:  # each card added can bring its neighbours within reach
        # The deck lies together, so a card is at most about a card away from the cards found;
        # further out are the photo's other things (a screenshot's buttons and logos).
        corners = np.concatenate(list(found) + list(seeds) + added)
        (left, top), (right, bottom) = corners.min(axis=0) - (width, height), corners.max(axis=0) + (width, height)
        before = len(added)
        for _, (x, y, cw, ch) in candidates:
            if not (left <= x + cw / 2 <= right and top <= y + ch / 2 <= bottom):
                continue
            if any(overlap_share((x, y, cw, ch), t) > OVERLAP for t in taken):
                continue
            taken.append((x, y, cw, ch))
            added.append(np.array([[x, y], [x + cw, y], [x + cw, y + ch], [x, y + ch]], dtype=np.float32))
        if len(added) == before:
            return added


def card_size(boxes: list[np.ndarray]) -> tuple[float, float]:
    """The typical (width, height) of the boxes."""
    sides = sorted(sorted((np.linalg.norm(b[1] - b[0]), np.linalg.norm(b[2] - b[1]))) for b in boxes)
    return float(np.median([s[0] for s in sides])), float(np.median([s[1] for s in sides]))


def side_edges(gray: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The photo's edges split into those running up and down and those running across,
    each widened by SIDE_EDGE so a rectangle's side a little off still lands on them."""
    edges = cv2.Canny(gray, 30, 100) > 0
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1)
    vertical = (edges & (np.abs(gx) > np.abs(gy))).astype(np.uint8)
    horizontal = (edges & (np.abs(gy) >= np.abs(gx))).astype(np.uint8)
    vertical = cv2.dilate(vertical, np.ones((1, SIDE_EDGE), np.uint8)).astype(np.float32)
    horizontal = cv2.dilate(horizontal, np.ones((SIDE_EDGE, 1), np.uint8)).astype(np.float32)
    return vertical, horizontal


def rectangles(
    vertical: np.ndarray, horizontal: np.ndarray, cw: int, ch: int, max_inner_row: float = 1.0
) -> list[tuple[float, tuple[int, int, int, int]]]:
    """Every upright cw x ch rectangle whose sides lie on edges (see card_sized_rectangles),
    as (score, (x, y, w, h)), best in its neighbourhood only. With `max_inner_row`, one with
    an edge running that share of the way across inside it is dropped too."""
    h, w = vertical.shape
    if cw < 3 or ch < 3 or cw >= w or ch >= h:
        return []
    # down[y, x]: share of the column x from row y down ch rows that is edge; across: of the row from x along cw.
    down = cv2.boxFilter(vertical, -1, (1, ch), anchor=(0, 0), borderType=cv2.BORDER_CONSTANT)
    across = cv2.boxFilter(horizontal, -1, (cw, 1), anchor=(0, 0), borderType=cv2.BORDER_CONSTANT)
    ny, nx = h - ch + 1, w - cw + 1  # top-left corners that keep the rectangle in the photo
    score = np.stack([
        down[:ny, :nx], down[:ny, cw - 1 : cw - 1 + nx],  # left, right
        across[:ny, :nx], across[ch - 1 : ch - 1 + ny, :nx],  # top, bottom
    ])
    total, weakest = score.mean(axis=0), score.min(axis=0)
    near = np.ones((max(3, ch // 4) | 1, max(3, cw // 4) | 1), np.uint8)
    best_nearby = total >= cv2.dilate(total, near)
    margin_x, margin_y = round(cw * 0.12), round(ch * 0.12)
    found = []
    for y, x in zip(*np.nonzero(best_nearby & (weakest >= MIN_SIDE) & (total >= MIN_SIDES))):
        inside_columns = down[y, x + margin_x : x + cw - margin_x]
        if inside_columns.max() >= MAX_INNER_LINE:
            continue  # straddles two cards
        # A card's sides are lines on a calmer face; on a busy surface (noise, a patterned
        # mat) edges are everywhere, so any rectangle's sides would score well.
        inside_rows = across[y + margin_y : y + ch - margin_y, x]
        if inside_rows.max() >= max_inner_row:
            continue  # straddles two cards, one above the other
        left, right, top, bottom = score[:, y, x]
        if min(left, right) - inside_columns.mean() < STANDS_OUT or min(top, bottom) - inside_rows.mean() < STANDS_OUT:
            continue
        found.append((float(total[y, x]), (int(x), int(y), cw, ch)))
    return found


def separate_rectangles(candidates: list[tuple[float, tuple[int, int, int, int]]]) -> list[tuple[int, int, int, int]]:
    """The best-scoring rectangles that don't overlap each other."""
    kept: list[tuple[int, int, int, int]] = []
    for _, rect in sorted(candidates, reverse=True):
        if not any(overlap_share(rect, k) > OVERLAP for k in kept):
            kept.append(rect)
    return kept


# The size check (see check_card_size).
SIZE_STEP = 1.05  # card heights tried go up by this much at a time
SIZE_RANGE = (0.06, 0.95)  # smallest and largest card height tried, as a share of the photo's shorter side
SIZE_POOL = 0.1  # each height tried also takes in rectangles up to this much smaller or larger
# The outlines are wrong when their cards are WRONG_SIZE times smaller or larger than the rectangles',
# and the rectangles cover MORE_COVERED times more of the photo.
WRONG_SIZE = 1.6
MORE_COVERED = 2.0
MIN_SEEDS = 3
SIZE_CHECK_SIZE = 1200  # photos bigger than this (at DETECT_SIZE, so most) are checked at half size
SAME_SIZE = 0.12  # an outline this close to the rectangles' size, across and down, is kept


def best_height(edges: tuple[np.ndarray, np.ndarray], heights: list[int]) -> tuple[int, list[tuple[int, int, int, int]]]:
    """Of the card heights, the one whose rectangles (taking in those up to SIZE_POOL smaller or
    larger) cover the most of the photo, and those rectangles."""
    by_height = {h: rectangles(*edges, round(h / CARD_RATIO), h) for h in heights}
    best, seeds, seeds_area = 0, [], 0
    for height in heights:
        pool = [c for h in heights if abs(h / height - 1) <= SIZE_POOL for c in by_height[h]]
        picked = separate_rectangles(pool)
        if (area := sum(r[2] * r[3] for r in picked)) > seeds_area:
            best, seeds, seeds_area = height, picked, area
    return best, seeds


def check_card_size(
    gray: np.ndarray, found: list[np.ndarray], outlines: list[np.ndarray] = ()
) -> tuple[list[np.ndarray], list[np.ndarray]]:
    """Checks the cards found by their outlines are the deck's cards, not something else.

    On a busy playmat with shiny cards, the cards' outlines can all break up while
    the mat's pattern, a logo's letters or a bit of a card's art close into card
    shapes. Those then set the card size the rectangle search looks for, and it
    finds more of the same. So the size is also found without the outlines:
    rectangles are searched for at every card height, and the height whose
    rectangles cover the most of the photo is taken as the deck's card size.

    If that size is far from the outlines' and its rectangles cover much more of
    the photo than the outlines and their own rectangle search do, the outlines
    were wrong. Then the outlines (from any edge setting, `outlines`) of about
    that size are kept, and the rectangles found at that size are returned as
    seeds, which give the rectangle search its size and where the deck lies.
    Otherwise the outlines stand, with no seeds.
    """
    # Every height is tried at half size, four times as fast; the best one is then tried again at
    # full size, for rectangles that sit on the cards as closely as the rectangle search needs.
    shrink = 2 if max(gray.shape) > SIZE_CHECK_SIZE else 1
    short = min(gray.shape) / shrink
    heights = []
    height = round(short * SIZE_RANGE[0])
    while height <= short * SIZE_RANGE[1]:
        heights.append(height)
        height = round(height * SIZE_STEP) + 1
    best, seeds = best_height(side_edges(gray[::shrink, ::shrink]), heights)
    if shrink > 1 and seeds:
        heights = [round(h * shrink) for h in heights if abs(h / best - 1) <= 2 * SIZE_POOL]
        _, seeds = best_height(side_edges(gray), heights)
    seeds_area = sum(r[2] * r[3] for r in seeds)
    if len(seeds) < max(MIN_SEEDS, len(found)):
        return found, []  # the outlines account for as many cards

    seed_height = float(np.median([r[3] for r in seeds]))
    found_height = card_size(found)[1] if found else 0.0
    if found_height and 1 / WRONG_SIZE < seed_height / found_height < WRONG_SIZE:
        return found, []  # the same size of card: the outlines are right
    found_area = sum(cv2.contourArea(b) for b in found + card_sized_rectangles(gray, found))
    if seeds_area < MORE_COVERED * found_area:
        return found, []
    seed_size = np.array([np.median([r[2] for r in seeds]), seed_height])
    kept: list[np.ndarray] = []
    for box in drop_nested([b for b in list(outlines) + found if np.all(np.abs(np.array(card_size([b])) / seed_size - 1) <= SAME_SIZE)]):
        rect = cv2.boundingRect(box.astype(np.float32))
        if not any(overlap_share(rect, cv2.boundingRect(k.astype(np.float32))) > OVERLAP for k in kept):
            kept.append(box)
    return kept, [np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], dtype=np.float32) for x, y, w, h in seeds]


# The search on a straightened photo (see straightened_rectangles).
STRAIGHT_RUN = 15  # pixels (at DETECT_SIZE): an edge must run straight this far to count as a card's side
# Card sizes tried: widths as shares of the photo's longest side (smallest, largest, step), and
# heights as multiples of the width, as a photo taken at a slant squashes cards from top to bottom.
GUESS_WIDTHS = (0.03, 0.3, 1.07)
GUESS_RATIOS = (1.1, 1.25, 1.4, 1.55)
MIN_GUESSED = 3  # cards a size must find before it is believed
STRAIGHTEN_BELOW = 10  # the search is only tried when fewer cards than this were found the usual way


def straightened_rectangles(gray: np.ndarray) -> list[np.ndarray]:
    """The deck's cards found as card-sized rectangles alone, on the photo straightened.

    For photos where no outline closes or the ones that do give the wrong size:
    fanned stacks whose cards touch, on a busy mat, taken at a slant. The
    rectangle search can't take its size from outlines then, and in a photo taken
    at a slant the cards' sides lean and the cards at the back look smaller, so
    no upright rectangle of one size fits them all. So the photo is
    straightened first (see `Straightened`): cards then stand upright and are all
    one size. Only edges running straight count, so the art on a card's face and
    a playmat's pattern drop out. Every card size in a range is tried, the one
    finding the most cards that don't overlap is taken, and the search then
    grows from those cards as card_sized_rectangles does.
    """
    view = Straightened(gray)
    vertical, horizontal = straight_side_edges(view.gray, view.valid)
    guess = guess_card_size(vertical, horizontal)
    if guess is None:
        return []
    width, height = guess
    candidates = []
    for size in SEARCH_SCALES:
        candidates += rectangles(vertical, horizontal, round(width * size), round(height * size))
    # The deck is where the best rectangles of the guessed size are.
    taken = separate_rectangles([c for c in candidates if c[1][2:] == (round(width), round(height))])
    candidates.sort(reverse=True)
    while True:  # each card added can bring its neighbours within reach
        corners = np.concatenate([box_of(r) for r in taken])
        (left, top), (right, bottom) = corners.min(axis=0) - (width, height), corners.max(axis=0) + (width, height)
        before = len(taken)
        for _, (x, y, cw, ch) in candidates:
            if not (left <= x + cw / 2 <= right and top <= y + ch / 2 <= bottom):
                continue
            if any(overlap_share((x, y, cw, ch), t) > OVERLAP for t in taken):
                continue
            taken.append((x, y, cw, ch))
        if len(taken) == before:
            return [view.to_photo(box_of(r)) for r in taken]


def box_of(rect: tuple[int, int, int, int]) -> np.ndarray:
    x, y, w, h = rect
    return np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], dtype=np.float32)


def straight_side_edges(gray: np.ndarray, valid: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Like side_edges, but only edges that run straight for STRAIGHT_RUN pixels, inside `valid`.

    The busy art on a card's face and a playmat's pattern leave mostly short,
    curved bits of edge; a card's sides are long straight lines.
    """
    edges = (cv2.Canny(gray, 30, 100) > 0) & valid
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1)
    vertical = (edges & (np.abs(gx) > np.abs(gy))).astype(np.uint8)
    horizontal = (edges & (np.abs(gy) >= np.abs(gx))).astype(np.uint8)
    # A line a little off straight steps sideways a pixel now and then; thicken it so the run holds.
    run = np.ones((STRAIGHT_RUN, 1), np.uint8)
    vertical = cv2.morphologyEx(cv2.dilate(vertical, np.ones((1, 3), np.uint8)), cv2.MORPH_OPEN, run)
    horizontal = cv2.morphologyEx(cv2.dilate(horizontal, np.ones((3, 1), np.uint8)), cv2.MORPH_OPEN, run.T)
    vertical = cv2.dilate(vertical, np.ones((1, SIDE_EDGE), np.uint8)).astype(np.float32)
    horizontal = cv2.dilate(horizontal, np.ones((SIDE_EDGE, 1), np.uint8)).astype(np.float32)
    return vertical, horizontal


def guess_card_size(vertical: np.ndarray, horizontal: np.ndarray) -> tuple[float, float] | None:
    """The card size (width, height) at which the most rectangles that don't overlap are found.

    Tried at half size, for speed. On a tie the bigger size wins, as a card's
    inner frame gives a slightly smaller rectangle inside it. None when no size
    finds MIN_GUESSED cards.
    """
    half = [cv2.resize(m, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA) for m in (vertical, horizontal)]
    longest = max(half[0].shape)
    smallest, largest, step = GUESS_WIDTHS
    best, best_key = None, (MIN_GUESSED - 1, 0)
    cw = smallest * longest
    while cw <= largest * longest:
        for ratio in GUESS_RATIOS:
            key = (len(separate_rectangles(rectangles(*half, round(cw), round(cw * ratio)))), round(cw))
            if key > best_key:
                best, best_key = (round(cw) * 2.0, round(cw * ratio) * 2.0), key
        cw *= step
    return best


STRAIGHTEN_SEGMENT = 40  # pixels (at DETECT_SIZE): shortest straight line used to see how the photo slants
STRAIGHTEN_ANGLE = 25  # degrees: lines this close to upright (or level) are taken as cards' sides
STRAIGHTEN_FIT = 1.0  # degrees: how far a line may point off a vanishing point and still agree with it
MAX_STRETCH = 2.0  # a straightening that grows one corner of the photo this much more than another is a bad guess


class Straightened:
    """The photo as if taken from straight above, so the cards on the table stand upright.

    In a photo of a table taken at a slant, lines that are parallel on the
    table meet at a vanishing point. That point is found for the cards'
    upright sides and for their level ones, from the photo's long straight
    lines, and a perspective warp sends both to infinity, making those sides
    upright and level again. A photo taken straight on (or a screenshot) has
    its lines parallel already, and the warp does next to nothing.
    """

    def __init__(self, gray: np.ndarray):
        h, w = gray.shape
        self.matrix, self.size = np.eye(3), (w, h)
        segments = cv2.createLineSegmentDetector().detect(gray)[0]
        if segments is not None:
            segments = segments.reshape(-1, 4)
            segments = segments[np.hypot(*(segments[:, 2:] - segments[:, :2]).T) >= STRAIGHTEN_SEGMENT]
            rng = np.random.default_rng(0)
            warp = straightening(vanishing_point(segments, True, rng), vanishing_point(segments, False, rng), w, h)
            if warp is not None:
                self.matrix, self.size = warp
        self.inverse = np.linalg.inv(self.matrix)
        self.gray = cv2.warpPerspective(gray, self.matrix, self.size)
        inside = cv2.warpPerspective(np.full((h, w), 255, np.uint8), self.matrix, self.size)
        # The edge of the warped photo isn't an edge in the photo.
        self.valid = cv2.erode(inside, np.ones((5, 5), np.uint8)) > 0

    def to_photo(self, box: np.ndarray) -> np.ndarray:
        points = cv2.perspectiveTransform(box.reshape(-1, 1, 2).astype(np.float64), self.inverse)
        return points.reshape(-1, 2).astype(np.float32)


def vanishing_point(segments: np.ndarray, upright: bool, rng: np.random.Generator) -> np.ndarray:
    """Where the photo's near-upright (or near-level) lines meet, in homogeneous coordinates.

    Where pairs of lines cross is tried, and the point the most line length
    points at is kept. Lines parallel in the photo meet at infinity (the third
    coordinate is 0); that is also the answer when there are too few lines.
    """
    default = np.array([0.0, 1.0, 0.0]) if upright else np.array([1.0, 0.0, 0.0])
    d = segments[:, 2:] - segments[:, :2]
    angle = np.degrees(np.arctan2(d[:, 1], d[:, 0])) % 180
    keep = (np.abs(angle - 90) if upright else np.minimum(angle, 180 - angle)) < STRAIGHTEN_ANGLE
    segments, d = segments[keep], d[keep]
    if len(segments) < 4:
        return default
    length = np.hypot(d[:, 0], d[:, 1])
    direction = d / length[:, None]
    middle = (segments[:, :2] + segments[:, 2:]) / 2
    ones = np.ones((len(segments), 1))
    lines = np.cross(np.hstack([segments[:, :2], ones]), np.hstack([segments[:, 2:], ones]))
    best, best_point = -1.0, default
    for i, j in rng.integers(0, len(segments), size=(400, 2)):
        point = np.cross(lines[i], lines[j])
        if i == j or not np.abs(point).any():
            continue
        point = point / np.linalg.norm(point)
        # The direction from each line's middle towards the point (this works for a point at infinity too).
        toward = point[:2][None, :] - middle * point[2]
        cos = np.abs((toward * direction).sum(axis=1)) / np.maximum(np.linalg.norm(toward, axis=1), 1e-12)
        support = float(length[cos > np.cos(np.radians(STRAIGHTEN_FIT))].sum())
        if support > best:
            best, best_point = support, point
    return best_point


def straightening(upright: np.ndarray, level: np.ndarray, w: int, h: int) -> tuple[np.ndarray, tuple[int, int]] | None:
    """The warp sending both vanishing points to infinity, along the y and x axes, and its output size.

    The line through both points (the horizon) is sent to infinity, then the two
    directions are turned and sheared onto the axes. The result is scaled to keep
    the photo's longest side. None when the points don't make a sensible warp.
    """
    horizon = np.cross(upright, level)
    centre = np.array([w / 2, h / 2, 1.0])
    if abs(horizon @ centre) < 1e-12:
        return None
    projective = np.array([[1.0, 0, 0], [0, 1.0, 0], horizon / (horizon @ centre)])
    corners = np.array([[0, 0, 1], [w, 0, 1], [w, h, 1], [0, h, 1]], np.float64)
    depth = corners @ projective[2]
    if (depth <= 0).any():
        return None  # part of the photo lies beyond the horizon
    if (depth.max() / depth.min()) ** 2 > MAX_STRETCH:
        return None  # areas scale by about 1 / depth²
    down, across = (projective @ upright)[:2], (projective @ level)[:2]
    down, across = down / np.linalg.norm(down), across / np.linalg.norm(across)
    down = down if down[1] > 0 else -down
    across = across if across[0] > 0 else -across
    if abs(float(across[0] * down[1] - across[1] * down[0])) < 0.5:
        return None  # the two directions are nearly the same: not a table's rows and columns
    turn = np.eye(3)
    turn[:2, :2] = np.linalg.inv(np.column_stack([across, down]))
    matrix = turn @ projective
    warped = cv2.perspectiveTransform(corners[:, None, :2], matrix).reshape(-1, 2)
    (x0, y0), (x1, y1) = warped.min(axis=0), warped.max(axis=0)
    fit = max(w, h) / max(x1 - x0, y1 - y0)
    matrix = np.array([[fit, 0, -x0 * fit], [0, fit, -y0 * fit], [0, 0, 1]]) @ matrix
    return matrix, (int(np.ceil((x1 - x0) * fit)), int(np.ceil((y1 - y0) * fit)))


def overlap_share(a, b) -> float:
    """How much two (x, y, w, h) rectangles overlap, as a share of the smaller."""
    ix = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    iy = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(ix, 0) * max(iy, 0) / min(a[2] * a[3], b[2] * b[3])


def card_shapes(gray: np.ndarray, close: int, low: int, high: int, max_area: float = MAX_AREA) -> list[np.ndarray]:
    """Every outline in the picture that has a card's shape.

    A card running off the photo is rebuilt to its full size (see `complete`),
    so the box can reach past the photo's edge.
    """
    edges = cv2.Canny(gray, low, high)
    if close:
        # Close small gaps so each card's edge is one unbroken outline.
        edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((close, close), np.uint8))
    # RETR_LIST also returns outlines inside other outlines, e.g. cards inside a decklist panel.
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    support = cv2.dilate(edges, np.ones((5, 5), np.uint8))  # edges, give or take two pixels

    h, w = gray.shape[:2]
    photo_area = h * w
    found = []
    for contour in contours:
        contour = close_at_edge(contour, w, h)
        rect = cv2.minAreaRect(contour)
        rw, rh = rect[1]
        if min(rw, rh) < 1:
            continue
        # The outline should fill its rectangle (ignoring small dents where an edge was faint),
        # which rules out L-shapes and odd clusters.
        if cv2.contourArea(cv2.convexHull(contour)) < 0.85 * rw * rh:
            continue
        if rw * rh < MIN_IN_VIEW * MIN_AREA * photo_area:
            continue  # too small to hold a card, even with part of it off the photo
        box = complete(front_card(contour, rect, support), w, h)
        if box is None:
            continue
        rw, rh = np.linalg.norm(box[1] - box[0]), np.linalg.norm(box[2] - box[1])
        area = rw * rh
        if not MIN_AREA * photo_area <= area <= max_area * photo_area:
            continue
        if not RATIO_RANGE[0] <= max(rw, rh) / min(rw, rh) <= RATIO_RANGE[1]:
            continue
        found.append(box)
    return found


STEP_TOLERANCE = 2  # pixels (at DETECT_SIZE): how far off a side an outline's point can be and still be on it
MIN_FRONT = 0.4  # the front card of a stack is at least this share of the stack
MIN_BACKING = 0.7  # share of a front card's outline that must lie on edges in the photo


def front_card(contour: np.ndarray, rect, support: np.ndarray) -> np.ndarray:
    """The front card of a fanned stack, or the whole box when it's one card.

    A stack fanned out (sideways, or corner-wise as in deck builder screenshots)
    has an outline like a staircase, and its box takes in the strips of the
    cards behind. The front card shares two sides with the stack's box, meeting
    at one corner: its other corners are where the outline steps away from
    those sides. Each corner of the box gives a candidate this way. The ones
    kept are card-shaped, upright, and have their sides showing as edges in the
    photo. That still leaves the back card (its corner is as clean as the front
    card's), but the front card's side runs down inside the back card, so a
    candidate with an edge running its length inside it is dropped. Should that
    not settle it, the lowest and furthest right is taken, as cards are usually
    laid left to right.
    """
    box = cv2.boxPoints(rect)
    origin, u, v = box[0], box[1] - box[0], box[3] - box[0]
    lu, lv = float(np.linalg.norm(u)), float(np.linalg.norm(v))
    if lu < 1 or lv < 1:
        return box
    u, v = u / lu, v / lv
    pts = contour.reshape(-1, 2).astype(np.float32) - origin
    pu, pv = pts @ u, pts @ v

    def to_photo(u0: float, u1: float, v0: float, v1: float) -> np.ndarray:
        corners = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
        return np.array([origin + a * u + b * v for a, b in corners], dtype=np.float32)

    def backing(candidate: np.ndarray) -> float:
        """Share of the candidate's outline that lies on an edge in the photo."""
        t = np.linspace(0, 1, 24, endpoint=False)[:, None, None]
        ends = np.roll(candidate, -1, axis=0)
        xy = (candidate + t * (ends - candidate)).reshape(-1, 2).round().astype(int)
        h, w = support.shape
        inside = (xy[:, 0] >= 0) & (xy[:, 0] < w) & (xy[:, 1] >= 0) & (xy[:, 1] < h)
        xy = xy[inside]
        return float(support[xy[:, 1], xy[:, 0]].astype(bool).mean()) if len(xy) else 0.0

    candidates = [box]
    for cu in (0.0, lu):
        for cv in (0.0, lv):
            along_u = pu[np.abs(pv - cv) <= STEP_TOLERANCE]  # the outline's points on the side v = cv
            along_v = pv[np.abs(pu - cu) <= STEP_TOLERANCE]
            if not len(along_u) or not len(along_v):
                continue
            u0, u1 = (along_u.min(), lu) if cu else (0.0, along_u.max())
            v0, v1 = (along_v.min(), lv) if cv else (0.0, along_v.max())
            if (u1 - u0) * (v1 - v0) >= MIN_FRONT * lu * lv:
                candidates.append(to_photo(u0, u1, v0, v1))

    def peeled(c: np.ndarray) -> bool:
        """A card-shaped part of the box, standing upright, with its sides showing in the photo."""
        cu, cv = np.linalg.norm(c[1] - c[0]), np.linalg.norm(c[3] - c[0])
        if cu * cv > 0.9 * lu * lv:
            return False  # about the whole box
        if not RATIO_RANGE[0] <= max(cu, cv) / max(min(cu, cv), 1e-6) <= RATIO_RANGE[1]:
            return False
        width, height = c.max(axis=0) - c.min(axis=0)
        return height > width and backing(c) >= MIN_BACKING

    def crossed(c: np.ndarray) -> bool:
        """Whether an edge runs the card's length inside it: the side of a card lying on top of it."""
        a, b, d = c[0], c[1] - c[0], c[3] - c[0]
        if np.linalg.norm(b) > np.linalg.norm(d):
            b, d = d, b  # b across the card, d along it
        across = np.linspace(0.12, 0.88, max(2, int(np.linalg.norm(b) * 0.76)))
        along = np.linspace(0.0, 1.0, max(2, int(np.linalg.norm(d))))
        xy = (a + across[:, None, None] * b + along[None, :, None] * d).round().astype(int)
        h, w = support.shape
        xy[..., 0] = xy[..., 0].clip(0, w - 1)
        xy[..., 1] = xy[..., 1].clip(0, h - 1)
        return bool((support[xy[..., 1], xy[..., 0]] > 0).mean(axis=1).max() >= MAX_INNER_LINE)

    fronts = [c for c in candidates[1:] if peeled(c)]
    if not fronts:
        return box
    # A card behind has the front card's side running down inside it; the front card doesn't.
    fronts = [c for c in fronts if not crossed(c)] or fronts
    # If that leaves more than one: each card in a stack is laid on the one before, so the
    # front card is usually the last laid, the lowest and furthest right.
    return max(fronts, key=lambda c: float(c[:, 0].mean() + c[:, 1].mean()))


def close_at_edge(contour: np.ndarray, w: int, h: int) -> np.ndarray:
    """Closes an outline left open where it runs off the photo.

    Canny draws no line along the photo's own edge, so a card running off the photo
    has an outline open on that side, often with one of its sides broken off short
    too. Adding the points where the outline's span meets the photo's edge closes it,
    so it fills its rectangle like a whole card's outline does.
    """
    pts = contour.reshape(-1, 2)
    x0, y0 = pts.min(axis=0)
    x1, y1 = pts.max(axis=0)
    extra = []
    if x0 <= EDGE_MARGIN:
        extra += [(0, y0), (0, y1)]
    if x1 >= w - 1 - EDGE_MARGIN:
        extra += [(w - 1, y0), (w - 1, y1)]
    if y0 <= EDGE_MARGIN:
        extra += [(x0, 0), (x1, 0)]
    if y1 >= h - 1 - EDGE_MARGIN:
        extra += [(x0, h - 1), (x1, h - 1)]
    if not extra:
        return contour
    return np.concatenate([pts, np.array(extra, dtype=pts.dtype)]).reshape(-1, 1, 2)


EDGE_MARGIN = 3  # pixels (at DETECT_SIZE): a box this close to the photo's edge is cut off by it
MIN_IN_VIEW = 0.4  # a card cut off by the photo's edge needs this share of it in the photo
SQUARE_TOLERANCE = 5  # degrees: how far a cut-off box may be turned from the photo's edges


def complete(box: np.ndarray, w: int, h: int) -> np.ndarray | None:
    """Rebuilds a card that runs off one edge of the photo to its full size.

    The visible part is too short for a card's shape, so it would fail the shape
    check. Its side along the photo's edge is whole, though, which gives the card's
    size: the box is stretched past the edge to a full card. The card is taken to be
    upright in the photo (as cards are usually laid out) unless the visible part is
    already deeper than an upright card would be, which means the card lies sideways.

    Boxes inside the photo come back as they are, as do boxes touching two or more
    edges or turned at an angle, since their full size can't be told. Returns None
    for a sliver too small to be a card.
    """
    x0, y0 = box.min(axis=0)
    x1, y1 = box.max(axis=0)
    cut = {
        "left": x0 <= EDGE_MARGIN,
        "right": x1 >= w - 1 - EDGE_MARGIN,
        "top": y0 <= EDGE_MARGIN,
        "bottom": y1 >= h - 1 - EDGE_MARGIN,
    }
    sides = [side for side, hit in cut.items() if hit]
    if len(sides) != 1:
        return box
    side = sides[0]
    angle = np.degrees(np.arctan2(*(box[1] - box[0])[::-1])) % 90
    if min(angle, 90 - angle) > SQUARE_TOLERANCE:
        return box

    horizontal = side in ("top", "bottom")  # the photo's edge the card runs off
    along, depth = (x1 - x0, y1 - y0) if horizontal else (y1 - y0, x1 - x0)
    # Along a top or bottom edge an upright card shows its width; along a side edge, its height.
    upright, sideways = (along * CARD_RATIO, along / CARD_RATIO) if horizontal else (along / CARD_RATIO, along * CARD_RATIO)
    full = upright if upright >= depth * 0.97 else sideways
    if full < depth * 0.97:
        return box  # deeper than any card this wide: not a cut-off card, leave it to the shape check
    if depth / full < MIN_IN_VIEW:
        return None
    full = max(full, depth)
    if side == "left":
        x0 = x1 - full
    elif side == "right":
        x1 = x0 + full
    elif side == "top":
        y0 = y1 - full
    else:
        y1 = y0 + full
    return np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=np.float32)


def similar_size(boxes: list[np.ndarray]) -> list[np.ndarray]:
    """Cards in one photo are about the same size; drops boxes far from the typical one."""
    if len(boxes) < 3:
        return boxes
    typical = float(np.median([cv2.contourArea(b) for b in boxes]))
    return [b for b in boxes if 0.5 * typical <= cv2.contourArea(b) <= 2 * typical]


def reading_order(boxes: list[np.ndarray]) -> list[np.ndarray]:
    """Top to bottom by row, then left to right, so results follow the layout."""
    if not boxes:
        return boxes
    by_y = sorted(boxes, key=lambda b: b[:, 1].mean())
    half_card = float(np.median([b[:, 1].max() - b[:, 1].min() for b in boxes])) / 2
    rows, row = [], [by_y[0]]
    for box in by_y[1:]:
        if box[:, 1].mean() - row[-1][:, 1].mean() > half_card:
            rows.append(row)
            row = []
        row.append(box)
    rows.append(row)
    return [box for r in rows for box in sorted(r, key=lambda b: b[:, 0].mean())]


def same_place(a: np.ndarray, b: np.ndarray) -> bool:
    area_a, area_b = cv2.contourArea(a), cv2.contourArea(b)
    close = np.linalg.norm(a.mean(axis=0) - b.mean(axis=0)) < 0.1 * np.sqrt(max(area_a, area_b))
    return close and 0.8 <= area_a / max(area_b, 1e-6) <= 1.25


def drop_nested(boxes: list[np.ndarray]) -> list[np.ndarray]:
    """Keeps one box per card.

    A box holding two or more other boxes is a panel or table around the cards, so
    it goes. Of the boxes left, one inside another is the card's art or inner
    frame (or the inside edge of the same outline), so only the outer one stays.
    """
    # The inside and outside edges of one outline give two near-identical boxes; keep one.
    unique: list[np.ndarray] = []
    for box in sorted(boxes, key=cv2.contourArea, reverse=True):
        if not any(same_place(box, u) for u in unique):
            unique.append(box)
    boxes = unique

    def inside(inner: np.ndarray, outer: np.ndarray) -> bool:
        cx, cy = inner.mean(axis=0)
        return cv2.pointPolygonTest(outer.astype(np.float32), (float(cx), float(cy)), False) >= 0 and (
            cv2.contourArea(inner) < cv2.contourArea(outer)
        )

    def separate(group: list[np.ndarray]) -> int:
        """How many boxes in the group don't sit inside another one in the group."""
        return sum(not any(inside(b, o) for o in group if o is not b) for b in group)

    kept = []
    for box in boxes:
        children = [b for b in boxes if b is not box and inside(b, box)]
        if separate(children) < 2:  # not a container of several cards
            kept.append(box)
    return [b for b in kept if not any(inside(b, o) for o in kept if o is not b)]


def order_corners(box: np.ndarray) -> np.ndarray:
    """Top-left, top-right, bottom-right, bottom-left, with the card standing upright.

    A sideways card gets turned a quarter. Which way up it ends is a guess; the
    identifier copes with upside-down cards.
    """
    pts = box.astype(np.float32)
    first, second = pts[1] - pts[0], pts[2] - pts[1]
    if first[0] * second[1] - first[1] * second[0] < 0:  # make the order clockwise on screen
        pts = pts[::-1].copy()
    best = None
    for i in range(4):
        p = np.roll(pts, -i, axis=0)
        top, side = np.linalg.norm(p[1] - p[0]), np.linalg.norm(p[3] - p[0])
        if top > side:
            continue  # the top edge must be a short edge
        height = p[0][1] + p[1][1]  # prefer the short edge that is higher in the photo
        if best is None or height < best[0]:
            best = (height, p)
    return best[1]


def crop(img: np.ndarray, corners: np.ndarray) -> np.ndarray:
    cw, ch = CROP_SIZE
    target = np.array([[0, 0], [cw - 1, 0], [cw - 1, ch - 1], [0, ch - 1]], dtype=np.float32)
    matrix = cv2.getPerspectiveTransform(corners, target)
    return cv2.warpPerspective(img, matrix, (cw, ch))


def find_cards(image: bytes, single: bool = False) -> list[FoundCard]:
    """Crops each card in the photo. With `single`, at most one: the photo is of one card."""
    img = decode(image)
    h, w = img.shape[:2]
    cards = []
    for box in find_outlines(img, single):
        corners = order_corners(box)
        ok, jpeg = cv2.imencode(".jpg", crop(img, corners), [cv2.IMWRITE_JPEG_QUALITY, 90])
        if ok:
            fractions = [[round(float(x) / w, 4), round(float(y) / h, 4)] for x, y in corners]
            cards.append(FoundCard(jpeg=jpeg.tobytes(), corners=fractions))
    return cards
