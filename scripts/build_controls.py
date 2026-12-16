"""Cut each scene's player controls out of the original video.

Usage: python scripts/build_controls.py [scene ...]

Every song in the video has its own player skin: the progress bar (played part,
unplayed part, knob) and the previous / play / next buttons. This script takes
the per-pixel median of the 30 frames of a scene (which removes most of the
moving artwork in front of the controls), separates the controls from the flat
page colour, and writes for each scene, in public/controls/:

  NN-done.webp   played line, 728 design px wide (the whole bar), knob removed
  NN-rest.webp   unplayed line, same size
  NN-knob.webp   the knob
  NN-prev.webp / NN-play.webp / NN-next.webp / NN-pause.webp   buttons

and public/controls/manifest.json with their geometry in design px: the cover
is 728 px wide with its top-left corner at (0, 0), as the player lays it out.
The pause button does not appear in the video; it is drawn in the play
button's colour, stroke and softness.
"""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import json
import sys

import cv2
import numpy as np
from PIL import Image

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from scenes import a, b, base, c, d  # noqa: E402

MODULES = {s: module for module in (base, a, b, c, d) for s in module.META}
work = root / '.work'
out = root / 'public' / 'controls'
FPS = 30
COVER_X, COVER_Y, COVER_W = 176, 466, 728
BAR_X0, BAR_X1 = COVER_X, COVER_X + COVER_W
# Search bands in original frame px.
BAR_BAND = (1335, 1405)
BUTTON_BAND = (1425, 1515)
# Buttons are told apart by x: previous / play / next.
BUTTON_SLOTS = {'prev': (250, 470), 'play': (470, 610), 'next': (610, 830)}
# The row above the cover's bottom edge... below it: playlist / like / add icons.
TOOL_BAND = (1210, 1304)
TOOL_SLOTS = {'list': (150, 300), 'heart': (440, 640), 'plus': (780, 930)}
# Icons kept still although the video's frames differ: scene 25's are only
# brightened by a passing highlight (the player gives it its own background).
STILL_ICONS = {25}
HALF = 15  # half height of the line strips (the times start about 17 px below the bar)
TOP, BOTTOM = 1200, 1540  # rows of the frame used here
# Scene 21's buttons and bar flicker (a glitch effect): its single most complete
# frame is used instead of the median.
SINGLE_FRAME = {21}
# Scenes whose page is not one flat colour behind the controls.
UNEVEN_PAGE = {30}
# The artwork covers these in every frame; they are drawn from the scene's
# other controls instead: a plain play button (from scene 7) in the button
# colour, and a plain knob in the scene's ink.
HIDDEN_PLAY = {2, 26}
HIDDEN_KNOB = {14}
# Hand-drawn buttons: the pause button is drawn as scribbled strokes.
SCRIBBLED = {30}
TEMPLATE_SCENE, TEMPLATE_FRAME = 7, 20
# Lines drawn by hand or as a waveform: taken from the one real frame closest
# to the median (a median flattens them) and repeated as they are.
WAVY = {22, 30}
# Dashed unplayed line (period measured from the video): the part under the played line is rebuilt.
DASHED = {8}
# Heart whose inside appears when liked: scene -> outline thickness in px.
HOLLOW = {5: 4.4, 4: 3.4, 15: 4.2}
# The played and unplayed parts are the same stroke (scene 30's hand-drawn line).
SAME_LINE = {30}
# The whole player slides left through every one-second clip (the cover's left
# edge per frame, as in scripts/scenes/d.py). Frames are shifted back onto
# frame REF before they are combined, so moving lines and buttons stay sharp.
SLIDE = (206, 192, 186, 183, 181, 180, 179, 178, 178, 177,
         177, 177, 177, 177, 177, 177, 177, 177, 177, 176,
         176, 176, 175, 174, 173, 171, 169, 165, 159, 147)
REF = 20


def aligned(image, t, fill=np.nan):
    """Frame t's image shifted horizontally onto frame REF; uncovered columns get `fill`."""
    dx = SLIDE[REF] - SLIDE[t]
    out = np.full_like(image, fill)
    if dx >= 0:
        out[:, dx:] = image[:, :image.shape[1] - dx]
    else:
        out[:, :dx] = image[:, -dx:]
    return out


def manifest_scenes():
    return {m['id']: m for m in json.loads((root / 'public/scenes/manifest.json').read_text())}


def hex_rgb(value):
    return np.array([int(value[i:i + 2], 16) for i in (1, 3, 5)], np.float32)


def median_frame(s):
    """Median of the scene's frames with the artwork (the cut-out character) left out.

    Returns the image and a mask of the pixels the artwork covers in every frame.
    """
    if s in SINGLE_FRAME:
        bg = hex_rgb(manifest_scenes()[s]['bg'])
        frames = [cv2.cvtColor(cv2.imread(str(work / f'{s * FPS + t:03}.png')), cv2.COLOR_BGR2RGB) for t in range(FPS)]
        a, b = BUTTON_BAND
        score = [min((np.abs(f[a:b, x0:x1] - bg).max(axis=2) > 30).sum() for x0, x1 in BUTTON_SLOTS.values()) for f in frames]
        t = int(np.argmax(score))
        rgb = aligned(frames[t][TOP:BOTTOM].astype(np.float32), t)
        rgb = np.where(np.isnan(rgb), bg, rgb)
        return rgb, np.zeros(rgb.shape[:2], bool), rgb[None]
    stack = []
    for t in range(FPS):
        rgb = cv2.cvtColor(cv2.imread(str(work / f'{s * FPS + t:03}.png')), cv2.COLOR_BGR2RGB)
        art = MODULES[s].cut(rgb, s, t)[TOP:BOTTOM, :, 3]
        art = cv2.dilate((art > 8).astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool)
        region = rgb[TOP:BOTTOM].astype(np.float32)
        region[art] = np.nan
        stack.append(aligned(region, t))
    stack = np.stack(stack)
    hidden = np.isnan(stack[..., 0]).all(axis=0)
    with np.errstate(all='ignore'):
        image = np.nanmedian(stack, axis=0)
    return image, hidden, stack


def sharpest(stack, image, rows, cols):
    """The region from the one frame closest to the median, among frames the artwork leaves clear.

    A median blurs controls that wobble a little from frame to frame (scene 8's
    play button); one real frame keeps their thin strokes.
    """
    region = stack[:, rows, cols]
    clear = ~np.isnan(region[..., 0]).any(axis=(1, 2))
    if not clear.any():
        return image[rows, cols]
    error = np.where(clear, np.nan_to_num(np.abs(region - image[rows, cols]).mean(axis=(1, 2, 3)), nan=1e9), np.inf)
    return region[int(np.argmin(error))]


def page(s, image, hidden, scene):
    """Page colour behind every pixel: flat, or a smoothed estimate for uneven pages."""
    bg = hex_rgb(scene['bg'])
    if s not in UNEVEN_PAGE:
        return np.broadcast_to(bg, image.shape).copy()
    filled = np.where(hidden[..., None], bg, image).astype(np.uint8)
    # Strokes are thin and dark: a wide median keeps only the page.
    return np.stack([cv2.medianBlur(filled[..., c], 75) for c in range(3)], axis=2).astype(np.float32)


def matte(region, bg, soft=(10, 70)):
    """Straight-alpha RGBA from a region over the page colour (one colour or one per pixel)."""
    diff = np.abs(region - bg).max(axis=2)
    lo, hi = soft
    alpha = np.clip((diff - lo) / (hi - lo), 0, 1)
    a = np.maximum(alpha, 1e-3)[..., None]
    color = np.clip(bg + (region - bg) / a, 0, 255)
    return np.dstack([color, alpha * 255]).round().astype(np.uint8)


def save(rgba, name):
    if name.startswith('34-') and name != '34-heart-scribble.webp':
        # Recover the white controls from the magenta source. Its green channel
        # separates the stroke from both the pink backdrop and the baked-in halo.
        green = rgba[..., 1].astype(np.float32)
        coverage = np.clip((green - 12) / 220, 0, 1)
        rgba = rgba.copy()
        rgba[..., 3] = np.rint(coverage * rgba[..., 3])
        rgba[..., :3] = 255
    Image.fromarray(rgba).save(out / name, 'WEBP', lossless=True, quality=100, method=6)


def find_bar(diff, y0):
    """Row of the bar: most non-page pixels across the bar width."""
    a, b = BAR_BAND
    band = diff[a - y0:b - y0, BAR_X0 + 20:BAR_X1 - 20] > 30
    return a + int(np.argmax(band.sum(axis=1)))


def find_knob(diff, y0, bar):
    """Knob centre and radius: the widest vertical run of non-page pixels around the bar."""
    rows = diff[bar - 30 - y0:bar + 30 - y0, BAR_X0:BAR_X1] > 30
    height = rows.sum(axis=0).astype(np.float32)
    # Artwork in front of the bar reaches the edges of the band; a knob does not.
    height[rows[0] | rows[-1]] = 0
    height = np.convolve(height, np.ones(5) / 5, 'same')
    # A hollow knob is tallest at its sides: take the middle of the span of tall columns.
    peak = int(np.argmax(height))
    tall = height > .55 * height[peak]
    lo = hi = peak
    while lo > 0 and tall[lo - 1]:
        lo -= 1
    while hi < len(tall) - 1 and tall[hi + 1]:
        hi += 1
    # Close the gap of a ring's see-through centre.
    for _ in range(2):
        right = hi + 1 + np.argmax(tall[hi + 1:hi + 40]) if tall[hi + 1:hi + 40].any() else hi
        if right > hi + 1 and tall[right]:
            hi = right
            while hi < len(tall) - 1 and tall[hi + 1]:
                hi += 1
    cx = BAR_X0 + (lo + hi) // 2
    ys = np.nonzero(rows[:, lo:hi + 1].any(axis=1))[0]
    top, bottom = ys.min(), ys.max()
    # Horizontal extent at the knob's centre row, outside the line itself.
    r = max(4, (bottom - top + 1) / 2, (hi - lo + 1) / 2)
    cy = bar - 30 + (top + bottom) / 2
    return cx, cy, r


def period(strip):
    """Repeat length of a patterned line (dashes, dots), or 0 if there is none."""
    signal = strip[..., 3].astype(np.float32).mean(axis=0)
    signal = signal - signal.mean()
    if signal.std() < 6:
        return 0
    corr = np.correlate(signal, signal, 'full')[len(signal) - 1:]
    corr /= corr[0]
    for lag in range(6, min(len(signal) // 3, 120)):
        if corr[lag] > .6 and corr[lag] >= corr[lag - 1] and corr[lag] >= corr[lag + 1]:
            return lag
    return 0


def is_detailed(seen):
    """A line with irregular detail (a waveform, a hand-drawn stroke)."""
    if not seen.shape[1]:
        return False
    a = seen[..., 3].astype(np.float32)
    # Only columns where the line is drawn: gaps in a cut-short line are not detail.
    present = a.max(axis=0) > .5 * a.max()
    return a[:, present].std(axis=1).mean() > 25 if present.sum() > 10 else False


def extend(strip, x_from, x_to, width, left, covered=None, plain_fill=False, wavy=False):
    """Fill a full-width line from the visible part [x_from, x_to) by repeating its pattern.

    Columns the artwork covers in every frame (`covered`) are filled the same way.
    With plain_fill, a line without pattern or detail continues as the median of
    its sample (a played part is one colour; its short visible stretch may fade
    at the ends), else as its nearest column (keeps gradients of unplayed parts).
    """
    seen = strip[:, x_from:x_to].copy()
    known = ~covered[x_from:x_to] if covered is not None else np.ones(x_to - x_from, bool)
    p = period(seen[:, known]) if known.any() else 0
    span = x_to - x_from
    # Lines without a regular pattern but with detail (waveforms) repeat as a whole;
    # plain and gradient lines continue with their nearest column.
    detailed = wavy or (is_detailed(seen[:, known]) if known.any() else False)
    step = p or (span if detailed else 0)
    good = np.nonzero(known)[0]
    for i in np.nonzero(~known)[0]:
        source = [g for g in good if p and (g - i) % p == 0]
        seen[:, i] = seen[:, source[0] if source else good[np.argmin(abs(good - i))]]
    full = np.zeros((strip.shape[0], width, 4), np.uint8)
    full[:, x_from:x_to] = seen
    if not step and plain_fill and known.sum() > 4:
        cols = seen[:, known].astype(np.float32)
        a = cols[..., 3]
        middle = slice(len(good) // 5, max(len(good) // 5 + 1, len(good) * 4 // 5))
        alpha = np.median(a[:, middle], axis=1)
        colour = (cols[:, middle, :3] * a[:, middle, None]).sum(axis=1) / np.maximum(a[:, middle, None].sum(axis=1), 1)
        column = np.column_stack([colour, alpha]).round().astype(np.uint8)
        for x in (range(x_from) if left else range(x_to, width)):
            full[:, x] = column
        # The sample's own columns next to the filled side are replaced too (soft ends).
        for x in (range(x_from, min(x_to, x_from + 3)) if left else range(max(x_from, x_to - 3), x_to)):
            full[:, x] = column
        return full
    for x in (range(x_from) if left else range(x_to, width)):
        if not step:
            src = 0 if left else span - 1
        elif left:
            src = (x - x_from) % step
        else:
            src = span - step + (x - x_to) % step
        full[:, x] = seen[:, src]
    return full


def crop_alpha(rgba, pad=3):
    ys, xs = np.nonzero(rgba[..., 3] > 8)
    if not len(xs):
        return rgba, (0, 0)
    y0, y1 = max(0, ys.min() - pad), min(rgba.shape[0], ys.max() + pad + 1)
    x0, x1 = max(0, xs.min() - pad), min(rgba.shape[1], xs.max() + pad + 1)
    return rgba[y0:y1, x0:x1], (x0, y0)


def template_play(colour):
    """Scene 7's plain play triangle in another colour, with its position."""
    rgb = cv2.cvtColor(cv2.imread(str(work / f'{TEMPLATE_SCENE * FPS + TEMPLATE_FRAME:03}.png')), cv2.COLOR_BGR2RGB)
    bg = hex_rgb(manifest_scenes()[TEMPLATE_SCENE]['bg'])
    a, b = BUTTON_BAND
    x0, x1 = BUTTON_SLOTS['play']
    rgba, (ox, oy) = crop_alpha(matte(rgb[a:b, x0:x1].astype(np.float32), bg))
    rgba[..., :3] = colour
    return rgba, x0 + ox, a + oy


def scribbled_pause(play, seed=30):
    """Two hand-drawn bars: several jittered strokes in the play button's colour."""
    alpha = play[..., 3].astype(np.float32) / 255
    h, w = alpha.shape
    ys, xs = np.nonzero(alpha > .5)
    colour = np.median(play[alpha > .5][:, :3], axis=0)
    gh = ys.max() - ys.min()
    rng = np.random.default_rng(seed)
    scale = 4
    canvas = np.zeros((h * scale, w * scale), np.uint8)
    bar_w, gap = gh * .24, gh * .3
    x0 = (w - 2 * bar_w - gap) / 2
    for i in range(2):
        left = x0 + i * (bar_w + gap)
        for k in range(5):
            x = left + bar_w * (k + .5) / 5
            points = [(x + rng.normal(0, .8), ys.min() + 2 + gh * j / 6 + rng.normal(0, .6)) for j in range(7)]
            pts = (np.array(points) * scale).astype(np.int32)
            # First approved sample: 14 px at 4×, retaining thin gaps between strokes.
            cv2.polylines(canvas, [pts], False, 255, int(3.5 * scale), cv2.LINE_AA)
    a = cv2.resize(canvas, (w, h), interpolation=cv2.INTER_AREA)
    rgba = np.zeros((h, w, 4), np.uint8)
    rgba[..., :3] = colour
    rgba[..., 3] = a
    return rgba


def filled(mask):
    """The mask with its holes filled (an outlined glyph's whole shape)."""
    m = mask.astype(np.uint8)
    padded = np.pad(m, 1)
    flood = padded.copy()
    cv2.floodFill(flood, None, (0, 0), 1)
    holes = (flood == 0)[1:-1, 1:-1]
    return mask | holes


def hollow_pencil_knob(knob):
    # Scene 30: remove the ruled paper and the static progress stroke. Follow
    # the existing uneven outline, bridging the two intersections with the bar.
    y, x = np.indices(knob.shape[:2])
    ink = np.clip((186.0 - knob[..., 0]) / 184, 0, 1) * (knob[..., 3] / 255)
    ink[(x < 5) | (x > 45)] = 0
    for left, right, top, bottom in [(4, 25, 21, 31), (25, 46, 19, 29)]:
        for row in range(top + 1, bottom):
            t = (row - top) / (bottom - top)
            ink[row, left:right] = (1-t)*ink[top, left:right] + t*ink[bottom, left:right]
    ink[np.hypot(x-25, y-25.5) < 13] = 0
    result = np.zeros_like(knob)
    result[..., 3] = np.rint(np.clip((ink - .08) / .92, 0, 1)*255)
    return result


def pierrot_heart(still):
    # Frame 359: nose, highlight and lower outline at (500, 794).
    nose, highlight, ink = (133, 59, 74), (205, 100, 124), (26, 3, 6)
    h, w = still.shape[:2]
    scale = 8
    path = (rounded_heart_path() - (28, 25.5))*1.06 + (w/2, h/2)
    # Leave the same break over the glint as on the nose. Draw the rim
    # last so its right end overlaps the tip of the tilted highlight.
    gaps = np.flatnonzero((path[:, 0] > 41) & (path[:, 0] < 51.8) & (path[:, 1] < 14))
    path = np.rint(path*scale).astype(np.int32)
    rim = np.vstack([path[gaps[-1]+1:], path[:gaps[0]]])
    mask = np.zeros((h*scale, w*scale), np.uint8)
    cv2.fillPoly(mask, [path], 255)
    cv2.polylines(mask, [path], True, 255, 36)
    rgb = np.full((*mask.shape, 3), nose, np.uint8)
    cv2.line(rgb, (41*scale, 17*scale), (54*scale, 12*scale), highlight, 66)
    cv2.polylines(rgb, [rim], False, ink, 36)
    image = Image.fromarray(np.dstack([rgb, mask]))
    return np.asarray(image.resize((w*2, h*2), Image.Resampling.LANCZOS))


def rounded_heart_path():
    # Follow the original heart with tangent-continuous curves. The small
    # arcs at the cleft and bottom keep both edges of the band rounded.
    points = [(28, 11.2)]
    t = np.linspace(0, 1, 64)[:, None]
    for a, b, end in [
        ((30.7, 11.2), (32.6, 5.7), (39.4, 5.7)),
        ((46.2, 5.7), (50, 11.1), (50, 17.9)),
        ((50, 26.4), (42, 34.5), (32.4, 42.5)),
        ((30.6, 44), (29.5, 44.8), (28, 44.8)),
    ]:
        points.extend((1-t)**3 * points[-1] + 3*(1-t)**2*t*a + 3*(1-t)*t**2*b + t**3*end)
    right = np.array(points)
    return np.vstack([right, (56, 0) + right[::-1] * (-1, 1)])


def strobe_heart(heart, frame):
    """Strobe Last: take both holes, fabric and dark edging from the stocking."""
    h, w = heart.shape[:2]
    scale = 8
    y, x = np.indices((h*scale, w*scale), dtype=np.float32)
    # Place the large opening against the left rim, preserving the smaller
    # opening above it. Keep the source's relative sizes and asymmetry.
    # Stop within the plain fabric before the opposite stocking edge.
    sx = np.minimum(560 + (x/scale - 5)/.37, 650)
    cloth = cv2.remap(frame, sx, 790 + (y/scale - 28)/.37, cv2.INTER_LINEAR)
    edge = tuple(map(int, frame[745, 600, :3]))  # upper rim of the small hole
    center = np.array([28, 25.5])
    path = center + (rounded_heart_path() - center)*1.07
    path = np.rint(path*scale - .5).astype(np.int32)
    mask = np.zeros(x.shape, np.uint8)
    cv2.fillPoly(mask, [path], 255)
    width = round(2.4*scale)
    cv2.polylines(mask, [path], True, 255, width)
    cv2.polylines(cloth, [path], True, edge, width)
    image = Image.fromarray(np.dstack([cloth, mask]))
    return np.asarray(image.resize((w*2, h*2), Image.Resampling.LANCZOS))


def train_ring(heart, frame):
    """1925: wrap the strap ring's metal and two ink rims around the original heart."""
    # Sample the metal and ink inside the right-hand ring of frame 239.
    y, x = np.indices((250, 260))
    r = np.hypot(x - 131.5, y - 125.3)
    crop = frame[600:850, 610:870, :3]
    metal = np.median(crop[abs(r - 78) < 3], axis=0)
    ink = np.median(crop[abs(r - 86) < 1], axis=0)
    path = rounded_heart_path()
    line = np.ones((heart.shape[0]*16, heart.shape[1]*16), np.uint8)
    cv2.polylines(line, [np.rint(path*16 - .5).astype(np.int32)], True, 0, 1)
    distance = cv2.distanceTransform(line, cv2.DIST_L2, cv2.DIST_MASK_PRECISE) / 16
    outer = distance <= 4
    band = distance <= 2.1
    rgb = np.where(band[..., None], metal, ink).astype(np.uint8)
    image = Image.fromarray(np.dstack([rgb, outer.astype(np.uint8)*255]))
    return np.asarray(image.resize((heart.shape[1]*2, heart.shape[0]*2), Image.Resampling.LANCZOS))


def romeo_apple(frame):
    """Cut the apple from frame 209 and continue its rim across the hairline."""
    # Trace the outside of the original fruit, including the short tilted stem.
    points = [(157, 78), (162, 78), (162, 93)]
    t = np.linspace(0, 1, 48)[:, None]
    for a, b, end in [
        ((188, 84), (225, 106), (227, 141)),
        ((228, 175), (214, 201), (190, 211)),
        ((165, 222), (133, 216), (114, 204)),
        ((97, 193), (80, 171), (82, 153)),
        ((84, 119), (98, 87), (125, 88)),
        ((139, 88), (150, 91), (157, 94)),
    ]:
        points.extend((1-t)**3 * points[-1] + 3*(1-t)**2*t*a + 3*(1-t)*t**2*b + t**3*end)
    origin = np.array([76, 75])
    mask = np.zeros((144*4, 158*4), np.uint8)
    cv2.fillPoly(mask, [np.rint((points - origin)*4).astype(np.int32)], 255)
    rgb = frame[685:829, 266:424, :3].copy()
    # Only the lower arc is obscured. Match its width and colour to the visible rim.
    edge = np.median(rgb[109:114, 20:22], axis=(0, 1))
    inner = cv2.erode(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (43, 43)))
    rim = cv2.resize(mask - inner, (158, 144), interpolation=cv2.INTER_AREA) / 255
    y, x = np.indices(rim.shape)
    mix = (rim * np.clip((y-121)/7, 0, 1) * np.clip((42-abs(x-79))/9, 0, 1))[..., None]
    rgb = np.rint(rgb*(1-mix) + edge*mix).astype(np.uint8)
    return np.dstack([rgb, cv2.resize(mask, (158, 144), interpolation=cv2.INTER_AREA)])


def outlined_heart(img, colour):
    result = img.copy()
    outline = img[..., 3] > 128
    hole = filled(outline) & ~outline
    inside = cv2.dilate(hole.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    alpha = img[inside, 3:4] / 255
    result[inside, :3] = np.rint(img[inside, :3] * alpha + (1-alpha) * colour)
    result[inside, 3] = 255
    return result


def signed_distance(shape):
    """Distance to the shape's edge: positive inside, negative outside."""
    m = shape.astype(np.uint8)
    inside = cv2.distanceTransform(m, cv2.DIST_L2, 5)
    outside = cv2.distanceTransform(1 - m, cv2.DIST_L2, 5)
    return np.where(shape, inside - .5, -outside + .5)


def pause_from(play):
    """A pause button styled like the play button.

    The play triangle's left side is vertical, so a horizontal walk into it
    from the left gives a clean profile of its layers (glow or blur outside,
    outline strokes, a hollow or filled centre) by depth. Two bars are painted
    with that profile by their own depth. Row-wise alpha changes (scanline
    stripes) are carried over too.
    """
    alpha = play[..., 3].astype(np.float32) / 255
    h, w = alpha.shape
    # The glyph itself is (nearly) opaque; a glow around it is not.
    shape = filled(alpha > .85 * alpha.max())
    ys, xs = np.nonzero(shape)
    gh = ys.max() - ys.min() + 1
    mid = (ys.min() + ys.max()) / 2
    rows = [y for y in range(int(mid - gh * .15), int(mid + gh * .15) + 1) if shape[y].any()]
    edges = {y: int(np.argmax(shape[y])) for y in rows}
    reach = int(min(gh * .25, max(shape[y].sum() for y in rows) * .45))
    depths = np.arange(-12, reach + 1)
    colour = np.zeros((len(depths), 3), np.float32)
    level = np.zeros(len(depths), np.float32)
    for k, d in enumerate(depths):
        px = [(y, edges[y] + d) for y in rows if 0 <= edges[y] + d < w]
        if not px:
            level[k] = 0
            colour[k] = colour[k - 1] if k else 0
            continue
        a = np.array([alpha[y, x] for y, x in px])
        c = np.array([play[y, x, :3] for y, x in px], np.float32)
        level[k] = a.mean()
        colour[k] = (c * a[:, None]).sum(axis=0) / a.sum() if a.sum() > .05 else (colour[k - 1] if k else c.mean(axis=0))
    # Nothing beyond the sampled glow: pixels further out than the profile are clear.
    level[0] = 0
    # Fill colours of the faint outer depths from the first solid one (no grey fringe).
    first = int(np.argmax(level > .5))
    colour[:first] = colour[first]
    # Signed depth of every pixel centre in two bars (axis-aligned, so exact).
    bar_w, gap = gh * .3, gh * .26
    x0 = (w - 2 * bar_w - gap) / 2
    top, bottom = ys.min() + gh * .03, ys.max() + 1 - gh * .03
    yy, xx = np.mgrid[:h, :w].astype(np.float32) + .5
    depth = np.full((h, w), -99, np.float32)
    for i in range(2):
        left = x0 + i * (bar_w + gap)
        right = left + bar_w
        inside = np.minimum.reduce([xx - left, right - xx, yy - top, bottom - yy])
        dx = np.maximum.reduce([left - xx, np.zeros_like(xx), xx - right])
        dy = np.maximum.reduce([top - yy, np.zeros_like(yy), yy - bottom])
        d = np.where(inside > 0, inside, -np.hypot(dx, dy))
        depth = np.maximum(depth, d)
    # Profile index: depth 0 is the first opaque column, whose centre is half a pixel in.
    t = np.clip(depth - .5, depths[0], depths[-1]) - depths[0]
    k0 = np.floor(t).astype(int)
    k1 = np.minimum(k0 + 1, len(depths) - 1)
    f = (t - k0)[..., None]
    rgba = np.zeros((h, w, 4), np.float32)
    rgba[..., :3] = colour[k0] * (1 - f) + colour[k1] * f
    rgba[..., 3] = (level[k0] * (1 - f[..., 0]) + level[k1] * f[..., 0]) * 255
    # Scanlines: rows of the play button's inside that are darker or fainter than the rest.
    core = cv2.erode(shape.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    if level[-1] > .5 and core.sum() > 20:
        light = play[..., :3].astype(np.float32).mean(axis=2) * alpha
        rows = np.array([light[y][core[y]].mean() if core[y].sum() > 2 else np.nan for y in range(h)])
        typical = np.nanpercentile(rows, 80)
        # Stripes alternate within a few rows; a shape's own changes are gradual.
        valid = ~np.isnan(rows)
        smooth = np.convolve(np.nan_to_num(rows, nan=typical), np.ones(7) / 7, 'same')
        ripple = np.std((rows - smooth)[valid]) if valid.sum() > 10 else 0
        if typical > 60 and ripple / typical > .06:
            factor = np.clip(np.nan_to_num(rows / typical, nan=1), 0, 1)[:, None]
            # Darker rows of a light glyph: scale its colour towards the page shown through.
            rgba[..., :3] *= factor[..., None] if factor.ndim == 1 else factor[..., None]
    return np.clip(rgba, 0, 255).round().astype(np.uint8)


RECOIL_FROM = 14


def recoil_sway(s, first):
    """Horizontal pan of the cover per frame, from `first` to the hold frame 29, in
    design px relative to frame `first` (phase correlation of consecutive frames)."""
    def cover(t):
        g = cv2.imread(str(root / '.work' / f'{s * 30 + t:03}.png'), cv2.IMREAD_GRAYSCALE)
        return g[COVER_Y:COVER_Y + COVER_W, COVER_X:COVER_X + COVER_W].astype('float32')
    sway, x, prev = [0.0], 0.0, cover(first)
    for t in range(first + 1, 30):
        g = cover(t)
        x += cv2.phaseCorrelate(prev, g)[0][0]
        sway.append(round(x, 1))
        prev = g
    return {'from': first, 'sway': sway}


def tool_icons(s, frame, hidden, stack, bgmap, y0):
    """Playlist / like / add icons. Animated ones (a hand-drawn wobble, a glitch)
    also get all 30 frames side by side. Icons the artwork hides are
    left out (the player draws its own)."""
    a, b = TOOL_BAND
    rows = slice(a - y0, b - y0)
    tools = {}
    for name, (x0, x1) in TOOL_SLOTS.items():
        cols = slice(x0, x1)
        region, hid, bg = frame[rows, cols], hidden[rows, cols], bgmap[rows, cols]
        diff = np.abs(region - bg).max(axis=2)
        diff[hid] = 0
        ink = (diff > 30).astype(np.uint8)
        if ink.sum() < 30:
            continue
        # The icon's own pixels: the biggest blob and what lies close to it
        # (a dashed outline's dashes); specks of artwork further off are dropped.
        n, labels, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(ink, np.ones((15, 15), np.uint8)))
        main = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        keep = (labels == main) & (ink > 0)
        stray = ink.astype(bool) & ~keep
        ys, xs = np.nonzero(keep)
        top, bottom, left, right = ys.min(), ys.max(), xs.min(), xs.max()
        if bottom - top > 75 or right - left > 80 or max(bottom - top, right - left) < 30:
            continue
        box_hidden = hid[max(0, top - 3):bottom + 4, max(0, left - 3):right + 4]
        if box_hidden.mean() > .03:
            continue
        # Frames: aligned, artwork pixels from the median.
        frames = []
        for t in range(len(stack)):
            f = stack[t][rows, cols]
            frames.append(np.where(np.isnan(f), region, f))
        moving = [np.mean(np.abs(f - region).max(axis=2)[top:bottom + 1, left:right + 1] > 60) for f in frames]
        animated = len(frames) == FPS and max(moving) > .05 and s not in STILL_ICONS
        pad = 8 if animated else 3
        y_a, y_b = max(0, top - pad), min(region.shape[0], bottom + pad + 1)
        x_a, x_b = max(0, left - pad), min(region.shape[1], right + pad + 1)
        crop = np.s_[y_a:y_b, x_a:x_b]

        def cut(img, cropped=False):
            rgba = matte(img if cropped else img[crop], bg[crop])
            rgba[hid[crop] | cv2.dilate(stray.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)[crop]] = 0
            return rgba
        if animated:
            still = cut(region)
        else:
            still = cut(sharpest(stack, frame, slice(rows.start + y_a, rows.start + y_b), slice(x0 + x_a, x0 + x_b)), True)
        info = {'x': x0 + x_a - COVER_X, 'y': a + y_a - COVER_Y, 'w': x_b - x_a, 'h': y_b - y_a}
        images = {'': still}
        if animated:
            images['-anim'] = np.hstack([cut(f) for f in frames])
            info['frames'] = FPS
        if name == 'heart':
            # Liked: the icon filled in with its own colour; an icon that is
            # already solid is tinted instead (info['liked'] = 'tint').
            alpha = still[..., 3] > 128
            solid = filled(alpha)
            if s == 1:
                info['liked'] = 'vanish'
            elif s == 2:
                from love_war import THREAD
                info['liked'] = 'fill'
                on = still.copy()
                on[..., :3] = THREAD
                images['-on'] = on
            elif s == 11:
                info['liked'] = 'fill'
                images['-on'] = pierrot_heart(still)
            elif s == 13:
                # Tell Your World: one white silhouette, not a separate inset fill.
                # Smooth only the outer contour at 4×; the centre stays opaque.
                info['liked'] = 'fill'
                mask = cv2.resize(solid.astype(np.float32), None, fx=4, fy=4, interpolation=cv2.INTER_LINEAR)
                edge = cv2.GaussianBlur(mask, (0, 0), 6)
                on = np.full((*mask.shape, 4), 255, np.uint8)
                on[..., 3] = np.clip((edge - .42) / .16 * 255, 0, 255).astype(np.uint8)
                images['-on'] = on
            elif s == 37:
                # 匿名M: the original censor square covers an outline heart until liked.
                info['liked'] = 'censor'
            elif s == 35:
                # ヴァンパイア: the red inside the heart is drained from the top down (CSS clip),
                # the two bite marks stay. Layers: the video's heart (white, bite holes), the red
                # inside ('-blood') and the two marks ('-dots') on top.
                info['liked'] = 'drain'
                a_ = still.astype(np.float32)
                closed = cv2.morphologyEx((still[..., 3] > 128).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
                dist = cv2.distanceTransform(filled(closed > 0).astype(np.uint8), cv2.DIST_L2, 5)
                mark = np.maximum(1 - a_[..., 3] / 255, np.clip((235 - a_[..., :3].min(axis=2)) / 100, 0, 1)) * np.clip(dist - 3, 0, 1)
                # Keep only the two bite marks (the video has a stray speck near the notch).
                n_, lab, stats_, _ = cv2.connectedComponentsWithStats((mark > .05).astype(np.uint8))
                keep = 1 + np.argsort(stats_[1:, cv2.CC_STAT_AREA])[-2:]
                mark = mark * np.isin(lab, keep)
                dots = np.zeros(still.shape, np.uint8)
                dots[..., :3] = (176, 0, 24)
                dots[..., 3] = (mark * 255).astype(np.uint8)
                # Trace one half of the 52×47 heart, then mirror it. Tangents meet
                # horizontally at the cleft and tip. Keep both edges at 4× for HiDPI.
                t = np.linspace(0, 1, 128)[:, None]
                weights = np.hstack([(1-t)**3, 3*t*(1-t)**2, 3*t*t*(1-t), t**3])
                half = np.vstack([
                    weights @ [(26, 10), (28.5, 10), (30, 3.5), (38, 3.5)],
                    weights @ [(38, 3.5), (45, 3.5), (49, 9), (49, 16)],
                    weights @ [(49, 16), (49, 26), (38, 35), (28, 42)],
                    weights @ [(28, 42), (27, 42.7), (26.7, 43), (26, 43)],
                ])
                contour = np.vstack([half, (52, 0) + half[::-1] * (-1, 1)])
                h, w = still.shape[:2]
                scale = 16
                mask = np.zeros((h * scale, w * scale), np.uint8)
                cv2.fillPoly(mask, [np.rint(contour * scale - .5).astype(np.int32)], 255)
                depth = cv2.distanceTransform(mask, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
                def layer(rgb, alpha):
                    rgba = np.empty((h * 4, w * 4, 4), np.uint8)
                    rgba[..., :3] = rgb
                    rgba[..., 3] = cv2.resize(alpha, (w * 4, h * 4), interpolation=cv2.INTER_AREA)
                    return rgba
                white = layer((254, 252, 251), mask)
                blood = layer((230, 0, 18), (depth > 3.6 * scale).astype(np.uint8) * 255)
                images[''] = white
                images['-dots'] = dots
                images['-blood'] = blood
            elif s in (21, 36):
                # Keep the original solid icon when liked. Trace its orientation as-is
                # (神っぽいな is upside down) and retain the original ink colour.
                info['liked'] = 'fill'
                images['-on'] = still
                h, w = still.shape[:2]
                coverage = still[..., 3].astype(float)
                if s == 21:
                    coverage *= still[..., 1] / 255
                mask = cv2.resize(coverage, (w*8, h*8), interpolation=cv2.INTER_CUBIC)
                shape = cv2.GaussianBlur(mask, (0, 0), 12) > 115
                depth = cv2.distanceTransform(shape.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
                ring = ((depth > 0) & (depth <= 8*3.8)).astype(np.uint8)*255
                outline = np.empty((h*4, w*4, 4), np.uint8)
                outline[..., :3] = (88, 244, 255) if s == 21 else (0, 0, 0)
                outline[..., 3] = cv2.resize(ring, (w*4, h*4), interpolation=cv2.INTER_AREA)
                images[''] = outline
            elif s in (32, 38):
                # Smooth the original silhouette before tracing a constant-width ring.
                info['liked'] = 'fillin'
                h, w = still.shape[:2]
                k = 16
                alpha_hi = cv2.resize(still[..., 3].astype(np.float32), (w*k, h*k), interpolation=cv2.INTER_CUBIC)
                alpha_hi = cv2.GaussianBlur((alpha_hi + alpha_hi[:, ::-1]) * .5, (0, 0), 2.1*k)
                depth = cv2.distanceTransform((alpha_hi > 127).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
                ring = ((depth > 0) & (depth <= 3.8*k)).astype(np.uint8) * 255
                off = np.empty((h*4, w*4, 4), np.uint8)
                off[..., 3] = cv2.resize(ring, (w*4, h*4), interpolation=cv2.INTER_AREA)
                images['-off'] = off
                if s == 38:
                    # HERO: cyan from the adjacent list and plus icons. Keep the pink original.
                    off[..., :3] = (44, 205, 255)
                else:
                    # 少女レイ: sample the blue gradient away from the compressed edges.
                    rows = np.flatnonzero((still[..., 3] > 250).sum(axis=1) >= 5)
                    colors = np.array([np.median(row[row[:, 3] > 250, :3], axis=0) for row in still[rows]])
                    gradient = np.column_stack([np.interp((np.arange(h*4)+.5)/4-.5, rows, c) for c in colors.T])
                    off[..., :3] = gradient[:, None, :]
                    # Fade in only the interior, avoiding a double edge over the outline.
                    on = off.copy()
                    on[..., 3] = cv2.resize((depth > 2*k).astype(np.uint8) * 255, (w*4, h*4), interpolation=cv2.INTER_AREA)
                    images[''] = on
            elif s in HOLLOW:
                # Not liked: only the outline, the inside is the page colour; liking fills it in
                # as in the video (CSS cross-fade). The outline's thickness is measured per scene.
                info['liked'] = 'fillin'
                closed = cv2.morphologyEx((still[..., 3] > 128).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
                dist = cv2.distanceTransform(filled(closed > 0).astype(np.uint8), cv2.DIST_L2, 5)
                inner = np.clip((dist - HOLLOW[s]) / 1.2, 0, 1)
                off = still.copy()
                off[..., 3] = (still[..., 3] * (1 - inner)).astype(np.uint8)
                images['-off'] = off
            elif s == 8:
                # マトリョシカ: the video's heart is an outline with diagonal stripes. Not liked,
                # the inside is plain white; liking brings the stripes in (CSS cross-fade).
                info['liked'] = 'stripes'
                cw = still.shape[1]
                for key in ('', '-anim'):
                    if key not in images:
                        continue
                    sheet_ = images[key].copy()
                    for k in range(sheet_.shape[1] // cw):
                        cell = sheet_[:, k * cw:(k + 1) * cw].astype(np.float32)
                        closed = cv2.morphologyEx((cell[..., 3] > 128).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
                        dist = cv2.distanceTransform(filled(closed > 0).astype(np.uint8), cv2.DIST_L2, 5)
                        # A clean ring: the outline is drawn black with an even width and a smooth
                        # inner edge (the stripes met the hand-drawn outline in lumps), white inside.
                        inner = np.clip((dist - 4.4) / 1.2, 0, 1)[..., None]
                        black = np.median(cell[(cell[..., 3] > 200) & (cell[..., :3].mean(axis=2) < 60)][:, :3], axis=0)
                        cell[..., :3] = black * (1 - inner) + 255 * inner
                        cell[..., 3] = np.maximum(cell[..., 3], inner[..., 0] * 255)
                        sheet_[:, k * cw:(k + 1) * cw] = np.clip(cell, 0, 255).astype(np.uint8)
                    images['-off' + key] = sheet_
            elif s == 23:
                # Liked: a solid heart, pink on the left shading to purple on the right,
                # with more of the heart pink. The outline's soft glow edge is kept.
                info['liked'] = 'fill'
                h, w = still.shape[:2]
                # Size: the bright stroke's outer edge only, not the faint glow around it,
                # so the solid heart is no bigger than the outline it replaces.
                bright = (still[..., 3] >= 230) & (still[..., :3].max(axis=2) > 150)
                hard = filled(bright).astype(np.float32) * 255
                # Rounded corners (blur) plus the outline's fuzzy glow around the solid shape.
                rounded = cv2.GaussianBlur(hard, (0, 0), 1.3)
                glow = cv2.GaussianBlur(hard, (0, 0), 2.6) * .8
                edge = np.maximum.reduce([still[..., 3].astype(np.float32), rounded, glow])
                xs = (np.arange(w) + .5) / w
                t = np.clip((xs - .42) / .5, 0, 1)         # pink for the left ~40%, then shading to purple
                t = t * t * (3 - 2 * t)
                # The colours of this scene's progress bar: the played part, then the unplayed part.
                pink, purple = np.array([242, 52, 244], np.float32), np.array([129, 32, 243], np.float32)
                row = pink[None] * (1 - t[:, None]) + purple[None] * t[:, None]
                on = np.zeros_like(still)
                on[..., :3] = np.broadcast_to(row[None], (h, w, 3)).astype(np.uint8)
                on[..., 3] = np.clip(edge, 0, 255).astype(np.uint8)
                images['-on'] = on
            elif s == 17:
                # Liked: sea water in the card's blue rises inside the heart (CSS). This is
                # the mask of the inside of the outline.
                info['liked'] = 'water'
                luma = still[..., :3].astype(np.float32).mean(axis=2)
                line = (still[..., 3] > 128) & (luma < 200)
                inside = filled(line) & ~line
                mask = np.zeros_like(still)
                mask[..., :3] = 255
                mask[..., 3] = cv2.GaussianBlur(inside.astype(np.float32) * 255, (0, 0), .5).astype(np.uint8)
                images['-fill'] = mask
            elif s == 34:
                from darling_heart import FRAMES, MS, drip_sheet
                info.update(liked='scribble', scribbleFrames=FRAMES, scribbleMs=MS)
                images['-scribble'] = drip_sheet(still)
            elif s == 3:
                from disappear_heart import FRAMES, MS, disappear_sheet
                info.update(liked='scribble', scribbleFrames=FRAMES, scribbleMs=MS)
                images['-scribble'] = disappear_sheet(still)
            elif s == 19:
                from crack_heart import FRAMES, MS, crack_sheet
                info.update(liked='scribble', scribbleFrames=FRAMES, scribbleMs=MS, replayCover=True)
                images['-scribble'] = crack_sheet(still)
                images[''] = images['-scribble'][:, :still.shape[1]]
            elif s == 20:
                from stitch_heart import FRAMES, draw_sheet
                sheet_, pad, width = draw_sheet(still)
                info.update(liked='scribble', scribbleFrames=FRAMES, x=info['x'] - pad, w=width)
                images['-scribble'] = sheet_
                images[''] = sheet_[:, :width]
            elif s == 24:
                # The video's white heart; liked, it fades to the 'off' image: the black line
                # alone, with the background showing through.
                info['liked'] = 'reveal'
                rgb = still[..., :3].astype(np.float32)
                luma = rgb.mean(axis=2)
                dark = (still[..., 3] > 128) & (luma < 110)
                inside = filled(dark) & ~dark
                # Before the like only the black line exists: every pixel becomes the line's
                # colour with its darkness as opacity, so no white or pink fringe is left.
                # The liked image keeps the original, white surroundings included.
                off = still.copy()
                off[..., :3] = (28, 24, 23)
                off[..., 3] = (np.clip((200 - luma) / 160, 0, 1) * still[..., 3]).astype(np.uint8)
                images['-off'] = off
            elif s == 26:
                # The heart sits on plain artwork: liked = it disappears (CSS fade).
                info['liked'] = 'vanish'
            elif s == 27:
                # 愛: split along the ink boundaries of the 59 × 54 source glyph.
                # The upper strokes dip around the dot at the centre of 心.
                info['liked'] = 'kanji'
                # Overlap shared ink at 冖 and 夂 so neither loses its tips when
                # the layers separate. Keep the four strokes of 心 independent.
                def layer_from(*contours):
                    mask = np.zeros((54 * 6, 59 * 6), np.uint8)
                    for contour in contours:
                        cv2.fillPoly(mask, [np.rint(np.array(contour) * 6).astype('int32')], 255)
                    mask = cv2.GaussianBlur(mask, (0, 0), 2.5)
                    layer = still.copy()
                    layer[..., 3] = np.minimum(still[..., 3], cv2.resize(mask, (59, 54), interpolation=cv2.INTER_AREA))
                    return layer

                images['-top'] = layer_from([(0,0),(59,0),(59,22),(53,21),(44,25),(47,19),
                                             (14,19),(11,25),(6,27),(0,26)])
                images['-core'] = layer_from(
                    [(10,26),(16,22),(17,21),(17,26),(15,30),(10,31),(8,29)],
                    [(20,20),(25,21),(25,26),(27,27),(35,27),(37,23),(40,28),(38,31),
                     (24,31),(21,30),(20,28)],
                    [(26,19),(30,19),(34,21),(34,24),(31,25),(28,22)],
                    [(39,21),(43,21),(48,23),(50,27),(48,30),(44,30),(42,25)])
                images['-bottom'] = layer_from([(0,54),(0,34),(19,33),(22,28),(30,30),(27,34),
                                                (35,34),(39,31),(46,35),(59,35),(59,54)])
            elif s == 29:
                # Hit by a bullet: the player recoils, replays the scope's swing and
                # sways with it, then blood soaks down the heart (CSS).
                info.update(liked='bleed', recoil=recoil_sway(s, RECOIL_FROM))
            elif s == 30:
                from scribble_heart import FRAMES, scribble_sheet
                info.update(liked='scribble', scribbleFrames=FRAMES)
                images['-scribble'] = scribble_sheet(still)
            elif (solid & ~alpha).sum() > .3 * solid.sum():
                info['liked'] = 'fill'
                colour = np.median(still[still[..., 3] >= 250][:, :3], axis=0)
                for key in list(images):
                    img = images[key]
                    w = still.shape[1]
                    on = img.copy()
                    for i in range(img.shape[1] // w):
                        part = on[:, i * w:(i + 1) * w]
                        a_ = part[..., 3] > 128
                        hole = filled(a_) & ~a_
                        part[hole, :3] = colour
                        part[hole, 3] = 255
                    if s == 6:
                        with Image.open(work / '209.png') as source:
                            on = romeo_apple(np.asarray(source))
                    if s == 7:
                        with Image.open(work / '239.png') as source:
                            on = train_ring(img, np.asarray(source))
                    if s == 10:
                        with Image.open(work / '329.png') as source:
                            on = strobe_heart(img, np.asarray(source))
                    if s in (16, 33):
                        # Behind the original stroke: falling petal or orange outfit.
                        on = outlined_heart(img, (252, 245, 232) if s == 16 else (218, 72, 7))
                    if s == 0:
                        # Solid hair colour sampled from scene 00's resting frame.
                        on[..., :3] = (101, 203, 219)
                        inside = cv2.erode(on[..., 3], np.ones((5, 5), np.uint8)) > 128
                        on[inside, 3] = 255
                    images[key + '-on'] = on
            else:
                info['liked'] = 'tint'
                if s == 22:
                    # 愛して愛して愛して: liked = the dark red of the scene's other controls
                    # (the play button / played line), not the generic pink.
                    info['tintColor'] = '#db0125'
        for key, img in images.items():
            save(img, f'{s:02}-{name}{key}.webp')
        tools[name] = info
    return tools


def motion_strips(s, stack, info, bg):
    """Scene 25: keep each control's original lighting in sync with the cover.
    Vertical sheets contain one cell per source frame, with the slide removed.
    """
    def sheet(name, cells):
        save(np.vstack(cells), f'{s:02}-{name}-loop.webp')

    for name, box in {**info['tools'], **info['buttons']}.items():
        if name == 'pause':
            continue
        x, y = int(box['x']) + COVER_X, int(box['y']) + COVER_Y - TOP
        w, h = int(box['w']), int(box['h'])
        cells = [matte(f[y:y+h, x:x+w], bg) for f in stack]
        sheet(name, cells)
        if name == 'heart':
            for cell in cells:
                # Liked: the whole heart becomes one solid piece. Its colour is the outline's
                # colour smoothed over the shape, so the inside continues the light running
                # round the edge and there is no seam between outline and fill.
                core = (cell[..., 3] >= 250).astype(np.float32)
                # Dark antialiasing pixels at the notch tip aren't outline colour.
                blue = cell[..., 2].astype(np.float32)
                core[blue < .7 * np.median(blue[core > 0])] = 0
                # Threshold high enough that the tip of the notch keeps the inside sealed.
                hard = filled(cell[..., 3] > 110).astype(np.uint8)
                full = cv2.dilate(hard, np.ones((3, 3), np.uint8)) > 0
                inside = cv2.erode(hard, np.ones((3, 3), np.uint8)) > 0
                rgb = cell[..., :3].astype(np.float32)
                field = cv2.GaussianBlur(rgb * core[..., None], (0, 0), 9) / np.maximum(
                    cv2.GaussianBlur(core, (0, 0), 9), 1e-3)[..., None]
                cell[full, :3] = np.clip(field[full], 0, 255).astype(np.uint8)
                cell[inside, 3] = 255
            sheet('heart-on', cells)
        if name == 'play':
            # Pause isn't in the source. Transfer each row of the lit triangle
            # onto the two existing pause strokes, preserving their alpha.
            pause = np.array(Image.open(out / f'{s:02}-pause.webp').convert('RGBA'))
            pauses = []
            for cell in cells:
                p = pause.copy()
                for row, target in zip(cell, p):
                    ink = row[row[:, 3] > 180, :3]
                    if len(ink):
                        target[:, :3] = cv2.resize(ink[None], (w, 1))[0]
                pauses.append(p)
            sheet('pause', pauses)

    k, strip = info['knob'], info['strip']
    x, y = int(k['left']), int(k['top']) + COVER_Y - TOP
    top = int(strip['y']) + COVER_Y - TOP
    yy, xx = np.mgrid[:k['h'], :k['w']]
    alpha = np.clip(k['r'] + .5 - np.hypot(xx + x - k['x'], yy + k['top'] - k['y']), 0, 1)
    lines, knobs = [], []
    for f in stack:
        bar = f[top:top+strip['h'], BAR_X0:BAR_X1].copy()
        # Remove the video's fixed 0:39 knob. Both sides share the same light.
        # The source knob also eases independently of the horizontal slide.
        tall = np.flatnonzero((bar[:, :, 2] > 48).sum(axis=0) > 20)
        left = int(round((tall[0] + tall[-1]) / 2 - (k['x'] - x)))
        right = left + k['w']
        weight = np.linspace(0, 1, right-left+2)[1:-1, None]
        bar[:, left:right] = bar[:, left-1:left] * (1-weight) + bar[:, right:right+1] * weight
        lines.append(matte(bar, bg))
        rgb = f[y:y+k['h'], BAR_X0+left:BAR_X0+right]
        knobs.append(np.dstack([rgb, alpha * 255]).round().astype(np.uint8))
    sheet('line', lines)
    sheet('knob', knobs)
    info['offsets'] = [COVER_X - left for left in SLIDE]


def build(s, scene):
    frame, hidden, stack = median_frame(s)
    y0 = TOP
    bgmap = page(s, frame, hidden, scene)
    frame = np.where(hidden[..., None], bgmap, frame)
    diff = np.abs(frame - bgmap).max(axis=2)
    diff[hidden] = 0
    bar = find_bar(diff, y0)
    cx, cy, r = find_knob(diff, y0, bar)
    info = {'bar': round(bar - COVER_Y, 1), 'knob': {'x': round(cx - COVER_X, 1), 'y': round(cy - COVER_Y, 1), 'r': round(float(r), 1)}}

    # Line strips: the whole bar width, with the knob blanked out.
    top = bar - HALF
    rows = slice(top - y0, bar + HALF + 1 - y0)
    source = sharpest(stack, frame, rows, slice(BAR_X0, BAR_X1)) if s in WAVY else frame[rows, BAR_X0:BAR_X1]
    strip = matte(source, bgmap[rows, BAR_X0:BAR_X1])
    covered = hidden[rows, BAR_X0:BAR_X1].any(axis=0)
    line = strip[..., 3].astype(np.float32).max(axis=0)
    # Gaps between the knob and the line (scenes 13, 21): the knob carries a ring
    # of page colour that wide, so the line stops short of it at any position.
    lx, rx = int(np.floor(cx - BAR_X0 - r)), int(np.ceil(cx - BAR_X0 + r))
    typical = np.percentile(line[~covered], 60) if (~covered).any() else 255
    patterned = period(strip[:, rx + 4:][:, ~covered[rx + 4:]]) > 0

    def gap(x, step):
        n = 0
        while 0 <= x < COVER_W and line[x] < .35 * typical and not covered[x] and n < 30:
            x, n = x + step, n + 1
        return n
    ring = 0 if patterned else min(gap(lx - 2, -1), gap(rx + 2, 1))
    ring = ring if ring >= 3 else 0
    info['knob']['ring'] = ring
    # Clean samples of each part: away from the knob, its ring and the line's
    # anti-aliased ends next to them.
    d1 = max(1, lx - 2 - ring - 2)
    r0 = min(COVER_W - 2, rx + 2 + ring + 2)
    # A buffered stretch right after the knob (scene 37): a sharp colour change
    # within the first 200 px of the unplayed part.
    buffer_end = 0
    colours = (strip[..., :3].astype(np.float32) * strip[..., 3:]).sum(axis=0) / np.maximum(strip[..., 3:].astype(np.float32).sum(axis=0), 1)
    wavy = s in WAVY or is_detailed(strip[:, rx + 4:][:, ~covered[rx + 4:]])
    if not patterned and not wavy:
        def jump(x):
            a, b = slice(x - 10, x), slice(x + 3, x + 13)
            if covered[a].any() or covered[b].any() or min(line[a].min(), line[b].min()) < .5 * typical:
                return 0
            ca, cb = colours[a], colours[b]
            # Both sides steady, and different from each other.
            if max(ca.std(axis=0).max(), cb.std(axis=0).max()) > 6:
                return 0
            return np.abs(ca.mean(axis=0) - cb.mean(axis=0)).max()
        jumps = [jump(x) for x in range(r0 + 10, min(r0 + 200, COVER_W - 14))]
        if jumps and max(jumps) > 20:
            buffer_end = r0 + 10 + int(np.argmax(jumps)) + 1
        # Dropouts inside the unplayed line (scene 21's glitch cuts it short):
        # filled like covered columns, when the line goes on after them.
        after = np.nonzero(line > .5 * typical)[0]
        if len(after):
            covered = covered | ((line < .35 * typical) & (np.arange(COVER_W) > r0) & (np.arange(COVER_W) < after.max()))
    if s in HIDDEN_KNOB or covered[:max(1, d1)].mean() > .5:
        # The artwork hides the played part in every frame (scene 14): the rest
        # line's shape in the scene's ink.
        done = extend(strip, r0, COVER_W, COVER_W, left=True, covered=covered, plain_fill=True)
        done[..., :3] = hex_rgb(scene['ink'])
    else:
        done = extend(strip, 0, d1, COVER_W, left=False, covered=covered, plain_fill=s not in WAVY, wavy=s in WAVY)
    if buffer_end:
        before = extend(strip, r0, buffer_end - 2, COVER_W, left=True, covered=covered, plain_fill=True)
        after = extend(strip, r0, buffer_end - 2, COVER_W, left=False, covered=covered, plain_fill=True)
        buffered = np.where((np.arange(COVER_W) < r0)[None, :, None], before, after)
        save(buffered, f'{s:02}-buffer.webp')
        info['buffer'] = buffer_end - 1 - rx
        r0 = buffer_end + 2
    else:
        info.pop('buffer', None)
    rest = extend(strip, r0, COVER_W, COVER_W, left=True, covered=covered, wavy=s in WAVY)
    if not patterned and not wavy:
        # An unplayed line runs to the bar's end; a glitch that cuts it short
        # (scene 21) continues with its last steady column.
        strong = np.nonzero(rest[..., 3].max(axis=0) > .5 * typical)[0]
        if len(strong) and strong.max() < COVER_W - 8:
            last = strong.max() - 3
            rest[:, last:] = rest[:, last:last + 1]
    if s in DASHED:
        # The video hides the first part of the unplayed line behind the played line and the
        # knob. Its dashes are periodic, so continue them to the left from the first visible one.
        white = (rest[..., :3].astype(np.float32).mean(axis=2) * rest[..., 3] / 255 > 200).any(axis=0)
        starts = [x for x in range(1, COVER_W) if white[x] and not white[x - 1]]
        dash = int(np.median(np.diff(starts)))
        first = starts[0]
        for x in range(first):
            rest[:, x] = rest[:, x + dash * -(-(first - x) // dash)]
    if s in SAME_LINE:
        # Close the single transparent column at the join of the two samples.
        if s == 30 and rest[:, 126, 3].max() < 128:
            rest[:, 126] = rest[:, 125]
        done = rest.copy()
    if s == 14:
        # ODDS&ENDS: the tip of a hair lock (and its shadow) touches the line near the
        # right end; repeat a clean column of the line over it.
        for part in (done, rest):
            part[:, 662:700] = part[:, 640:641]
    # Faint haze left by the page's own shading is not part of a line.
    for part in (done, rest):
        part[part[..., 3] < 20] = 0
    save(done, f'{s:02}-done.webp')
    save(rest, f'{s:02}-rest.webp')
    info['strip'] = {'y': top - COVER_Y, 'h': 2 * HALF + 1}

    kr = int(np.ceil(r)) + 3 + ring
    # Knob, cut with the line under it removed: the line rows at the knob's
    # edges are replaced by the knob-free strip so only the knob remains.
    kx0, ky0 = int(cx - kr - 2), int(cy - kr - 2)
    knob_region = frame[ky0 - y0:ky0 + 2 * kr + 5 - y0, kx0:kx0 + 2 * kr + 5]
    kb = bgmap[ky0 - y0:ky0 + 2 * kr + 5 - y0, kx0:kx0 + 2 * kr + 5]
    knob = matte(knob_region, kb)
    # Inside its outline the knob is opaque in the frame's colours (a white or
    # page-coloured centre must hide the line); outside it keeps only its glow.
    yy, xx = np.mgrid[:knob.shape[0], :knob.shape[1]]
    dist = np.sqrt((yy - (cy - ky0)) ** 2 + (xx - (cx - kx0)) ** 2)
    disc = np.clip(r + .5 - dist, 0, 1)
    glow = np.where(dist > r + 1.5, knob[..., 3] * (diff[ky0 - y0:ky0 + 2 * kr + 5 - y0, kx0:kx0 + 2 * kr + 5] < 90), 0)
    knob[..., :3] = np.where(disc[..., None] > 0, knob_region.round().astype(np.uint8), knob[..., :3])
    knob[..., 3] = np.maximum(disc * 255, glow).round().astype(np.uint8)
    if ring:
        around = np.clip(r + ring + .5 - dist, 0, 1) * (disc < 1)
        page_colour = kb.round().astype(np.uint8)
        knob[..., :3] = np.where(around[..., None] > 0, page_colour, knob[..., :3])
        knob[..., 3] = np.maximum(knob[..., 3], (around * 255).round().astype(np.uint8))
    if s in HIDDEN_KNOB:
        r = 17.0
        disc = np.clip(r + .5 - dist, 0, 1)
        knob[..., :3] = hex_rgb(scene['ink'])
        knob[..., 3] = (disc * 255).round().astype(np.uint8)
    if s == 30:
        knob = hollow_pencil_knob(knob)
    save(knob, f'{s:02}-knob.webp')
    info['knob'].update({'left': kx0 - COVER_X, 'top': ky0 - COVER_Y, 'w': knob.shape[1], 'h': knob.shape[0]})

    # Times: digit height, top and colour of the elapsed time (left) and the duration (right).
    info['time'] = {}
    for side, (x0, x1) in {'left': (BAR_X0 - 4, BAR_X0 + 110), 'right': (BAR_X1 - 110, BAR_X1 + 4)}.items():
        rows = slice(bar + 12 - y0, bar + 52 - y0)
        ink = (diff[rows, x0:x1] > 40) & ~hidden[rows, x0:x1]
        ys, xs = np.nonzero(ink)
        if len(ys) < 20:
            continue
        # The digits' rows: the densest run (drops stray marks from the artwork).
        counts = np.bincount(ys, minlength=ink.shape[0])
        on = np.nonzero(counts > 1)[0]
        top, bottom = on.min(), on.max()
        colour = np.median(frame[rows, x0:x1][ink & (diff[rows, x0:x1] > .7 * diff[rows, x0:x1][ink].max())], axis=0)
        info['time'][side] = {'top': int(bar + 12 + top - COVER_Y), 'h': int(bottom - top + 1),
                              'x': int((x0 + xs.min() if side == 'left' else x0 + xs.max() + 1) - COVER_X),
                              'color': '#%02x%02x%02x' % tuple(int(v) for v in colour)}

    # Buttons.
    a, b = BUTTON_BAND
    buttons = {}
    for name, (x0, x1) in BUTTON_SLOTS.items():
        region = sharpest(stack, frame, slice(a - y0, b - y0), slice(x0, x1))
        rgba = matte(region, bgmap[a - y0:b - y0, x0:x1])
        rgba[hidden[a - y0:b - y0, x0:x1]] = 0
        rgba, (ox, oy) = crop_alpha(rgba)
        buttons[name] = (rgba, x0 + ox, a + oy)
    # The previous button mirrors the next one when the artwork hides it in most frames.
    p, n = buttons['prev'][0], buttons['next'][0]
    seen = lambda x0, x1: 1 - hidden[a - y0:b - y0, x0:x1].mean()
    mass = lambda g: g[..., 3].astype(np.float32).sum()
    if mass(p) < .5 * mass(n) or seen(*BUTTON_SLOTS['prev']) < .97 and mass(p) < .9 * mass(n):
        mirror_x = COVER_X + COVER_W / 2 - (buttons['next'][1] + n.shape[1] - (COVER_X + COVER_W / 2))
        buttons['prev'] = (n[:, ::-1].copy(), int(round(mirror_x)), buttons['next'][2])
    elif mass(n) < .5 * mass(p) or seen(*BUTTON_SLOTS['next']) < .97 and mass(n) < .9 * mass(p):
        mirror_x = COVER_X + COVER_W / 2 + (COVER_X + COVER_W / 2 - buttons['prev'][1] - p.shape[1])
        buttons['next'] = (p[:, ::-1].copy(), int(round(mirror_x)), buttons['prev'][2])
    # The play triangle is symmetric top to bottom: hidden parts come from the mirror.
    x0, x1 = BUTTON_SLOTS['play']
    if seen(x0, x1) < .995:
        full = matte(frame[a - y0:b - y0, x0:x1], bgmap[a - y0:b - y0, x0:x1])
        gone = hidden[a - y0:b - y0, x0:x1]
        n_rgba, nx, ny = buttons['next']
        centre = int(round(ny - a + n_rgba.shape[0] / 2))
        flipped = np.zeros_like(full)
        for y in range(full.shape[0]):
            m = 2 * centre - y
            if 0 <= m < full.shape[0]:
                flipped[y] = full[m]
        full[gone] = flipped[gone]
        full[gone & hidden[a - y0:b - y0, x0:x1][::-1]] = 0
        rgba, (ox, oy) = crop_alpha(full)
        buttons['play'] = (rgba, x0 + ox, a + oy)
    if s in HIDDEN_PLAY:
        n_rgba = buttons['next'][0]
        colour = np.median(n_rgba[n_rgba[..., 3] > 200][:, :3], axis=0)
        buttons['play'] = template_play(colour)
    play, px, py = buttons['play']
    buttons['pause'] = (scribbled_pause(play) if s in SCRIBBLED else pause_from(play), px, py)
    info['tools'] = tool_icons(s, frame, hidden, stack, bgmap, y0)
    info['buttons'] = {}
    for name, (rgba, x, y) in buttons.items():
        save(rgba, f'{s:02}-{name}.webp')
        info['buttons'][name] = {'x': x - COVER_X, 'y': y - COVER_Y, 'w': rgba.shape[1], 'h': rgba.shape[0]}
    if s == 25:
        motion_strips(s, stack, info, hex_rgb(scene['bg']))
    return info


def list_files(manifest):
    """Every image of a scene, for the player to preload (scene switches in MV mode come
    once a second; without this the icons appear a moment after the picture)."""
    for key, info in manifest.items():
        info['files'] = sorted(f.name for f in out.glob(f'{int(key):02}-*.webp'))


def main():
    scenes = manifest_scenes()
    wanted = [int(a) for a in sys.argv[1:]] or sorted(scenes)
    out.mkdir(parents=True, exist_ok=True)
    path = out / 'manifest.json'
    manifest = json.loads(path.read_text()) if path.exists() else {}
    with ProcessPoolExecutor() as pool:
        for s, info in zip(wanted, pool.map(build, wanted, [scenes[s] for s in wanted])):
            manifest[str(s)] = info
            print(s, json.dumps(info['knob'], default=float), 'bar', info['bar'])
    list_files(manifest)
    path.write_text(json.dumps(dict(sorted(manifest.items(), key=lambda kv: int(kv[0]))), indent=1, default=float))


if __name__ == '__main__':
    main()
