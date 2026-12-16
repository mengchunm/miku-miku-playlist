"""ダーリンダンス: one bead travels down the right lobe and stretches the outline."""
import cv2
import numpy as np

FRAMES, MS = 65, 2200


def drip_sheet(still):
    h, w = still.shape[:2]
    k = 6
    y, x = np.mgrid[:h, :w] + .5
    def ease(v):
        v = np.clip(v, 0, 1)
        return v*v*(3-2*v)

    # Cubic segments share the same landmarks in the plain and hanging shapes.
    # Only the lower right edge stretches; the other lobe stays in the source.
    start = np.array([[31,19], [39,6],[53,9],[53,23],
                      [53,29],[48,34],[44,38],
                      [42,40],[41,41],[39,43],
                      [38,44],[37,45],[36,46],
                      [34,47.5],[32,49],[31,50],
                      [27,47.5],[22,44],[18,40]],float)
    end = np.array([[31,19], [39,6],[53,9],[53,23],
                    [53,29],[48,34],[44.5,39],
                    [44,44],[44,55],[41,57],
                    [36,60],[34.5,55],[34.5,47.5],
                    [33,48.5],[32,49.5],[31,50],
                    [27,47.5],[22,44],[18,40]],float)
    t = np.linspace(0,1,100)[:,None]
    basis = np.hstack([(1-t)**3, 3*t*(1-t)**2, 3*t*t*(1-t), t**3])
    def curve(points):
        return np.vstack([basis @ points[i:i+4] for i in range(0,len(points)-1,3)])
    plain, hanging = curve(start), curve(end)
    length = np.r_[0, np.cumsum(np.linalg.norm(np.diff(plain,axis=0),axis=1))]
    tangent = np.gradient(plain, axis=0)
    normal = np.column_stack([tangent[:,1], -tangent[:,0]]) / np.maximum(.001,np.linalg.norm(tangent,axis=1))[:,None]
    # Extract just the white ink, not the baked-in shadow of the final drop.
    # On magenta, green measures white coverage independently of the backdrop.
    original = np.clip((still[...,1].astype(float)-8)/231, 0, 1) * (still[...,3]/255)
    region = ease((x-26)/5) * ease((y-31)/6) * ease((53-x)/5)
    first = length[np.argmin(np.linalg.norm(plain-[46,36],axis=1))]
    last = length[np.argmin(np.linalg.norm(plain-[40,42],axis=1))]
    cells = []
    for i in range(FRAMES):
        p = i/(FRAMES-1)
        travel = ease(p/.62)
        stretch = ease((p-.27)/.69)
        bead = ease(p/.30) * (1-ease((p-.36)/.43))
        center = first + (last-first)*travel
        # Bend the whole stroke instead of attaching a disk: the inner edge
        # follows the droplet outwards, with gravity pulling its tip down.
        bump = np.exp(-.5*((length-center)/3.65)**2) * bead
        line = plain + (hanging-plain)*stretch + (normal*2.8 + [0,1.55])*bump[:,None]
        stroke = np.zeros((h*k,w*k),np.uint8)
        points = np.rint(line*k-.5).astype(np.int32)
        cv2.polylines(stroke,[points],False,255,round(4.6*k),cv2.LINE_AA)
        ink = cv2.resize(stroke,(w,h),interpolation=cv2.INTER_AREA).astype(float)/255
        mix = region*(1-ease((p-.84)/.16))
        ink = original*(1-mix) + cv2.GaussianBlur(ink,(0,0),.68)*mix
        # The transparent centre follows the live theme throughout the drip.
        layer = np.full_like(still, 255)
        layer[...,3] = np.rint(255*ink)
        cells.append(layer)
    return np.hstack(cells)
