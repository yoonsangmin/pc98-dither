import subprocess,sys,json
import numpy as np
from PIL import Image
from sprite_lines import preserve_lines
from geometry import Contain
from project import valid_grid
def run_backend(args, label):
    try:
        subprocess.run([str(arg) for arg in args], check=True, capture_output=True, timeout=240,
                       creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
    except subprocess.TimeoutExpired:
        raise ValueError(f"{label} preparation timed out.") from None
    except subprocess.CalledProcessError as error:
        lines = error.stderr.decode(errors="replace").strip().splitlines()
        detail = lines[-1][:240] if lines else f"exit status {error.returncode}"
        raise ValueError(f"{label} preparation failed. {detail}") from None
    except OSError:
        raise ValueError(f"Could not launch {label}.") from None

def read_result(path, size):
    with Image.open(path, formats=("PNG",)) as image:
        if image.size != size:
            raise ValueError("Sampling backend returned unexpected dimensions.")
        return image.copy()

def hybrid_weights(source, size, mix):
    pixels = np.asarray(source, dtype=np.float32)
    rgb, alpha = pixels[..., :3], pixels[..., 3] / 255

    def average(values):
        return np.asarray(Image.fromarray(values).resize(size, Image.Resampling.BOX))

    coverage = average(alpha)
    divisor = np.maximum(coverage, 1e-6)
    means = np.stack([average(alpha * channel) / divisor for channel in rgb.transpose(2, 0, 1)])
    squares = np.stack([average(alpha * channel**2) / divisor for channel in rgb.transpose(2, 0, 1)])
    contrast = np.sqrt(np.maximum(squares - means**2, 0).mean(axis=0))
    detail = np.clip((contrast - 22) / (73 - 22), 0, 1)
    edge = 4 * coverage * (1 - coverage) * 0.24
    return mix * (0.10 / 0.85 + (1 - 0.10 / 0.85) * np.maximum(detail**2 * (3 - 2 * detail), edge))

def prepare_snapper(source, output, sampling, backend, folder):
    opts = sampling["snapper"]
    if opts["hint"] > min(source.size) / 2:
        raise ValueError("Pixel Snapper grid hint must be at most half the shorter source side.")
    pixels = np.array(source)
    pixels[..., 3] = np.where(pixels[..., 3] >= 128, 255, 0)
    pixels[pixels[..., 3] == 0] = 0
    input_path, prefix = folder / "source.png", folder / "snapper"
    Image.fromarray(pixels).save(input_path)
    run_backend([backend.path, input_path, prefix, opts["hint"] or "auto", "000000,ffffff"], "Pixel Snapper")
    info_path = folder / "snapper-grid.json"
    if info_path.stat().st_size > 128 * 1024:
        raise ValueError("Pixel Snapper returned too many grid edges.")
    metadata = json.loads(info_path.read_text(encoding="utf-8"))
    grid = {axis: metadata[axis] for axis in ("cols", "rows")} if isinstance(metadata, dict) and (
        "cols" in metadata and "rows" in metadata) else None
    if not valid_grid(grid, source.size) or metadata.get("source_size") != list(source.size):
        raise ValueError("Pixel Snapper returned invalid grid edges.")
    grid_size = len(grid["cols"]) - 1, len(grid["rows"]) - 1
    if metadata.get("output_size") != list(grid_size):
        raise ValueError("Pixel Snapper returned inconsistent grid dimensions.")
    modal = read_result(folder / "snapper-rebuilt-modal.png", grid_size).convert("RGBA")
    transform = Contain.from_output(source.size, output, grid)
    if opts["recover_lines"]:
        recovered, _, _ = preserve_lines(pixels, grid["cols"], grid["rows"], np.asarray(modal))
        modal = Image.fromarray(recovered)
    baseline = transform.cells(source)
    rgb = np.array(modal)[..., :3].copy()
    # An opaque aligned cell can lack a native RGB donor if transparent pixels won the modal vote.
    missing = (np.asarray(modal)[..., 3] == 0) & (baseline[..., 3] >= 128)
    rgb[missing] = baseline[missing, :3]
    return transform, transform.fit(Image.fromarray(rgb)), grid, {}
