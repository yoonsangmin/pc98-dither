"""Run one pinned PixelOE operation in its own interpreter and job directory."""

from hashlib import sha256
from importlib.metadata import version
import json
import math
from pathlib import Path
import sys


ENTRY_SHA256 = "7211292cfcbf42a8550a0b080b0e26afd8d8b80bd4b0f70e091721f180c9d072"


def donor_rgb(source):
    import cv2
    import numpy as np
    from PIL import Image

    pixels = np.asarray(source.convert("RGBA"))
    alpha = pixels[..., 3]
    cutoff = max(1, min(250, int(alpha.max())))
    donors = alpha >= cutoff
    _, labels = cv2.distanceTransformWithLabels((~donors).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_5,
                                               labelType=cv2.DIST_LABEL_PIXEL)
    colors = np.zeros((labels.max() + 1, 3), dtype=np.uint8)
    colors[labels[donors]] = pixels[donors, :3]
    return Image.fromarray(colors[labels])


def scalar_target(size):
    width, height = size
    ratio = width / height
    target = math.sqrt(width * height)
    for _ in range(4):
        h = math.sqrt(target**2 / ratio)
        if (int(h * ratio), int(h)) == size:
            return target
        target = math.nextafter(target, math.inf)
    raise ValueError("Could not represent this rectangular legacy target.")


def legacy(rgb, size, patch, recipe, inspect, working_size=None):
    import cv2
    import numpy as np
    from PIL import Image
    from pixeloe.legacy.color import color_quant, match_color
    from pixeloe.legacy.downscale import downscale_mode
    from pixeloe.legacy.outline import expansion_weight, kernel_expansion, outline_expansion
    from pixeloe.legacy.pixelize import pixelize

    if version("pixeloe") != "1.0.0" or sha256(Path(pixelize.__code__.co_filename).read_bytes()).hexdigest() != ENTRY_SHA256:
        raise ValueError("Expected the pinned legacy PixelOE 1.0.0 source.")
    opts = recipe["legacy"]
    width, height = size
    target = inspect["target"] if type(inspect["target"]) is int else scalar_target(size)
    resized = cv2.resize(np.asarray(rgb)[..., ::-1], working_size or (width * patch, height * patch))
    artifact = inspect["artifact"]
    receipt = dict(engine="legacy", backend="opencv", device="cpu", dtype="uint8", revision="1.0.0", patch_size=patch)
    def image(bgr):
        return Image.fromarray(bgr[..., ::-1]), receipt

    if artifact == "pre-resize":
        return image(resized)
    if artifact in ("eroded", "dilated"):
        operation = cv2.erode if artifact == "eroded" else cv2.dilate
        strength = inspect["erode"] if artifact == "eroded" else inspect["dilate"]
        return image(operation(resized, kernel_expansion, iterations=strength))
    if artifact == "weight":
        k = inspect["neighborhood"]
        weight = expansion_weight(resized, k, k // 4 * 2, inspect["avg_scale"], inspect["dist_scale"])
        weight = (np.abs(weight * 2 - 1) * 255).astype(np.uint8)
        return Image.fromarray(cv2.dilate(weight, kernel_expansion, iterations=inspect["dilate"])), receipt
    if artifact == "outline":
        expanded, _ = outline_expansion(resized, inspect["erode"], inspect["dilate"],
                                             inspect["neighborhood"], inspect["avg_scale"], inspect["dist_scale"])
        return image(expanded)
    expanded, weight = resized, None
    if recipe["thickness"] and np.any(np.asarray(rgb) != np.asarray(rgb)[0, 0]):
        expanded, weight = outline_expansion(resized, recipe["thickness"], recipe["thickness"], patch, 9, 4)
    if recipe["color_matching"]:
        expanded = match_color(expanded, resized)
    if artifact == "expanded":
        return image(expanded)
    result = downscale_mode[recipe["mode"]](expanded, target)
    if opts["quantizer"] != "none":
        weights = None
        repeats = int(math.sqrt(patch * opts["colors"]))
        if opts["weighted"]:
            if weight is None:
                weight = np.abs(expansion_weight(resized, patch, (patch // 4) * 2, 9, 4) * 2 - 1)
            weights = cv2.resize(weight, size, interpolation=cv2.INTER_LINEAR) ** (target / 512)
            if not np.isfinite(weights).all() or not weights.max():
                raise ValueError("Legacy weighted K-means needs nonzero finite outline weights.")
            samples = np.maximum(1, (weights / weights.max() * repeats).astype(np.int64)).sum()
            if samples < opts["colors"]:
                raise ValueError("Legacy weighted K-means palette exceeds its repeated pixel sample count.")
        quantized = color_quant(result, opts["colors"], weights, repeats, opts["quantizer"])
        result = match_color(quantized, result, 3)
    if opts["contrast"] != 1 or opts["saturation"] != 1:
        hsv = cv2.cvtColor(result.astype(np.float32) / 255, cv2.COLOR_BGR2HSV)
        hsv[..., 1] = np.clip(hsv[..., 1] * opts["saturation"], 0, 1)
        hsv[..., 2] = np.clip(1 + (hsv[..., 2] - 1) * opts["contrast"], 0, 1)
        result = np.rint(cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR) * 255).clip(0, 255).astype(np.uint8)
    return image(result)


def slang_context(tensor, modern, slang, select_context):
    backend = modern["backend"]
    if backend == "torch":
        return None
    if select_context is None:
        if backend == "auto":
            return None
        raise ValueError("This backend requires SlangPy. Install the optional slang dependency.")
    if backend == "cpu":
        backend += ":" + slang["cpu_isa"]
        if slang["cpu_threads"]:
            backend += ":t" + str(slang["cpu_threads"])
    if backend in ("vulkan", "d3d12") and slang["adapter"]:
        backend += ":" + slang["adapter"]
    ctx = select_context(tensor, backend)
    if ctx and ctx.backend == "cpu" and slang["colorfix_blur"] == "exact" and slang["blur_impl"] == "tiled":
        raise ValueError("Tiled exact blur requires a GPU Slang backend.")
    return ctx


def modern_outline(tensor, ctx, recipe, inspect):
    from pixeloe.torch.minmax import KERNELS, dilate_cont, erode_cont
    from pixeloe.torch.outline import expansion_weight, outline_expansion

    artifact = inspect["artifact"]
    erode, dilate = inspect["erode"], inspect["dilate"]
    options = recipe["modern"]
    args = (erode, dilate, inspect["neighborhood"], inspect["avg_scale"], inspect["dist_scale"],
            options["weight_mapping"], options["weight_normalize"])
    if ctx is None:
        if artifact == "eroded":
            return erode_cont(tensor, KERNELS[erode].to(tensor))
        if artifact == "dilated":
            return dilate_cont(tensor, KERNELS[dilate].to(tensor))
        if artifact == "weight":
            return expansion_weight(tensor, args[2], args[2] // 2, *args[3:])
        return outline_expansion(tensor, *args)[0]
    from pixeloe.slang.ops.outline import morph, outline_expansion as slang_outline

    source = ctx.from_torch(tensor)
    if artifact in ("eroded", "dilated"):
        eroding = artifact == "eroded"
        arr = morph(ctx, source, erode if eroding else dilate, "erode" if eroding else "dilate", int(not eroding))
        result = ctx.to_torch(arr, like=tensor)
        ctx.release(arr)
    elif artifact == "weight":
        from pixeloe.slang.ops.outline import expansion_weight as slang_weight, normalized_weight
        weight = slang_weight(ctx, source, args[2], args[2] // 2, *args[3:], local_stats=recipe["slang"]["local_stats"],
                              stat_padding=recipe["slang"]["stat_padding"])
        image = normalized_weight(ctx, weight)
        result = ctx.to_torch(image, like=tensor).unsqueeze(1)
        ctx.release(image)
    else:
        output, weight = slang_outline(ctx, source, *args, local_stats=recipe["slang"]["local_stats"],
                                       stat_padding=recipe["slang"]["stat_padding"])
        result = ctx.to_torch(output, like=tensor)
        ctx.release(output, weight)
    ctx.release(source)
    return result


def modern_image(rgb, size, patch, recipe, inspect, revision):
    import torch
    from PIL import Image
    from pixeloe.torch.color import quantize_and_dither
    from pixeloe.torch.pixelize import pixelize, select_context
    from pixeloe.torch.utils import pre_resize, to_numpy

    opts, slang = recipe["modern"], recipe["slang"]
    tensor = pre_resize(rgb, size, patch).to(device=opts["device"], dtype=getattr(torch, opts["dtype"]))
    artifact = inspect["artifact"]
    ctx = None if artifact == "pre-resize" else slang_context(tensor, opts, slang, select_context)
    backend = "torch" if ctx is None else ctx.backend
    receipt = dict(engine="modern", backend=backend, device=str(tensor.device), dtype=opts["dtype"],
                   revision=revision, patch_size=patch)
    if artifact == "pre-resize":
        result = tensor
    elif artifact in ("outline", "eroded", "dilated", "weight"):
        result = modern_outline(tensor, ctx, recipe, inspect)
    else:
        quant = opts["quantizer"] != "none"
        pipeline = opts["quant_stage"] == "pipeline"
        kwargs = dict(pixel_size=patch, thickness=recipe["thickness"], mode="nearest" if artifact == "expanded" else recipe["mode"].replace("k-centroid", "k_centroid"),
                      sharpen_mode=opts["sharpen"], sharpen_factor=opts["sharpen_factor"],
                      do_color_match=recipe["color_matching"], do_quant=quant and pipeline and artifact != "expanded", num_colors=opts["colors"],
                      quant_mode=opts["quantizer"], dither_mode=opts["dither"], no_post_upscale=True,
                      return_intermediate=artifact == "expanded", weight_mapping=opts["weight_mapping"],
                      weight_normalize=opts["weight_normalize"])
        if ctx is None:
            result = pixelize(tensor, backend="torch", **kwargs)
        else:
            from pixeloe.slang.pixelize import pixelize as slang_pixelize
            result = slang_pixelize(tensor, context=ctx, **kwargs, **{k: slang[k] for k in
                                    ("colorfix_blur", "blur_impl", "blur_rank", "local_stats", "stat_padding")})
        if artifact == "expanded":
            result = result[1]
        elif quant and not pipeline:
            if ctx is None:
                result = quantize_and_dither(result, num_centroids=opts["colors"], dither_method=opts["dither"])
            else:
                from pixeloe.slang.ops.quant import quantize_and_dither as slang_quantize
                src = ctx.from_torch(result)
                out = slang_quantize(ctx, src, num_centroids=opts["colors"], dither_method=opts["dither"])
                result = ctx.to_torch(out, like=tensor)
                ctx.release(src, out)
    if not torch.isfinite(result).all():
        raise ValueError("PixelOE returned non-finite values for this image and precision.")
    array = to_numpy(result)[0]
    return Image.fromarray(array[..., 0] if array.shape[-1] == 1 else array), receipt


