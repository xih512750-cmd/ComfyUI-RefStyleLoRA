"""
Lightweight Local Style LoRA Indexer, Multi-Tier Preview/Metadata Linkage Fallback,
Stratified Contact-Sheet Builder & PNG Metadata Reader for ComfyUI-RefStyleLoRA.

Design (Zero Local Vision Model / 0 MB Weight Download / 0 VRAM Overhead):
1. Pure-Python + Pillow + NumPy metadata & lightweight tone indexer:
   - No PyTorch vision weights, no torchvision, no GPU VRAM allocation.
   - Millisecond incremental file fingerprinting (`size + sha256(head 64KB + tail 64KB)`).
   - Pure JSON index cache (`index_cache/<profile>.json`).
2. 4-Tier Automatic Preview & Metadata Linkage Fallback:
   - Tier 1: Local same-folder previews (`<stem>.preview.*`, `<stem>.jpg/.png/.webp`)
     and sidecars (`.info`, `.civitai.info`, `.rgthree-info.json`, `.note.txt`, embedded thumbnail).
   - Tier 2: Auto-linkage to sibling `ComfyUI-Krea2-LoRA-Catalog` plugin (if installed) —
     automatically supplies HD cover image, Chinese display title, style description,
     triggers, and category slot even when users drop bare `.safetensors` files anywhere
     under `ComfyUI/models/loras/`! (Zero hard dependency; silently skipped if absent.)
   - Tier 3: Sidecar remote Civitai preview URL fallback (`images[0].url` inside
     `.rgthree-info.json` / `.civitai.info`), lazily cached into `index_cache/thumbs/`.
   - Tier 4: Bare-file inclusion — LoRAs without any preview image are STILL indexed into
     the full `L01..LN` catalog so online VLM visual review can match them by name/triggers.
3. Stratified Top-16 Visual Contact Sheet:
   - Uses a fast pure-PIL 15-dim color/tone/contrast descriptor to select up to 16
     visually diverse, slot-balanced, family-deduped preview tiles for the online VLM.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import struct
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import requests
import torch
from PIL import Image, ImageDraw, ImageFont

try:
    from . import config_manager
except ImportError:
    import config_manager  # type: ignore


_BUILD_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
_BUILD_PROVENANCE_ID = "e8478709cbd04b662557c67d"

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
LORA_EXTS = (".safetensors",)
_HTTP_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ComfyUI-RefStyleLoRA/2.0"


# ---------------------------------------------------------------------------
# Path Discovery & Sibling Catalog Auto-Linkage
# ---------------------------------------------------------------------------

def get_comfy_models_dir() -> Path:
    try:
        import folder_paths  # type: ignore

        md = getattr(folder_paths, "models_dir", None)
        if md:
            return Path(md)
    except Exception:
        pass
    return config_manager.PLUGIN_DIR.parent.parent / "models"


def get_loras_root_dirs() -> List[Path]:
    try:
        import folder_paths  # type: ignore

        paths = folder_paths.get_folder_paths("loras")
        if paths:
            return [Path(p) for p in paths if Path(p).is_dir()]
    except Exception:
        pass
    default_loras = get_comfy_models_dir() / "loras"
    return [default_loras] if default_loras.is_dir() else []


def get_thumbs_cache_dir() -> Path:
    d = config_manager.get_index_cache_dir() / "thumbs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _normalize_match_key(name: str) -> str:
    """Normalize a filename/stem for resilient cross-folder & catalog linkage matching."""
    stem = Path(name).stem.lower() if name.lower().endswith(".safetensors") else str(name or "").lower()
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", stem)


def find_sibling_catalog_dir() -> Optional[Path]:
    """
    Locate sibling `ComfyUI-Krea2-LoRA-Catalog` plugin if installed next to this plugin.
    100% optional: returns None silently if the user didn't install the catalog plugin.
    """
    custom_nodes_dir = config_manager.PLUGIN_DIR.parent
    cand = custom_nodes_dir / "ComfyUI-Krea2-LoRA-Catalog"
    if (cand / "catalog_data.json").is_file():
        return cand
    return None


def get_allowed_preview_roots() -> List[Path]:
    """All strictly whitelisted directories from which `/refstyle/preview` may serve images."""
    roots: List[Path] = list(get_loras_root_dirs())
    cat_dir = find_sibling_catalog_dir()
    if cat_dir is not None:
        prev_dir = cat_dir / "assets" / "preview_images"
        if prev_dir.is_dir():
            roots.append(prev_dir)
    roots.append(get_thumbs_cache_dir())
    return roots


def _load_catalog_linkage_map() -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
    """
    Load optional metadata & HD cover paths from sibling `ComfyUI-Krea2-LoRA-Catalog`.
    Returns `(by_norm_key_map, status_dict)`.
    """
    cat_dir = find_sibling_catalog_dir()
    if cat_dir is None:
        return {}, {"linked": False, "entries": 0, "plugin_name": ""}

    cat_json = cat_dir / "catalog_data.json"
    prev_dir = cat_dir / "assets" / "preview_images"
    by_key: Dict[str, Dict[str, Any]] = {}
    count = 0

    try:
        data = json.loads(cat_json.read_text(encoding="utf-8", errors="replace"))
        entries = data.get("entries") if isinstance(data, dict) else []
        if not isinstance(entries, list):
            entries = []
        for ent in entries:
            if not isinstance(ent, dict):
                continue
            fname = str(ent.get("filename") or "").strip()
            if not fname:
                continue
            prev_name = str(ent.get("preview_image") or "").strip()
            prev_path = str(prev_dir / prev_name) if (prev_name and (prev_dir / prev_name).is_file()) else ""
            idx_num = ent.get("index")
            title = str(ent.get("title") or "").strip()
            disp = f"#{int(idx_num):02d} {title}" if (idx_num is not None and title) else title
            desc = str(ent.get("description") or "").strip()
            style_note = f"{title}：{desc}" if (title and desc) else (desc or title)
            cat_folder = str(ent.get("category") or "").strip()
            tw = [str(w).strip() for w in (ent.get("trigger_words") or []) if str(w).strip()]
            rec = {
                "filename": fname,
                "display_name": disp,
                "style_note": style_note,
                "category": cat_folder,
                "triggers": tw,
                "civitai_url": str(ent.get("civitai_url") or "").strip() or None,
                "preview_path": prev_path,
            }
            for k in (fname.lower(), Path(fname).stem.lower(), _normalize_match_key(fname)):
                if k:
                    by_key[k] = rec
            count += 1
    except Exception:
        return {}, {"linked": False, "entries": 0, "plugin_name": ""}

    return by_key, {"linked": count > 0, "entries": count, "plugin_name": "ComfyUI-Krea2-LoRA-Catalog"}


def get_catalog_linkage_status() -> Dict[str, Any]:
    _, info = _load_catalog_linkage_map()
    return info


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
            out = dict(meta) if isinstance(meta, dict) else {}
            # Capture a tiny sample of tensor keys (0 extra I/O) to identify stripped-metadata LoRAs
            sample_keys = [k for k in hdr.keys() if k != "__metadata__"][:24]
            if sample_keys:
                out["_rsl_tensor_keys_sample"] = sample_keys
            return out
    except Exception:
        return {}


def _extract_sidecar_base_model(lora_path: Path) -> str:
    """Read Civitai/rgthree sidecar `baseModel` field if present."""
    parent = lora_path.parent
    stem = lora_path.stem
    sidecars = (
        Path(f"{lora_path}.rgthree-info.json"),
        parent / f"{stem}.civitai.info",
        parent / f"{stem}.info",
        parent / f"{stem}.json",
    )
    for sc in sidecars:
        if not sc.is_file():
            continue
        try:
            data = json.loads(sc.read_text(encoding="utf-8", errors="replace"))
            if not isinstance(data, dict):
                continue
            bm = (
                data.get("baseModel")
                or ((data.get("raw") or {}).get("civitai") or {}).get("baseModel")
                or (data.get("modelVersion") or {}).get("baseModel")
                or ""
            )
            bm_s = str(bm or "").strip()
            if bm_s:
                return bm_s
        except Exception:
            continue
    return ""


def _classify_base_model_text(text: str, *, strict_tokens: bool = False) -> str:
    """
    Map a base-model string, safetensors metadata text, or path into a canonical base ID:
      krea2 | moss | illustrious | noobai | pony | flux | zimage | sdxl | sd15 | unknown
    Ordered carefully so derivatives (Illustrious/NoobAI/Pony) match before generic SDXL,
    and Krea 2 matches before Qwen/Z-Image.
    """
    s = str(text or "").strip().lower()
    if not s:
        return "unknown"

    if re.search(r"krea[\s._-]?2|lora_krea2|krea-ai/krea|krea2", s):
        return "krea2"
    if re.search(r"openmoss|moss[\s._-]?image|(?<![a-z0-9])moss(?![a-z0-9])", s):
        return "moss"
    if re.search(r"illustrious|ilxl|(?<![a-z0-9])il(?:_xl|-xl|xl)(?![a-z0-9])", s):
        return "illustrious"
    if re.search(r"noob[\s._-]?ai|noobxl|(?<![a-z0-9])noob(?![a-z0-9])", s):
        return "noobai"
    if re.search(r"pony[\s._-]?diffusion|pdxl|(?<![a-z0-9])pony(?![a-z0-9])", s):
        return "pony"
    if re.search(r"flux(?:\.1|1|[\s._-]?dev|[\s._-]?schnell|[\s._-]?d|[\s._-]?s)?(?![a-z])", s):
        return "flux"
    if re.search(r"z[\s._-]?image|qwen[\s._-]?image|(?<![a-z0-9])qwen(?![a-z0-9])", s):
        return "zimage"
    if re.search(r"sd[\s._-]?xl|sdxl", s):
        return "sdxl"
    if re.search(r"sd[\s._-]?1\.?5|sd15|sd_v1|v1-5|stable-diffusion-v1", s):
        return "sd15"

    if not strict_tokens:
        # Path/filename shorthand tokens (require clear separators to avoid false hits like "oil" or "nail")
        if re.search(r"(?:^|[/\\_\-\s.])krea(?:$|[/\\_\-\s.\d])", s):
            return "krea2"
        if re.search(r"(?:^|[/\\_\-\s.])il(?:$|[/\\_\-\s.])", s):
            return "illustrious"
        if re.search(r"(?:^|[/\\_\-\s.])xl(?:$|[/\\_\-\s.])", s):
            return "sdxl"

    return "unknown"


def detect_lora_base_model(
    lora_path: Path,
    rel_posix: str,
    st_meta: Dict[str, Any],
    krea2_catalog_hit: bool = False,
) -> Tuple[str, str]:
    """
    Detect a LoRA's base model using:
      1) Sidecar `.rgthree-info.json` / `.civitai.info` / `.info` `baseModel`
      2) `.safetensors` header architecture/base fields (excluding `ss_vae_name` so Krea2's qwen VAE never misclassifies!)
      3) Subfolder & filename tokens
      4) Sibling Krea2 catalog membership (identification only)
    Returns `(detected_base_id, raw_base_hint)`.
    """
    # 1) Sidecar baseModel (highest confidence)
    sc_base = _extract_sidecar_base_model(lora_path)
    if sc_base:
        det = _classify_base_model_text(sc_base, strict_tokens=True)
        if det != "unknown":
            return det, sc_base

    # 2) Safetensors header base/architecture metadata
    meta_parts: List[str] = []
    for k in (
        "ss_base_model_version",
        "modelspec.architecture",
        "base_model",
        "ss_network_module",
        "ss_sd_model_name",
        "modelspec.implementation",
    ):
        v = str(st_meta.get(k) or "").strip()
        if v:
            meta_parts.append(v)
    if meta_parts:
        joined = " | ".join(meta_parts)
        det = _classify_base_model_text(joined, strict_tokens=True)
        if det != "unknown":
            return det, sc_base or meta_parts[0]

    # 2.5) Tensor-key & PEFT adapter architectural fingerprint (catches stripped-metadata LoRAs!)
    tkeys = st_meta.get("_rsl_tensor_keys_sample") or []
    adapter_meta_txt = str(st_meta.get("lora_adapter_metadata") or "")
    arch_blob = (" ".join(str(k) for k in tkeys) + " " + adapter_meta_txt).lower()
    if arch_blob.strip():
        # Krea 2 unique DiT module signatures (`text_fusion`, `attn.gate`, `attn_gate`, `time_mod_proj`)
        if any(sig in arch_blob for sig in ("text_fusion", "attn.gate", "attn_gate", "time_mod_proj")):
            return "krea2", sc_base or "Krea 2 (Tensor Arch)"
        # Flux.1 DiT double_blocks + single_blocks signature
        if "double_blocks" in arch_blob and "single_blocks" in arch_blob:
            return "flux", sc_base or "Flux (Tensor Arch)"

    # 3) Path & filename keywords
    det_path = _classify_base_model_text(rel_posix, strict_tokens=False)
    if det_path != "unknown":
        return det_path, sc_base or det_path

    # 4) Known Krea2 catalog filename match (used purely for base identification even when catalog linkage is off)
    if krea2_catalog_hit:
        return "krea2", sc_base or "Krea 2 (Catalog)"

    return "unknown", sc_base


def matches_target_base_model(
    detected_base: str,
    target_spec: Dict[str, Any],
    rel_posix: str = "",
    filename: str = "",
    raw_base_hint: str = "",
) -> bool:
    """
    Decide whether a local LoRA is compatible with `target_spec`:
      - `all`: accepts everything
      - `nai`: returns False (NAI operates via direct artist strings, no local LoRA)
      - Standard preset: accepts exact match OR `unknown` (non-destructive for stripped bare files),
        strictly excludes LoRAs positively identified as a DIFFERENT base model!
      - `custom`: excludes LoRAs positively identified as a standard preset (unless custom name matches it),
        otherwise matches custom name tokens or keeps unlabeled `unknown`.
    """
    tid = str(target_spec.get("id") or "krea2").lower()
    if tid == "all":
        return True
    if tid == "nai":
        return False

    det = str(detected_base or "unknown").lower()
    if tid == "custom":
        cname = str(target_spec.get("custom_name") or target_spec.get("display_name") or "").strip().lower()
        if not cname or cname == "custom":
            return True
        hay = f"{rel_posix} {filename} {raw_base_hint}".lower()
        if cname in hay:
            return True
        if det != "unknown":
            return False
        # For unknown bare files under custom base model, check token overlap if custom name has multiple words
        toks = [t for t in re.split(r"[\s._/-]+", cname) if len(t) >= 3]
        return any(t in hay for t in toks) if toks else True

    if det == tid:
        return True
    if det == "unknown":
        return True
    return False


def _extract_sidecar_remote_preview_url(lora_path: Path) -> str:
    """Extract first SFW image URL from `.rgthree-info.json` / `.civitai.info` / `.info`."""
    parent = lora_path.parent
    stem = lora_path.stem
    sidecars = (
        Path(f"{lora_path}.rgthree-info.json"),
        parent / f"{stem}.civitai.info",
        parent / f"{stem}.info",
        parent / f"{stem}.json",
    )
    for sc in sidecars:
        if not sc.is_file():
            continue
        try:
            data = json.loads(sc.read_text(encoding="utf-8", errors="replace"))
            if not isinstance(data, dict):
                continue
            img_lists = [
                data.get("images"),
                ((data.get("raw") or {}).get("civitai") or {}).get("images"),
            ]
            for imgs in img_lists:
                if not isinstance(imgs, list):
                    continue
                for im in imgs:
                    if not isinstance(im, dict):
                        continue
                    u = str(im.get("url") or "").strip()
                    if not u or not u.startswith(("http://", "https://")):
                        continue
                    t = str(im.get("type") or "image").lower()
                    if t == "video" or u.lower().endswith((".mp4", ".webm", ".mov")):
                        continue
                    nsfw = im.get("nsfwLevel", 1)
                    if isinstance(nsfw, str):
                        nsfw = {"None": 1, "Soft": 2, "Mature": 4, "X": 8}.get(nsfw, 1)
                    if int(nsfw) <= 2:
                        return u
        except Exception:
            continue
    return ""


def _cache_remote_preview_thumb(url: str, fp: str) -> Optional[Tuple[Image.Image, str]]:
    """Best-effort cached thumbnail fetch for sidecar-linked LoRAs that have no local image."""
    safe_fp = re.sub(r"[^a-zA-Z0-9_-]+", "_", fp)
    thumb_path = get_thumbs_cache_dir() / f"{safe_fp}.jpg"
    if thumb_path.is_file():
        try:
            return Image.open(thumb_path).convert("RGB"), str(thumb_path)
        except Exception:
            pass

    target = url
    if "image.civitai.com" in target and "/original=true/" in target:
        target = target.replace("/original=true/", "/width=384/")
    cfg = config_manager.load_raw_config()
    proxies = config_manager.get_requests_proxies(cfg)
    try:
        r = requests.get(target, headers={"User-Agent": _HTTP_UA}, proxies=proxies, timeout=8)
        if r.status_code == 200 and len(r.content) > 500:
            im = Image.open(io.BytesIO(r.content)).convert("RGB")
            im.thumbnail((384, 384), Image.Resampling.LANCZOS)
            im.save(thumb_path, format="JPEG", quality=82, optimize=True)
            return im, str(thumb_path)
    except Exception:
        pass
    return None


def _discover_preview_images(lora_path: Path, st_meta: Dict[str, Any]) -> Tuple[List[Image.Image], List[str]]:
    """
    Discover local preview image(s) next to a LoRA:
      - <stem>.preview.(png|jpg|jpeg|webp)
      - <stem>.preview_*.(png|jpg|jpeg|webp)
      - <stem>.(png|jpg|jpeg|webp)
      - Embedded modelspec.thumbnail (base64)
    """
    parent = lora_path.parent
    stem = lora_path.stem
    candidate_paths: List[Path] = []

    for ext in IMAGE_EXTS:
        p1 = parent / f"{stem}.preview{ext}"
        if p1.is_file():
            candidate_paths.append(p1)
    try:
        for child in sorted(parent.iterdir()):
            if not child.is_file():
                continue
            low = child.name.lower()
            if not low.endswith(IMAGE_EXTS):
                continue
            if (
                child.name.startswith(f"{stem}.preview_")
                or child.name.startswith(f"{stem}.preview.")
                or child.name.startswith(f"{stem}.calib_")
                or child.name.startswith(f"{stem}_0")
            ):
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
            if len(images) >= 3:
                break
        except Exception:
            continue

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
            if display_name == stem:
                cname = (
                    data.get("anomalous_custom_name")
                    or (data.get("model") or {}).get("name")
                    or (((data.get("raw") or {}).get("civitai") or {}).get("model") or {}).get("name")
                    or data.get("name")
                )
                if isinstance(cname, str) and cname.strip():
                    display_name = cname.strip()

            if not civitai_url:
                mid = data.get("modelId") or ((data.get("raw") or {}).get("civitai") or {}).get("modelId")
                vid = data.get("id") or ((data.get("raw") or {}).get("civitai") or {}).get("id")
                if mid:
                    civitai_url = f"https://civitai.com/models/{mid}" + (f"?modelVersionId={vid}" if vid else "")

            _add_words(data.get("trainedWords"))
            _add_words(data.get("activation text"))
            _add_words(data.get("activation_text"))
            civ_block = (data.get("raw") or {}).get("civitai") or {}
            if isinstance(civ_block, dict):
                _add_words(civ_block.get("trainedWords"))
        except Exception:
            continue

    if not triggers:
        for k in ("modelspec.trigger_phrase", "trigger_word", "trigger"):
            if st_meta.get(k):
                _add_words(st_meta[k])

    clean_triggers: List[str] = []
    for t in triggers:
        if len(t) > 90:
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


_NOISE_TRAINING_TAGS = {
    "1girl", "1boy", "2girls", "2boys", "multiple girls", "multiple boys", "solo", "solo focus",
    "looking at viewer", "looking away", "looking back", "looking to the side", "smile", "open mouth",
    "closed mouth", "blush", "upper body", "portrait", "cowboy shot", "full body", "close-up",
    "simple background", "white background", "grey background", "black background", "outdoors", "indoors",
    "long hair", "short hair", "medium hair", "very long hair", "blonde hair", "black hair", "brown hair",
    "white hair", "blue hair", "pink hair", "red hair", "silver hair", "grey hair", "purple hair", "green hair",
    "blue eyes", "red eyes", "brown eyes", "green eyes", "yellow eyes", "purple eyes", "pink eyes", "grey eyes",
    "bangs", "blunt bangs", "hair between eyes", "twintails", "ponytail", "braid", "ahoge",
    "dress", "white dress", "black dress", "shirt", "white shirt", "skirt", "jacket", "coat", "gloves",
    "ribbon", "bow", "hair ornament", "jewelry", "earrings", "necklace", "hat", "glasses", "thighhighs",
    "breasts", "medium breasts", "large breasts", "small breasts", "cleavage", "bare shoulders", "navel",
    "standing", "sitting", "lying", "holding", "hands up", "hand on hip", "arms up",
    "sky", "cloud", "clouds", "tree", "trees", "flower", "flowers", "water", "window", "building",
    "masterpiece", "best quality", "highres", "absurdres", "newest", "newest aesthetic", "high aesthetic",
    "very aesthetic", "newest style", "score_9", "score_8_up", "score_7_up", "safe", "sfw", "general",
    "nsfw", "explicit", "questionable", "sensitive", "no humans", "english text", "signature", "watermark",
}

_STYLE_TAG_PRIORITY_HINTS = (
    "style", "art", "paint", "brush", "impasto", "watercolor", "ink", "sketch", "lineart", "line",
    "cel", "flat", "shading", "shadow", "chiaroscuro", "light", "backlit", "rim", "bloom", "halation",
    "glow", "bokeh", "grain", "film", "retro", "vintage", "90s", "80s", "anime", "manga", "comic",
    "pastel", "vivid", "monochrome", "grayscale", "noir", "neon", "cyber", "gothic", "oil", "gouache",
    "pastel", "textured", "texture", "chromatic", "lens", "soft", "sharp", "crisp", "muted", "saturated",
    "cinematic", "dramatic", "ethereal", "dreamy", "semi-realistic", "2.5d", "3d", "cel-shaded",
    "hatching", "crosshatching", "poster", "editorial", "illustration", "concept", "matte", "glossy",
)


def _extract_safetensors_style_tags(st_meta: Dict[str, Any], max_tags: int = 8) -> List[str]:
    """
    Mine pure rendering/style training tags from Kohya/OneTrainer/ai-toolkit
    `__metadata__["ss_tag_frequency"]` (0 extra disk IO, 0 tokens).
    Helps bare `.safetensors` files with cryptic filenames reveal their real aesthetic!
    """
    raw_tf = st_meta.get("ss_tag_frequency")
    if not raw_tf:
        return []
    try:
        tf_obj = json.loads(raw_tf) if isinstance(raw_tf, str) else raw_tf
    except Exception:
        return []
    if not isinstance(tf_obj, dict):
        return []

    counts: Dict[str, int] = {}
    for _ds_name, tag_map in tf_obj.items():
        if not isinstance(tag_map, dict):
            continue
        for raw_tag, cnt in tag_map.items():
            tag = re.sub(r"\s+", " ", str(raw_tag or "").replace("_", " ")).strip()
            if not tag or len(tag) < 2 or len(tag) > 48:
                continue
            low = tag.lower()
            if low in _NOISE_TRAINING_TAGS or low.startswith(("artist:", "character:", "copyright:")):
                continue
            if re.fullmatch(r"[\d\W_]+", low):
                continue
            try:
                c_int = int(cnt)
            except Exception:
                c_int = 1
            counts[tag] = counts.get(tag, 0) + max(c_int, 1)

    if not counts:
        return []

    style_hits: List[Tuple[int, str]] = []
    other_hits: List[Tuple[int, str]] = []
    for tag, cnt in counts.items():
        low = tag.lower()
        if any(h in low for h in _STYLE_TAG_PRIORITY_HINTS):
            style_hits.append((cnt, tag))
        else:
            other_hits.append((cnt, tag))

    style_hits.sort(key=lambda x: -x[0])
    other_hits.sort(key=lambda x: -x[0])

    out: List[str] = []
    seen = set()
    for _cnt, tag in style_hits + other_hits:
        lk = tag.lower()
        if lk in seen:
            continue
        seen.add(lk)
        out.append(tag)
        if len(out) >= max_tags:
            break
    return out


def _get_profile_notes_path(profile_name: str) -> Path:
    safe = re.sub(r"[^\w\u4e00-\u9fff\-]+", "_", (profile_name or "default").strip()).strip("_") or "default"
    return config_manager.get_lora_notes_dir() / f"{safe}.json"


def _load_profile_style_notes(profile_name: str) -> Dict[str, str]:
    """Load optional external per-LoRA style notes from ComfyUI/user/.../lora_notes/<profile>.json."""
    notes_dir = config_manager.get_lora_notes_dir()
    out: Dict[str, str] = {}
    for cand in (_get_profile_notes_path(profile_name), notes_dir / "global.json"):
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


def save_profile_style_notes(profile_name: str, notes_patch: Dict[str, str]) -> int:
    """
    Persist AI-generated or user-authored Chinese style notes to
    `ComfyUI/user/default/ComfyUI-RefStyleLoRA/lora_notes/<profile>.json`
    AND patch the cached `index_cache/<profile>.json` immediately so the very next match uses them.
    """
    if not notes_patch:
        return 0
    notes_path = _get_profile_notes_path(profile_name)
    notes_path.parent.mkdir(parents=True, exist_ok=True)

    existing: Dict[str, str] = {}
    if notes_path.is_file():
        try:
            raw = json.loads(notes_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                existing = {str(k).strip().lower(): str(v).strip() for k, v in raw.items() if str(v).strip()}
        except Exception:
            existing = {}

    updated_cnt = 0
    norm_patch: Dict[str, str] = {}
    for k, v in notes_patch.items():
        ks = str(k or "").strip().lower()
        vs = re.sub(r"\s+", " ", str(v or "")).strip()[:200]
        if ks and vs:
            existing[ks] = vs
            norm_patch[ks] = vs
            updated_cnt += 1

    tmp_n = notes_path.with_suffix(".json.tmp")
    tmp_n.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_n.replace(notes_path)

    # Immediately update index_cache/<profile>.json in-place
    idx_path = get_profile_cache_path(profile_name)
    if idx_path.is_file():
        try:
            meta = json.loads(idx_path.read_text(encoding="utf-8"))
            if isinstance(meta, dict) and isinstance(meta.get("items"), list):
                changed = False
                for it in meta["items"]:
                    rp = str(it.get("rel_posix") or "").lower()
                    fn = str(it.get("filename") or "").lower()
                    new_note = norm_patch.get(rp) or norm_patch.get(fn)
                    if new_note:
                        it["style_note"] = new_note
                        it["note_source"] = "ai_note"
                        changed = True
                if changed:
                    tmp_i = idx_path.with_suffix(".json.tmp")
                    tmp_i.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
                    tmp_i.replace(idx_path)
        except Exception:
            pass
    return updated_cnt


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


def assign_slot(rel_path: str, slot_rules: Dict[str, List[str]], fallback_hint: str = "") -> str:
    """Assign a LoRA to one of the 4 style slots based on its subfolder/filename or linked catalog category."""
    low = f"{rel_path} {fallback_hint}".replace("\\", "/").lower()
    for slot_name in ("base_medium", "artist_style", "lighting_film", "enhancer_fx"):
        kws = slot_rules.get(slot_name) or []
        for kw in kws:
            if kw.lower() in low:
                return slot_name
    for slot_name, kws in slot_rules.items():
        if slot_name in ("base_medium", "artist_style", "lighting_film", "enhancer_fx"):
            continue
        for kw in kws:
            if kw.lower() in low:
                return slot_name
    return "general"


def extract_family_key(filename: str) -> str:
    """Normalize version/rank/epoch suffixes so two versions of the same LoRA never stack together."""
    stem = Path(filename).stem.lower()
    stem = re.sub(
        r"(?:[-_.\s]+(?:v?\d+(?:\.\d+)?|r\d+|epoch[-_]?\d+|step[-_]?\d+|st\d+|ep\d+|fp8|bf16|raw|krea2?))+$",
        "",
        stem,
    )
    stem = re.sub(r"[\s\-_.()（）]+", "_", stem).strip("_")
    return stem or Path(filename).stem.lower()


# ---------------------------------------------------------------------------
# Lightweight JSON-Only Incremental Catalog Indexer (0 MB Model, 0 VRAM)
# ---------------------------------------------------------------------------

def _parse_csv_list(raw: str) -> List[str]:
    return [x.strip() for x in re.split(r"[,;\n]+", raw or "") if x.strip()]


_VISUAL_STYLE_KEEP_HINTS = ("fisheye", "鱼眼", "wide_angle", "wide-angle", "广角")


def _should_exclude(rel_posix: str, exclude_tokens: Sequence[str], linked_category: str = "") -> bool:
    low = rel_posix.lower()
    # Keep visual camera/lens style LoRAs (e.g. Krea 2 Fisheye Perspective Slider) even if placed under tools/sliders
    if any(vh in low for vh in _VISUAL_STYLE_KEEP_HINTS):
        return False
    parts = [p for p in low.split("/") if p]
    cat_low = (linked_category or "").lower()
    for tok in exclude_tokens:
        t = tok.lower()
        if not t:
            continue
        if any(t in part for part in parts[:-1]) or (t in low and "/" in t):
            return True
        if cat_low and t in cat_low:
            return True
    return False


def has_disk_lora_changes(
    profile_name: str,
    lora_subfolder: str = "",
    exclude_subfolders: str = "",
    base_model: str = "krea2",
    custom_base_model: str = "",
) -> bool:
    """Fast (~2ms) check whether any .safetensors files were added/removed on disk since last scan."""
    jp = get_profile_cache_path(profile_name)
    if not jp.is_file():
        return True
    try:
        meta = json.loads(jp.read_text(encoding="utf-8"))
    except Exception:
        return True
    base_spec = config_manager.resolve_base_model_spec(base_model, custom_base_model)
    if int(meta.get("schema_version") or 0) < 4 or str(meta.get("base_model") or "") != base_spec["id"]:
        return True
    if base_spec["mode"] == "nai_prompt":
        return False

    cfg = config_manager.load_raw_config()
    eff_sub = (lora_subfolder or str(cfg.get("default_lora_subfolder") or "")).strip().strip("/\\")
    exc_tokens = _parse_csv_list(exclude_subfolders or str(cfg.get("default_exclude_subfolders") or ""))
    lora_roots = get_loras_root_dirs()
    if eff_sub and not any((r / eff_sub).is_dir() for r in lora_roots):
        eff_sub = ""

    cached_count = int(meta.get("disk_candidate_count") or -1)
    cached_sig = str(meta.get("disk_candidate_sig") or "")
    disk_entries: List[str] = []
    for root in lora_roots:
        scan_dir = (root / eff_sub) if eff_sub else root
        if not scan_dir.is_dir():
            continue
        for p in sorted(scan_dir.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in LORA_EXTS:
                continue
            rel_posix = p.relative_to(root).as_posix()
            if _should_exclude(rel_posix, exc_tokens):
                continue
            try:
                st = p.stat()
                disk_entries.append(f"{rel_posix.lower()}|{st.st_size}")
            except Exception:
                disk_entries.append(rel_posix.lower())

    cur_sig = hashlib.sha1("\n".join(disk_entries).encode("utf-8", errors="ignore")).hexdigest()[:16]
    if cached_count < 0 or not cached_sig:
        return True
    return (len(disk_entries) != cached_count) or (cur_sig != cached_sig)


def collect_all_installed_loras_for_dedup(
    catalog_items: Optional[Sequence[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    Collect EVERY installed LoRA across ALL ComfyUI `models/loras/` directories (plus active catalog_items
    and Krea2 catalog metadata) so Civitai recommendations NEVER claim an already-installed LoRA is missing!
    """
    by_rel_low: Dict[str, Dict[str, Any]] = {}

    for it in catalog_items or []:
        rel = str(it.get("rel_path") or it.get("rel_posix") or "").strip()
        if not rel:
            continue
        k = rel.replace("\\", "/").lower()
        by_rel_low[k] = dict(it)

    krea2_map, _ = _load_catalog_linkage_map()
    for root in get_loras_root_dirs():
        for p in sorted(root.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in LORA_EXTS:
                continue
            rel_os = os.path.relpath(str(p), str(root))
            rel_posix = p.relative_to(root).as_posix()
            k = rel_posix.lower()
            if k in by_rel_low:
                continue
            civitai_url = ""
            triggers: List[str] = []
            display_name = p.stem
            for sc in (Path(f"{p}.rgthree-info.json"), p.parent / f"{p.stem}.civitai.info", p.parent / f"{p.stem}.info"):
                if not sc.is_file():
                    continue
                try:
                    sd = json.loads(sc.read_text(encoding="utf-8", errors="replace"))
                    if isinstance(sd, dict):
                        mid = sd.get("modelId") or ((sd.get("raw") or {}).get("civitai") or {}).get("modelId")
                        vid = sd.get("id") or ((sd.get("raw") or {}).get("civitai") or {}).get("id")
                        if mid:
                            civitai_url = f"https://civitai.com/models/{mid}" + (f"?modelVersionId={vid}" if vid else "")
                        tw = sd.get("trainedWords") or ((sd.get("raw") or {}).get("civitai") or {}).get("trainedWords") or []
                        if isinstance(tw, list):
                            triggers = [str(x).strip() for x in tw if str(x).strip()][:5]
                        nm = sd.get("name") or ((sd.get("model") or {}).get("name"))
                        if nm:
                            display_name = str(nm).strip()
                        break
                except Exception:
                    continue
            khit = krea2_map.get(p.name.lower()) or krea2_map.get(p.stem.lower()) or krea2_map.get(_normalize_match_key(p.name))
            if khit:
                if not civitai_url and khit.get("civitai_url"):
                    civitai_url = str(khit["civitai_url"])
                if not triggers and khit.get("triggers"):
                    triggers = list(khit["triggers"])[:5]
                if display_name == p.stem and khit.get("display_name"):
                    display_name = str(khit["display_name"])
            preview_paths = []
            for ext in IMAGE_EXTS:
                for cand_prev in (p.parent / f"{p.stem}.preview{ext}", p.parent / f"{p.stem}{ext}"):
                    if cand_prev.is_file():
                        preview_paths.append(str(cand_prev))
                        break
                if preview_paths:
                    break
            if not preview_paths and khit and khit.get("preview_path") and Path(khit["preview_path"]).is_file():
                preview_paths = [str(khit["preview_path"])]
            by_rel_low[k] = {
                "index": -1,
                "rel_path": rel_os,
                "rel_posix": rel_posix,
                "filename": p.name,
                "display_name": display_name,
                "slot": "lighting_film" if any(vh in k for vh in _VISUAL_STYLE_KEEP_HINTS) else "general",
                "slot_label": "镜头/光影" if any(vh in k for vh in _VISUAL_STYLE_KEEP_HINTS) else "通用风格",
                "family": extract_family_key(p.name),
                "triggers": triggers,
                "civitai_url": civitai_url,
                "preview_paths": preview_paths,
                "preview_source": "local" if preview_paths else "none",
                "is_character_path": any(ch in k for ch in ("01_角色/", "/character/", "/characters/", "/角色/")),
            }

    return list(by_rel_low.values())


def get_profile_cache_path(profile_name: str) -> Path:
    safe = re.sub(r"[^\w\u4e00-\u9fff\-]+", "_", (profile_name or "default_style").strip()).strip("_") or "default_style"
    return config_manager.get_index_cache_dir() / f"{safe}.json"


def get_profile_cache_paths(profile_name: str) -> Tuple[Path, Path]:
    """Compatibility helper returning (json_path, json_path) since v2 uses pure JSON cache."""
    p = get_profile_cache_path(profile_name)
    return p, p


def list_profiles() -> List[Dict[str, Any]]:
    cache_dir = config_manager.get_index_cache_dir()
    out: List[Dict[str, Any]] = []
    for jp in sorted(cache_dir.glob("*.json")):
        try:
            meta = json.loads(jp.read_text(encoding="utf-8"))
            items = meta.get("items") or []
            noted = sum(1 for x in items if str(x.get("style_note") or "").strip() and not str(x.get("style_note") or "").startswith("训练词:"))
            out.append({
                "profile_name": meta.get("profile_name", jp.stem),
                "base_model": meta.get("base_model", "krea2"),
                "base_model_label": meta.get("base_model_label", "Krea 2"),
                "count": len(items),
                "noted_count": noted,
                "unnoted_count": max(0, len(items) - noted),
                "preview_count": sum(1 for x in items if x.get("has_preview")),
                "catalog_linked_count": sum(1 for x in items if x.get("preview_source") == "catalog_link"),
                "lora_subfolder": meta.get("lora_subfolder", ""),
                "exclude_subfolders": meta.get("exclude_subfolders", ""),
                "updated_at": meta.get("updated_at", ""),
            })
        except Exception:
            continue
    return out


def build_or_update_index(
    profile_name: str = "default_style",
    lora_subfolder: str = "",
    exclude_subfolders: str = "",
    force_rebuild: bool = False,
    fetch_remote_thumbs: bool = False,
    base_model: str = "krea2",
    custom_base_model: str = "",
) -> Dict[str, Any]:
    """
    Incrementally scan `models/loras/<lora_subfolder>` with base-model isolation
    and 4-tier preview & metadata linkage:
      1) Local same-folder previews & sidecars
      2) Sibling `ComfyUI-Krea2-LoRA-Catalog` auto-linkage (ONLY when target base_model is Krea 2!)
      3) Sidecar remote Civitai preview URL (optional lazy thumbnail cache)
      4) Bare `.safetensors` files STILL included so online VLM can match them by name/triggers!
    Saves lightweight JSON manifest (`index_cache/<profile>.json`) in milliseconds (0 VRAM).
    """
    t0 = time.perf_counter()
    cfg = config_manager.load_raw_config()
    base_spec = config_manager.resolve_base_model_spec(base_model, custom_base_model)
    enable_krea2_cat = bool(base_spec.get("enable_krea2_catalog", False))

    slot_rules = cfg.get("slot_rules") or config_manager.DEFAULT_SLOT_RULES
    profile_notes = _load_profile_style_notes(profile_name)
    # Load Krea2 catalog map privately so we can identify Krea2 files (preventing cross-base leak),
    # while ONLY attaching Krea2 catalog covers/notes when target base model is actually Krea 2!
    krea2_catalog_map, raw_catalog_info = _load_catalog_linkage_map()
    catalog_info = (
        raw_catalog_info
        if enable_krea2_cat
        else {"linked": False, "entries": 0, "plugin_name": ""}
    )

    if not exclude_subfolders:
        exclude_subfolders = str(cfg.get("default_exclude_subfolders") or "")
    exclude_tokens = _parse_csv_list(exclude_subfolders)

    json_path = get_profile_cache_path(profile_name)

    old_by_fp: Dict[str, Dict[str, Any]] = {}
    if not force_rebuild and json_path.is_file():
        try:
            old_meta = json.loads(json_path.read_text(encoding="utf-8"))
            # Invalidate reuse if the profile was previously built for a different base model
            if str(old_meta.get("base_model") or "krea2") == base_spec["id"]:
                for item in old_meta.get("items") or []:
                    fp = item.get("fingerprint")
                    if fp:
                        old_by_fp[fp] = item
        except Exception:
            old_by_fp = {}

    lora_roots = get_loras_root_dirs()
    if not lora_roots:
        raise FileNotFoundError("未找到 ComfyUI models/loras 目录。")

    sub_clean = (lora_subfolder or "").strip().strip("/\\")
    subfolder_fallback_note = ""
    effective_sub = sub_clean
    if sub_clean and not any((root / sub_clean).is_dir() for root in lora_roots):
        effective_sub = ""
        subfolder_fallback_note = f"（未找到子目录 loras/{sub_clean}，已自动回退扫描整个 models/loras/）"

    scanned_files: List[Tuple[Path, Path]] = []
    if base_spec["mode"] != "nai_prompt":
        for root in lora_roots:
            scan_dir = (root / effective_sub) if effective_sub else root
            if not scan_dir.is_dir():
                continue
            for p in sorted(scan_dir.rglob("*")):
                if not p.is_file() or p.suffix.lower() not in LORA_EXTS:
                    continue
                scanned_files.append((root, p))

    new_items: List[Dict[str, Any]] = []
    added_count = 0
    reused_count = 0
    moved_count = 0
    catalog_linked_count = 0
    bare_no_preview_count = 0
    filtered_other_base_count = 0
    seen_fps = set()

    disk_sig_entries: List[str] = []
    for root, lora_path in scanned_files:
        rel_os = os.path.relpath(str(lora_path), str(root))
        rel_posix = lora_path.relative_to(root).as_posix()

        # Check Krea2 catalog match (used for base identification; metadata attached ONLY when enable_krea2_cat=True)
        krea2_hit = (
            krea2_catalog_map.get(lora_path.name.lower())
            or krea2_catalog_map.get(lora_path.stem.lower())
            or krea2_catalog_map.get(_normalize_match_key(lora_path.name))
        )
        linked = krea2_hit if enable_krea2_cat else None
        linked_cat = str(linked.get("category") or "") if linked else ""
        if _should_exclude(rel_posix, exclude_tokens, linked_category=linked_cat):
            continue
        try:
            disk_sig_entries.append(f"{rel_posix.lower()}|{lora_path.stat().st_size}")
        except Exception:
            disk_sig_entries.append(rel_posix.lower())

        st_meta = _read_safetensors_meta(lora_path)
        detected_base, raw_base_hint = detect_lora_base_model(
            lora_path, rel_posix, st_meta, krea2_catalog_hit=(krea2_hit is not None)
        )
        if not matches_target_base_model(
            detected_base, base_spec, rel_posix=rel_posix, filename=lora_path.name, raw_base_hint=raw_base_hint
        ):
            filtered_other_base_count += 1
            continue

        fp = compute_fast_fingerprint(lora_path)
        if fp in seen_fps:
            continue
        seen_fps.add(fp)

        triggers, display_name, civitai_url = _extract_triggers_and_display(lora_path, st_meta)
        training_tags = _extract_safetensors_style_tags(st_meta, max_tags=8)

        # Merge Krea2 catalog linkage metadata ONLY when target base model is Krea 2
        if linked:
            if display_name == lora_path.stem and linked.get("display_name"):
                display_name = linked["display_name"]
            if not triggers and linked.get("triggers"):
                triggers = list(linked["triggers"])[:4]
            if not civitai_url and linked.get("civitai_url"):
                civitai_url = linked["civitai_url"]

        user_or_ai_note = profile_notes.get(rel_posix.lower()) or profile_notes.get(lora_path.name.lower()) or ""
        sidecar_note = _extract_sidecar_style_note(lora_path)
        catalog_note = str(linked.get("style_note") or "") if linked else ""
        if user_or_ai_note:
            style_note = user_or_ai_note
            note_source = "ai_note"
        elif sidecar_note:
            style_note = sidecar_note
            note_source = "sidecar"
        elif catalog_note:
            style_note = catalog_note
            note_source = "catalog_link"
        elif training_tags:
            style_note = "训练词:" + ", ".join(training_tags[:6])
            note_source = "training_tags"
        else:
            style_note = ""
            note_source = "none"
        slot = assign_slot(rel_posix, slot_rules, fallback_hint=linked_cat)
        family = extract_family_key(lora_path.name)

        # Tier 1 -> Tier 2 (Krea2 only) -> Tier 3 -> Tier 4 preview resolution
        old_item = old_by_fp.get(fp)
        preview_paths: List[str] = []
        preview_source = "none"
        tone_vec: Optional[List[float]] = None

        if old_item is not None:
            old_src = str(old_item.get("preview_source") or "local")
            if enable_krea2_cat or old_src != "catalog_link":
                old_pp = [p for p in (old_item.get("preview_paths") or []) if p and (str(p).startswith("<") or Path(p).is_file())]
                if old_pp and isinstance(old_item.get("tone_vec"), list) and len(old_item["tone_vec"]) >= 12:
                    preview_paths = old_pp
                    preview_source = old_src
                    tone_vec = old_item["tone_vec"]

        if not preview_paths:
            # Tier 1: local same-folder preview image
            imgs, local_pp = _discover_preview_images(lora_path, st_meta)
            if imgs:
                preview_paths = local_pp
                preview_source = "local"
                tone_vec = [round(float(x), 4) for x in compute_tone_descriptor(imgs[0]).tolist()]
            # Tier 2: sibling Krea2 catalog cover linkage (strictly Krea 2 only)
            elif linked and linked.get("preview_path") and Path(linked["preview_path"]).is_file():
                try:
                    im = Image.open(linked["preview_path"]).convert("RGB")
                    preview_paths = [linked["preview_path"]]
                    preview_source = "catalog_link"
                    tone_vec = [round(float(x), 4) for x in compute_tone_descriptor(im).tolist()]
                except Exception:
                    pass
            # Tier 3: sidecar remote preview URL (cached thumb)
            else:
                remote_url = _extract_sidecar_remote_preview_url(lora_path)
                if remote_url and fetch_remote_thumbs:
                    got = _cache_remote_preview_thumb(remote_url, fp)
                    if got is not None:
                        im, tpath = got
                        preview_paths = [tpath]
                        preview_source = "sidecar_cache"
                        tone_vec = [round(float(x), 4) for x in compute_tone_descriptor(im).tolist()]

        if preview_source == "catalog_link":
            catalog_linked_count += 1
        if not preview_paths:
            bare_no_preview_count += 1

        if old_item is not None:
            reused_count += 1
            if old_item.get("rel_path") != rel_os:
                moved_count += 1
        else:
            added_count += 1

        new_items.append({
            "fingerprint": fp,
            "rel_path": rel_os,
            "rel_posix": rel_posix,
            "filename": lora_path.name,
            "display_name": display_name,
            "detected_base": detected_base,
            "base_hint": raw_base_hint,
            "slot": slot,
            "family": family,
            "triggers": triggers,
            "training_tags": training_tags,
            "style_note": style_note,
            "note_source": note_source,
            "civitai_url": civitai_url,
            "preview_paths": preview_paths,
            "preview_source": preview_source,
            "has_preview": bool(preview_paths),
            "tone_vec": tone_vec or [],
        })

    old_fps = set(old_by_fp.keys())
    new_fps = {it["fingerprint"] for it in new_items}
    removed_count = len(old_fps - new_fps)

    # Persist lightweight JSON index (cleanly remove legacy .safetensors vector file if present)
    legacy_st = json_path.with_suffix(".safetensors")
    if legacy_st.is_file():
        try:
            legacy_st.unlink()
        except Exception:
            pass

    meta_out = {
        "schema_version": 4,
        "profile_name": profile_name,
        "base_model": base_spec["id"],
        "base_model_label": base_spec["display_name"],
        "lora_subfolder": effective_sub,
        "exclude_subfolders": exclude_subfolders,
        "disk_candidate_count": len(disk_sig_entries),
        "disk_candidate_sig": hashlib.sha1("\n".join(disk_sig_entries).encode("utf-8", errors="ignore")).hexdigest()[:16],
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "catalog_linkage": catalog_info,
        "items": new_items,
    }
    tmp_json = json_path.with_suffix(".json.tmp")
    tmp_json.write_text(json.dumps(meta_out, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_json.replace(json_path)

    elapsed = round(time.perf_counter() - t0, 2)
    slot_counts: Dict[str, int] = {}
    for it in new_items:
        s = it["slot"]
        slot_counts[s] = slot_counts.get(s, 0) + 1
    slot_summary = " / ".join(
        f"{config_manager.SLOT_LABELS_ZH.get(k, k)}:{v}" for k, v in sorted(slot_counts.items())
    )

    lines = [
        f"【RefStyle 本地风格库扫描完成】底模：{base_spec['display_name']}｜档案：{profile_name}（耗时 {elapsed}s · 0 显存）{subfolder_fallback_note}",
        f"共收录：{len(new_items)} 款（新增 {added_count} / 复用 {reused_count} / 改名迁移 {moved_count} / 移除 {removed_count}）",
    ]
    if filtered_other_base_count > 0:
        lines.append(f"🛡️ 防串库保护：已自动跳过 {filtered_other_base_count} 款属于其他底模的 LoRA。")
    if slot_summary:
        lines.append(f"分类分布：{slot_summary}")
    if base_spec["mode"] == "nai_prompt":
        lines.append("✨ 当前为 NAI (NovelAI) 画师串模式，无需扫描本地 LoRA，上传参考图即可直接生成画师串与标签配方。")
    elif catalog_info.get("linked"):
        if catalog_linked_count > 0:
            lines.append(
                f"🔗 已自动联动图鉴插件（{catalog_info['plugin_name']}）：补全了 {catalog_linked_count} 款无封面 LoRA 的预览图与中文说明。"
            )
        else:
            lines.append(
                f"🔗 图鉴联动就绪（{catalog_info['plugin_name']} · {catalog_info['entries']} 款封面兜底；当前本地 LoRA 均已自带封面）。"
            )
    if bare_no_preview_count > 0:
        lines.append(
            f"ℹ️ 其中 {bare_no_preview_count} 款无封面裸文件也已自动收录进全库清单，在线视觉模型仍可按名称与触发词直接识别。"
        )

    return {
        "profile_name": profile_name,
        "base_model": base_spec["id"],
        "base_model_label": base_spec["display_name"],
        "total": len(new_items),
        "added": added_count,
        "reused": reused_count,
        "moved": moved_count,
        "removed": removed_count,
        "filtered_other_base": filtered_other_base_count,
        "catalog_linked": catalog_linked_count,
        "bare_no_preview": bare_no_preview_count,
        "slot_counts": slot_counts,
        "elapsed_sec": elapsed,
        "report": "\n".join(lines),
    }


def load_index(profile_name: str) -> Dict[str, Any]:
    json_path = get_profile_cache_path(profile_name)
    if not json_path.is_file():
        return {"profile_name": profile_name, "items": []}
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"profile_name": profile_name, "items": []}
    except Exception:
        return {"profile_name": profile_name, "items": []}


# ---------------------------------------------------------------------------
# Online-First Local Catalog Preparation & Stratified 16-Tile Selection
# ---------------------------------------------------------------------------

def _match_excluded(item: Dict[str, Any], exclude_tokens: Sequence[str]) -> bool:
    if not exclude_tokens:
        return False
    hay = f"{item.get('rel_posix', '')} {item.get('filename', '')} {item.get('display_name', '')}".lower()
    return any(tok.lower() in hay for tok in exclude_tokens if tok)


def prepare_local_catalog(
    reference_image: Image.Image,
    profile_name: str = "default_style",
    slot_exclusive: bool = False,
    exclude_loras: str = "",
    base_model: str = "krea2",
    custom_base_model: str = "",
) -> Dict[str, Any]:
    """
    Prepare the complete local style LoRA catalog (`L01..LN`) plus a stratified,
    palette-ranked Top-16 preview candidate list for the online VLM visual review.
    Zero local vision model weights, zero GPU VRAM.
    """
    base_spec = config_manager.resolve_base_model_spec(base_model, custom_base_model)
    if base_spec["mode"] == "nai_prompt":
        return {
            "profile_name": profile_name,
            "base_model": base_spec["id"],
            "base_model_label": base_spec["display_name"],
            "base_model_mode": "nai_prompt",
            "slot_exclusive": False,
            "metadata_hit": False,
            "local_coverage": 100,
            "needs_fallback": False,
            "matches": [],
            "top_candidates": [],
            "catalog_items": [],
            "style_analysis": {},
            "nai_recipe": None,
            "trigger_prompt": "",
            "report": f"当前底模为 {base_spec['display_name']}（画师串模式），将直接输出 NAI 专属画师串与标签配方。",
        }

    meta = load_index(profile_name)
    items: List[Dict[str, Any]] = meta.get("items") or []
    exclude_tokens = _parse_csv_list(exclude_loras)

    ref_tone = compute_tone_descriptor(reference_image)

    catalog_items: List[Dict[str, Any]] = []
    preview_pool: List[Dict[str, Any]] = []

    for idx, it in enumerate(items):
        if _match_excluded(it, exclude_tokens):
            continue
        if not matches_target_base_model(
            it.get("detected_base", "unknown"),
            base_spec,
            rel_posix=it.get("rel_posix", ""),
            filename=it.get("filename", ""),
            raw_base_hint=it.get("base_hint", ""),
        ):
            continue
        t_raw = it.get("tone_vec") or []
        if len(t_raw) >= 12:
            t_sim = compute_tone_harmony(ref_tone, np.asarray(t_raw, dtype=np.float32))
        else:
            t_sim = 0.50

        slot = it.get("slot", "general")
        entry = {
            "index": idx,
            "rel_path": it["rel_path"],
            "filename": it["filename"],
            "display_name": it["display_name"],
            "detected_base": it.get("detected_base", "unknown"),
            "slot": slot,
            "slot_label": config_manager.SLOT_LABELS_ZH.get(slot, slot),
            "family": it.get("family") or extract_family_key(it["filename"]),
            "tone_similarity": round(t_sim, 4),
            "triggers": it.get("triggers") or [],
            "training_tags": it.get("training_tags") or [],
            "style_note": it.get("style_note") or "",
            "note_source": it.get("note_source") or "none",
            "civitai_url": it.get("civitai_url"),
            "preview_paths": it.get("preview_paths") or [],
            "preview_source": it.get("preview_source", "none"),
            "has_preview": bool(it.get("preview_paths")),
        }
        catalog_items.append(entry)
        if entry["has_preview"]:
            preview_pool.append(entry)

    # Build a slot-balanced, family-deduped Top-16 shortlist for the visual contact sheet
    # Sort within each slot by tone/palette harmony so the 16 preview tiles are visually closest
    preview_pool.sort(key=lambda x: -x["tone_similarity"])

    slot_quotas = [
        ("artist_style", 6),
        ("base_medium", 3),
        ("lighting_film", 4),
        ("enhancer_fx", 3),
    ]
    top_candidates: List[Dict[str, Any]] = []
    used_idx = set()
    used_fam = set()

    def _try_add(item: Dict[str, Any]) -> bool:
        if item["index"] in used_idx:
            return False
        fam = item["family"]
        if fam and fam in used_fam:
            return False
        used_idx.add(item["index"])
        if fam:
            used_fam.add(fam)
        top_candidates.append(item)
        return True

    for slot_name, quota in slot_quotas:
        taken = 0
        for item in preview_pool:
            if item["slot"] == slot_name and _try_add(item):
                taken += 1
                if taken >= quota:
                    break

    for item in preview_pool:
        if len(top_candidates) >= 16:
            break
        _try_add(item)

    return {
        "profile_name": profile_name,
        "base_model": base_spec["id"],
        "base_model_label": base_spec["display_name"],
        "base_model_mode": base_spec["mode"],
        "slot_exclusive": False,
        "metadata_hit": False,
        "local_coverage": 0,
        "needs_fallback": len(catalog_items) == 0,
        "matches": [],
        "top_candidates": top_candidates[:16],
        "catalog_items": catalog_items,
        "style_analysis": {},
        "nai_recipe": None,
        "trigger_prompt": "",
        "report": (
            f"本地档案「{profile_name}」暂无 {base_spec['display_name']} 风格 LoRA，将直接使用在线视觉模型拆解画风并提供在线检索推荐。"
            if not catalog_items
            else f"已加载本地档案「{profile_name}」共 {len(catalog_items)} 款 {base_spec['display_name']} 风格 LoRA，等待在线视觉审查。"
        ),
    }


# ---------------------------------------------------------------------------
# Visual Contact Sheet & Watermarked Preview Card Helpers
# ---------------------------------------------------------------------------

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


def _load_multi_sample_tile_pil(
    preview_paths: Sequence[str],
    size: Tuple[int, int],
    benchmark_path: Optional[str] = None,
) -> Tuple[Image.Image, str]:
    """
    Build a theme-unbiased candidate tile:
      - Priority 1: Standardized Same-Prompt/Same-Seed Benchmark Cover (alone or side-by-side with cover -> '[基准]')
      - Priority 2: Multi-Sample Strip when 2-3 distinct preview images exist ('[多图]')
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
        # 3 samples: left tall primary + right stacked 2 samples
        w1 = int(tw * 0.54)
        w2 = tw - gap - w1
        h1 = (th - gap) // 2
        h2 = th - gap - h1
        canvas.paste(_fit_cover(real_pils[0], (w1, th)), (0, 0))
        canvas.paste(_fit_cover(real_pils[1], (w2, h1)), (w1 + gap, 0))
        canvas.paste(_fit_cover(real_pils[2], (w2, h2)), (w1 + gap, h1 + gap))
    return canvas, ("基准" if used_bench else "多图")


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
        # 3x3 local mean residual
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

    # Build concise Chinese engineering diagnostics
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


def extract_character_focus_crop(
    reference_image: Image.Image,
    target_max: int = 768,
) -> Image.Image:
    """
    Extract a sharp upper-body / head-focused zoom crop for dual-image blind character ID.
    Evaluates both medium (42%) and tight distant-subject (28%) high-energy windows so small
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
    # Highlight local colorful/skin/hair detail saliency over plain sky/grass
    cmax = np.max(arr, axis=2)
    cmin = np.min(arr, axis=2)
    sat = (cmax - cmin) / np.maximum(cmax, 1.0)
    sal = edge * (0.7 + 0.6 * sat)

    # First locate peak saliency band across a 5x4 grid (favoring upper-middle portrait zone)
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
                sx1, sy1 = max(sx0 + 1, min(sw, int((x0 + cw) * scale))), max(sy0 + 1, min(sh, int((y0 + ch) * scale)))
                patch = sal[sy0:sy1, sx0:sx1]
                if patch.size == 0:
                    continue
                sc = (float(patch.mean()) + 0.45 * float(np.percentile(patch, 92))) * y_bias * f_bias
                if sc > best_score:
                    best_score = sc
                    best_box = (x0, y0, x0 + cw, y0 + ch)

    crop = rgb.crop(best_box)
    # Upscale small distant crops gently to 512-768 so VLM sees crisp facial/accessory detail
    mx = max(crop.size)
    if mx > target_max:
        r = target_max / mx
        crop = crop.resize((max(1, int(crop.width * r)), max(1, int(crop.height * r))), Image.Resampling.LANCZOS)
    elif mx < 448:
        r = min(2.0, 512.0 / max(mx, 1))
        crop = crop.resize((max(1, int(crop.width * r)), max(1, int(crop.height * r))), Image.Resampling.LANCZOS)
    return crop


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


def _fit_cover(im: Image.Image, target_size: Tuple[int, int]) -> Image.Image:
    tw, th = target_size
    iw, ih = im.size
    scale = max(tw / max(iw, 1), th / max(ih, 1))
    nw, nh = max(1, int(round(iw * scale))), max(1, int(round(ih * scale)))
    resized = im.resize((nw, nh), Image.Resampling.LANCZOS)
    left = max(0, (nw - tw) // 2)
    top = max(0, (nh - th) // 2)
    return resized.crop((left, top, left + tw, top + th))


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

    return _embed_invisible_lsb_watermark(canvas)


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

    # Downsample once for fast gradient-energy scoring across 5 well-placed candidate crops
    scale = 256.0 / max(w, h)
    sw, sh = max(32, int(round(w * scale))), max(32, int(round(h * scale)))
    gray = np.asarray(rgb.resize((sw, sh), Image.Resampling.BILINEAR).convert("L"), dtype=np.float32)
    gx = np.abs(np.diff(gray, axis=1, append=gray[:, -1:]))
    gy = np.abs(np.diff(gray, axis=0, append=gray[-1:, :]))
    energy = gx + gy

    # Candidate windows: center, upper-center (portraits/faces/hair lineart), 4 quadrants
    candidates = [
        ((w - cw) // 2, (h - ch) // 2, 1.15),                    # center (slight focal bonus)
        ((w - cw) // 2, int((h - ch) * 0.22), 1.18),             # upper-center (face/hair/eyes)
        (int((w - cw) * 0.18), int((h - ch) * 0.25), 1.0),       # upper-left
        (int((w - cw) * 0.82), int((h - ch) * 0.25), 1.0),       # upper-right
        ((w - cw) // 2, int((h - ch) * 0.72), 0.95),             # lower-center (clothing/texture)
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
        # Combine mean gradient + 90th-percentile crisp edge strength so blank backgrounds lose
        sc = (float(patch.mean()) + 0.35 * float(np.percentile(patch, 90))) * bias
        if sc > best_score:
            best_score = sc
            best_box = (x0, y0, x0 + cw, y0 + ch)

    crop = rgb.crop(best_box)
    if max(crop.size) > target_max:
        r = target_max / max(crop.size)
        crop = crop.resize((max(1, int(crop.width * r)), max(1, int(crop.height * r))), Image.Resampling.LANCZOS)
    return crop


def render_hd_candidate_sheet(
    candidates: Sequence[Dict[str, Any]],
    max_items: int = 9,
    tile_size: int = 360,
    tile_prefix: str = "高清图",
    profile_name: str = "",
) -> Image.Image:
    """
    Create a crystal-clear HD visual contact sheet (up to 3x3, 360x360 per tile).
    Automatically prioritizes standardized Same-Prompt/Same-Seed Benchmark Covers ('[基准]')
    and Multi-Sample Strips ('[多图]') when multiple previews exist, eliminating single-cover bias!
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
        # High-contrast corner tag inside top-left of tile for effortless VLM visual grounding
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


# ---------------------------------------------------------------------------
# Optional ComfyUI PNG Metadata Exact LoRA Extraction
# ---------------------------------------------------------------------------

def _iter_png_lora_entries(raw_bytes: bytes) -> List[Tuple[str, float, float]]:
    """Return active (name, strength_model, strength_clip) from image metadata.

    Supports the ComfyUI API prompt graph, the UI workflow graph and A1111
    ``<lora:name:weight>`` text.  Handles the LoraManager loader
    (``Lora Loader (LoraManager)`` / ``LoraLoaderLM``), native LoraLoader /
    LoraLoaderModelOnly and Power Lora Loader.
    """
    try:
        im = Image.open(io.BytesIO(raw_bytes))
        info = getattr(im, "info", {}) or {}
    except Exception:
        return []

    out: List[Tuple[str, float, float]] = []
    seen_bases = set()

    def _num(v, default=0.0):
        try:
            return float(v)
        except Exception:
            return default

    def _push(name, sm, sc=None):
        nm = re.sub(r"\.safetensors$", "", str(name or "").strip(), flags=re.I).replace("\\", "/").strip()
        if not nm or nm.lower() == "none":
            return
        smf = _num(sm, 0.0)
        scf = _num(sc, smf) if sc is not None else smf
        if abs(smf) < 1e-4 and abs(scf) < 1e-4:
            return
        base = nm.split("/")[-1].lower()
        if base in seen_bases:
            return
        seen_bases.add(base)
        out.append((nm, smf, scf))

    def _push_lm_entries(raw):
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except Exception:
                return
        if isinstance(raw, dict):
            raw = [
                (dict(v, name=v.get("name") or k) if isinstance(v, dict) else {"name": k})
                for k, v in raw.items()
            ]
        if not isinstance(raw, list):
            return
        for e in raw:
            if not isinstance(e, dict):
                continue
            if e.get("active") is False or e.get("on") is False:
                continue
            nm = e.get("name") or e.get("lora") or e.get("lora_name") or ""
            sm = e.get("strength", e.get("strength_model", e.get("weight", 1.0)))
            sc = e.get("clipStrength", e.get("strength_clip", sm))
            _push(nm, sm, sc)

    def _push_power_dicts(vals):
        for it in vals or []:
            if isinstance(it, dict) and it.get("on") and it.get("lora"):
                sm = it.get("strength", 0.0)
                sc = it.get("strengthTwo", sm)
                _push(it.get("lora"), sm, sc)

    # 1) ComfyUI API prompt graph
    pr_raw = info.get("prompt")
    if pr_raw:
        try:
            pr = json.loads(pr_raw) if isinstance(pr_raw, str) else pr_raw
            for node in (pr.values() if isinstance(pr, dict) else []):
                if not isinstance(node, dict):
                    continue
                ctype = str(node.get("class_type") or "")
                low = ctype.lower()
                inp = node.get("inputs") or {}
                if ctype in ("Lora Loader (LoraManager)", "LoraLoaderLM") or "loramanager" in low:
                    _push_lm_entries(inp.get("loras"))
                elif "power lora loader" in low:
                    _push_power_dicts([v for v in inp.values() if isinstance(v, dict)])
                elif ctype == "LoraLoader" or ctype == "LoraLoaderModelOnly":
                    if inp.get("lora_name"):
                        sm = _num(inp.get("strength_model"), 1.0)
                        sc = _num(inp.get("strength_clip"), sm)
                        _push(inp.get("lora_name"), sm, sc)
                elif "krea2multilora" in low:
                    i = 1
                    while f"lora_{i}" in inp or f"strength_{i}" in inp:
                        nm = inp.get(f"lora_{i}")
                        on = inp.get(f"lora_{i}_on", inp.get(f"on_{i}", True))
                        if nm and str(nm) != "None" and on not in (False, 0, "false", "False", "0"):
                            _push(nm, _num(inp.get(f"strength_{i}"), 0.6))
                        i += 1
        except Exception:
            pass

    # 2) ComfyUI UI workflow graph
    if not out and info.get("workflow"):
        try:
            wf = json.loads(info["workflow"]) if isinstance(info["workflow"], str) else info["workflow"]
            for node in (wf.get("nodes") or []):
                if not isinstance(node, dict) or int(node.get("mode") or 0) in (2, 4):
                    continue
                ntype = str(node.get("type") or "")
                low = ntype.lower()
                wv = node.get("widgets_values") or []
                if "loramanager" in low or ntype == "Lora Loader (LoraManager)":
                    for v in wv:
                        if isinstance(v, list) and any(isinstance(x, dict) and "name" in x for x in v[:3]):
                            _push_lm_entries(v)
                            break
                elif "power lora loader" in low:
                    _push_power_dicts(wv)
                elif ntype == "LoraLoader" and len(wv) >= 3:
                    _push(str(wv[0]), wv[1], wv[2])
                elif ntype == "LoraLoaderModelOnly" and len(wv) >= 2:
                    _push(str(wv[0]), wv[1], wv[1])
        except Exception:
            pass

    # 3) A1111 / Forge parameters text
    if not out and info.get("parameters"):
        try:
            for m in re.finditer(r"<lora:([^:>]+)(?::([^:>]+))?(?::([^>]+))?>", str(info["parameters"])):
                _push(m.group(1).strip(), m.group(2) or 1.0, m.group(3) or m.group(2) or 1.0)
        except Exception:
            pass

    return out


def extract_image_loras_for_refine(raw_bytes: bytes) -> Dict[str, Any]:
    """Read active LoRAs + exact weights from a generated image's embedded metadata.

    Used by the QA-refine step so the VLM's weight suggestions are based on the
    LoRA recipe that actually produced the placed image (like LoRA Manager does).
    """
    entries = _iter_png_lora_entries(raw_bytes)
    loras = [
        {"name": n, "strength_model": round(sm, 2), "strength_clip": round(sc, 2), "active": True}
        for n, sm, sc in entries
    ]
    return {"ok": True, "count": len(loras), "loras": loras}


def extract_comfyui_png_loras(
    raw_bytes: bytes,
    profile_name: str = "default_style",
) -> Optional[Dict[str, Any]]:
    """
    If the reference image is an original ComfyUI PNG containing embedded workflow/prompt
    metadata, extract the exact enabled style LoRAs & weights (filtering character/tool LoRAs).
    """
    try:
        im = Image.open(io.BytesIO(raw_bytes))
        info = getattr(im, "info", {}) or {}
    except Exception:
        return None

    wf_raw = info.get("workflow")
    pr_raw = info.get("prompt")
    if not wf_raw and not pr_raw:
        return None

    cfg = config_manager.load_raw_config()
    exclude_tokens = _parse_csv_list(str(cfg.get("default_exclude_subfolders") or ""))
    slot_rules = cfg.get("slot_rules") or config_manager.DEFAULT_SLOT_RULES

    meta = load_index(profile_name)
    idx_by_name: Dict[str, Dict[str, Any]] = {}
    for item in meta.get("items") or []:
        idx_by_name[item["filename"].lower()] = item
        idx_by_name[item["rel_posix"].lower()] = item

    extracted: List[Tuple[str, float, float]] = []
    seen_names = set()
    for lname, sm, sc in _iter_png_lora_entries(raw_bytes):
        norm = str(lname or "").replace("\\", "/")
        if _should_exclude(norm, exclude_tokens):
            continue
        base_low = Path(norm).name.lower()
        if base_low in seen_names:
            continue
        seen_names.add(base_low)
        extracted.append((str(lname), float(sm), float(sc)))

    if not extracted:
        return None

    matches: List[Dict[str, Any]] = []
    merged_triggers: List[str] = []
    for k, (lname, sm, sc) in enumerate(extracted):
        norm = lname.replace("\\", "/")
        base = Path(norm).name
        hit = idx_by_name.get(norm.lower()) or idx_by_name.get(base.lower())
        if hit:
            slot = hit.get("slot", "general")
            triggers = list(hit.get("triggers") or [])
            for t in triggers:
                if t not in merged_triggers:
                    merged_triggers.append(t)
            matches.append({
                "index": k,
                "rel_path": hit["rel_path"],
                "filename": hit["filename"],
                "display_name": hit["display_name"],
                "slot": slot,
                "slot_label": config_manager.SLOT_LABELS_ZH.get(slot, slot),
                "strength_model": round(sm, 2),
                "strength_clip": round(sc, 2),
                "triggers": triggers,
                "civitai_url": hit.get("civitai_url"),
                "preview_paths": hit.get("preview_paths") or [],
                "vlm_reason": "从 ComfyUI PNG 原图元数据精确还原",
            })
        else:
            slot = assign_slot(norm, slot_rules)
            matches.append({
                "index": k,
                "rel_path": lname,
                "filename": base,
                "display_name": Path(base).stem,
                "slot": slot,
                "slot_label": config_manager.SLOT_LABELS_ZH.get(slot, slot),
                "strength_model": round(sm, 2),
                "strength_clip": round(sc, 2),
                "triggers": [],
                "civitai_url": None,
                "preview_paths": [],
                "vlm_reason": "从 PNG 元数据提取（本地索引暂未收录该文件）",
            })

    lines = [
        f"【⚡ PNG 元数据直读 · 100% 精准还原】共提取 {len(matches)} 款画风 LoRA（已自动过滤角色/工具 LoRA）",
        "-" * 42,
    ]
    for i, m in enumerate(matches, 1):
        lines.append(
            f"{i}. [{m['slot_label']}] {m['display_name']}\n"
            f"   文件: {m['rel_path']}\n"
            f"   原始权重: Model={m['strength_model']:.2f} / CLIP={m['strength_clip']:.2f}"
        )

    return {
        "profile_name": profile_name,
        "slot_exclusive": False,
        "metadata_hit": True,
        "local_coverage": 100,
        "needs_fallback": False,
        "matches": matches,
        "top_candidates": matches,
        "catalog_items": [],
        "style_analysis": {},
        "trigger_prompt": ", ".join(merged_triggers),
        "report": "\n".join(lines),
    }


# ---------------------------------------------------------------------------
# ComfyUI Tensor <-> PIL Helpers
# ---------------------------------------------------------------------------

def pil_to_comfy_tensor(img: Image.Image) -> torch.Tensor:
    arr = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
    return torch.from_numpy(arr).unsqueeze(0)


def comfy_tensor_to_pil(tensor: torch.Tensor) -> Image.Image:
    t = tensor.detach().cpu()
    if t.ndim == 4:
        t = t[0]
    arr = (t.numpy().clip(0.0, 1.0) * 255.0).round().astype(np.uint8)
    return Image.fromarray(arr, mode="RGB")
