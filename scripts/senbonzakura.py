"""千本桜: keep the original atlas for likes, remove the lowest blossom for the plain sleeve."""
from pathlib import Path
import cv2
import numpy as np
from PIL import Image


def conceal(cell):
    h, w = cell.shape[:2]
    rgb = cell[..., :3]
    r, g, b = rgb.transpose(2, 0, 1)
    pink = (r > 165) & (g < 150) & (b > 80) & (cell[..., 3] == 255)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(pink.astype('uint8'))
    k = max((i for i, (x, y, _, _, area) in enumerate(stats) if i and y > .74*h and area > .01*w*h), key=lambda i: stats[i, 4])
    x, y, width, height, _ = stats[k]
    flower = (labels == k).astype('uint8')
    # Sample the flat cloth surrounding this petal cluster, excluding shadows and ink.
    ring = cv2.dilate(flower, np.ones((25, 25), 'uint8')).astype(bool)
    cloth = np.median(rgb[ring & (r > 80) & (r < 108) & (g > 35) & (g < 55)], axis=0)
    near = cv2.dilate(flower, np.ones((9, 9), 'uint8')).astype(bool)
    rgb[near & (r >= 80) & (cell[..., 3] == 255)] = cloth
    return [round((x + width/2)/w, 5), round((y + height/2)/h, 5)]


def build(folder: Path, cols, rows):
    original = np.array(Image.open(folder / '12.webp').convert('RGBA'))
    sheet = original.copy()
    h, w = sheet.shape[0] // rows, sheet.shape[1] // cols
    positions = [conceal(sheet[y:y+h, x:x+w]) for y in range(0, h*rows, h) for x in range(0, w*cols, w)]
    sheet[np.all(sheet == original, axis=2)] = 0
    Image.fromarray(sheet).save(folder / '12-sleeve.webp', lossless=True)
    # The square thumbnail contains only the tips of the lowest petals.
    thumb = np.array(Image.open(folder / '12-thumb.webp').convert('RGB'))
    tip = thumb[168:, 54:97]
    pink = ((tip[..., 0] > 145) & (tip[..., 2] > 75)).astype('uint8')
    tip[(cv2.dilate(pink, np.ones((5, 5), 'uint8')) > 0) & (tip[..., 0] > 80)] = thumb[167, 84]
    Image.fromarray(thumb).save(folder / '12-sleeve-thumb.webp', lossless=True)
    return positions
