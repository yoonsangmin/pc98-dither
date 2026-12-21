"""Source-backed thin-line sampling on an existing sprite grid."""

import numpy as np


def luma(rgb):
    return np.asarray(rgb)[..., :3] @ np.array([0.2126, 0.7152, 0.0722])


def shifted(array, dx, dy):
    height, width = array.shape
    pad = max(abs(dx), abs(dy))
    padded = np.pad(array, pad, mode='edge')
    return padded[pad + dy:pad + dy + height, pad + dx:pad + dx + width]


def ridge_evidence(source, step):
    light = luma(source)
    opaque = source[:, :, 3] > 0
    surroundings = np.where(opaque, light, 255)
    distance = max(2, round(step * 0.64))
    diagonal = round(distance * 0.71)
    response = np.zeros_like(light)
    for dx, dy in [(distance, 0), (0, distance), (diagonal, diagonal), (diagonal, -diagonal)]:
        sides = np.minimum(shifted(surroundings, dx, dy), shifted(surroundings, -dx, -dy))
        response = np.maximum(response, sides - light)
    return opaque & (light < 100) & (response >= 22), response


def thin(mask):
    ys, xs = np.where(mask)
    output = np.zeros_like(mask)
    if len(xs) == 0:
        return output
    left, right, top, bottom = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    work = np.pad(mask[top:bottom, left:right].astype(np.uint8), 1)
    while True:
        count = 0
        for phase in range(2):
            p = [work[:-2, 1:-1], work[:-2, 2:], work[1:-1, 2:], work[2:, 2:],
                 work[2:, 1:-1], work[2:, :-2], work[1:-1, :-2], work[:-2, :-2]]
            total = sum(p)
            transitions = sum(((p[i] == 0) & (p[(i + 1) % 8] == 1)).astype(np.uint8) for i in range(8))
            if phase == 0:
                cross = (p[0] * p[2] * p[4] == 0) & (p[2] * p[4] * p[6] == 0)
            else:
                cross = (p[0] * p[2] * p[6] == 0) & (p[0] * p[4] * p[6] == 0)
            remove = (work[1:-1, 1:-1] > 0) & (total >= 2) & (total <= 6) & (transitions == 1) & cross
            count += int(remove.sum())
            work[1:-1, 1:-1][remove] = 0
        if count == 0:
            break
    output[top:bottom, left:right] = work[1:-1, 1:-1]
    return output


def box_count(mask, radius):
    padded = np.pad(mask.astype(np.int32), radius, mode='reflect')
    integral = np.pad(padded, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    size = radius * 2 + 1
    return integral[size:, size:] - integral[:-size, size:] - integral[size:, :-size] + integral[:-size, :-size]


def bright_features(source, step):
    rgb = source[:, :, :3].astype(np.int16)
    bright = (source[:, :, 3] > 0) & (luma(rgb) >= 130)
    maximum, minimum = np.argmax(rgb, axis=2), np.argmin(rgb, axis=2)
    groups = maximum * 3 + minimum + 1
    groups[np.max(rgb, axis=2) - np.min(rgb, axis=2) < 35] = 0
    features = np.zeros(bright.shape, dtype=bool)
    for group in np.unique(groups[bright]):
        pixels = bright & (groups == group)
        nearby = box_count(pixels, max(1, round(step * 2.5)))
        features |= pixels & (nearby <= 16 * step * step)
    return features


def palette_color(rgb, palette):
    distances = np.sum((palette[:, :3].astype(float) - rgb) ** 2, axis=1)
    distances[0] = np.inf
    return palette[np.argmin(distances)]


def modal_grid(source, cols, rows):
    output = np.zeros((len(rows) - 1, len(cols) - 1, 4), dtype=np.uint8)
    for y, (top, bottom) in enumerate(zip(rows, rows[1:])):
        for x, (left, right) in enumerate(zip(cols, cols[1:])):
            colors, counts = np.unique(source[top:bottom, left:right].reshape(-1, 4), axis=0, return_counts=True)
            output[y, x] = colors[np.argmax(counts)]
    return output


def mapped_grid(image, palette):
    output = image.copy()
    for y, x in np.argwhere(image[:, :, 3] > 0):
        output[y, x] = palette_color(image[y, x, :3], palette)
    output[image[:, :, 3] == 0] = 0
    return output


def describe_cells(source, cols, rows, ridge, response, skeleton, highlights):
    records = []
    for y, (top, bottom) in enumerate(zip(rows, rows[1:])):
        for x, (left, right) in enumerate(zip(cols, cols[1:])):
            pixels = source[top:bottom, left:right]
            opaque = pixels[:, :, 3] > 0
            if not np.any(opaque):
                continue
            stroke = ridge[top:bottom, left:right]
            ys, xs = np.where(stroke)
            center = skeleton[top:bottom, left:right]
            cy, cx = np.where(center)
            normal = [0, 0]
            if len(cx) >= 3:
                _, vectors = np.linalg.eigh(np.cov(np.stack([cx, cy])))
                tangent = vectors[:, -1]
                direction = np.array([-tangent[1], tangent[0]])
                normal = np.round(direction / np.max(np.abs(direction))).astype(int).tolist()
            span = max(np.ptp(xs) / pixels.shape[1], np.ptp(ys) / pixels.shape[0]) if len(xs) else 0
            stroke_rgb = pixels[:, :, :3][stroke]
            if len(stroke_rgb):
                median = np.median(stroke_rgb, axis=0)
                distances = np.sum((stroke_rgb.astype(float) - median) ** 2, axis=1)
                representative = stroke_rgb[np.argmin(distances)].tolist()
            else:
                representative = [0, 0, 0]
            records.append(dict(x=x, y=y, bounds=[left, top, right, bottom],
                                alpha_coverage=float(np.mean(opaque)),
                                ridge_coverage=float(np.mean(stroke)), ridge_span=float(span),
                                center_length=len(cx) / max(pixels.shape[:2]), normal=normal,
                                ridge_rgb=representative,
                                ridge_contrast=float(np.median(response[top:bottom, left:right][stroke])) if len(xs) else 0,
                                small_bright_coverage=float(np.mean(highlights[top:bottom, left:right]))))
    return records


def preserve_lines(source, cols, rows, baseline, palette=None, min_ridge_coverage=0.12, min_center_length=0.38):
    """Return corrected RGBA, changed-cell evidence, and the source ridge mask."""
    step = min(np.median(np.diff(cols)), np.median(np.diff(rows)))
    ridge, response = ridge_evidence(source, step)
    evidence = describe_cells(source, cols, rows, ridge, response, thin(ridge), bright_features(source, step))
    lookup = {(cell['x'], cell['y']): cell for cell in evidence}
    output = baseline.copy()
    changes = []
    protected = []

    def ridge_color(cell):
        rgb = np.array(cell['ridge_rgb'])
        return palette_color(rgb, palette) if palette is not None else np.array([*rgb, 255], dtype=np.uint8)

    for cell in evidence:
        if cell['ridge_coverage'] < min_ridge_coverage or cell['ridge_span'] < 0.57 or cell['center_length'] < min_center_length:
            continue
        x, y = cell['x'], cell['y']
        previous = baseline[y, x]
        if previous[3]:
            if luma(previous) > 115 and cell['small_bright_coverage'] >= 0.25:
                protected.append(cell)
                continue
            if cell['ridge_coverage'] < min_ridge_coverage * 2 and cell['center_length'] < 0.75:
                continue
        dx, dy = cell['normal']
        suppressed = False
        for sign in [-1, 1]:
            adjacent = lookup.get((x + dx * sign, y + dy * sign))
            if adjacent is None:
                continue
            color = baseline[adjacent['y'], adjacent['x']]
            if color[3] and luma(color) < 38 and adjacent['center_length'] >= 0.20:
                suppressed = True
        if suppressed:
            continue
        color = ridge_color(cell)
        if previous[3] and luma(previous) - luma(color) < 8:
            continue
        if not previous[3] and cell['alpha_coverage'] < 0.17:
            continue
        if np.array_equal(previous, color):
            continue
        output[y, x] = color
        changes.append(dict(cell, before=previous.tolist(), after=color.tolist(),
                            reason='source ridge centerline without a parallel existing ink cell'))
    for cell in protected:
        dx, dy = cell['normal']
        if abs(dx) + abs(dy) != 1:
            continue
        proposals = []
        for sign in [-1, 1]:
            adjacent = lookup.get((cell['x'] + dx * sign, cell['y'] + dy * sign))
            if adjacent is None or output[adjacent['y'], adjacent['x'], 3]:
                continue
            if adjacent['ridge_coverage'] < min_ridge_coverage or adjacent['ridge_span'] < 0.57:
                continue
            left, top, right, bottom = cell['bounds']
            if dx:
                edge = right if sign * dx > 0 else left
                first, second = ridge[top:bottom, edge - 1], ridge[top:bottom, edge]
            else:
                edge = bottom if sign * dy > 0 else top
                first, second = ridge[edge - 1, left:right], ridge[edge, left:right]
            connected = int(np.sum(first & second))
            if connected >= max(1, round(len(first) * 0.25)):
                proposals.append((adjacent['ridge_coverage'], connected, adjacent))
        if not proposals:
            continue
        _, connected, adjacent = max(proposals, key=lambda proposal: (proposal[0], proposal[1]))
        x, y = adjacent['x'], adjacent['y']
        color = ridge_color(adjacent)
        previous = baseline[y, x]
        output[y, x] = color
        changes.append(dict(adjacent, before=previous.tolist(), after=color.tolist(),
                            reason='source-connected outer stroke beside a protected bright core',
                            protected_core=[cell['x'], cell['y']], shared_boundary_ink_pixels=connected))
    return output, changes, ridge
