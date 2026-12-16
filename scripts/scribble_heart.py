"""Scene 30. Trace the single zigzag separately from the handwritten heart.
Coordinates are in the 71 x 70 heart cutout, measured from its top left.
"""
import cv2
import numpy as np

STROKE = [
    (5.5,37), (9,34), (14,28), (19,22), (26,14), (32,6),
    (30,12), (26,18), (21,24), (17,31), (14,40), (9,48),
    (16,42), (24,35), (31,29), (39,23), (46,15), (53,9),
    (49,16), (43,25), (36,33), (31,40), (25,51), (20,60),
    (24,57), (31,49), (39,41), (46,35), (53,26), (60,19), (64,14),
    (60,24), (56,32), (51,40), (44,50), (39,58), (34.5,63),
    (42,57), (48,50), (57,43), (65,35.5),
    (61,43), (56,49), (54,54), (51,56), (50,60),
]
HEART = [(37,22), (33,19), (29,16), (25,15.6), (20,17), (15.5,19),
         (14.5,25), (15,31), (17,37), (21,42), (26,48), (32,54),
         (37.5,57), (43,53), (49,46), (55,39), (59.5,32), (60.5,27),
         (59,21), (55,17), (50,14), (46,14), (43,16), (37,22)]
FRAMES = 49
SCALE = 6


def scribble_sheet(still):
    h, w = still.shape[:2]
    def mask(points, radius):
        m = np.zeros((h*SCALE, w*SCALE), np.uint8)
        cv2.polylines(m, [np.rint(points*SCALE).astype('int32')], False, 255, round(2*radius*SCALE))
        return m

    heart = mask(np.array(HEART), 2.35)
    pts = np.array(STROKE)
    length = np.r_[0., np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
    total = length[-1]
    length /= total

    # Assign the original pixels to the first pass of the pen that touches
    # them. Fringe pixels outside the nib follow the closest stroke segment.
    y, x = np.mgrid[:h*SCALE, :w*SCALE] / SCALE
    best = np.full_like(x, np.inf)
    arrival = np.zeros_like(x)
    for i, ((x0, y0), (dx, dy)) in enumerate(zip(pts, np.diff(pts, axis=0))):
        t = np.clip(((x-x0)*dx + (y-y0)*dy) / (dx*dx + dy*dy), 0, 1)
        distance = np.hypot(x-x0-t*dx, y-y0-t*dy)
        # Round off the advancing tip by the width of the nib at this pixel.
        near = (distance < best) & (best > 3.6)
        lead = np.sqrt(np.maximum(0, 3.6**2 - distance[near]**2)) / total
        arrival[near] = length[i] + t[near] * (length[i+1] - length[i]) - lead
        best[near] = distance[near]

    cells = []
    for i in range(FRAMES):
        keep = heart.copy()
        if i:
            keep[arrival <= i / (FRAMES - 1)] = 255
        alpha = cv2.resize(cv2.GaussianBlur(keep, (0,0), SCALE*.65), (w,h), interpolation=cv2.INTER_AREA)
        cell = still.copy()
        cell[...,3] = np.minimum(still[...,3], alpha)
        cells.append(cell)
    return np.hstack(cells)
