"""
Pure visual math, color/tone descriptors, physical image fingerprints,
invisible LSB provenance watermark, and ComfyUI tensor <-> PIL conversion.

Domain layer: depends ONLY on stdlib, NumPy, Pillow, lazy PyTorch, and `infra.config`.
"""

from __future__ import annotations

import base64
import struct
from typing import Any, Dict, Optional

import numpy as np
from PIL import Image

from ..infra import config

_BUILD_PROVENANCE_B64 = config._BUILD_PROVENANCE_B64
_BUILD_PROVENANCE_ID = config._BUILD_PROVENANCE_ID


# ---------------------------------------------------------------------------
# Fast Pure-PIL Color / Tone / Contrast Descriptor (0 MB weights, 0 VRAM)
# ---------------------------------------------------------------------------

def compute_tone_descriptor(img: Image.Image) -> np.ndarray:
    """
    Lightweight 15-dim pure-PIL visual palette/tone descriptor:
    [3 global mean RGB, 3 global std RGB, 3 luminance quantiles (p15/p50/p85),
     mean saturation, p85 saturation, colorfulness ratio, warm-cool bias,
     hue hist (3 broad bands: warm / cool / vivid-magenta)]
    Used only to select visually diverse, palette-compatible tiles for the 16-tile
    contact sheet and to help pre-sort Civitai candidates (0 GPU VRAM, <2ms/img).
    """
    small = img.convert("RGB").resize((64, 64), Image.Resampling.BILINEAR)
    arr = np.asarray(small, dtype=np.float32) / 255.0
    rgb_mean = arr.mean(axis=(0, 1))
    rgb_std = arr.std(axis=(0, 1))

    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    q15, q50, q85 = np.percentile(lum, [15, 50, 85]).astype(np.float32)

    cmax = arr.max(axis=2)
    cmin = arr.min(axis=2)
    sat = np.where(cmax > 1e-4, (cmax - cmin) / np.maximum(cmax, 1e-4), 0.0)
    sat_mean = float(sat.mean())
    sat_p85 = float(np.percentile(sat, 85))
    color_frac = float((sat > 0.20).mean())
    warm_cool = float(rgb_mean[0] - rgb_mean[2])

    # Soft RGB channel dominance for palette similarity
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    warm_ratio = float(((r > b + 0.06) & (sat > 0.15)).mean())
    cool_ratio = float(((b > r + 0.06) & (sat > 0.15)).mean())
    vivid_ratio = float((sat > 0.45).mean())

    desc = np.array(
        [
            rgb_mean[0], rgb_mean[1], rgb_mean[2],
            rgb_std[0], rgb_std[1], rgb_std[2],
            q15, q50, q85,
            sat_mean, sat_p85, color_frac,
            warm_cool, warm_ratio, cool_ratio + 0.5 * vivid_ratio,
        ],
        dtype=np.float32,
    )
    return desc


def compute_tone_harmony(ref_tone: np.ndarray, cand_tone: np.ndarray) -> float:
    """Return palette/tone compatibility score in [0, 1] with anti-monochrome clash guard."""
    if ref_tone.size < 12 or cand_tone.size < 12:
        return 0.5
    diff = np.abs(ref_tone[:12] - cand_tone[:12])
    l1 = float(diff.mean())
    sim = float(np.exp(-3.2 * l1))
    # Strongly penalize monochrome/grayscale LoRAs when reference is vibrant color
    ref_sat = float(ref_tone[10])
    cand_sat = float(cand_tone[10])
    if ref_sat > 0.30 and cand_sat < 0.12:
        sim *= 0.25
    return float(np.clip(sim, 0.0, 1.0))


def compute_visual_physics_metrics(reference_image: Image.Image) -> Dict[str, Any]:
    """
    Fast (<10ms, 0 VRAM) pure-NumPy physical image fingerprint for objective VLM style grounding:
    measures shadow crushing (chiaroscuro vs high-key), highlight bloom, saturation profile,
    edge sharpness / cel flatness vs impasto texture, micro-grain, and warm/cool bias.
    """
    rgb = reference_image.convert("RGB")
    arr = np.asarray(rgb.resize((256, 256), Image.Resampling.BILINEAR), dtype=np.float32)
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    luma = 0.299 * r + 0.587 * g + 0.114 * b

    dark_ratio = float(np.mean(luma < 42.0) * 100.0)
    highlight_clip = float(np.mean(luma > 232.0) * 100.0)
    luma_mean = float(np.mean(luma))
    contrast_std = float(np.std(luma))

    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    sat = np.where(cmax > 1e-3, (cmax - cmin) / np.maximum(cmax, 1e-3), 0.0) * 100.0
    sat_mean = float(np.mean(sat))
    sat_p90 = float(np.percentile(sat, 90))

    gx = np.abs(np.diff(luma, axis=1, append=luma[:, -1:]))
    gy = np.abs(np.diff(luma, axis=0, append=luma[-1:, :]))
    grad = gx + gy
    edge_density = float(np.mean(grad > 24.0) * 100.0)
    flatness_ratio = float(np.mean(grad < 4.5) * 100.0)

    # High-pass micro-grain on smooth non-edge regions (distinguishes vintage film grain vs clean digital cel)
    smooth_mask = grad < 14.0
    if np.any(smooth_mask):
        pad_l = np.pad(luma, 1, mode="edge")
        local_avg = (
            pad_l[:-2, :-2] + pad_l[:-2, 1:-1] + pad_l[:-2, 2:]
            + pad_l[1:-1, :-2] + pad_l[1:-1, 1:-1] + pad_l[1:-1, 2:]
            + pad_l[2:, :-2] + pad_l[2:, 1:-1] + pad_l[2:, 2:]
        ) / 9.0
        grain_index = float(np.mean(np.abs(luma - local_avg)[smooth_mask]))
    else:
        grain_index = 0.0

    warm_cool = float(np.mean(r - b))

    tone_tag = (
        "强暗调/明暗对照(Chiaroscuro)" if dark_ratio >= 34 else
        "高调通透/明亮系(High-Key)" if (luma_mean >= 168 and dark_ratio <= 8) else
        "均衡影调"
    )
    bloom_tag = "明显高光溢散/逆光泛白" if highlight_clip >= 10 else "克制高光"
    sat_tag = (
        "高饱和鲜明" if sat_mean >= 44 else
        "低饱和电影/冷淡调" if sat_mean <= 22 else
        "中饱和自然"
    )
    surface_tag = (
        "大面积干净平涂/赛璐璐倾向" if (flatness_ratio >= 52 and grain_index < 2.2) else
        "强笔触肌理/胶片颗粒倾向" if (grain_index >= 2.8 or flatness_ratio <= 28) else
        "精修插画/轻厚涂过渡倾向"
    )
    temp_tag = "偏暖色调" if warm_cool >= 12 else ("偏冷色调" if warm_cool <= -12 else "冷暖均衡")

    summary_zh = (
        f"【参考图客观物理指纹（0显存实测，用于防误判笔触与影调）】\n"
        f"- 影调光影：{tone_tag}（暗部占比 {dark_ratio:.0f}% · 高光溢出 {highlight_clip:.0f}% · 对比度 {contrast_std:.0f} · {bloom_tag}）\n"
        f"- 色彩温饱：{sat_tag}（均值 {sat_mean:.0f}% / 高彩区 {sat_p90:.0f}% · {temp_tag}）\n"
        f"- 表面笔触：{surface_tag}（锐利线密度 {edge_density:.1f}% · 平滑区占比 {flatness_ratio:.0f}% · 颗粒度 {grain_index:.2f}）"
    )
    return {
        "dark_ratio_pct": round(dark_ratio, 1),
        "highlight_clip_pct": round(highlight_clip, 1),
        "luma_mean": round(luma_mean, 1),
        "contrast_std": round(contrast_std, 1),
        "sat_mean": round(sat_mean, 1),
        "sat_p90": round(sat_p90, 1),
        "edge_density_pct": round(edge_density, 1),
        "flatness_ratio_pct": round(flatness_ratio, 1),
        "grain_index": round(grain_index, 2),
        "warm_cool_bias": round(warm_cool, 1),
        "summary_zh": summary_zh,
    }


# ---------------------------------------------------------------------------
# Invisible LSB Watermark Helpers
# ---------------------------------------------------------------------------

def _embed_invisible_lsb_watermark(img: Image.Image) -> Image.Image:
    """Embed a 1-bit RGB LSB provenance watermark (imperceptible to human eye)."""
    arr = np.array(img.convert("RGB"), dtype=np.uint8)
    payload = base64.b64decode(_BUILD_PROVENANCE_B64)
    header = b"RSLWM1\x00" + struct.pack(">H", len(payload))
    bits = np.unpackbits(np.frombuffer(header + payload, dtype=np.uint8))
    flat = arr.reshape(-1)
    if bits.size <= flat.size:
        flat[: bits.size] = (flat[: bits.size] & 0xFE) | bits
    return Image.fromarray(flat.reshape(arr.shape), mode="RGB")


def _extract_invisible_lsb_watermark(img: Image.Image) -> Optional[str]:
    """Decode the 1-bit RGB LSB provenance watermark from a rendered preview card."""
    flat = np.array(img.convert("RGB"), dtype=np.uint8).reshape(-1)
    if flat.size < 72:
        return None
    hdr = np.packbits(flat[:72] & 1).tobytes()
    if hdr[:7] != b"RSLWM1\x00":
        return None
    length = struct.unpack(">H", hdr[7:9])[0]
    end_bit = 72 + length * 8
    if length == 0 or end_bit > flat.size:
        return None
    return np.packbits(flat[72:end_bit] & 1).tobytes().decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# ComfyUI Tensor <-> PIL Helpers
# ---------------------------------------------------------------------------

def pil_to_comfy_tensor(img: Image.Image) -> Any:
    import torch

    arr = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
    return torch.from_numpy(arr).unsqueeze(0)


def comfy_tensor_to_pil(tensor: Any) -> Image.Image:
    t = tensor.detach().cpu()
    if t.ndim == 4:
        t = t[0]
    arr = (t.numpy().clip(0.0, 1.0) * 255.0).round().astype(np.uint8)
    return Image.fromarray(arr, mode="RGB")
