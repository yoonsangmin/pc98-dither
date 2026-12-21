from PIL import Image
SAMPLING = {
    "area": Image.Resampling.BOX,
    "bicubic": Image.Resampling.BICUBIC,
    "lanczos": Image.Resampling.LANCZOS,
    "nearest": Image.Resampling.NEAREST,
}
def is_object(value, *keys):
    return isinstance(value, dict) and value.keys() == set(keys)

def is_int(value, minimum, maximum):
    return type(value) is int and minimum <= value <= maximum

def valid_grid(grid, source_size):
    if not is_object(grid, "cols", "rows"):
        return False
    for axis, span in zip(("cols", "rows"), source_size):
        edges = grid[axis]
        if not isinstance(edges, list) or not 2 <= len(edges) <= span + 1:
            return False
        if edges[0] != 0 or edges[-1] != span or not all(is_int(edge, 0, span) for edge in edges):
            return False
        if any(left >= right for left, right in zip(edges, edges[1:])):
            return False
    return True
