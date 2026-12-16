"""初音ミクの消失: extend each dash clockwise until the outline closes."""
import cv2
import numpy as np

FRAMES, MS = 37, 1050


def disappear_sheet(still):
    h, w = still.shape[:2]
    k = 8
    color = np.median(still[still[..., 3] > 220, :3], axis=0)
    # Trace the centre of the broken outline in the 55 × 50 source crop.
    t = np.linspace(0, 1, 200, endpoint=False)[:, None]
    basis = np.hstack([(1-t)**3, 3*t*(1-t)**2, 3*t*t*(1-t), t**3])
    half = np.vstack([
        basis @ [(27.5, 14), (30, 9), (34, 5), (39, 5)],
        basis @ [(39, 5), (46, 5), (49.5, 10), (49.5, 17)],
        basis @ [(49.5, 17), (49.5, 26), (37, 38), (27.5, 44.5)],
    ])
    path = np.vstack([half, (27.5, 44.5), (55, 0) + half[::-1] * (-1, 1)])
    arc = np.r_[0, np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))]
    n = 2048
    u = np.linspace(0, arc[-1], n, endpoint=False)
    xy = np.column_stack([np.interp(u, arc, coord) for coord in path.T])
    # Keep each tail anchored and advance its tip towards the next dash.
    alpha = still[..., 3]
    ink = cv2.remap(alpha, (xy[:, None, :] - .5).astype(np.float32), None, cv2.INTER_LINEAR).ravel() > 128
    starts = np.flatnonzero(ink & ~np.roll(ink, 1))
    ends = np.flatnonzero(~ink & np.roll(ink, 1))
    ends = starts + np.min((ends[:, None] - starts) % n, axis=0)
    following = np.r_[starts[1:], starts[0] + n]
    pts = np.rint(xy * k - .5).astype(np.int32)
    shape = np.zeros((h*k, w*k), np.uint8)
    cv2.fillPoly(shape, [pts], 255)
    cells = []
    # Rounded stroke caps extend beyond the traced centre line.
    cap = round(1.9*n/arc[-1])
    for i in range(FRAMES):
        p = i / (FRAMES-1)
        f = p*p*(3-2*p)
        line = np.zeros_like(shape)
        for a, b, c in zip(starts, ends, following):
            # Overlap the next stroke's rounded cap to avoid pinholes at the joins.
            left = a + cap
            right = round((b-cap)*(1-f) + (c+cap)*f)
            segment = pts[np.arange(left, right+1) % n]
            cv2.polylines(line, [segment], False, 255, 4*k, cv2.LINE_AA)
        # Merge before downsampling so the centre and border share a seamless edge.
        heart = np.maximum(line, (shape*f).astype(np.uint8))
        heart = cv2.resize(heart, (w, h), interpolation=cv2.INTER_AREA)
        mix = min(1, p*5)
        cell = np.empty_like(still)
        cell[..., :3] = color
        cell[..., 3] = alpha*(1-mix) + heart*mix
        cells.append(cell if i else still)
    return np.hstack(cells)
