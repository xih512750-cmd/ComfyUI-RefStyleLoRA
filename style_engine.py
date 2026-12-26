"""
Core Style Engine for ComfyUI-RefStyleLoRA.

Includes:
1. Self-contained CSD ViT-L/14 encoder (pure PyTorch + torchvision, ZERO timm/clip deps)
   with automatic weight download (HuggingFace + hf-mirror.com fallback + resumable .part)
   and ComfyUI VRAM lifecycle management (FP16 on CUDA, immediate offload to CPU + cache clear).
2. Incremental LoRA style indexer with millisecond file fingerprinting
   (size + first/last 64KB SHA256), multi-preview mean pooling, rich metadata/trigger
   extraction (.info / .civitai.info / .rgthree-info.json / .json / safetensors header),
   and automatic 4-slot classification.
3. Slot-Exclusive NN-OMP (Non-Negative Orthogonal Matching Pursuit) solver with:
   - Library mean-centering for style-offset isolation
   - 4-slot mutual-exclusion anti-fighting guard (`slot_exclusive`) + same-family dedup
   - Lightweight lighting/color tone auxiliary descriptor for the `lighting_film` slot
   - Residual gain early-stopping (never forces noisy extra LoRAs)
   - Damping, practical strength calibration, `weight_scale`, and `exclude_loras`
   - Visual comparison card (`MATCH_PREVIEW`) renderer.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
import re
import struct
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
import requests
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFont
from safetensors.torch import load_file as safetensors_load_file
from safetensors.torch import save_file as safetensors_save_file
from torchvision import transforms

try:
    from . import config_manager
except ImportError:
    import config_manager  # type: ignore

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

CSD_FILENAME = "csd_clip_model_pytorch.safetensors"
_BUILD_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
_BUILD_PROVENANCE_ID = "e8478709cbd04b662557c67d"
CSD_DOWNLOAD_URLS = [
    "https://huggingface.co/yuxi-liu-wired/CSD/resolve/main/csd_clip_model_pytorch.safetensors",
    "https://hf-mirror.com/yuxi-liu-wired/CSD/resolve/main/csd_clip_model_pytorch.safetensors",
]
CSD_MIN_VALID_BYTES = 500 * 1024 * 1024  # ~610 MB expected

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
LORA_EXTS = (".safetensors",)

# Shared download progress state (readable by sidebar UI)
_DOWNLOAD_LOCK = threading.Lock()
_DOWNLOAD_STATE: Dict[str, Any] = {
    "status": "idle",  # idle | downloading | ready | error
    "progress": 0.0,
    "downloaded_mb": 0.0,
    "total_mb": 0.0,
    "source": "",
    "message": "",
}


def get_csd_download_state() -> Dict[str, Any]:
    with _DOWNLOAD_LOCK:
        st = dict(_DOWNLOAD_STATE)
    path = find_existing_csd_weight()
    st["weight_exists"] = path is not None
    st["weight_path"] = str(path) if path else str(get_default_csd_weight_path())
    return st


def _set_download_state(**kwargs: Any) -> None:
    with _DOWNLOAD_LOCK:
        _DOWNLOAD_STATE.update(kwargs)


# ---------------------------------------------------------------------------
# Path Resolution Helpers
# ---------------------------------------------------------------------------

def get_comfy_models_dir() -> Path:
    try:
        import folder_paths  # type: ignore

        if getattr(folder_paths, "models_dir", None):
            return Path(folder_paths.models_dir)
    except Exception:
        pass
    candidate = config_manager.PLUGIN_DIR.parent.parent / "models"
    return candidate


def get_loras_root_dirs() -> List[Path]:
    try:
        import folder_paths  # type: ignore

        paths = folder_paths.get_folder_paths("loras")
        if paths:
            return [Path(p) for p in paths if Path(p).is_dir()]
    except Exception:
        pass
    fallback = get_comfy_models_dir() / "loras"
    return [fallback] if fallback.is_dir() else []


def get_default_csd_weight_path() -> Path:
    return get_comfy_models_dir() / "style_encoders" / CSD_FILENAME


def find_existing_csd_weight(cfg: Optional[Dict[str, Any]] = None) -> Optional[Path]:
    c = cfg if cfg is not None else config_manager.load_raw_config()
    custom = str(c.get("csd_weight_path") or "").strip()
    if custom:
        p = Path(custom)
        if p.is_file() and p.stat().st_size > 10 * 1024 * 1024:
            return p

    models_dir = get_comfy_models_dir()
    candidate_dirs = [
        models_dir / "style_encoders",
        models_dir / "style_models",
        config_manager.PLUGIN_DIR / "models",
    ]
    candidate_names = [
        CSD_FILENAME,
        "csd_clip_model_pytorch.pt",
        "csd-vit-l.pth",
        "pytorch_model.bin",
    ]
    for d in candidate_dirs:
        if not d.is_dir():
            continue
        for name in candidate_names:
            p = d / name
            if p.is_file() and p.stat().st_size > 10 * 1024 * 1024:
                return p
    return None


def _validate_safetensors_header(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            raw_len = f.read(8)
            if len(raw_len) < 8:
                return False
            hlen = struct.unpack("<Q", raw_len)[0]
            if hlen <= 0 or hlen > 20 * 1024 * 1024:
                return False
            hdr = json.loads(f.read(hlen).decode("utf-8"))
            return "last_layer_style" in hdr and "backbone.conv1.weight" in hdr
    except Exception:
        return False


def ensure_csd_weight(
    auto_download: bool = True,
    progress_cb: Optional[Callable[[float, float, float, str], None]] = None,
) -> Path:
    """
    Locate CSD ViT-L/14 weight file; if missing and `auto_download=True`,
    download with resume support from HuggingFace -> hf-mirror.com fallback.
    """
    existing = find_existing_csd_weight()
    if existing is not None:
        _set_download_state(status="ready", progress=1.0, message="CSD 权重已就绪")
        return existing

    target = get_default_csd_weight_path()
    if not auto_download:
        raise FileNotFoundError(
            f"未找到 CSD 风格编码器权重：{target}\n"
            f"请下载 {CSD_DOWNLOAD_URLS[0]}（或国内镜像 {CSD_DOWNLOAD_URLS[1]}）放入该目录。"
        )

    target.parent.mkdir(parents=True, exist_ok=True)
    part_path = target.with_suffix(target.suffix + ".part")
    proxies = config_manager.get_requests_proxies()
    headers_base = {
        "User-Agent": "Mozilla/5.0 (ComfyUI-RefStyleLoRA/0.1)",
    }

    last_err = ""
    for url in CSD_DOWNLOAD_URLS:
        source_label = "hf-mirror.com" if "hf-mirror" in url else "huggingface.co"
        try:
            existing_bytes = part_path.stat().st_size if part_path.is_file() else 0
            headers = dict(headers_base)
            if existing_bytes > 0:
                headers["Range"] = f"bytes={existing_bytes}-"

            _set_download_state(
                status="downloading",
                source=source_label,
                message=f"正在从 {source_label} 下载 CSD 权重...",
            )
            with requests.get(url, headers=headers, proxies=proxies, stream=True, timeout=(15, 60)) as r:
                if r.status_code == 416:
                    # Already completely downloaded in .part
                    existing_bytes = part_path.stat().st_size
                elif r.status_code in (200, 206):
                    if r.status_code == 200 and existing_bytes > 0:
                        existing_bytes = 0
                    content_len = int(r.headers.get("Content-Length", "0") or 0)
                    total_bytes = existing_bytes + content_len if content_len > 0 else 0
                    mode = "ab" if (r.status_code == 206 and existing_bytes > 0) else "wb"
                    downloaded = existing_bytes
                    last_tick = 0.0
                    with open(part_path, mode) as f:
                        for chunk in r.iter_content(chunk_size=1024 * 512):
                            if not chunk:
                                continue
                            f.write(chunk)
                            downloaded += len(chunk)
                            now = time.monotonic()
                            if now - last_tick >= 0.25 or (total_bytes and downloaded >= total_bytes):
                                last_tick = now
                                prog = (downloaded / total_bytes) if total_bytes > 0 else 0.0
                                dl_mb = downloaded / (1024 * 1024)
                                tot_mb = total_bytes / (1024 * 1024)
                                _set_download_state(
                                    status="downloading",
                                    progress=round(min(prog, 0.999), 4),
                                    downloaded_mb=round(dl_mb, 1),
                                    total_mb=round(tot_mb, 1),
                                    source=source_label,
                                    message=f"正在从 {source_label} 下载：{dl_mb:.1f} / {tot_mb:.1f} MB",
                                )
                                if progress_cb:
                                    progress_cb(prog, dl_mb, tot_mb, source_label)
                else:
                    raise RuntimeError(f"HTTP {r.status_code}")

            if part_path.is_file() and part_path.stat().st_size >= CSD_MIN_VALID_BYTES and _validate_safetensors_header(part_path):
                part_path.replace(target)
                size_mb = target.stat().st_size / (1024 * 1024)
                _set_download_state(
                    status="ready",
                    progress=1.0,
                    downloaded_mb=round(size_mb, 1),
                    total_mb=round(size_mb, 1),
                    source=source_label,
                    message=f"下载并校验完成 ({size_mb:.1f} MB)",
                )
                return target
            else:
                if part_path.is_file():
                    part_path.unlink(missing_ok=True)
                raise RuntimeError("下载文件校验失败（文件不完整或损坏）")
        except Exception as e:
            last_err = f"{source_label}: {e}"
            continue

    _set_download_state(status="error", message=f"CSD 权重下载失败：{last_err}")
    raise RuntimeError(
        f"自动下载 CSD 权重失败（{last_err}）。\n"
        f"请手动下载并放入：{target}\n"
        f"官方地址：{CSD_DOWNLOAD_URLS[0]}\n"
        f"国内镜像：{CSD_DOWNLOAD_URLS[1]}"
    )


# ---------------------------------------------------------------------------
# Self-Contained Pure PyTorch CSD ViT-L/14 (OpenAI CLIP Visual + Style Head)
# ---------------------------------------------------------------------------

class _FP32LayerNorm(nn.LayerNorm):
    """Exact OpenAI CLIP LayerNorm subclass handling FP16 inputs in FP32."""

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        orig_type = x.dtype
        ret = super().forward(x.to(torch.float32))
        return ret.to(orig_type)


class _QuickGELU(nn.Module):
    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return x * torch.sigmoid(1.702 * x)


class _ResidualAttentionBlock(nn.Module):
    def __init__(self, d_model: int, n_head: int):
        super().__init__()
        self.attn = nn.MultiheadAttention(d_model, n_head, batch_first=False)
        self.ln_1 = _FP32LayerNorm(d_model)
        self.mlp = nn.Sequential(
            OrderedDict([
                ("c_fc", nn.Linear(d_model, d_model * 4)),
                ("gelu", _QuickGELU()),
                ("c_proj", nn.Linear(d_model * 4, d_model)),
            ])
        )
        self.ln_2 = _FP32LayerNorm(d_model)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = self.ln_1(x)
        attn_out, _ = self.attn(h, h, h, need_weights=False)
        x = x + attn_out
        x = x + self.mlp(self.ln_2(x))
        return x


class _Transformer(nn.Module):
    def __init__(self, width: int, layers: int, heads: int):
        super().__init__()
        self.resblocks = nn.Sequential(*[_ResidualAttentionBlock(width, heads) for _ in range(layers)])

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.resblocks(x)


class _VisionTransformer(nn.Module):
    def __init__(self, input_resolution: int = 224, patch_size: int = 14, width: int = 1024, layers: int = 24, heads: int = 16):
        super().__init__()
        self.input_resolution = input_resolution
        self.conv1 = nn.Conv2d(in_channels=3, out_channels=width, kernel_size=patch_size, stride=patch_size, bias=False)
        scale = width ** -0.5
        self.class_embedding = nn.Parameter(scale * torch.randn(width))
        grid = input_resolution // patch_size
        self.positional_embedding = nn.Parameter(scale * torch.randn(grid * grid + 1, width))
        self.ln_pre = _FP32LayerNorm(width)
        self.transformer = _Transformer(width, layers, heads)
        self.ln_post = _FP32LayerNorm(width)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.conv1(x)  # [B, width, grid, grid]
        x = x.reshape(x.shape[0], x.shape[1], -1).permute(0, 2, 1)  # [B, grid^2, width]
        cls = self.class_embedding.to(x.dtype).unsqueeze(0).unsqueeze(0).expand(x.shape[0], 1, -1)
        x = torch.cat([cls, x], dim=1)  # [B, grid^2 + 1, width]
        x = x + self.positional_embedding.to(x.dtype)
        x = self.ln_pre(x)
        x = x.permute(1, 0, 2)  # NLD -> LND
        x = self.transformer(x)
        x = x.permute(1, 0, 2)  # LND -> NLD
        x = self.ln_post(x[:, 0, :])
        return x


class CSDViTL14(nn.Module):
    """Self-contained CSD ViT-L/14 style encoder outputting L2-normalized 768-d style embeddings."""

    def __init__(self) -> None:
        super().__init__()
        self.backbone = _VisionTransformer(
            input_resolution=224, patch_size=14, width=1024, layers=24, heads=16
        )
        self.last_layer_style = nn.Parameter(torch.zeros(1024, 768))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        feat = self.backbone(x)
        style = feat.to(self.last_layer_style.dtype) @ self.last_layer_style
        return F.normalize(style.float(), dim=1, p=2)


# Exact CLIP ViT-L/14 image preprocessing
_CLIP_TRANSFORM = transforms.Compose([
    transforms.Resize(224, interpolation=transforms.InterpolationMode.BICUBIC, antialias=True),
    transforms.CenterCrop(224),
    transforms.ToTensor(),
    transforms.Normalize(
        mean=(0.48145466, 0.4578275, 0.40821073),
        std=(0.26862954, 0.26130258, 0.27577711),
    ),
])


def _extract_multiscale_views(img: Image.Image) -> List[Image.Image]:
    """
    Anti-composition multi-scale crops:
      1) Full image
      2) Center 65% crop
      3-6) Four corner 65% crops
    """
    rgb = img.convert("RGB")
    w, h = rgb.size
    views = [rgb]
    if w >= 96 and h >= 96:
        cw, ch = max(64, int(w * 0.65)), max(64, int(h * 0.65))
        cx, cy = (w - cw) // 2, (h - ch) // 2
        views.extend([
            rgb.crop((cx, cy, cx + cw, cy + ch)),
            rgb.crop((0, 0, cw, ch)),
            rgb.crop((w - cw, 0, w, ch)),
            rgb.crop((0, h - ch, cw, h)),
            rgb.crop((w - cw, h - ch, w, h)),
        ])
    return views


def compute_tone_descriptor(img: Image.Image) -> np.ndarray:
    """
    Zero-dependency 12-dim lighting/color/contrast descriptor (L2-normalized float32)
    used as a gentle 15% auxiliary signal for the `lighting_film` slot.
    """
    small = img.convert("RGB").resize((128, 128), Image.Resampling.BILINEAR)
    arr = np.asarray(small, dtype=np.float32) / 255.0  # [H, W, 3]
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]

    lum = 0.299 * r + 0.587 * g + 0.114 * b
    lum_mean = float(np.mean(lum))
    lum_std = float(np.std(lum))
    dark_ratio = float(np.mean(lum < 0.20))
    bright_ratio = float(np.mean(lum > 0.80))
    contrast_p95 = float(np.percentile(lum, 95) - np.percentile(lum, 5))

    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    sat = np.where(cmax > 1e-5, (cmax - cmin) / (cmax + 1e-5), 0.0)
    sat_mean = float(np.mean(sat))
    sat_high = float(np.mean(sat > 0.55))

    warm_cool = float(np.mean(r - b))            # >0 warm amber, <0 cool cyan/blue
    green_mag = float(np.mean(g - 0.5 * (r + b)))
    chroma_std = float(np.std(r - b) + np.std(g - b))

    # Shadow warmth (film / noir differentiation)
    shadow_mask = lum < 0.35
    shadow_warm = float(np.mean((r - b)[shadow_mask])) if np.any(shadow_mask) else 0.0

    # Edge energy (sharp ink/lineart vs soft painterly bloom)
    gx = np.abs(lum[:, 1:] - lum[:, :-1]).mean()
    gy = np.abs(lum[1:, :] - lum[:-1, :]).mean()
    edge_energy = float((gx + gy) * 4.0)

    vec = np.array([
        lum_mean - 0.5,
        lum_std * 2.0,
        dark_ratio - 0.25,
        bright_ratio - 0.15,
        contrast_p95 - 0.7,
        sat_mean - 0.35,
        sat_high - 0.2,
        warm_cool * 2.5,
        green_mag * 2.5,
        chroma_std * 2.0,
        shadow_warm * 2.5,
        edge_energy - 0.25,
    ], dtype=np.float32)
    norm = float(np.linalg.norm(vec))
    return (vec / norm) if norm > 1e-6 else vec


class CSDStyleEncoder:
    """Singleton-managed CSD encoder with strict GPU offload back to CPU."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model: Optional[CSDViTL14] = None
        self._loaded_path: Optional[Path] = None

    def _get_device(self) -> torch.device:
        try:
            import comfy.model_management as mm  # type: ignore

            return mm.get_torch_device()
        except Exception:
            return torch.device("cuda" if torch.cuda.is_available() else "cpu")

    def _soft_empty_cache(self) -> None:
        try:
            import comfy.model_management as mm  # type: ignore

            mm.soft_empty_cache()
        except Exception:
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

    def _load_weights_if_needed(self, auto_download: bool = True) -> CSDViTL14:
        weight_path = ensure_csd_weight(auto_download=auto_download)
        if self._model is not None and self._loaded_path == weight_path:
            return self._model

        model = CSDViTL14()
        if weight_path.suffix.lower() == ".safetensors":
            raw_sd = safetensors_load_file(str(weight_path), device="cpu")
        else:
            ckpt = torch.load(str(weight_path), map_location="cpu", weights_only=False)
            if isinstance(ckpt, dict):
                raw_sd = ckpt.get("model_state_dict") or ckpt.get("state_dict") or ckpt
            else:
                raise RuntimeError(f"Unsupported checkpoint structure in {weight_path}")

        # Strip optional `module.` prefix and keep only keys belonging to CSDViTL14
        model_keys = set(model.state_dict().keys())
        cleaned: Dict[str, torch.Tensor] = {}
        for k, v in raw_sd.items():
            nk = k[7:] if k.startswith("module.") else k
            if nk in model_keys:
                cleaned[nk] = v

        missing, unexpected = model.load_state_dict(cleaned, strict=False)
        if missing:
            raise RuntimeError(f"CSD 权重缺少关键张量 ({len(missing)}): {missing[:6]}")
        model.eval()
        for p in model.parameters():
            p.requires_grad_(False)

        self._model = model
        self._loaded_path = weight_path
        return model

    def encode_images_batch(
        self,
        images: Sequence[Image.Image],
        multiscale: bool = True,
        auto_download: bool = True,
    ) -> Tuple[np.ndarray, np.ndarray]:
        """
        Encode one or more PIL images into:
          - style_vecs: [N, 768] L2-normalized float32 CSD style embeddings
          - tone_vecs:  [N, 12]  L2-normalized float32 lighting/color tone descriptors
        Always unloads model back to CPU and frees VRAM in `finally`.
        """
        if not images:
            return np.zeros((0, 768), dtype=np.float32), np.zeros((0, 12), dtype=np.float32)

        tone_vecs = np.stack([compute_tone_descriptor(im) for im in images], axis=0)

        with self._lock:
            model = self._load_weights_if_needed(auto_download=auto_download)
            device = self._get_device()
            use_fp16 = device.type == "cuda"

            try:
                if use_fp16:
                    model.to(device=device, dtype=torch.float16)
                    # Keep LayerNorm weights in fp32 for exact numerical stability
                    for m in model.modules():
                        if isinstance(m, _FP32LayerNorm):
                            m.float()
                else:
                    model.to(device=device, dtype=torch.float32)

                out_vecs: List[np.ndarray] = []
                with torch.inference_mode():
                    for img in images:
                        views = _extract_multiscale_views(img) if multiscale else [img.convert("RGB")]
                        batch = torch.stack([_CLIP_TRANSFORM(v) for v in views], dim=0)
                        batch = batch.to(device=device, dtype=torch.float16 if use_fp16 else torch.float32)
                        emb = model(batch)  # [V, 768] float32 normalized
                        mean_emb = F.normalize(emb.mean(dim=0, keepdim=True), dim=1, p=2)
                        out_vecs.append(mean_emb.squeeze(0).cpu().numpy().astype(np.float32))
                return np.stack(out_vecs, axis=0), tone_vecs
            finally:
                # Immediately offload back to CPU so sampling base models have full VRAM
                try:
                    model.to(device="cpu")
                except Exception:
                    pass
                self._soft_empty_cache()

    def encode_single(self, img: Image.Image, multiscale: bool = True, auto_download: bool = True) -> Tuple[np.ndarray, np.ndarray]:
        s, t = self.encode_images_batch([img], multiscale=multiscale, auto_download=auto_download)
        return s[0], t[0]


_ENCODER_SINGLETON = CSDStyleEncoder()


def get_encoder() -> CSDStyleEncoder:
    return _ENCODER_SINGLETON


# ---------------------------------------------------------------------------
# Fast File Fingerprinting, Preview Discovery, Trigger & Slot Extraction
# ---------------------------------------------------------------------------

def compute_fast_fingerprint(file_path: Path) -> str:
    """Millisecond fingerprint: '<size>:<sha256(first_64KB + last_64KB)>'."""
    size = file_path.stat().st_size
    h = hashlib.sha256()
    chunk_size = 65536
    with open(file_path, "rb") as f:
        head = f.read(chunk_size)
        h.update(head)
        if size > chunk_size:
            f.seek(max(0, size - chunk_size))
            tail = f.read(chunk_size)
            h.update(tail)
    return f"{size}:{h.hexdigest()[:24]}"


def _read_safetensors_meta(path: Path) -> Dict[str, Any]:
    try:
        with open(path, "rb") as f:
            raw_len = f.read(8)
            if len(raw_len) < 8:
                return {}
            hlen = struct.unpack("<Q", raw_len)[0]
            if hlen <= 0 or hlen > 25 * 1024 * 1024:
                return {}
            hdr = json.loads(f.read(hlen).decode("utf-8"))
            meta = hdr.get("__metadata__")
            return meta if isinstance(meta, dict) else {}
    except Exception:
        return {}


def _discover_preview_images(lora_path: Path, st_meta: Dict[str, Any]) -> Tuple[List[Image.Image], List[str]]:
    """
    Discover one or more preview images next to a LoRA (deduplicated by content hash):
      - <stem>.preview.(png|jpg|jpeg|webp)
      - <stem>.preview_*.(png|jpg|jpeg|webp)
      - <stem>.calib_*.(png|jpg|jpeg|webp)
      - <stem>.(png|jpg|jpeg|webp)
      - Embedded modelspec.thumbnail (base64) as fallback
    """
    parent = lora_path.parent
    stem = lora_path.stem
    candidate_paths: List[Path] = []

    for ext in IMAGE_EXTS:
        p1 = parent / f"{stem}.preview{ext}"
        if p1.is_file():
            candidate_paths.append(p1)
    # Multi-preview / calibration files
    try:
        for child in sorted(parent.iterdir()):
            if not child.is_file():
                continue
            low = child.name.lower()
            if not low.endswith(IMAGE_EXTS):
                continue
            if child.name.startswith(f"{stem}.preview_") or child.name.startswith(f"{stem}.calib_"):
                candidate_paths.append(child)
    except Exception:
        pass
    for ext in IMAGE_EXTS:
        p2 = parent / f"{stem}{ext}"
        if p2.is_file():
            candidate_paths.append(p2)

    images: List[Image.Image] = []
    used_paths: List[str] = []
    seen_hashes = set()

    for cp in candidate_paths:
        try:
            raw = cp.read_bytes()
            h = hashlib.md5(raw).hexdigest()
            if h in seen_hashes:
                continue
            seen_hashes.add(h)
            im = Image.open(io.BytesIO(raw)).convert("RGB")
            images.append(im)
            used_paths.append(str(cp))
            if len(images) >= 5:
                break
        except Exception:
            continue

    # Fallback: embedded safetensors modelspec.thumbnail
    if not images:
        thumb = st_meta.get("modelspec.thumbnail")
        if isinstance(thumb, str) and "base64," in thumb:
            try:
                raw = base64.b64decode(thumb.split("base64,", 1)[1])
                im = Image.open(io.BytesIO(raw)).convert("RGB")
                images.append(im)
                used_paths.append("<embedded:modelspec.thumbnail>")
            except Exception:
                pass

    return images, used_paths


def _extract_triggers_and_display(lora_path: Path, st_meta: Dict[str, Any]) -> Tuple[List[str], str, Optional[str]]:
    """
    Extract trigger words, friendly display name, and optional Civitai URL from:
      1) <stem>.info
      2) <stem>.civitai.info
      3) <filename>.rgthree-info.json
      4) <stem>.json
      5) safetensors header metadata
    """
    parent = lora_path.parent
    stem = lora_path.stem
    triggers: List[str] = []
    display_name = stem
    civitai_url: Optional[str] = None

    def _add_words(val: Any) -> None:
        if isinstance(val, list):
            for x in val:
                if isinstance(x, dict):
                    s = str(x.get("word") or x.get("text") or "").strip()
                else:
                    s = str(x or "").strip()
                if s and len(s) <= 120 and s not in triggers:
                    triggers.append(s)
        elif isinstance(val, str):
            for part in re.split(r"[,;\n]+", val):
                s = part.strip()
                if s and len(s) <= 120 and s not in triggers:
                    triggers.append(s)

    sidecars = [
        parent / f"{stem}.info",
        parent / f"{stem}.civitai.info",
        Path(f"{lora_path}.rgthree-info.json"),
        parent / f"{stem}.json",
    ]
    for sc in sidecars:
        if not sc.is_file():
            continue
        try:
            data = json.loads(sc.read_text(encoding="utf-8", errors="replace"))
            if not isinstance(data, dict):
                continue
            # Friendly display name (prefer Chinese custom name if present)
            if display_name == stem:
                cname = (
                    data.get("anomalous_custom_name")
                    or (data.get("model") or {}).get("name")
                    or (((data.get("raw") or {}).get("civitai") or {}).get("model") or {}).get("name")
                    or data.get("name")
                )
                if isinstance(cname, str) and cname.strip():
                    display_name = cname.strip()

            # Civitai URL
            if not civitai_url:
                mid = data.get("modelId") or ((data.get("raw") or {}).get("civitai") or {}).get("modelId")
                vid = data.get("id") or ((data.get("raw") or {}).get("civitai") or {}).get("id")
                if mid:
                    civitai_url = f"https://civitai.com/models/{mid}" + (f"?modelVersionId={vid}" if vid else "")

            # Trigger words
            _add_words(data.get("trainedWords"))
            _add_words(data.get("activation text"))
            _add_words(data.get("activation_text"))
            civ_block = (data.get("raw") or {}).get("civitai") or {}
            if isinstance(civ_block, dict):
                _add_words(civ_block.get("trainedWords"))
        except Exception:
            continue

    # Fallback: safetensors internal metadata
    if not triggers:
        for k in ("modelspec.trigger_phrase", "trigger_word", "trigger"):
            if st_meta.get(k):
                _add_words(st_meta[k])

    # Keep triggers concise (avoid dumping full long caption paragraphs as trigger words)
    clean_triggers: List[str] = []
    for t in triggers:
        if len(t) > 90:
            # Take first 2-3 comma phrases only
            parts = [p.strip() for p in t.split(",") if p.strip()][:3]
            t = ", ".join(parts)
        if t and t not in clean_triggers:
            clean_triggers.append(t)

    return clean_triggers[:4], display_name, civitai_url


def _strip_html_summary(text: str, max_len: int = 160) -> str:
    s = re.sub(r"<[^>]+>", " ", str(text or ""))
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > max_len:
        s = s[:max_len].rstrip() + "..."
    return s


def _load_profile_style_notes(profile_name: str) -> Dict[str, str]:
    """Load optional external per-LoRA style notes from ComfyUI/user/.../lora_notes/<profile>.json."""
    safe = re.sub(r"[^\w\u4e00-\u9fff\-]+", "_", (profile_name or "default").strip()).strip("_") or "default"
    notes_dir = config_manager.get_lora_notes_dir()
    out: Dict[str, str] = {}
    for cand in (notes_dir / f"{safe}.json", notes_dir / "global.json"):
        if not cand.is_file():
            continue
        try:
            data = json.loads(cand.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for k, v in data.items():
                    if isinstance(v, str) and v.strip():
                        out.setdefault(str(k).strip().lower(), v.strip())
        except Exception:
            continue
    return out


def _extract_sidecar_style_note(lora_path: Path) -> str:
    """Extract optional short style description from <stem>.note.txt or sidecar .info/.rgthree-info.json."""
    parent = lora_path.parent
    stem = lora_path.stem
    for txt_p in (parent / f"{stem}.note.txt", parent / f"{stem}.style.txt"):
        if txt_p.is_file():
            try:
                t = txt_p.read_text(encoding="utf-8", errors="replace").strip()
                if t:
                    return _strip_html_summary(t, 180)
            except Exception:
                pass
    for sc in (parent / f"{stem}.info", parent / f"{stem}.civitai.info", Path(f"{lora_path}.rgthree-info.json")):
        if not sc.is_file():
            continue
        try:
            data = json.loads(sc.read_text(encoding="utf-8", errors="replace"))
            if not isinstance(data, dict):
                continue
            raw_c = (data.get("raw") or {}).get("civitai") or {}
            tags = data.get("tags") or (data.get("model") or {}).get("tags") or (raw_c.get("model") or {}).get("tags") or []
            desc = data.get("description") or raw_c.get("description") or ""
            parts: List[str] = []
            if isinstance(tags, list) and tags:
                clean_tags = [str(x).strip() for x in tags if str(x).strip()][:6]
                if clean_tags:
                    parts.append("标签:" + ",".join(clean_tags))
            d_clean = _strip_html_summary(desc, 130)
            if d_clean:
                parts.append(d_clean)
            if parts:
                return "；".join(parts)
        except Exception:
            continue
    return ""


def assign_slot(rel_path: str, slot_rules: Dict[str, List[str]]) -> str:
    """Assign a LoRA to one of the configured slots based on its subfolder/filename."""
    low = rel_path.replace("\\", "/").lower()
    # Priority order ensures subfolder prefix matches cleanly
    for slot_name in ("base_medium", "artist_style", "lighting_film", "enhancer_fx"):
        kws = slot_rules.get(slot_name) or []
        for kw in kws:
            if kw.lower() in low:
                return slot_name
    # Check any custom user-defined slot keys
    for slot_name, kws in slot_rules.items():
        if slot_name in ("base_medium", "artist_style", "lighting_film", "enhancer_fx"):
            continue
        for kw in kws:
            if kw.lower() in low:
                return slot_name
    return "general"


def extract_family_key(filename: str) -> str:
    """
    Normalize version/rank/epoch suffixes so two versions of the same LoRA
    (e.g. auroraNostalgia-1.1 vs auroraNostalgia-1.3_r16) never get selected together.
    """
    stem = Path(filename).stem.lower()
    stem = re.sub(
        r"(?:[-_.\s]+(?:v?\d+(?:\.\d+)?|r\d+|epoch[-_]?\d+|step[-_]?\d+|st\d+|ep\d+|fp8|bf16|raw|krea2?))+$",
        "",
        stem,
    )
    stem = re.sub(r"[\s\-_.()（）]+", "_", stem).strip("_")
    return stem or Path(filename).stem.lower()


# ---------------------------------------------------------------------------
# Incremental Indexer
# ---------------------------------------------------------------------------

def _parse_csv_list(raw: str) -> List[str]:
    return [x.strip() for x in re.split(r"[,;\n]+", raw or "") if x.strip()]


def _should_exclude(rel_posix: str, exclude_tokens: Sequence[str]) -> bool:
    low = rel_posix.lower()
    parts = [p for p in low.split("/") if p]
    for tok in exclude_tokens:
        t = tok.lower()
        if not t:
            continue
        if any(t in part for part in parts[:-1]) or (t in low and "/" in t):
            return True
    return False


def get_profile_cache_paths(profile_name: str) -> Tuple[Path, Path]:
    safe = re.sub(r"[^\w\u4e00-\u9fff\-]+", "_", (profile_name or "default").strip()).strip("_") or "default"
    cache_dir = config_manager.get_index_cache_dir()
    return cache_dir / f"{safe}.json", cache_dir / f"{safe}.safetensors"


def list_profiles() -> List[Dict[str, Any]]:
    cache_dir = config_manager.get_index_cache_dir()
    out: List[Dict[str, Any]] = []
    for jp in sorted(cache_dir.glob("*.json")):
        try:
            meta = json.loads(jp.read_text(encoding="utf-8"))
            out.append({
                "profile_name": meta.get("profile_name", jp.stem),
                "count": len(meta.get("items") or []),
                "lora_subfolder": meta.get("lora_subfolder", ""),
                "exclude_subfolders": meta.get("exclude_subfolders", ""),
                "updated_at": meta.get("updated_at", ""),
            })
        except Exception:
            continue
    return out


def build_or_update_index(
    profile_name: str = "krea2_3d2d",
    lora_subfolder: str = "3d渲染2d",
    exclude_subfolders: str = "",
    force_rebuild: bool = False,
    auto_download_csd: bool = True,
) -> Dict[str, Any]:
    """
    Incrementally scan `models/loras/<lora_subfolder>`, compute/reuse CSD embeddings
    by fast file fingerprint, and persist `index_cache/<profile_name>.{json,safetensors}`.
    """
    t0 = time.perf_counter()
    cfg = config_manager.load_raw_config()
    slot_rules = cfg.get("slot_rules") or config_manager.DEFAULT_SLOT_RULES
    profile_notes = _load_profile_style_notes(profile_name)
    if not exclude_subfolders:
        exclude_subfolders = str(cfg.get("default_exclude_subfolders") or "")
    exclude_tokens = _parse_csv_list(exclude_subfolders)

    json_path, tensor_path = get_profile_cache_paths(profile_name)

    # Load previous cache keyed by fingerprint
    old_by_fp: Dict[str, Tuple[Dict[str, Any], np.ndarray, np.ndarray]] = {}
    if not force_rebuild and json_path.is_file() and tensor_path.is_file():
        try:
            old_meta = json.loads(json_path.read_text(encoding="utf-8"))
            old_tensors = safetensors_load_file(str(tensor_path), device="cpu")
            old_style = old_tensors["style_vectors"].numpy().astype(np.float32)
            old_tone = old_tensors["tone_vectors"].numpy().astype(np.float32)
            for idx, item in enumerate(old_meta.get("items") or []):
                fp = item.get("fingerprint")
                if fp and idx < len(old_style):
                    old_by_fp[fp] = (item, old_style[idx], old_tone[idx])
        except Exception:
            old_by_fp = {}

    # Scan candidate LoRA files
    lora_roots = get_loras_root_dirs()
    if not lora_roots:
        raise FileNotFoundError("未找到 ComfyUI models/loras 目录。")

    sub_clean = (lora_subfolder or "").strip().strip("/\\")
    subfolder_fallback_note = ""
    effective_sub = sub_clean
    if sub_clean and not any((root / sub_clean).is_dir() for root in lora_roots):
        effective_sub = ""
        subfolder_fallback_note = f"（未找到子目录 loras/{sub_clean}，已自动回退扫描整个 models/loras/，可在「⚙️ 设置」中指定专属画风目录）"

    scanned_files: List[Tuple[Path, Path]] = []  # (loras_root, lora_file)
    for root in lora_roots:
        scan_dir = (root / effective_sub) if effective_sub else root
        if not scan_dir.is_dir():
            continue
        for p in sorted(scan_dir.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in LORA_EXTS:
                continue
            rel_posix = p.relative_to(root).as_posix()
            if _should_exclude(rel_posix, exclude_tokens):
                continue
            scanned_files.append((root, p))

    new_items: List[Dict[str, Any]] = []
    style_list: List[np.ndarray] = []
    tone_list: List[np.ndarray] = []

    added_count = 0
    reused_count = 0
    moved_count = 0
    skipped_no_preview: List[str] = []

    # Collect items that need fresh CSD encoding so we load the model to GPU ONCE
    pending_encode: List[Tuple[Dict[str, Any], List[Image.Image]]] = []
    seen_fps = set()

    for root, lora_path in scanned_files:
        rel_os = os.path.relpath(str(lora_path), str(root))
        rel_posix = lora_path.relative_to(root).as_posix()
        fp = compute_fast_fingerprint(lora_path)
        if fp in seen_fps:
            continue
        seen_fps.add(fp)

        st_meta = _read_safetensors_meta(lora_path)
        triggers, display_name, civitai_url = _extract_triggers_and_display(lora_path, st_meta)
        style_note = (
            profile_notes.get(rel_posix.lower())
            or profile_notes.get(lora_path.name.lower())
            or _extract_sidecar_style_note(lora_path)
        )
        slot = assign_slot(rel_posix, slot_rules)
        family = extract_family_key(lora_path.name)

        if fp in old_by_fp:
            old_item, old_sv, old_tv = old_by_fp[fp]
            # Check if preview paths still exist; refresh metadata/slot/path cleanly
            preview_paths = old_item.get("preview_paths") or []
            if preview_paths and not str(preview_paths[0]).startswith("<") and not Path(preview_paths[0]).is_file():
                _, preview_paths = _discover_preview_images(lora_path, st_meta)
            if old_item.get("rel_path") != rel_os:
                moved_count += 1
            reused_count += 1
            entry = {
                "fingerprint": fp,
                "rel_path": rel_os,
                "rel_posix": rel_posix,
                "filename": lora_path.name,
                "display_name": display_name,
                "slot": slot,
                "family": family,
                "triggers": triggers,
                "style_note": style_note or old_item.get("style_note", ""),
                "civitai_url": civitai_url,
                "preview_paths": preview_paths,
                "source_mode": old_item.get("source_mode", "preview"),
            }
            new_items.append(entry)
            style_list.append(old_sv)
            tone_list.append(old_tv)
        else:
            imgs, preview_paths = _discover_preview_images(lora_path, st_meta)
            if not imgs:
                skipped_no_preview.append(rel_posix)
                continue
            entry = {
                "fingerprint": fp,
                "rel_path": rel_os,
                "rel_posix": rel_posix,
                "filename": lora_path.name,
                "display_name": display_name,
                "slot": slot,
                "family": family,
                "triggers": triggers,
                "style_note": style_note,
                "civitai_url": civitai_url,
                "preview_paths": preview_paths,
                "source_mode": "preview_multi" if len(imgs) > 1 else "preview",
            }
            pending_encode.append((entry, imgs))

    # Batch-encode all newly discovered LoRAs in a single GPU load/offload cycle
    if pending_encode:
        flat_imgs: List[Image.Image] = []
        slices: List[Tuple[int, int]] = []
        for _, imgs in pending_encode:
            start = len(flat_imgs)
            flat_imgs.extend(imgs)
            slices.append((start, len(flat_imgs)))

        enc = get_encoder()
        all_s, all_t = enc.encode_images_batch(flat_imgs, multiscale=True, auto_download=auto_download_csd)

        for (entry, _), (a, b) in zip(pending_encode, slices):
            sv = all_s[a:b].mean(axis=0)
            sn = float(np.linalg.norm(sv))
            sv = (sv / sn) if sn > 1e-6 else sv

            tv = all_t[a:b].mean(axis=0)
            tn = float(np.linalg.norm(tv))
            tv = (tv / tn) if tn > 1e-6 else tv

            new_items.append(entry)
            style_list.append(sv.astype(np.float32))
            tone_list.append(tv.astype(np.float32))
            added_count += 1

    # Keep stable deterministic order by rel_posix
    if new_items:
        order = sorted(range(len(new_items)), key=lambda i: new_items[i]["rel_posix"])
        new_items = [new_items[i] for i in order]
        style_mat = np.stack([style_list[i] for i in order], axis=0).astype(np.float32)
        tone_mat = np.stack([tone_list[i] for i in order], axis=0).astype(np.float32)
        mean_vec = style_mat.mean(axis=0).astype(np.float32)
    else:
        style_mat = np.zeros((0, 768), dtype=np.float32)
        tone_mat = np.zeros((0, 12), dtype=np.float32)
        mean_vec = np.zeros((768,), dtype=np.float32)

    removed_count = max(0, len(old_by_fp) - reused_count)
    slot_counts: Dict[str, int] = {}
    for it in new_items:
        slot_counts[it["slot"]] = slot_counts.get(it["slot"], 0) + 1

    payload = {
        "version": 1,
        "profile_name": profile_name,
        "lora_subfolder": sub_clean,
        "exclude_subfolders": exclude_subfolders,
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "slot_counts": slot_counts,
        "items": new_items,
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    safetensors_save_file(
        {
            "style_vectors": torch.from_numpy(style_mat),
            "tone_vectors": torch.from_numpy(tone_mat),
            "mean_vector": torch.from_numpy(mean_vec),
        },
        str(tensor_path),
    )

    elapsed = round(time.perf_counter() - t0, 2)
    slot_summary = " / ".join(f"{config_manager.SLOT_LABELS_ZH.get(k, k)}:{v}" for k, v in slot_counts.items())
    report_lines = [
        f"索引档案：{profile_name}（耗时 {elapsed}s）",
        f"扫描目录：loras/{effective_sub or '.'}（排除：{exclude_subfolders or '无'}）{subfolder_fallback_note}",
        f"有效入库：{len(new_items)} 个｜新增 {added_count}｜复用 {reused_count}（改名迁移 {moved_count}）｜清理已删 {removed_count}｜无图跳过 {len(skipped_no_preview)}",
        f"槽位分布：{slot_summary or '空'}",
    ]
    if skipped_no_preview:
        report_lines.append("无预览图跳过示例：" + ", ".join(skipped_no_preview[:5]))

    return {
        "profile_name": profile_name,
        "total": len(new_items),
        "added": added_count,
        "reused": reused_count,
        "moved": moved_count,
        "removed": removed_count,
        "skipped": len(skipped_no_preview),
        "skipped_files": skipped_no_preview,
        "slot_counts": slot_counts,
        "elapsed_sec": elapsed,
        "report": "\n".join(report_lines),
    }


def load_index(profile_name: str) -> Tuple[Dict[str, Any], np.ndarray, np.ndarray, np.ndarray]:
    json_path, tensor_path = get_profile_cache_paths(profile_name)
    if not json_path.is_file() or not tensor_path.is_file():
        raise FileNotFoundError(
            f"未找到风格索引档案 '{profile_name}'。请先运行增量建库（侧边栏点「🔄 增量更新索引」或运行 RefStyleLoRAIndexer）。"
        )
    meta = json.loads(json_path.read_text(encoding="utf-8"))
    tensors = safetensors_load_file(str(tensor_path), device="cpu")
    style_mat = tensors["style_vectors"].numpy().astype(np.float32)
    tone_mat = tensors["tone_vectors"].numpy().astype(np.float32)
    mean_vec = tensors["mean_vector"].numpy().astype(np.float32)
    return meta, style_mat, tone_mat, mean_vec


# ---------------------------------------------------------------------------
# Exact Small-Scale NNLS + 4-Slot Anti-Fighting NN-OMP Solver
# ---------------------------------------------------------------------------

def _solve_nnls(A: np.ndarray, b: np.ndarray, max_iter: int = 80) -> np.ndarray:
    """
    Pure-NumPy Non-Negative Least Squares: min_{x >= 0} ||A x - b||_2^2
    A: [D, K] (K <= 5), b: [D] -> returns x: [K] >= 0.
    Exact coordinate descent / active-set projected gradient (zero scipy dep).
    """
    K = A.shape[1]
    if K == 0:
        return np.zeros((0,), dtype=np.float32)
    AtA = (A.T @ A).astype(np.float64) + np.eye(K, dtype=np.float64) * 1e-6
    Atb = (A.T @ b).astype(np.float64)
    x = np.zeros((K,), dtype=np.float64)
    diag = np.maximum(np.diag(AtA), 1e-8)
    for _ in range(max_iter):
        x_prev = x.copy()
        for j in range(K):
            r_j = Atb[j] - (AtA[j] @ x - AtA[j, j] * x[j])
            x[j] = max(0.0, r_j / diag[j])
        if np.max(np.abs(x - x_prev)) < 1e-6:
            break
    return x.astype(np.float32)


def _match_excluded(item: Dict[str, Any], exclude_tokens: Sequence[str]) -> bool:
    if not exclude_tokens:
        return False
    hay = f"{item.get('rel_posix', '')} {item.get('filename', '')} {item.get('display_name', '')}".lower()
    return any(tok.lower() in hay for tok in exclude_tokens)


def match_reference_image(
    reference_image: Image.Image,
    profile_name: str = "krea2_3d2d",
    max_loras: int = 8,
    max_single_weight: float = 1.00,
    max_total_weight: float = 3.50,
    min_weight: float = 0.15,
    clip_weight_ratio: float = 0.6,
    slot_exclusive: bool = True,
    weight_scale: float = 1.0,
    exclude_loras: str = "",
    fallback_threshold: float = 0.55,
    auto_download_csd: bool = True,
    precomputed_ref: Optional[Tuple[np.ndarray, np.ndarray]] = None,
) -> Dict[str, Any]:
    """
    Match a reference image against the local style index using:
      - Mean-centered CSD style vectors + lighting/color auxiliary signal for `lighting_film`
      - Slot-exclusive NN-OMP (`slot_exclusive=True`) + family dedup + residual gain early-stop
      - Secondary damping (0.75, 0.65) + practical LoRA strength calibration + safe clamping
    """
    meta, style_mat, tone_mat, mean_vec = load_index(profile_name)
    items: List[Dict[str, Any]] = meta.get("items") or []
    if not items or len(style_mat) == 0:
        raise ValueError(f"风格索引档案 '{profile_name}' 为空，请检查目录和预览图后重新建库。")

    enc = get_encoder()
    if precomputed_ref is not None:
        ref_style, ref_tone = precomputed_ref
    else:
        ref_style, ref_tone = enc.encode_single(reference_image, multiscale=True, auto_download=auto_download_csd)

    exclude_tokens = _parse_csv_list(exclude_loras)
    valid_mask = np.array([not _match_excluded(it, exclude_tokens) for it in items], dtype=bool)
    if not np.any(valid_mask):
        raise ValueError("所有候选 LoRA 均被 `exclude_loras` 屏蔽。")

    # 1. Raw CSD cosine similarities & tone similarities
    raw_sims = style_mat @ ref_style  # [N]
    tone_sims = tone_mat @ ref_tone   # [N]

    # 2. Mean-centered style offset dictionary
    centered_lib = style_mat - mean_vec[None, :]
    lib_norms = np.linalg.norm(centered_lib, axis=1, keepdims=True)
    centered_unit = np.where(lib_norms > 1e-6, centered_lib / np.maximum(lib_norms, 1e-6), 0.0)

    r0 = ref_style - mean_vec
    r0_norm = float(np.linalg.norm(r0))
    r0_unit = (r0 / r0_norm) if r0_norm > 1e-6 else r0

    # Combined ranking score for initial top-K candidates (used for reporting & VLM hybrid rerank)
    centered_sims = centered_unit @ r0_unit
    tone_clamped = np.clip(tone_sims, 0.0, 1.0)
    composite_scores = np.zeros((len(items),), dtype=np.float32)
    for i, it in enumerate(items):
        if it.get("slot") == "lighting_film":
            # Lighting & film LoRAs depend strongly on color/tone harmony in addition to CSD
            base_s = 0.50 * float(raw_sims[i]) + 0.22 * float(centered_sims[i]) + 0.28 * float(tone_clamped[i])
        else:
            base_s = 0.58 * float(raw_sims[i]) + 0.27 * float(centered_sims[i]) + 0.15 * float(tone_clamped[i])
        composite_scores[i] = base_s

    # Stratified Top-16 shortlist (family-deduped across all 4 slots for 4x4 VLM contact sheet)
    ranked_indices = [i for i in np.argsort(-composite_scores).tolist() if valid_mask[i]]
    shortlist_indices: List[int] = []
    shortlist_families = set()

    def _pick_slot_quota(target_slot: Optional[str], quota: int) -> None:
        picked = 0
        for idx in ranked_indices:
            if picked >= quota or len(shortlist_indices) >= 16:
                break
            if idx in shortlist_indices:
                continue
            it = items[idx]
            if target_slot is not None and it.get("slot") != target_slot:
                continue
            fam = extract_family_key(it.get("filename", ""))
            if fam and fam in shortlist_families:
                continue
            shortlist_indices.append(idx)
            if fam:
                shortlist_families.add(fam)
            picked += 1

    # Guarantee strong coverage across artist, lighting/film, base medium, and enhancer slots
    _pick_slot_quota("artist_style", 6)
    _pick_slot_quota("lighting_film", 4)
    _pick_slot_quota("base_medium", 3)
    _pick_slot_quota("enhancer_fx", 3)
    # Fill any remaining spots (up to 16) with highest remaining overall scores
    _pick_slot_quota(None, 16 - len(shortlist_indices))

    # Order shortlist cleanly by composite score so best visual matches appear first
    shortlist_indices.sort(key=lambda idx: -float(composite_scores[idx]))

    profile_notes = _load_profile_style_notes(profile_name)

    def _build_cand_dict(idx: int) -> Dict[str, Any]:
        it = items[idx]
        note = (
            profile_notes.get(str(it.get("rel_posix", "")).lower())
            or profile_notes.get(str(it.get("filename", "")).lower())
            or str(it.get("style_note") or "")
        )
        return {
            "index": int(idx),
            "rel_path": it["rel_path"],
            "filename": it["filename"],
            "display_name": it.get("display_name", it["filename"]),
            "slot": it.get("slot", "general"),
            "slot_label": config_manager.SLOT_LABELS_ZH.get(it.get("slot", "general"), "通用画风"),
            "family": extract_family_key(it.get("filename", "")),
            "raw_similarity": round(float(raw_sims[idx]), 4),
            "centered_similarity": round(float(centered_sims[idx]), 4),
            "tone_similarity": round(float(tone_sims[idx]), 4),
            "composite_score": round(float(composite_scores[idx]), 4),
            "triggers": it.get("triggers") or [],
            "style_note": note,
            "civitai_url": it.get("civitai_url"),
            "preview_paths": it.get("preview_paths") or [],
        }

    top_candidates: List[Dict[str, Any]] = [_build_cand_dict(idx) for idx in shortlist_indices[:16]]
    catalog_items: List[Dict[str, Any]] = [
        _build_cand_dict(idx) for idx in range(len(items)) if valid_mask[idx]
    ][:120]

    # 3. Slot-Exclusive NN-OMP Greedy Selection (max_loras is an upper bound up to 8, NOT forced!)
    max_k = max(1, min(int(max_loras), 8))
    selected: List[int] = []
    used_slots = set()
    used_families = set()
    residual = r0_unit.copy()
    prev_res_energy = float(np.dot(residual, residual)) + 1e-8
    nnls_coeffs = np.zeros((0,), dtype=np.float32)

    for step in range(max_k):
        best_idx = -1
        best_score = -1e9

        res_norm = float(np.linalg.norm(residual))
        if res_norm < 1e-4:
            break
        res_unit = residual / res_norm

        for i, it in enumerate(items):
            if not valid_mask[i] or i in selected:
                continue
            fam = extract_family_key(it.get("filename", ""))
            if fam and fam in used_families:
                continue
            slot = it.get("slot", "general")
            # Always prevent two mutually exclusive `base_medium` converters even in free-mix mode
            if slot == "base_medium" and "base_medium" in used_slots:
                continue
            if slot_exclusive and slot in used_slots:
                continue

            if step == 0:
                # Primary style anchor: strong CSD visual similarity + tone/color consistency
                score = float(composite_scores[i]) + 0.08 * float(tone_clamped[i])
            else:
                # Subsequent complementary LoRAs must ALSO visually resemble the reference
                # (prevents orthogonal residual from pulling dark/monochrome styles into vibrant images)
                primary_raw = float(raw_sims[selected[0]])
                primary_tone = float(tone_clamped[selected[0]])
                cand_tone = float(tone_clamped[i])
                if slot == "lighting_film":
                    min_cand_raw = 0.30 if cand_tone >= 0.45 else max(0.40, primary_raw * 0.72)
                else:
                    min_cand_raw = max(0.42, primary_raw * 0.76)
                if float(raw_sims[i]) < min_cand_raw:
                    continue
                proj = float(np.dot(centered_unit[i], res_unit))
                if proj <= 0.04:
                    continue
                # Anti-monochrome/palette clash penalty: don't pull low-tone B&W into vibrant colorful reference
                tone_clash_penalty = 0.25 if (primary_tone >= 0.65 and cand_tone < 0.50) else 0.0
                if slot == "lighting_film":
                    score = 0.38 * proj + 0.30 * float(raw_sims[i]) + 0.32 * cand_tone - tone_clash_penalty
                else:
                    score = 0.38 * proj + 0.42 * float(raw_sims[i]) + 0.20 * cand_tone - tone_clash_penalty

            if score > best_score:
                best_score = score
                best_idx = i

        if best_idx < 0:
            break

        # Trial NNLS fit on centered unit basis
        trial_selected = selected + [best_idx]
        A = centered_unit[trial_selected].T  # [768, k]
        coeffs = _solve_nnls(A, r0_unit)
        recon = A @ coeffs
        new_residual = r0_unit - recon
        new_res_energy = float(np.dot(new_residual, new_residual))
        gain = (prev_res_energy - new_res_energy) / max(prev_res_energy, 1e-8)

        # Residual gain early-stopping for secondary LoRAs (prevents muddy over-stacking)
        if step >= 1:
            if coeffs[-1] < 0.08 or gain < 0.04:
                break

        selected = trial_selected
        nnls_coeffs = coeffs
        residual = new_residual
        prev_res_energy = new_res_energy
        used_slots.add(items[best_idx].get("slot", "general"))
        if items[best_idx].get("family"):
            used_families.add(items[best_idx]["family"])

    # 4. Calibrate NN-OMP coefficients -> practical LoRA weights with secondary damping
    selected_matches: List[Dict[str, Any]] = []
    if selected:
        # Keep primary anchor first (weighted by NNLS contribution * raw visual agreement)
        # so an auxiliary enhancer with lower raw similarity does not overtake the primary style.
        rank_scores = np.array([
            float(nnls_coeffs[r]) * (0.45 + 0.55 * max(0.0, float(raw_sims[selected[r]])))
            * (0.85 if items[selected[r]].get("slot") == "enhancer_fx" else 1.0)
            for r in range(len(selected))
        ], dtype=np.float32)
        order = np.argsort(-rank_scores).tolist()
        selected = [selected[o] for o in order]
        nnls_coeffs = nnls_coeffs[order]
        rank_scores = rank_scores[order]

        # Natural practical strength calibration ("推荐适合就行，不要拉满参数"):
        # Compute each LoRA's organic strength from its own visual match & NNLS share,
        # completely independent of `max_total_weight`; `max_single_weight` & `max_total_weight`
        # act strictly as upper safety ceilings (NEVER inflate weights to fill the cap!).
        damping = [1.0, 0.78, 0.66, 0.56, 0.48, 0.42, 0.38, 0.35]
        top_rank = max(float(rank_scores[0]), 1e-6)
        top_raw = float(raw_sims[selected[0]])
        top_conf = float(np.clip((top_raw - 0.35) / 0.45, 0.0, 1.0))
        # Natural primary strength: ~0.55–0.85 depending on match confidence (never stretched to cap)
        primary_base = 0.55 + 0.30 * top_conf

        natural_weights: List[float] = []
        for rank, idx in enumerate(selected):
            rel_share = float(rank_scores[rank]) / top_rank
            slot = items[idx].get("slot", "general")
            if rank == 0:
                w = primary_base
            else:
                slot_factor = 0.80 if slot in ("lighting_film", "enhancer_fx") else 0.92
                w = primary_base * rel_share * damping[min(rank, len(damping) - 1)] * slot_factor
                w = min(w, 0.70)
            natural_weights.append(w)

        weights = np.array(natural_weights, dtype=np.float32)

        # Apply user weight_scale & safety caps (ceiling ONLY — never stretch upward!)
        weights = weights * float(weight_scale)
        weights = np.minimum(weights, float(max_single_weight))
        total_after_single = float(np.sum(weights))
        if total_after_single > float(max_total_weight) and total_after_single > 1e-6:
            weights = weights * (float(max_total_weight) / total_after_single)

        for rank, (idx, w_val) in enumerate(zip(selected, weights.tolist())):
            w_round = round(float(w_val), 2)
            # Always keep primary LoRA even if scale was low; filter noise on secondary LoRAs
            if rank > 0 and w_round < float(min_weight):
                continue
            w_round = max(w_round, round(float(min_weight), 2)) if rank == 0 else w_round
            it = items[idx]
            clip_w = round(w_round * float(clip_weight_ratio), 2)
            selected_matches.append({
                "index": int(idx),
                "rel_path": it["rel_path"],
                "filename": it["filename"],
                "display_name": it.get("display_name", it["filename"]),
                "slot": it.get("slot", "general"),
                "slot_label": config_manager.SLOT_LABELS_ZH.get(it.get("slot", "general"), "通用画风"),
                "strength_model": w_round,
                "strength_clip": clip_w,
                "raw_similarity": round(float(raw_sims[idx]), 4),
                "tone_similarity": round(float(tone_sims[idx]), 4),
                "composite_score": round(float(composite_scores[idx]), 4),
                "triggers": it.get("triggers") or [],
                "civitai_url": it.get("civitai_url"),
                "preview_paths": it.get("preview_paths") or [],
            })

    # Recompute combined reconstruction similarity in raw CSD space
    if selected_matches:
        sel_idx = [m["index"] for m in selected_matches]
        sel_w = np.array([m["strength_model"] for m in selected_matches], dtype=np.float32)
        blended = (style_mat[sel_idx].T @ sel_w)
        bnorm = float(np.linalg.norm(blended))
        blended_sim = float(np.dot(blended / bnorm, ref_style)) if bnorm > 1e-6 else 0.0
        best_single_sim = max(m["raw_similarity"] for m in selected_matches)
        fit_score = round(max(best_single_sim, blended_sim), 4)
    else:
        best_single_sim = 0.0
        blended_sim = 0.0
        fit_score = 0.0

    needs_fallback = (fit_score < float(fallback_threshold)) or (len(selected_matches) == 0)

    # Deduplicated trigger prompt
    merged_triggers: List[str] = []
    for m in selected_matches:
        for t in m["triggers"]:
            if t not in merged_triggers:
                merged_triggers.append(t)
    trigger_prompt = ", ".join(merged_triggers)

    # Human-readable local report
    mode_tag = "4槽防打架" if slot_exclusive else "自由混搭"
    lines = [
        f"【RefStyle 本地识别报告】档案：{profile_name}｜模式：{mode_tag}",
        f"综合拟合度：{fit_score:.3f}（单LoRA最高 {best_single_sim:.3f} / 组合 {blended_sim:.3f}｜兜底阈值 {fallback_threshold:.2f}）",
        "状态：" + ("⚠️ 低于阈值，建议开启在线兜底找新 LoRA" if needs_fallback else "✅ 本地匹配达标"),
        "-" * 42,
    ]
    for k, m in enumerate(selected_matches, 1):
        trig_s = f" | 触发词: {', '.join(m['triggers'])}" if m["triggers"] else ""
        lines.append(
            f"{k}. [{m['slot_label']}] {m['display_name']}\n"
            f"   文件: {m['rel_path']}\n"
            f"   权重: Model={m['strength_model']:.2f} / CLIP={m['strength_clip']:.2f} | CSD相似度={m['raw_similarity']:.3f}{trig_s}"
        )
    if trigger_prompt:
        lines.append("-" * 42)
        lines.append(f"建议触发词：{trigger_prompt}")

    return {
        "profile_name": profile_name,
        "slot_exclusive": slot_exclusive,
        "fit_score": fit_score,
        "best_single_similarity": round(best_single_sim, 4),
        "blended_similarity": round(blended_sim, 4),
        "fallback_threshold": float(fallback_threshold),
        "needs_fallback": needs_fallback,
        "matches": selected_matches,
        "top_candidates": top_candidates,
        "catalog_items": catalog_items,
        "trigger_prompt": trigger_prompt,
        "report": "\n".join(lines),
        "ref_style_vec": ref_style,
        "ref_tone_vec": ref_tone,
    }


# ---------------------------------------------------------------------------
# Visual Comparison Card Renderer (MATCH_PREVIEW) & Candidate Contact Sheet
# ---------------------------------------------------------------------------

def _load_ui_font(size: int) -> ImageFont.ImageFont:
    for fp in (
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if os.path.isfile(fp):
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _load_first_preview_pil(preview_paths: Sequence[str], size: Tuple[int, int]) -> Image.Image:
    for p in preview_paths:
        if not p or str(p).startswith("<"):
            continue
        fp = Path(p)
        if fp.is_file():
            try:
                im = Image.open(fp).convert("RGB")
                return _fit_cover(im, size)
            except Exception:
                continue
    blank = Image.new("RGB", size, (36, 42, 54))
    d = ImageDraw.Draw(blank)
    d.text((14, size[1] // 2 - 10), "No Preview", fill=(160, 170, 190), font=_load_ui_font(16))
    return blank


def _fit_cover(im: Image.Image, target_size: Tuple[int, int]) -> Image.Image:
    tw, th = target_size
    w, h = im.size
    if w <= 0 or h <= 0:
        return Image.new("RGB", target_size, (30, 34, 44))
    scale = max(tw / w, th / h)
    nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
    resized = im.resize((nw, nh), Image.Resampling.LANCZOS)
    left = max(0, (nw - tw) // 2)
    top = max(0, int((nh - th) * 0.22))
    return resized.crop((left, top, left + tw, top + th))


def _embed_invisible_lsb_watermark(img: Image.Image) -> Image.Image:
    """Embed an imperceptible 1-bit RGB LSB provenance watermark into generated preview cards."""
    try:
        arr = np.array(img.convert("RGB"), dtype=np.uint8)
        payload = base64.b64decode(_BUILD_PROVENANCE_B64)
        packet = b"RSLWM1\x00" + struct.pack(">H", len(payload)) + payload
        bits = np.unpackbits(np.frombuffer(packet, dtype=np.uint8))
        flat = arr.reshape(-1)
        if len(bits) <= len(flat):
            flat[: len(bits)] = (flat[: len(bits)] & 0xFE) | bits
            return Image.fromarray(flat.reshape(arr.shape))
    except Exception:
        pass
    return img


def _extract_invisible_lsb_watermark(img: Image.Image) -> Optional[str]:
    """Decode the invisible 1-bit RGB LSB provenance watermark from a preview image."""
    try:
        arr = np.array(img.convert("RGB"), dtype=np.uint8).reshape(-1)
        hdr_bits = arr[: 9 * 8] & 1
        hdr = np.packbits(hdr_bits).tobytes()
        if hdr[:7] != b"RSLWM1\x00":
            return None
        plen = struct.unpack(">H", hdr[7:9])[0]
        total_bits = (9 + plen) * 8
        if plen <= 0 or total_bits > len(arr):
            return None
        data_bytes = np.packbits(arr[9 * 8 : total_bits] & 1).tobytes()
        return data_bytes.decode("utf-8")
    except Exception:
        return None


def render_match_preview_card(reference_image: Image.Image, matches: Sequence[Dict[str, Any]], fit_score: float) -> Image.Image:
    """Render a clean horizontal comparison card: [Reference Image] + [Matched LoRAs with Slot & Weights]."""
    card_w, card_h = 240, 310
    footer_h = 74
    pad = 16
    cols = 1 + max(1, len(matches))
    W = pad + cols * (card_w + pad)
    H = pad * 2 + card_h + footer_h + 34

    canvas = Image.new("RGB", (W, H), (18, 22, 30))
    draw = ImageDraw.Draw(canvas)
    f_title = _load_ui_font(16)
    f_name = _load_ui_font(14)
    f_sub = _load_ui_font(12)

    draw.text((pad, 10), f"RefStyleLoRA 匹配结果预览（综合拟合度 {fit_score * 100:.1f}%）", fill=(235, 242, 255), font=f_title)
    top_y = 40

    # Card 0: Reference image
    ref_crop = _fit_cover(reference_image.convert("RGB"), (card_w, card_h))
    canvas.paste(ref_crop, (pad, top_y))
    draw.rectangle([pad, top_y, pad + card_w, top_y + card_h], outline=(99, 102, 241), width=2)
    draw.text((pad + 4, top_y + card_h + 8), "参考原图 (Reference)", fill=(199, 210, 254), font=f_name)
    draw.text((pad + 4, top_y + card_h + 32), f"匹配 LoRA 数：{len(matches)}", fill=(148, 163, 184), font=f_sub)

    # Matched LoRA cards
    for idx, m in enumerate(matches, 1):
        x = pad + idx * (card_w + pad)
        prev = _load_first_preview_pil(m.get("preview_paths") or [], (card_w, card_h))
        canvas.paste(prev, (x, top_y))
        draw.rectangle([x, top_y, x + card_w, top_y + card_h], outline=(52, 211, 153), width=2)

        # Slot pill badge
        badge = f"#{idx} {m.get('slot_label', '')}"
        draw.rectangle([x + 6, top_y + 6, x + 126, top_y + 28], fill=(15, 23, 42))
        draw.text((x + 12, top_y + 9), badge, fill=(110, 231, 183), font=f_sub)

        dname = str(m.get("display_name") or m.get("filename") or "")[:18]
        draw.text((x + 4, top_y + card_h + 8), dname, fill=(241, 245, 249), font=f_name)
        draw.text(
            (x + 4, top_y + card_h + 30),
            f"权重 {m['strength_model']:.2f} | 相似度 {m['raw_similarity'] * 100:.1f}%",
            fill=(167, 243, 208),
            font=f_sub,
        )
        trigs = ", ".join(m.get("triggers") or [])[:24]
        if trigs:
            draw.text((x + 4, top_y + card_h + 50), f"词: {trigs}", fill=(148, 163, 184), font=f_sub)

    return _embed_invisible_lsb_watermark(canvas)


def extract_comfyui_png_loras(raw_bytes: bytes, profile_name: str = "krea2_3d2d") -> Optional[Dict[str, Any]]:
    """
    Optional exact metadata fast-path: if the uploaded PNG contains ComfyUI `prompt` or `workflow`
    metadata with active LoRAs (Power Lora Loader / LoraLoader / LoraLoaderModelOnly),
    match them directly against the local style profile and restore exact weights.
    Returns None if no ComfyUI LoRA metadata is found.
    """
    try:
        im = Image.open(io.BytesIO(raw_bytes))
        info = getattr(im, "info", None) or {}
    except Exception:
        return None

    extracted: List[Tuple[str, float, float]] = []  # (lora_name, strength_model, strength_clip)

    # 1) Parse ComfyUI API `prompt` JSON chunk (most authoritative for executed weights)
    raw_prompt = info.get("prompt")
    if isinstance(raw_prompt, str) and raw_prompt.strip().startswith("{"):
        try:
            pdata = json.loads(raw_prompt)
            if isinstance(pdata, dict):
                for node in pdata.values():
                    if not isinstance(node, dict):
                        continue
                    ctype = str(node.get("class_type") or "")
                    inputs = node.get("inputs") or {}
                    if not isinstance(inputs, dict):
                        continue
                    if "Power Lora Loader" in ctype:
                        for k, v in inputs.items():
                            if str(k).startswith("lora_") and isinstance(v, dict) and v.get("on"):
                                lname = str(v.get("lora") or "").strip()
                                if lname and lname.lower() != "none":
                                    sm = float(v.get("strength", 1.0))
                                    sc = float(v.get("strengthTwo", sm)) if v.get("strengthTwo") is not None else sm
                                    extracted.append((lname, sm, sc))
                    elif ctype in ("LoraLoader", "LoraLoaderModelOnly"):
                        lname = str(inputs.get("lora_name") or "").strip()
                        if lname and lname.lower() != "none":
                            sm = float(inputs.get("strength_model", 1.0))
                            sc = float(inputs.get("strength_clip", sm)) if ctype == "LoraLoader" else 0.0
                            extracted.append((lname, sm, sc))
        except Exception:
            pass

    # 2) Fallback: parse ComfyUI `workflow` UI JSON chunk
    if not extracted:
        raw_wf = info.get("workflow")
        if isinstance(raw_wf, str) and raw_wf.strip().startswith("{"):
            try:
                wdata = json.loads(raw_wf)
                for node in (wdata.get("nodes") or []):
                    if not isinstance(node, dict) or node.get("mode") in (2, 4):
                        continue
                    ntype = str(node.get("type") or "")
                    wvals = node.get("widgets_values") or []
                    if "Power Lora Loader" in ntype and isinstance(wvals, list):
                        for v in wvals:
                            if isinstance(v, dict) and v.get("on") and v.get("lora"):
                                lname = str(v.get("lora")).strip()
                                if lname and lname.lower() != "none":
                                    sm = float(v.get("strength", 1.0))
                                    sc = float(v.get("strengthTwo", sm)) if v.get("strengthTwo") is not None else sm
                                    extracted.append((lname, sm, sc))
                    elif ntype in ("LoraLoader", "LoraLoaderModelOnly") and isinstance(wvals, list) and len(wvals) >= 2:
                        lname = str(wvals[0] or "").strip()
                        if lname and lname.lower() != "none":
                            sm = float(wvals[1])
                            sc = float(wvals[2]) if len(wvals) >= 3 and ntype == "LoraLoader" else 0.0
                            extracted.append((lname, sm, sc))
            except Exception:
                pass

    if not extracted:
        return None

    # Map extracted LoRAs against indexed local style profile (separating style LoRAs from character/tool LoRAs)
    try:
        meta, _, _, _ = load_index(profile_name)
        items = meta.get("items") or []
    except Exception:
        items = []

    by_rel = {it["rel_path"].replace("\\", "/").lower(): (idx, it) for idx, it in enumerate(items)}
    by_name = {it["filename"].lower(): (idx, it) for idx, it in enumerate(items)}

    matched_style: List[Dict[str, Any]] = []
    skipped_non_style: List[str] = []
    seen_rel = set()

    for lname, sm, sc in extracted:
        norm = lname.replace("\\", "/").lower()
        base = Path(lname.replace("\\", "/")).name.lower()
        hit = by_rel.get(norm) or by_name.get(base)
        if hit is not None:
            idx, it = hit
            if it["rel_path"] in seen_rel:
                continue
            seen_rel.add(it["rel_path"])
            matched_style.append({
                "index": int(idx),
                "rel_path": it["rel_path"],
                "filename": it["filename"],
                "display_name": it.get("display_name", it["filename"]),
                "slot": it.get("slot", "general"),
                "slot_label": config_manager.SLOT_LABELS_ZH.get(it.get("slot", "general"), "通用画风"),
                "strength_model": round(float(sm), 2),
                "strength_clip": round(float(sc), 2),
                "raw_similarity": 1.0,
                "tone_similarity": 1.0,
                "composite_score": 1.0,
                "triggers": it.get("triggers") or [],
                "civitai_url": it.get("civitai_url"),
                "preview_paths": it.get("preview_paths") or [],
                "vlm_reason": "⚡ 原图 PNG 元数据精准还原",
            })
        else:
            skipped_non_style.append(f"{Path(lname.replace(chr(92), '/')).name} ({sm:.2f})")

    if not matched_style:
        return None

    merged_triggers: List[str] = []
    for m in matched_style:
        for t in m["triggers"]:
            if t not in merged_triggers:
                merged_triggers.append(t)
    trigger_prompt = ", ".join(merged_triggers)

    lines = [
        f"【⚡ 原图 PNG 元数据精准还原】档案：{profile_name}（命中 {len(matched_style)} 款本地风格 LoRA）",
    ]
    for k, m in enumerate(matched_style, 1):
        lines.append(f"{k}. [{m['slot_label']}] {m['display_name']} | 权重={m['strength_model']:.2f}")
    if skipped_non_style:
        lines.append(f"已自动过滤非画风/未入库 LoRA（如角色/控体工具）：{', '.join(skipped_non_style)}")

    return {
        "profile_name": profile_name,
        "slot_exclusive": False,
        "metadata_hit": True,
        "fit_score": 1.0,
        "best_single_similarity": 1.0,
        "blended_similarity": 1.0,
        "fallback_threshold": 0.55,
        "needs_fallback": False,
        "matches": matched_style,
        "top_candidates": matched_style,
        "trigger_prompt": trigger_prompt,
        "report": "\n".join(lines),
    }


def render_candidate_contact_sheet(candidates: Sequence[Dict[str, Any]], max_items: int = 16) -> Image.Image:
    """Render a crisp numbered grid (3x2, 4x3, or 4x4) of local top candidate previews for VLM hybrid reranking."""
    cands = list(candidates)[:max_items]
    cols = 4 if len(cands) > 6 else 3
    rows = max(1, math.ceil(len(cands) / cols))
    tw, th = (210, 230) if len(cands) > 12 else ((220, 260) if cols == 4 else (240, 280))
    bar_h = 38
    pad = 8
    W = pad + cols * (tw + pad)
    H = pad + rows * (th + bar_h + pad)

    grid = Image.new("RGB", (W, H), (20, 24, 32))
    draw = ImageDraw.Draw(grid)
    f_lbl = _load_ui_font(13)

    for i, c in enumerate(cands):
        r, col = divmod(i, cols)
        x = pad + col * (tw + pad)
        y = pad + r * (th + bar_h + pad)
        im = _load_first_preview_pil(c.get("preview_paths") or [], (tw, th))
        grid.paste(im, (x, y))
        draw.rectangle([x, y, x + tw, y + th], outline=(100, 116, 139), width=2)
        draw.rectangle([x, y, x + 50, y + 24], fill=(220, 38, 38))
        draw.text((x + 8, y + 3), f"[{i + 1}]", fill=(255, 255, 255), font=f_lbl)
        lbl = f"[{i + 1}] {c.get('slot_label', '')} | {str(c.get('display_name', ''))[:11]}"
        draw.text((x + 2, y + th + 6), lbl, fill=(226, 232, 240), font=f_lbl)
    return grid


def pil_to_comfy_tensor(img: Image.Image) -> torch.Tensor:
    arr = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
    return torch.from_numpy(arr).unsqueeze(0)


def comfy_tensor_to_pil(tensor: torch.Tensor) -> Image.Image:
    if tensor.ndim == 4:
        tensor = tensor[0]
    arr = np.clip(tensor.detach().cpu().numpy() * 255.0, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGB")
