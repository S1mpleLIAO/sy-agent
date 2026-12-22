"""Locate printed rules by their projected ink density, then sample each cell.

A rule is expressed as y = intercept + slope*x (transpose for vertical
rules). We do not require visible page corners or a connected outer frame.
"""
import cv2
import numpy as np
from PIL import Image


def projected_rules(gray, minimum):
    height, width = gray.shape
    if min(height, width) < 100:
        raise ValueError("照片分辨率过低，请保留整个表格")
    # Evaluate a family of slanted scan lines. A pen stroke is short compared
    # with a rule. Preserve the slope of each rule independently.
    _, ink = cv2.threshold(gray, 0, 1, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    span = round(width * 0.072)
    steps = np.arange(-span, span + 1, 2)
    density = np.empty((len(steps), height), dtype=np.float32)
    for i, step in enumerate(steps):
        transform = np.float32([[1, 0, 0], [-step / width, 1, step / 2]])
        shifted = cv2.warpAffine(ink, transform, (width, height), flags=cv2.INTER_NEAREST)
        density[i] = shifted.mean(axis=1)
    strength = density.max(axis=0)
    # Rank local peaks by their support and suppress repeated edges of a
    # single thick line. Ignore black scan margins touching the page edge.
    blocked = np.zeros(height, dtype=bool)
    radius = max(4, round(height * .007))
    blocked[:radius] = blocked[-radius:] = True
    found = []
    for y in np.argsort(-strength):
        if strength[y] < minimum:
            break
        if blocked[y]:
            continue
        start, stop = max(y-radius, 0), min(y+radius+1, height)
        blocked[start:stop] = True
        points = density[:, start:stop]
        weight = np.maximum(points - strength[y] * .85, 0) ** 2
        pos = np.average(np.arange(start, stop), weights=weight.sum(axis=0))
        drift = np.average(steps, weights=weight.sum(axis=1))
        found.append((pos, drift/width))
    return np.asarray(sorted(found), dtype=float).reshape(-1, 2)


def check_spacing(coords, error):
    gaps = np.diff(coords)
    return len(gaps) > 0 and gaps.min() >= 6 and np.max(abs(gaps/np.median(gaps)-1)) <= error


def sheet_mesh(image, days):
    gray = np.array(image.convert("L"))
    h, w = gray.shape
    horizontal = projected_rules(gray, .53)
    # Department, two date headings, employee rows and three footer rows.
    n = len(horizontal) - 7
    if not 1 <= n <= 60 or not check_spacing(horizontal[3:-3,0], .28):
        raise ValueError("无法确认人员行和签字区，请上传完整清晰的照片")
    start, end = horizontal[[3,-4],0]
    margin = min(int((end-start)*.1), round(w*.018))
    top, bottom = int(start)+margin, int(end)-margin
    vertical = projected_rules(gray[top:bottom].T, .56)
    # Find a unique layout. Both the calendar and the ten narrow monthly
    # totals must have regular spacing. Do not synthesize missing boundaries.
    candidates = []
    count = days+15
    for offset in range(len(vertical)-count+1):
        subset = vertical[offset:offset+count]
        x = subset[:,0]
        size = x[-1]-x[0]
        if size < w*.6 or not .08 < (x[3]-x[0])/size < .16:
            continue
        if not .61 < (x[days+3]-x[0])/size < .8:
            continue
        if not check_spacing(x[3:days+4], .23) or not check_spacing(x[days+3:-1], .24):
            continue
        if x[2]-x[1] < 1.3*np.median(np.diff(x[3:days+4])):
            continue
        candidates.append(subset)
    if len(candidates) != 1:
        raise ValueError("日期与汇总栏无法唯一定位，请检查模板或补拍")
    x, dx = candidates[0].T
    y, dy = horizontal.T
    # Intersect x=x0+dx*y and y=y0+dy*x in the original photo.
    x0 = x-dx*(top+bottom)/2
    y0 = (y-dy*w/2)[:,None]
    xx = (x0+dx*y0)/(1-dy[:,None]*dx)
    yy = y0+dy[:,None]*xx
    if np.any(np.diff(xx,axis=1)<5) or np.any(np.diff(yy,axis=0)<5):
        raise ValueError("表格有交叉错位，请重新拍照")
    return xx, yy


def straighten(image, days):
    xx, yy = sheet_mesh(image, days)
    # Piecewise linear interpolation through every measured intersection.
    xs = np.rint(np.median(xx, axis=0)).astype(int)
    ys = np.rint(np.median(yy, axis=1)).astype(int)
    xs -= xs[0]
    ys -= ys[0]
    def expand(axis, values):
        return np.array([np.interp(np.arange(axis[-1]+1),axis,row) for row in values],np.float32)
    def sample(values):
        return np.ascontiguousarray(expand(ys,expand(xs, values).T).T)
    grid = cv2.remap(np.asarray(image), sample(xx), sample(yy), cv2.INTER_LINEAR, borderValue=(255,255,255))
    return Image.fromarray(grid), xs.tolist(), ys.tolist()
