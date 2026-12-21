"""Keep source pixels, maps and gradient points in one sampling geometry."""

from dataclasses import dataclass

import numpy as np
from PIL import Image

from project import SAMPLING


@dataclass(frozen=True)
class Contain:
    size: tuple
    fitted: tuple
    offset: tuple
    method: Image.Resampling
    grid: tuple | None = None

    @classmethod
    def from_output(cls, source_size, output, grid=None):
        size = output["width"], output["height"]
        method = SAMPLING[output["sampling"]]
        if grid:
            grid = (tuple(grid["cols"]), tuple(grid["rows"]))
            source_size = tuple(len(axis) - 1 for axis in grid)
            method = Image.Resampling.NEAREST
        scale = min(canvas / original for canvas, original in zip(size, source_size))
        fitted = tuple(max(1, round(original * scale)) for original in source_size)
        offset = tuple((canvas - art) // 2 for canvas, art in zip(size, fitted))
        return cls(size, fitted, offset, method, grid)

    def fit(self, image, background=0, method=None):
        canvas = Image.new(image.mode, self.size, background)
        canvas.paste(image.resize(self.fitted, self.method if method is None else method), self.offset)
        return canvas

    def sample(self, image, background=0):
        if self.grid:
            image = Image.fromarray(self.cells(image))
        return self.fit(image, background)

    def cells(self, image):
        cols, rows = self.grid
        area = np.diff(rows)[:, None] * np.diff(cols)
        pixels = np.asarray(image, dtype=np.float32)
        if image.mode == "RGBA":
            pixels[..., :3] *= pixels[..., 3:4]
        sums = np.add.reduceat(np.add.reduceat(pixels, rows[:-1], axis=0), cols[:-1], axis=1)
        if image.mode == "RGBA":
            sums[..., :3] /= np.maximum(sums[..., 3:4], 1)
            sums[..., 3] /= area
        else:
            sums /= area if pixels.ndim == 2 else area[..., None]
        return np.rint(sums).clip(0, 255).astype(np.uint8)

    def point(self, xy):
        if not self.grid:
            return [origin + fraction * max(1, span - 1) for fraction, origin, span in zip(xy, self.offset, self.fitted)]
        result = []
        for fraction, origin, span, edges in zip(xy, self.offset, self.fitted, self.grid):
            count = len(edges) - 1
            position = np.interp(fraction * edges[-1], edges, np.arange(len(edges)))
            result.append(origin + float(np.clip(position * span / count - 0.5, 0, span - 1)))
        return result
