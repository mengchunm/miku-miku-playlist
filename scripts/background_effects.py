"""Separate the moving effects from the resting pose. All layers use source video crops."""
import cv2
import numpy as np
from PIL import Image


def save(folder, name, pixels):
    Image.fromarray(pixels).save(folder / (name + '.webp'), lossless=True)


def disappearing(frames, folder):
    body = frames[29].copy()
    # Repair the interrupted hairline from the same contour before each block rises.
    body[150:191, 75:111] = frames[9][150:191, 106:142]
    body[165:238, 211:241] = frames[0][165:238, 284:314]
    body[:165, 210:241] = frames[29][:165, 260:291]
    body[135:155, 565:600] = frames[29][135:155, 600:635]
    save(folder, '03-still', body)


# Horizontal slide measured at the collar. Late frames have the closest pose.
SLIDE = [79,63,46,35,28,24,22,21,21,22,24,26,27,29,30,30,31,31,30,30,29,28,27,25,24,22,19,16,10,0]


def foreground(frame):
    white = (frame[:, :, 0] > 246).astype(np.uint8)
    return cv2.morphologyEx(white, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))


def soften_outline(body, water):
    # Work only on the boundary of open water. Remove narrow spikes before
    # fitting subpixel coverage, leaving all interior linework untouched.
    diff = np.linalg.norm(body.astype(np.float32) - water, axis=2)
    silhouette = (diff > 28).astype(np.uint8)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    clean = cv2.morphologyEx(silhouette, cv2.MORPH_OPEN, kernel)
    clean = cv2.morphologyEx(clean, cv2.MORPH_CLOSE, kernel)
    high = cv2.resize(clean.astype(np.float32), None, fx=4, fy=4, interpolation=cv2.INTER_LINEAR)
    high = cv2.GaussianBlur(high, (0,0), 6)
    coverage = cv2.resize(np.clip((high-.44)*8,0,1), (728,728), interpolation=cv2.INTER_AREA)
    edge = cv2.dilate(1-clean, kernel) > 0
    ink = np.median(body[body[:,:,0] < 34],axis=0)
    rgb = body.copy()
    rgb[edge & (body[:,:,0] > 65)] = ink
    return np.rint(water + (rgb.astype(float)-water)*coverage[...,None]).astype(np.uint8)


def refine_contours(body, source):
    # Trace the three joins obscured by bubbles. Work locally at 6x with the
    # ink, stocking, hair and water sampled directly from the hold frame.
    white, blue, water = [tuple(map(int, source[y,x])) for x,y in
                               [(200,500),(530,303),(100,350)]]
    ink = tuple(map(int, np.median(source[source[:,:,0] < 32],axis=0)))
    k = 6
    t = np.linspace(0,1,160)[:,None]
    weights = np.hstack([(1-t)**3,3*t*(1-t)**2,3*t*t*(1-t),t**3])

    def patch(x,y,w,h,paint):
        region = body[y:y+h,x:x+w]
        tile = cv2.resize(region,(w*k,h*k),interpolation=cv2.INTER_CUBIC)
        def path(points, color, width=0):
            pts = np.rint((np.asarray(points)-(x,y)+.5)*k).astype(np.int32)
            if width:
                cv2.polylines(tile,[pts],False,color,round(width*k),cv2.LINE_AA)
                for p in [pts[0],pts[-1]]:
                    cv2.circle(tile,tuple(p),round(width*k/2),color,-1,cv2.LINE_AA)
            else:
                cv2.fillPoly(tile,[pts],color,cv2.LINE_AA)
        paint(path)
        fitted = cv2.resize(tile,(w,h),interpolation=cv2.INTER_AREA)
        yy,xx = np.indices((h,w))
        blend = np.minimum.reduce([xx,w-1-xx,yy,h-1-yy,xx*0+6])[...,None]/6
        region[:] = np.rint(region + (fitted.astype(float)-region)*blend)

    def knee(path):
        # Smooth the two ends of the continuous knee arc into the shin.
        upper = weights @ [(284,123),(307,108),(340,107),(398,96)]
        path([(284,90),(398,76),*upper[::-1]],water)
        path([*upper,(398,115),(284,140)],white)
        path(upper,ink,4.6)
        lower = weights @ [(259,194),(271,251),(309,240),(386,269)]
        path([(259,194),(299,188),(386,252),*lower[::-1]],white)
        path([*lower,(386,277),(279,248),(261,215)],white)
        arc = weights @ [(285,122),(257,138),(254,163),(259,194)]
        path([*arc,(286,203),(287,137)],white)
        path(arc,ink,5)
        path(lower,ink,5)

    def heel(path):
        # A small open wedge of water between the heel and skirt.
        line = weights @ [(560,175),(601,163),(651,149),(692,136)]
        skirt = weights @ [(588,168),(680,181),(691,190),(691,227)]
        path([(553,159),(686,116),(688,143),(558,187)],white)
        path([*line,(704,140),(704,230),*skirt[::-1]],water)
        path([*skirt,(672,206),(655,199),(587,175)],blue)
        path([(582,180),(590,167)],ink,5)
        path(skirt,ink,5)
        path(line,ink,5)

    def hair(path):
        path([(80,424),(163,424),(163,457),(147,459),(120,459),(81,464)],water)
        upper = weights @ [(89,457),(121,435),(139,427),(157,463)]
        lower = weights @ [(89,457),(108,447),(139,449),(157,463)]
        path([*upper,*lower[::-1]],blue)
        path(upper,ink,5)
        path(lower,ink,5)
        path(weights @ [(111,468),(127,461),(143,460),(157,463)],ink,4.5)

    patch(284,87,114,59,knee)
    patch(246,116,46,94,knee)
    patch(255,186,130,90,knee)
    patch(560,122,136,100,heel)
    patch(82,425,86,45,hair)
    return body


def sea(frames, folder):
    body = frames[-1].copy()
    y, x = np.indices(body.shape[:2])
    # Composite only unobstructed pixels. Prefer the hold frame, except at the
    # knee where frame 3 gives a continuous contour without a bubble over it.
    for i, (frame, dx) in enumerate(zip(frames, SLIDE)):
        f = np.roll(frame, -dx, axis=1)
        valid = (cv2.dilate(foreground(f), np.ones((29, 29), np.uint8)) == 0) & (x < 696)
        body[valid] = f[valid]
    leg = np.roll(frames[3], -35, axis=1)
    body[86:306, 180:350] = leg[86:306, 180:350]
    body[186:297, 350:482] = leg[186:297, 350:482]
    # Use frame 3 across the whole diagonal. Frame 9 supplies the obscured
    # corner, registered at the lower outline rather than at the collar.
    body[:206, :230] = leg[:206, :230]
    body[:100, :110] = frames[9][:100, 14:124]
    body[65:140, 46:135] = leg[65:140, 46:135]
    body[0:50, 102:155] = leg[0:50, 102:155]
    # Trace the open water just outside the source contours to discard distant
    # bubble remnants. The replacement water sample comes from frame 29.
    water = frames[-1][350,100]
    mask = np.zeros(body.shape[:2],np.uint8)
    for points in [
        [(0,44),(172,193),(225,240),(256,263),(289,280),(354,290),(357,313),(417,339),(425,382),(437,415),(457,447),(450,478),(401,479),(387,514),(378,514),(373,481),(365,464),(345,466),(329,457),(328,433),(302,424),(281,422),(277,444),(269,453),(252,458),(204,454),(160,460),(144,438),(130,433),(108,440),(84,455),(89,464),(110,456),(130,459),(108,469),(85,487),(65,513),(48,549),(21,547),(18,526),(16,517),(0,527)],
        [(141,0),(285,120),(310,110),(524,69),(638,41),(688,9),(700,9),(700,0)],
        [(613,163),(695,140),(695,202),(686,193),(673,185),(641,171)],
        [(693,445),(660,523),(679,525),(693,536)],
    ]:
        cv2.fillPoly(mask,[np.array(points,np.int32)],1)
    # Refine the coarse selection against the original navy outlines.
    band = cv2.dilate(mask, np.ones((11,11),np.uint8)) > 0
    inner = cv2.erode(mask, np.ones((11,11),np.uint8)) > 0
    blue = (body[:,:,0] < 80) & (body[:,:,2] > 80)
    mask = inner | (mask.astype(bool) & ~blue) | (band & (body[:,:,0] > 160) & (body[:,:,0] < 230) & (body[:,:,1] > 208))
    body[mask] = water
    # Clear isolated blue compression specks outside the continuous contour.
    navy = (body[:,:,0] < 140).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(navy)
    body[(stats[labels,cv2.CC_STAT_AREA] < 110) & band] = water
    body[:,696:] = water
    # Clip attached bubble rims along the outside of the two shoe edges.
    body[(x < 43) & (y > .89*x+38) & (y < 100)] = water
    body[(x > 216) & (x < 255) & (y < .87*(x-140))] = water
    body[106:118,284:291] = water
    # Restore the open water outside the sleeve and the continuous bottom
    # hairline using unobstructed strips of the same hold frame.
    body[205:537,693:] = water
    body[347:447,691:] = water
    body[417:451,689:694] = water
    body[555:713,688:696] = body[676:677,688:696]
    body[:3,137:147] = water
    body[708:,187:263] = body[708:,283:359]
    body[188:214,693:] = water
    save(folder, '17-still', refine_contours(soften_outline(body, water), frames[-1]))
    # Isolated white bubbles of different sizes, with their original outlines.
    sheet = np.zeros((160, 160*4, 4), np.uint8)
    for i,(t,cx,cy) in enumerate([(29,597,400),(29,386,334),(29,486,362),(3,457,376)]):
        patch = frames[t][cy-80:cy+80,cx-80:cx+80]
        sheet[:,i*160:(i+1)*160,:3] = patch
        # Trace the white interior, including its slight hand-drawn asymmetry.
        _, labels = cv2.connectedComponents(foreground(patch))
        inside = (labels == labels[80,80]).astype(np.uint8)
        inside = cv2.morphologyEx(inside, cv2.MORPH_CLOSE, np.ones((7,7),np.uint8))
        depth = cv2.distanceTransform(1-inside,cv2.DIST_L2,5)
        alpha = np.clip(8-depth,0,1)
        # Retain the dark edge of the ring, without carrying the material
        # behind it into the transparent sprite.
        rim = depth > 4
        sheet[:,i*160:(i+1)*160,:3][rim] = np.median(patch[(depth > 2) & (depth < 7) & (patch[:,:,0] < 100)],axis=0)
        sheet[:,i*160:(i+1)*160,3] = (alpha*255).astype(np.uint8)


# Both cards are drawn 28-31 px left of the cover square in the video. The
# still therefore carries a strip of PAD px on its left (BackgroundEffects.vue).
PAD = 32


def left_strip(scene, wide):
    if scene == 3:
        return wide[-1][:, :PAD].copy()
    # The slide moves the figure, so each frame shows the strip at another
    # offset. Composite unobstructed pixels, the hold frame last.
    strip = wide[-1][:, :PAD].copy()
    for frame, dx in zip(wide, SLIDE):
        part = frame[:, dx:dx + PAD]
        clear = cv2.dilate(foreground(part), np.ones((29, 29), np.uint8)) == 0
        strip[clear] = part[clear]
    water = wide[-1][350, 132]
    # Above the hair only open water (and distant bubbles) is left.
    navy = (strip[:, :, 0] < 120) & (strip[:, :, 2] > 120)
    rows = np.flatnonzero(navy.sum(axis=1) > 4)
    top = rows[rows > 480].min() if (rows > 480).any() else 728
    strip[:top - 3] = water
    return strip


def water_mask(still, water):
    """Where open water shows, for the pale distant bubbles behind the figure."""
    diff = np.linalg.norm(still.astype(np.float32) - water, axis=2)
    mask = np.clip((30 - diff) / 14, 0, 1)
    mask = cv2.erode(mask, np.ones((3, 3), np.uint8))
    return np.dstack([np.zeros(mask.shape + (3,), np.uint8), (mask * 255).astype(np.uint8)])


# Scene 3, in the 730 x 300 crop beginning at x=30. Each track has a
# constant x and width. Only the measured top and bottom rows change.
# The last two strips cross the loop boundary instead of jumping back.
STRIPS = [
    # x, width, first frame, top rows, bottom rows (clipped behind the pose)
    (84, 23, 27, [174,170,164,155,143,130,115,98,79,58,35,10,-17,-46,-78],
     [195]*8 + [169,147,122,95,65,32,0]),
    (148, 30, 1, [169,158,145,131,118,104,91,79,70,62,53,44,35,24,15,5,-7,-24,-47],
     [189]*12 + [180,159,143,122,99,71,41]),
    (217, 20, 9, [214,207,200,195,192,189,185,181,176,170,164,159,152,145,137,129,120,111,102,92,
                  81,69,55,38,18,-6,-32,-61,-92,-125],
     [232]*20 + [220,206,188,168,145,120,94,65,34,6]),
    (573, 23, 8, [228,207,193,182,178,175,172,168,164,159,154,149,144,139,134,129,124,119,114,110,107,105,104,103],
     [248]*16 + [231,215,195,174,149,130,115,104]),
    (632, 29, 1, [205,189,172,154,135,116,97,76,55,45,36,27,20,26],
     [225]*7 + [197,176,156,134,111,82,33]),
]


def glitch_sheet(wide, still, folder):
    # Use one stable sample of each original texture instead of moving
    # video difference masks, which also capture the moving hairline.
    page = wide[29][30, 10]
    hair = wide[14][100, 222]
    outline = wide[14][100, 210]
    leg = wide[9][110, 704]
    base = still[:300, 30:760]
    sheet = np.zeros((6, 300, 5, 730, 4), np.uint8)
    for frame in range(30):
        cell = sheet[frame//5, :, frame%5]
        for x, width, start, tops, bottoms in STRIPS:
            k = (frame-start) % 30
            if k >= len(tops):
                continue
            top, bottom = tops[k], bottoms[k]
            y0 = max(2, top)
            if bottom <= y0:
                continue
            strip = cell[y0:bottom, x:x+width]
            strip[:, :, :3] = leg if x > 500 else outline
            if x < 500:
                strip[max(0,top+5-y0):-5,5:-5,:3] = hair
            # Sink the roots under the original dark outline. Its edge never
            # moves or gets replaced by a halo of sampled background pixels.
            strip[...,3] = np.where(base[y0:bottom,x:x+width,0] > 165,255,0)

        # Holes in the hair: emerge upward, then the lower edge retreats
        # upward in the same three-frame steps as the source animation.
        for x, width, first, cuts in [
            (192,41,0,[(254,268),(188,254),(188,238),(188,211)]),
            (94,20,9,[(248,253),(200,249),(165,245),(165,243),(165,231),(165,203)]),
        ]:
            if first <= frame < first + 3*len(cuts):
                top, bottom = cuts[(frame-first)//3]
                hole = cell[top:bottom,x:x+width]
                # Cut the still only. A detached strip can pass above it.
                hole[base[top:bottom,x:x+width,0] < 215] = (*page,255)
    save(folder, '03-glitch', sheet.reshape(1800,3650,4))


def build_from_wide(scene, wide, folder):
    frames = [f[:, PAD:].copy() for f in wide]
    (disappearing if scene == 3 else sea)(frames, folder)
    name = f'{scene:02}-still.webp'
    still = np.array(Image.open(folder / name).convert('RGB'))
    full = np.hstack([left_strip(scene, wide), still])
    save(folder, f'{scene:02}-still', full)
    if scene == 3:
        glitch_sheet(wide, full, folder)
    if scene == 17:
        save(folder, '17-water', water_mask(full, wide[-1][350, 132].astype(np.float32)))


def build_effects(scene, load, folder):
    wide = [load(scene*30+i)[466:1194, 176 - PAD:904].copy() for i in range(30)]
    build_from_wide(scene, wide, folder)
