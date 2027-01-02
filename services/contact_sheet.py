"""
Visual Contact Sheet Rendering, Detail Crops & Watermarked Preview Cards
for ComfyUI-RefStyleLoRA.

Services layer (leaf): depends ONLY on stdlib, NumPy, Pillow, and `domain.visual_metrics`.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from ..domain import visual_metrics


def _load_ui_font(size: int) -> ImageFont.ImageFont:
    candidates = [
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/System/Library/Fonts/PingFang.ttc",
    ]
    for fp in candidates:
        if os.path.isfile(fp):
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _fit_cover(im: Image.Image, target_size: Tuple[int, int]) -> Image.Image:
    tw, th = target_size
    iw, ih = im.size
    scale = max(tw / max(iw, 1), th / max(ih, 1))
    nw, nh = max(1, int(round(iw * scale))), max(1, int(round(ih * scale)))
    resized = im.resize((nw, nh), Image.Resampling.LANCZOS)
    left = max(0, (nw - tw) // 2)
    top = max(0, (nh - th) // 2)
    return resized.crop((left, top, left + tw, top + th))


def _load_first_preview_pil(preview_paths: Sequence[str], size: Tuple[int, int]) -> Image.Image:
    for p in preview_paths:
        if not p or p.startswith("<"):
            continue
        if os.path.isfile(p):
            try:
                im = Image.open(p).convert("RGB")
                return _fit_cover(im, size)
            except Exception:
                continue
    placeholder = Image.new("RGB", size, (36, 40, 52))
    draw = ImageDraw.Draw(placeholder)
    draw.text((12, size[1] // 2 - 8), "No Preview", fill=(160, 170, 190))
    return placeholder


def _load_multi_sample_tile_pil(
    preview_paths: Sequence[str],
    size: Tuple[int, int],
    benchmark_path: Optional[str] = None,
) -> Tuple[Image.Image, str]:
    """
    Build a theme-unbiased candidate tile:
      - Priority 1: Standardized Same-Prompt/Same-Seed Benchmark Cover (alone or side-by-side with cover -> '基准')
      - Priority 2: Multi-Sample Strip when 2-3 distinct preview images exist ('多图')
      - Priority 3: Standard single cover ('')
    """
    tw, th = size
    real_pils: List[Image.Image] = []
    used_bench = False

    if benchmark_path and os.path.isfile(benchmark_path):
        try:
            real_pils.append(Image.open(benchmark_path).convert("RGB"))
            used_bench = True
        except Exception:
            pass

    for p in preview_paths:
        if not p or str(p).startswith("<"):
            continue
        if benchmark_path and os.path.abspath(str(p)) == os.path.abspath(str(benchmark_path)):
            continue
        if os.path.isfile(p):
            try:
                real_pils.append(Image.open(p).convert("RGB"))
                if len(real_pils) >= (2 if used_bench else 3):
                    break
            except Exception:
                continue

    if not real_pils:
        placeholder = Image.new("RGB", size, (36, 40, 52))
        draw = ImageDraw.Draw(placeholder)
        draw.text((12, th // 2 - 8), "No Preview", fill=(160, 170, 190))
        return placeholder, ""

    if len(real_pils) == 1:
        return _fit_cover(real_pils[0], size), ("基准" if used_bench else "")

    canvas = Image.new("RGB", size, (16, 20, 30))
    gap = 2
    if len(real_pils) == 2:
        w1 = (tw - gap) // 2
        w2 = tw - gap - w1
        canvas.paste(_fit_cover(real_pils[0], (w1, th)), (0, 0))
        canvas.paste(_fit_cover(real_pils[1], (w2, th)), (w1 + gap, 0))
    else:
        w1 = int(tw * 0.54)
        w2 = tw - gap - w1
        h1 = (th - gap) // 2
        h2 = th - gap - h1
        canvas.paste(_fit_cover(real_pils[0], (w1, th)), (0, 0))
        canvas.paste(_fit_cover(real_pils[1], (w2, h1)), (w1 + gap, 0))
        canvas.paste(_fit_cover(real_pils[2], (w2, h2)), (w1 + gap, h1 + gap))
    return canvas, ("基准" if used_bench else "多图")


def extract_character_focus_crop(
    reference_image: Image.Image,
    target_max: int = 768,
) -> Image.Image:
    """
    Extract a sharp upper-body / head-focused zoom crop for dual-image blind character ID.
    Evaluates both medium (44%) and tight distant-subject (30%) high-energy windows so small
    or full-body characters (hair ornaments, ear wings, halos, pupils) become crystal-clear!
    """
    rgb = reference_image.convert("RGB")
    w, h = rgb.size
    if min(w, h) < 260:
        return rgb

    scale = 256.0 / max(w, h)
    sw, sh = max(32, int(round(w * scale))), max(32, int(round(h * scale)))
    arr = np.asarray(rgb.resize((sw, sh), Image.Resampling.BILINEAR), dtype=np.float32)
    gray = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    gx = np.abs(np.diff(gray, axis=1, append=gray[:, -1:]))
    gy = np.abs(np.diff(gray, axis=0, append=gray[-1:, :]))
    edge = gx + gy
    cmax = np.max(arr, axis=2)
    cmin = np.min(arr, axis=2)
    sat = (cmax - cmin) / np.maximum(cmax, 1.0)
    sal = edge * (0.7 + 0.6 * sat)

    best_box = (int(w * 0.2), int(h * 0.05), int(w * 0.8), int(h * 0.62))
    best_score = -1.0
    for frac, f_bias in ((0.44, 1.05), (0.30, 1.0)):
        cw = max(180, min(w, int(round(w * frac))))
        ch = max(180, min(h, int(round(h * frac))))
        for gx_pos in (0.15, 0.35, 0.50, 0.65, 0.85):
            for gy_pos, y_bias in ((0.18, 1.22), (0.35, 1.18), (0.55, 1.00)):
                x0 = int(round((w - cw) * gx_pos))
                y0 = int(round((h - ch) * gy_pos))
                x0 = max(0, min(x0, w - cw))
                y0 = max(0, min(y0, h - ch))
                sx0, sy0 = max(0, int(x0 * scale)), max(0, int(y0 * scale))
                sx1 = max(sx0 + 1, min(sw, int((x0 + cw) * scale)))
                sy1 = max(sy0 + 1, min(sh, int((y0 + ch) * scale)))
                patch = sal[sy0:sy1, sx0:sx1]
                if patch.size == 0:
                    continue
                sc = (float(patch.mean()) + 0.45 * float(np.percentile(patch, 92))) * y_bias * f_bias
                if sc > best_score:
                    best_score = sc
                    best_box = (x0, y0, x0 + cw, y0 + ch)

    crop = rgb.crop(best_box)
    mx = max(crop.size)
    if mx > target_max:
        r = target_max / mx
        crop = crop.resize((max(1, int(crop.width * r)), max(1, int(crop.height * r))), Image.Resampling.LANCZOS)
    elif mx < 448:
        r = min(2.0, 512.0 / max(mx, 1))
        crop = crop.resize((max(1, int(crop.width * r)), max(1, int(crop.height * r))), Image.Resampling.LANCZOS)
    return crop


def extract_reference_detail_crop(
    reference_image: Image.Image,
    crop_frac: float = 0.48,
    target_max: int = 768,
) -> Image.Image:
    """
    Extract a high-frequency texture/lineart detail crop (~48% area) from `reference_image`
    using fast pure-NumPy Sobel/gradient energy so the VLM can clearly inspect fine lineart
    weight, brushwork grain, halation bloom, and shading transitions without whole-image blur.
    """
    rgb = reference_image.convert("RGB")
    w, h = rgb.size
    if min(w, h) < 280:
        return rgb

    cw = max(224, int(round(w * crop_frac)))
    ch = max(224, int(round(h * crop_frac)))
    cw, ch = min(cw, w), min(ch, h)

    scale = 256.0 / max(w, h)
    sw, sh = max(32, int(round(w * scale))), max(32, int(round(h * scale)))
    gray = np.asarray(rgb.resize((sw, sh), Image.Resampling.BILINEAR).convert("L"), dtype=np.float32)
    gx = np.abs(np.diff(gray, axis=1, append=gray[:, -1:]))
    gy = np.abs(np.diff(gray, axis=0, append=gray[-1:, :]))
    energy = gx + gy

    candidates = [
        ((w - cw) // 2, (h - ch) // 2, 1.15),
        ((w - cw) // 2, int((h - ch) * 0.22), 1.18),
        (int((w - cw) * 0.18), int((h - ch) * 0.25), 1.0),
        (int((w - cw) * 0.82), int((h - ch) * 0.25), 1.0),
        ((w - cw) // 2, int((h - ch) * 0.72), 0.95),
    ]

    best_box = ((w - cw) // 2, (h - ch) // 2, (w - cw) // 2 + cw, (h - ch) // 2 + ch)
    best_score = -1.0
    for x0, y0, bias in candidates:
        x0 = max(0, min(x0, w - cw))
        y0 = max(0, min(y0, h - ch))
        sx0 = max(0, int(x0 * scale))
        sy0 = max(0, int(y0 * scale))
        sx1 = max(sx0 + 1, min(sw, int((x0 + cw) * scale)))
        sy1 = max(sy0 + 1, min(sh, int((y0 + ch) * scale)))
        patch = energy[sy0:sy1, sx0:sx1]
        if patch.size == 0:
            continue
        sc = (float(patch.mean()) + 0.35 * float(np.percentile(patch, 90))) * bias
        if sc > best_score:
            best_score = sc
            best_box = (x0, y0, x0 + cw, y0 + ch)

    crop = rgb.crop(best_box)
    if max(crop.size) > target_max:
        r = target_max / max(crop.size)
        crop = crop.resize((max(1, int(crop.width * r)), max(1, int(crop.height * r))), Image.Resampling.LANCZOS)
    return crop


def render_match_preview_card(
    reference_image: Image.Image,
    matches: Sequence[Dict[str, Any]],
    coverage_score: float = 0.0,
) -> Image.Image:
    """Render a side-by-side comparison card: Reference Image vs Matched LoRA Previews."""
    tile_w, tile_h = 260, 260
    pad = 16
    header_h = 46
    footer_h = 64
    num_tiles = 1 + max(1, min(len(matches), 5))
    canvas_w = pad + num_tiles * (tile_w + pad)
    canvas_h = header_h + tile_h + footer_h + pad

    canvas = Image.new("RGB", (canvas_w, canvas_h), (18, 21, 30))
    draw = ImageDraw.Draw(canvas)
    font_hdr = _load_ui_font(18)
    font_lbl = _load_ui_font(14)
    font_sub = _load_ui_font(12)

    cov_pct = int(round(coverage_score * 100)) if coverage_score <= 1.0 else int(round(coverage_score))
    draw.text(
        (pad, 13),
        f"RefStyleLoRA 在线视觉审查对比卡  |  匹配覆盖度: {cov_pct}%  |  推荐 {len(matches)} 款",
        fill=(230, 236, 250),
        font=font_hdr,
    )

    ref_tile = _fit_cover(reference_image, (tile_w, tile_h))
    canvas.paste(ref_tile, (pad, header_h))
    draw.rectangle([pad, header_h, pad + tile_w, header_h + tile_h], outline=(100, 180, 255), width=2)
    draw.text((pad, header_h + tile_h + 8), "【输入参考图】", fill=(120, 200, 255), font=font_lbl)
    draw.text((pad, header_h + tile_h + 30), f"{reference_image.width}x{reference_image.height}", fill=(160, 170, 190), font=font_sub)

    for i, m in enumerate(matches[:5]):
        x = pad + (i + 1) * (tile_w + pad)
        tile = _load_first_preview_pil(m.get("preview_paths") or [], (tile_w, tile_h))
        canvas.paste(tile, (x, header_h))
        draw.rectangle([x, header_h, x + tile_w, header_h + tile_h], outline=(80, 220, 160), width=2)
        name_txt = str(m.get("display_name") or m.get("filename") or "")
        if len(name_txt) > 19:
            name_txt = name_txt[:18] + "…"
        draw.text((x, header_h + tile_h + 8), name_txt, fill=(240, 244, 252), font=font_lbl)
        draw.text(
            (x, header_h + tile_h + 30),
            f"[{m.get('slot_label', '')}] 权重 {m.get('strength_model', 0):.2f}",
            fill=(110, 230, 175),
            font=font_sub,
        )

    return visual_metrics._embed_invisible_lsb_watermark(canvas)


def render_hd_candidate_sheet(
    candidates: Sequence[Dict[str, Any]],
    max_items: int = 9,
    tile_size: int = 360,
    tile_prefix: str = "高清图",
    profile_name: str = "",
) -> Image.Image:
    """
    Create a crystal-clear HD visual contact sheet (up to 3x3, 360x360 per tile).
    Automatically prioritizes standardized Same-Prompt/Same-Seed Benchmark Covers ('基准')
    and Multi-Sample Strips ('多图') when multiple previews exist, eliminating single-cover bias!
    """
    items = list(candidates)[:max_items]
    if not items:
        return Image.new("RGB", (360, 360), (20, 24, 34))
    n = len(items)
    cols = 1 if n == 1 else (2 if n <= 4 else 3)
    rows = (n + cols - 1) // cols
    tw = th = int(tile_size)
    pad = 12
    lbl_h = 44
    w = pad + cols * (tw + pad)
    h = pad + rows * (th + lbl_h + pad)
    sheet = Image.new("RGB", (w, h), (18, 22, 32))
    draw = ImageDraw.Draw(sheet)
    font_main = _load_ui_font(16)
    font_sub = _load_ui_font(13)

    for idx, c in enumerate(items):
        r, col = divmod(idx, cols)
        x = pad + col * (tw + pad)
        y = pad + r * (th + lbl_h + pad)
        tile, mode_tag = _load_multi_sample_tile_pil(c.get("preview_paths") or [], (tw, th), benchmark_path=None)
        sheet.paste(tile, (x, y))
        draw.rectangle([x, y, x + tw, y + th], outline=(251, 191, 36) if mode_tag == "基准" else (120, 150, 210), width=2)
        badge_txt = f"[{tile_prefix}{idx + 1}" + (f"·{mode_tag}" if mode_tag else "") + "]"
        draw.rectangle([x + 4, y + 4, x + 4 + len(badge_txt) * 11 + 16, y + 30], fill=(14, 18, 28))
        draw.text((x + 10, y + 7), badge_txt, fill=(253, 224, 71) if mode_tag == "基准" else (125, 211, 252), font=font_main)
        name = str(c.get("display_name") or c.get("filename") or "")[:22]
        draw.text((x + 2, y + th + 4), f"{badge_txt} {name}", fill=(245, 248, 255), font=font_main)
        draw.text((x + 2, y + th + 24), f"{c.get('slot_label', '')}", fill=(160, 210, 255), font=font_sub)
    return sheet


def render_candidate_contact_sheet(candidates: Sequence[Dict[str, Any]], max_items: int = 16) -> Image.Image:
    """Create a numbered visual contact sheet of local candidate previews for online VLM review."""
    if len(candidates) <= 9 and max_items <= 9:
        return render_hd_candidate_sheet(candidates, max_items=max_items, tile_size=360, tile_prefix="图")
    items = list(candidates)[:max_items]
    if not items:
        return Image.new("RGB", (256, 256), (20, 24, 34))
    cols = min(4, max(1, len(items)))
    rows = (len(items) + cols - 1) // cols
    tw, th = (240, 240) if len(items) > 9 else (320, 320)
    pad = 10
    lbl_h = 38
    w = pad + cols * (tw + pad)
    h = pad + rows * (th + lbl_h + pad)
    sheet = Image.new("RGB", (w, h), (20, 24, 34))
    draw = ImageDraw.Draw(sheet)
    font = _load_ui_font(13)

    for idx, c in enumerate(items):
        r, col = divmod(idx, cols)
        x = pad + col * (tw + pad)
        y = pad + r * (th + lbl_h + pad)
        tile = _load_first_preview_pil(c.get("preview_paths") or [], (tw, th))
        sheet.paste(tile, (x, y))
        draw.rectangle([x, y, x + tw, y + th], outline=(110, 130, 175), width=2)
        name = str(c.get("display_name") or c.get("filename") or "")[:18]
        draw.text((x + 2, y + th + 3), f"[图{idx + 1}] {name}", fill=(245, 248, 255), font=font)
        draw.text((x + 2, y + th + 20), f"{c.get('slot_label', '')}", fill=(160, 210, 255), font=font)
    return sheet


def render_civitai_pil_sheet(
    images: Sequence[Image.Image],
    tile_size: int = 300,
    prefix: str = "C",
) -> Image.Image:
    """Render up to 9 in-memory PIL candidate thumbnails into a crisp labeled 3x3 contact sheet."""
    ims = list(images)[:9]
    n = max(1, len(ims))
    cols = min(3, n)
    rows = (n + cols - 1) // cols
    canvas = Image.new("RGB", (cols * tile_size, rows * tile_size), (15, 19, 28))
    draw = ImageDraw.Draw(canvas)
    for idx, im in enumerate(ims):
        r, c = divmod(idx, cols)
        x0, y0 = c * tile_size, r * tile_size
        tile = ImageOps.fit(im.convert("RGB"), (tile_size, tile_size), method=Image.Resampling.LANCZOS)
        canvas.paste(tile, (x0, y0))
        lbl = f" {prefix}{idx + 1} "
        draw.rectangle([x0 + 4, y0 + 4, x0 + 54, y0 + 26], fill=(10, 14, 24))
        draw.rectangle([x0 + 4, y0 + 4, x0 + 54, y0 + 26], outline=(251, 191, 36), width=2)
        draw.text((x0 + 10, y0 + 9), lbl, fill=(254, 243, 199))
    return canvas
