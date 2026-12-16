"""メルト: extract a sleeve-only pass from frames 38–55 over the resting pose.

All coordinates are relative to (141, 850) after registering the shoulder.
The keyboard stays in the main atlas. Only the pixels behind its top rim move.
"""
import cv2
import numpy as np
from PIL import Image

# Left edge of cuff, its top and lower corner, sleeve top and bottom at x=430.
PROFILES = [
    (199,246,248,163,318), (199,211,250,144,305), (210,184,256,143,284),
    (222,173,261,140,276), (245,173,273,148,283), (270,178,294,157,300),
    (296,188,317,175,322), (321,199,347,191,334), (350,207,368,201,338),
    (380,211,398,207,345), (402,217,417,210,346), (430,212,444,207,338),
    (442,212,463,209,329), (457,207,482,207,327), (475,198,509,202,318),
    (491,190,521,192,309), (505,185,537,186,298), (515,180,543,181,290),
]
SHIFT = [20]*12 + [19,19,19,18,18,17]
# Edges of the rising keys in the original, which must not enter the pass.
OCCLUSION = [(299,340,449), (317,350,462), (313,410,530), (305,433,650),
             (292,462,730), (296,490,730), (299,503,730), (300,515,730)]


def extract(frame, rest, hair, n):
    cx, cy, foot, top, bottom = PROFILES[n]
    y, x = np.mgrid[:400, :800]
    rim = np.interp(x, [0,145,210,276,410,475,542,600,739,800],
                    [386,322,331,337,337,332,323,314,371,371])
    # The hand is the white component immediately left of the cuff.
    _, labels, stats, _ = cv2.connectedComponentsWithStats((frame[..., 0] > 180).astype('uint8'))
    finger = next(j for j, (u,v,_,h,area) in enumerate(stats)
                  if 93 < v < 230 and area > 2400 and u < cx and h >= 100)
    hand = cv2.dilate((labels == finger).astype('uint8'), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15,15))) > 0
    sleeve = x > np.interp(y, [0,cy,cy+53,cy+92,cy+135], [cx,cx,cx+5,cx+10,foot])
    sleeve &= y > np.interp(x, [cx,max(cx+1,430),max(cx+2,516),610], [cy,top,94,75])
    sleeve &= y < np.interp(x, [foot,max(foot+1,430),max(foot+2,506)], [cy+160,bottom,345])
    # Show the shirt uncovered by the moving arm, keeping the collar, leg and hair fixed.
    shirt = (x >= 486) & (y > np.interp(x, [486,530,565,598,620,651,695,725], [90,79,72,69,89,96,95,90]))
    if n < 9:
        shirt |= (x > 465) & (y > np.interp(x, [465,491,530], [137,104,90]))
    if n > 11:
        shirt &= x > 493
    mask = (hand | sleeve | shirt) & (x < 724) & (y < rim-2)
    mask &= ~((x < 477) & (x > 415) & (y < 175) & (frame[..., 1] > 135) & ~hand)
    if n <= 6:
        mask &= ~((y >= 312) & (x < 300) & (frame[..., 0] > 155) & ~hand)
    if n in (7,8):
        mask &= ~((y > 319) & (x < 355))
    if n >= 10:
        # Resample the final visible sleeve rows down to the fixed rim where
        # the incoming white keys obscured the elbow in the video.
        start, left, right = OCCLUSION[n-10]
        end = np.minimum(rim-1, 350)
        ratio = np.clip((y-(start-35)) / (end-(start-35)), 0, 1)
        last = np.minimum(y, np.rint(start-35+ratio*34).astype(int))
        use = (x > left) & (x < right) & (y > start-35)
        frame[use] = frame[last[use], x[use]]
    mask &= ~((x > 617) & (y < np.interp(x, [617,640,700,720], [81,111,119,125])))
    if n < 16:
        frame[312:371,696:724] = frame[311,696:724]
    else:
        mask &= ~((x > 683) & (y > 170))
    # Avoid changing stationary pixels as the source compression varies.
    delta = cv2.absdiff(frame, rest).max(axis=2)
    changed = cv2.morphologyEx((delta > 32).astype('uint8'), cv2.MORPH_CLOSE, np.ones((11,11),'uint8'))
    mask &= (cv2.dilate(changed, np.ones((7,7), 'uint8')) > 0) | hand | sleeve
    # The rest pose has a sleeve against the right-hand border. Reveal the
    # matching hair contour from frame 46 when that sleeve lifts away.
    if n < 16:
        edge = (x >= 711) & (x < 733) & (y >= 250) & (y < rim-2)
        frame[edge] = hair[edge]
        mask |= edge
    cell = np.dstack([frame, mask.astype('uint8')*255])[64:372, 96:736]
    return Image.fromarray(cell).resize((480,231), Image.Resampling.LANCZOS)


def expressions(load):
    """Register the eyes and mouth to the fixed hairline of the resting frame.

    The opening gaze holds while the mouth closes. Sample it once to avoid
    bringing the original head rotation or codec shimmer into the swipe.
    """
    y, x = np.mgrid[:270, :300]
    opened = load(45)[640:910,580:880]
    for t in (8, 14, 15, 16, 17):
        source = load(30+t)[640:910,580:880]
        blink = t >= 16
        # Landmark columns at the temples, pupils and tip of the fringe.
        cols = [7,49,84,144,158,207,259,307] if blink else [6,48,83,141,156,206,257,305]
        sx = np.interp(x, [0,40,75,139,155,205,252,300], cols)
        if blink:
            # Align the cheek outline even when the eyelid no longer covers it.
            sx += np.interp(y, [108,130,160,185,202], [0,3,5,7,3]) * np.clip((70-x)/22, 0, 1)
        sy = y + np.interp(x, [40,135,183,250], [16,10,6,4])
        face = cv2.remap(source if blink else opened, sx.astype('float32'), sy.astype('float32'), cv2.INTER_LINEAR)
        mask = np.zeros((270,300), np.uint8)
        cv2.fillPoly(mask, [np.array([(18,188),(43,188),(44,110),(53,90),(74,109),
            (92,114),(103,124),(135,145),(150,120),(161,90),(164,56),(208,78),
            (242,96),(250,106),(274,102),(273,132),(252,135),(239,155),(224,175),
            (206,197),(176,233),(122,231),(79,218),(64,210),(56,202),(18,203)])], 255)
        if blink:
            mask[90:188,31:45] = 255
            mask[70:120,162:227] = 255
        else:
            face[170:236,132:203] = source[180:246,143:214]
            mask[179:229,146:197] = 255
            mask[(x>195) & (y>197)] = 0
        # Preserve the fixed cheek and bangs without leaving a second eyelid.
        mask[(y>202) & (x<60)] = 0
        mask[(y>203) & (x<68) & (face[...,0]<150)] = 0
        mask[(x<39) & (y<189)] = 0
        mask[(x>100) & (x<159) & (y<116)] = 0
        mask[(x>171) & (x<230) & (y<.54*(x-160)+44) & (face[...,1]<145)] = 0
        alpha = cv2.GaussianBlur(mask, (5,5), 1.2)
        yield Image.fromarray(np.dstack([face, alpha]))


def build(load, folder):
    rest = load(59)[850:1250,141:941]
    hair = load(46)[850:1250,171:971]
    atlas = Image.new('RGBA', (480*6,231*3+270))
    for n, dx in enumerate(SHIFT):
        frame = load(38+n)[850:1250,141+dx:941+dx].copy()
        atlas.paste(extract(frame, rest, hair, n), (n%6*480, n//6*231))
    for i, face in enumerate(expressions(load)):
        atlas.paste(face, (i*300, 231*3))
    atlas.save(folder / '01-swipe.webp', lossless=True)
