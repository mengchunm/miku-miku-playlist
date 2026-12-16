"""Split ヒビカセ's last frame into a steady plate and a rotatable neon hair tie.
Coordinates are in the original 1080x1920 video. MV/intro frames are untouched.
"""
import cv2
import numpy as np
from PIL import Image


def build_layers(load, out):
    src = load(659)
    body = src.copy()
    # Undo the last travelling glitch in the source before animating new ones.
    # Measured offsets against frame 25, at the left, centre, and right edge.
    yy, xx = np.mgrid[660:710, 140:890].astype(np.float32)
    anchors = [660, 668, 671, 675, 677, 679, 682, 686, 693, 695, 697, 700, 704, 709]
    shifts = [[0,0,0,4,2,-2,-6,-4,-6,-2,0,0,0,0],
              [0,0,6,6,5,-2,-7,-4,-6,-3,2,0,0,0],
              [0,0,0,0,0,-2,-3,-2,-2,2,4,2,0,0]]
    dx = np.array([np.interp(xx[0], [245,530,865], row) for row in
                   np.stack([np.interp(yy[:,0], anchors, v) for v in shifts], axis=1)])
    # Use the undisturbed scan lines of frame 25 for the central band.
    clean = load(655)
    shift = np.interp(xx, [151,245,400,680,865], [22,22,19,19,22])
    restored = cv2.remap(clean, (xx+shift).astype(np.float32), yy, cv2.INTER_LINEAR)
    mix = np.clip(np.minimum(yy-660,710-yy)/10,0,1)[...,None]
    steady = cv2.remap(src, xx+dx.astype(np.float32), yy, cv2.INTER_LINEAR)
    body[660:710,140:890] = steady*(1-mix) + restored*mix

    # Rectify the slanted square; the hair hides the lower rail. Restore that
    # rail from the opposite edge, including its original pink light and casing.
    corners = np.float32([[669,1049],[904,1047],[868,1283],[633,1285]])
    dst = np.float32([[24,24],[260,24],[260,260],[24,260]])
    ring = cv2.warpPerspective(src, cv2.getPerspectiveTransform(corners,dst), (284,284))
    ring[142:] = ring[:142][::-1]
    ring[42:242,6:42] = ring[80:81,6:42]
    ring[42:242,242:278] = ring[80:81,242:278]
    ring[:42,48:236] = ring[:42,60:61]
    ring[-42:,48:236] = ring[-42:,60:61]
    y,x = np.indices(ring.shape[:2])
    edge = np.minimum.reduce([x,y,283-x,283-y])
    # Black shell, bright filament. Remove the flat blue that surrounds it.
    r,g,b = ring.astype(float).transpose(2,0,1)
    coverage = np.clip((243-b)/105 + r/95,0,1) * np.clip((44-edge)/4,0,1) * np.clip((edge-4)/3,0,1)
    ring = np.dstack([ring, np.rint(coverage*255).astype(np.uint8)])
    Image.fromarray(ring).save(out/'21-ring.webp', lossless=True)

    # Continue the blue hair behind the moving tie to the card edge. The black
    # triangle in the source must not show through as the tie turns.
    patch = body[1030:1192,610:871]
    y,x = np.indices(patch.shape[:2]); x += 610; y += 1030
    left = 669 - .154*(y-1049)
    mask = (x > left-24) & (y >= 1031)
    # The left rail runs over a gradient: recover its continuation from the
    # neighbouring lit hair, tapering to the lock's sampled blue.
    # Match the page at the join, avoiding a horizontal seam from video compression.
    blue = np.array([0, 0, 245])
    sample = body[y, (left-25).astype(int)].astype(float)
    blend = np.clip((x-left+25)/42,0,1)[...,None]
    repaired = sample*(1-blend)+blue*blend
    patch[mask] = repaired[mask]
    # Exact 720px card from the last intro frame, without the outer blue page.
    Image.fromarray(body[471:1191,151:871]).save(out/'21-body.webp', quality=95, method=6)
