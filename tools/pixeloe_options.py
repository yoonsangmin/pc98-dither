"""PixelOE recipe, inspector parameters, and allocation limits shared by both front ends."""

from copy import deepcopy
import math


REVISION = "7ce444b36d3876a151d845d4493240e904454d89"
LEGACY_MODES = ("contrast", "center", "k-centroid", "bicubic", "nearest")
MODERN_MODES = ("contrast", "k-centroid", "lanczos", "nearest", "nearest-exact", "bilinear", "bicubic", "area")
ARTIFACTS = ("native", "enlarged", "pre-resize", "expanded", "outline", "eroded", "dilated", "weight")
MORPHOLOGY = ("outline", "eroded", "dilated", "weight")


def choice(label, default, *choices):
    return dict(label=label, default=default, choices=choices)


def number(label, default, low, high, step=1):
    return dict(label=label, default=default, min=low, max=high, step=step)


FIELDS = {
    "engine": choice("Engine", "legacy", "legacy", "modern"),
    "patch_size": choice("Working pixels per output pixel", "auto", "auto", *range(1, 33)),
    "mode": choice("Downsampler", "k-centroid", *dict.fromkeys(LEGACY_MODES + MODERN_MODES)),
    "thickness": number("Pre-scale outline expansion", 0, 0, 8),
    "color_matching": dict(label="Match source color", default=False),
    "mix": number("PixelOE mix", 0.85, 0, 1, 0.05),
    "adaptive": dict(label="Adapt mix to local contrast", default=True),
    "legacy.contrast": number("Contrast", 1.0, 0, 8, "any"),
    "legacy.saturation": number("Saturation", 1.0, 0, 8, "any"),
    "legacy.quantizer": choice("Quantizer", "none", "none", "kmeans", "maxcover"),
    "legacy.colors": number("Requested colors", 32, 2, 256),
    "legacy.weighted": dict(label="Weight K-means by outline", default=False),
    "modern.weight_mapping": choice("Outline weights", "current", "current", "polarity", "contrast_ratio", "contrast_gated"),
    "modern.weight_normalize": choice("Normalize weights", "global", "global", "per_image", "none"),
    "modern.sharpen": choice("Sharpen", "none", "none", "unsharp", "laplacian"),
    "modern.sharpen_factor": number("Sharpen factor", 0.5, -16, 16, "any"),
    "modern.quantizer": choice("Quantizer", "none", "none", "kmeans", "weighted-kmeans", "repeat-kmeans"),
    "modern.quant_stage": choice("Quantize", "pipeline", "pipeline", "after"),
    "modern.colors": number("Requested colors", 32, 2, 256),
    "modern.dither": choice("Dither", "none", "none", "ordered", "error_diffusion"),
    "modern.backend": choice("Execution backend", "torch", "torch", "auto", "cpu", "cuda", "vulkan", "d3d12"),
    "modern.device": choice("Tensor device", "cpu", "cpu", "cuda", "mps", "xpu"),
    "modern.dtype": choice("Tensor precision", "float32", "float32", "float16", "bfloat16"),
    "slang.local_stats": choice("Local statistics", "lattice", "lattice", "sliding"),
    "slang.stat_padding": choice("Sliding padding", "zero", "zero", "replicate"),
    "slang.colorfix_blur": choice("Color-match blur", "exact", "exact", "separable"),
    "slang.blur_impl": choice("Exact blur implementation", "lowrank", "lowrank", "direct", "sym", "tiled"),
    "slang.blur_rank": number("Low-rank components", 1, 1, 65),
    "slang.adapter": dict(label="GPU adapter index or name", default="", text=True),
    "slang.cpu_isa": choice("CPU instruction set", "slang", "slang", "sse2", "avx2", "avx512"),
    "slang.cpu_threads": number("CPU threads (0 = runtime default)", 0, 0, 256),
}
INSPECT = {
    "artifact": choice("Output", "native", *ARTIFACTS),
    "scale": number("Nearest enlargement", 4, 1, 32),
    "erode": number("Erosion strength", 2, 1, 8),
    "dilate": number("Dilation strength", 2, 1, 8),
    "neighborhood": number("Luminance neighborhood", 16, 2, 32),
    "avg_scale": number("Average luminance weight", 10.0, -100, 100, "any"),
    "dist_scale": number("Detail distance weight", 3.0, -100, 100, "any"),
}
WEIGHT_FIELDS = ("neighborhood", "avg_scale", "dist_scale")
INSPECT_FIELDS = {
    engine: {
        "native": (), "enlarged": ("scale",), "pre-resize": (), "expanded": (),
        "eroded": ("erode",), "dilated": ("dilate",), "outline": ("erode", "dilate", *WEIGHT_FIELDS),
        "weight": ("dilate", *WEIGHT_FIELDS) if engine == "legacy" else WEIGHT_FIELDS,
    } for engine in ("legacy", "modern")
}
CATALOG = dict(fields=FIELDS, inspector=INSPECT, inspector_fields=INSPECT_FIELDS,
               modes=dict(legacy=LEGACY_MODES, modern=MODERN_MODES))


def defaults():
    result = {}
    for key, field in FIELDS.items():
        group, sep, leaf = key.partition(".")
        target = result.setdefault(group, {}) if sep else result
        target[leaf or group] = field["default"]
    return result


DEFAULTS = defaults()
OLD_KEYS = ("mode", "thickness", "mix", "adaptive")


def valid_value(value, spec):
    if "choices" in spec:
        return any(type(value) is type(option) and value == option for option in spec["choices"])
    if "min" in spec:
        types = (int,) if type(spec["default"]) is int else (int, float)
        return type(value) in types and spec["min"] <= value <= spec["max"]
    if spec.get("text"):
        return isinstance(value, str) and len(value) <= 100 and all(c.isprintable() and c != ":" for c in value)
    return type(value) is bool


def checked_recipe(recipe, old=False):
    if old:
        if not isinstance(recipe, dict) or set(recipe) != set(OLD_KEYS):
            raise ValueError("Invalid legacy PixelOE settings.")
        recipe = {**deepcopy(DEFAULTS), **recipe}
    if not isinstance(recipe, dict) or recipe.keys() != DEFAULTS.keys():
        raise ValueError("PixelOE settings have missing or unknown fields.")
    for key, spec in FIELDS.items():
        group, _, leaf = key.partition(".")
        value = recipe[group]
        if leaf:
            if not isinstance(value, dict) or value.keys() != DEFAULTS[group].keys():
                raise ValueError(f"Invalid PixelOE {group} fields.")
            value = value[leaf]
        if not valid_value(value, spec):
            raise ValueError(f"Invalid PixelOE {key}.")
    engine = recipe["engine"]
    if recipe["mode"] not in CATALOG["modes"][engine]:
        raise ValueError(f"The {engine} engine does not support this downsampler.")
    modern, legacy = recipe["modern"], recipe["legacy"]
    patch = recipe["patch_size"]
    if engine == "legacy":
        if legacy["quantizer"] == "maxcover" and legacy["weighted"]:
            raise ValueError("Legacy MAXCOVERAGE has no weighted mode.")
        if patch != "auto" and patch < 4 and (recipe["thickness"] or legacy["weighted"] and legacy["quantizer"] == "kmeans"):
            raise ValueError("Legacy outline weights require a patch of at least 4.")
    else:
        weighted = modern["quantizer"] in ("weighted-kmeans", "repeat-kmeans")
        if recipe["thickness"] > 6 or patch == 1 and (recipe["thickness"] or weighted):
            raise ValueError("Modern thickness is 0 to 6. Outline weights require a patch of at least 2.")
        if weighted and modern["quant_stage"] == "after":
            raise ValueError("After-pixelization quantization supports unweighted K-means.")
        if modern["backend"] == "cpu" and recipe["slang"]["blur_impl"] == "tiled" and recipe["slang"]["colorfix_blur"] == "exact":
            raise ValueError("Tiled exact blur requires a GPU Slang backend.")
        if modern["backend"] not in ("auto", "torch") and modern["dtype"] == "bfloat16":
            raise ValueError("Explicit Slang backends require float16 or float32 tensors.")
    return recipe


def inspect_options(options, engine="legacy"):
    if not isinstance(options, dict) or options.keys() - INSPECT.keys() - {"target"}:
        raise ValueError("Unknown PixelOE inspector options.")
    artifact = options.get("artifact", "native")
    if not valid_value(artifact, INSPECT["artifact"]):
        raise ValueError("Unknown PixelOE artifact.")
    active = ("artifact", *INSPECT_FIELDS[engine][artifact])
    result = {}
    for key, spec in INSPECT.items():
        value = options.get(key, spec["default"]) if key in active else spec["default"]
        if not valid_value(value, spec):
            raise ValueError(f"Invalid PixelOE inspector {key}.")
        result[key] = value
    target = options.get("target")
    if target is not None:
        sizes = target if isinstance(target, list) and len(target) == 2 else [target]
        if not all(type(item) is int and 1 <= item <= 1024 for item in sizes):
            raise ValueError("Inspector target needs a geometric mean or [width,height], 1 to 1024.")
    result["target"] = target
    return result


def dimensions(source_size, fitted, target):
    if target is None:
        return tuple(fitted)
    if isinstance(target, list):
        return tuple(target)
    ratio = source_size[0] / source_size[1]
    height = (target**2 / ratio)**0.5
    return int(height * ratio), int(height)


def choose_patch(recipe, size):
    patch = recipe["patch_size"]
    if patch == "auto":
        choices = (4,) if recipe["engine"] == "modern" else (16, 8, 4)
        patch = next((p for p in choices if math.prod(size) * p**2 <= 2048**2), None)
        if patch is None:
            raise ValueError("Automatic PixelOE patch exceeds the working image budget.")
    return patch


def job_geometry(recipe, inspect, source_size, fitted):
    target = inspect["target"]
    native = dimensions(source_size, fitted, target)
    patch = choose_patch(recipe, native)
    working = tuple(n * patch for n in native)
    if recipe["engine"] == "legacy" and type(target) is int:
        ratio = source_size[0] / source_size[1]
        h = (target**2 * patch**2 / ratio)**0.5
        working = int(h * ratio), int(h)
        if min(working) < 1:
            raise ValueError("PixelOE scalar target rounds to an empty working image.")
        native = dimensions(working, fitted, target)
    plan(recipe, inspect, native, working, patch)
    return native, working, patch


def plan(recipe, inspect, size, working_size=None, patch=None):
    if min(size) < 1 or max(size) > 2048:
        raise ValueError("PixelOE native dimensions must be 1 to 2048 per side.")
    area = math.prod(size)
    modern = recipe["engine"] == "modern"
    patch = patch or choose_patch(recipe, size)
    working_size = working_size or tuple(n * patch for n in size)
    working = math.prod(working_size)
    artifact = inspect["artifact"]
    enlargement = inspect["scale"] if artifact == "enlarged" else 1
    if (max(working, area * enlargement**2) > 2048**2
            or max(max(working_size), max(size) * enlargement) > 8192):
        raise ValueError("PixelOE intermediate limit is 4,194,304 pixels and 8192 per side.")
    active = INSPECT_FIELDS[recipe["engine"]][artifact]
    if artifact in MORPHOLOGY:
        if modern and any(inspect[key] > 6 for key in ("erode", "dilate") if key in active):
            raise ValueError("Modern morphology strengths are 1 to 6.")
        if not modern and "neighborhood" in active and inspect["neighborhood"] < 4:
            raise ValueError("Legacy morphology requires a neighborhood of at least 4.")
    group = recipe[recipe["engine"]]
    downsampling = artifact in ("native", "enlarged")
    quantizing = downsampling and group["quantizer"] != "none"
    weighted = quantizing and (group["quantizer"] in ("weighted-kmeans", "repeat-kmeans") if modern else group["weighted"])
    strength = max((inspect[key] for key in ("erode", "dilate") if key in active), default=0) if artifact in MORPHOLOGY else recipe["thickness"]
    estimate = working * 32
    if modern and strength and artifact != "pre-resize":
        kernel = (0, 3, 3, 3, 5, 5, 7)[strength]
        estimate = max(estimate, working * 3 * kernel**2 * 8)
    needs_weights = artifact in ("weight", "outline") or artifact not in MORPHOLOGY + ("pre-resize",) and (strength or weighted)
    if needs_weights:
        k = inspect["neighborhood"] if artifact in MORPHOLOGY else patch
        stride = k // 2 if modern else k // 4 * 2
        windows = math.prod(n // stride + 1 for n in working_size)
        estimate = max(estimate, windows * (2 * k)**2 * (12 if modern else 9))
    if modern and downsampling and recipe["mode"] == "lanczos" and patch > 1:
        estimate = max(estimate, max(size)**2 * patch * 48)
    if modern and downsampling and recipe["mode"] == "k-centroid":
        estimate = max(estimate, working * 80)
    if quantizing:
        if not modern and group["quantizer"] == "kmeans" and not group["weighted"] and group["colors"] > area:
            raise ValueError("Legacy palette size exceeds the number of output pixels.")
        repeat = 4 if group["quantizer"] == "repeat-kmeans" else 1
        estimate = max(estimate, area * group["colors"] * repeat * 36)
        if not modern and group["weighted"]:
            estimate = max(estimate, area * int(math.sqrt(patch * group["colors"])) * 160)
    if estimate > 768 * 1024**2:
        raise ValueError("PixelOE estimated working arrays exceed 768 MiB. Reduce target, patch or palette size.")
    return patch


def valid_receipt(receipt):
    if not isinstance(receipt, dict) or set(receipt) != {"engine", "backend", "device", "dtype", "revision", "patch_size"}:
        return False
    if not valid_value(receipt["patch_size"], number("Patch", 4, 1, 32)):
        return False
    if receipt["engine"] == "legacy":
        return (receipt["backend"], receipt["device"], receipt["dtype"], receipt["revision"]) == ("opencv", "cpu", "uint8", "1.0.0")
    device = receipt["device"]
    if not isinstance(device, str) or len(device) > 32:
        return False
    name, separator, index = device.partition(":")
    return (receipt["engine"] == "modern" and receipt["revision"] == REVISION
            and receipt["backend"] in ("torch", "cpu", "vulkan", "d3d12", "cuda")
            and name in FIELDS["modern.device"]["choices"] and (not separator or index.isdecimal())
            and receipt["dtype"] in FIELDS["modern.dtype"]["choices"])


def receipt_matches(receipt, recipe, fitted):
    if receipt["engine"] != recipe["engine"] or receipt["patch_size"] != choose_patch(recipe, fitted):
        return False
    if recipe["engine"] == "legacy":
        return True
    opts = recipe["modern"]
    device = receipt["device"].partition(":")[0]
    if device != opts["device"] or receipt["dtype"] != opts["dtype"]:
        return False
    if opts["backend"] != "auto":
        return receipt["backend"] == opts["backend"]
    if opts["dtype"] == "bfloat16":
        return receipt["backend"] == "torch"
    candidates = {"cpu": ("cpu", "torch"), "cuda": ("cuda", "vulkan", "d3d12", "torch")}
    return receipt["backend"] in candidates.get(device, ("torch",))


def processing_options(recipe):
    group = recipe["engine"]
    values = {key: recipe[key] for key in ("engine", "patch_size", "color_matching")}
    values[group] = {k: float(v) if type(DEFAULTS[group][k]) is float else v for k, v in recipe[group].items()}
    if group == "modern" and recipe["modern"]["backend"] != "torch":
        values["slang"] = recipe["slang"]
    return values
