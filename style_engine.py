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
            return meta if isinstance(meta, dict) else {}
    except Exception:
        return {}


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
            if len(images) >= 2:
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


def _should_exclude(rel_posix: str, exclude_tokens: Sequence[str], linked_category: str = "") -> bool:
    low = rel_posix.lower()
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
            out.append({
                "profile_name": meta.get("profile_name", jp.stem),
                "count": len(meta.get("items") or []),
                "preview_count": sum(1 for x in (meta.get("items") or []) if x.get("has_preview")),
                "catalog_linked_count": sum(1 for x in (meta.get("items") or []) if x.get("preview_source") == "catalog_link"),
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
) -> Dict[str, Any]:
    """
    Incrementally scan `models/loras/<lora_subfolder>` with 4-tier preview & metadata linkage:
      1) Local same-folder previews & sidecars
      2) Sibling `ComfyUI-Krea2-LoRA-Catalog` auto-linkage (cover + title + Chinese notes + slot)
      3) Sidecar remote Civitai preview URL (optional lazy thumbnail cache)
      4) Bare `.safetensors` files STILL included so online VLM can match them by name/triggers!
    Saves lightweight JSON manifest (`index_cache/<profile>.json`) in milliseconds (0 VRAM).
    """
    t0 = time.perf_counter()
    cfg = config_manager.load_raw_config()
    slot_rules = cfg.get("slot_rules") or config_manager.DEFAULT_SLOT_RULES
    profile_notes = _load_profile_style_notes(profile_name)
    catalog_map, catalog_info = _load_catalog_linkage_map()

    if not exclude_subfolders:
        exclude_subfolders = str(cfg.get("default_exclude_subfolders") or "")
    exclude_tokens = _parse_csv_list(exclude_subfolders)

    json_path = get_profile_cache_path(profile_name)

    old_by_fp: Dict[str, Dict[str, Any]] = {}
    if not force_rebuild and json_path.is_file():
        try:
            old_meta = json.loads(json_path.read_text(encoding="utf-8"))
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
    seen_fps = set()

    for root, lora_path in scanned_files:
        rel_os = os.path.relpath(str(lora_path), str(root))
        rel_posix = lora_path.relative_to(root).as_posix()

        # Check optional sibling catalog linkage first (also tells us if a bare file is a tool/character LoRA)
        linked = (
            catalog_map.get(lora_path.name.lower())
            or catalog_map.get(lora_path.stem.lower())
            or catalog_map.get(_normalize_match_key(lora_path.name))
        )
        linked_cat = str(linked.get("category") or "") if linked else ""
        if _should_exclude(rel_posix, exclude_tokens, linked_category=linked_cat):
            continue

        fp = compute_fast_fingerprint(lora_path)
        if fp in seen_fps:
            continue
        seen_fps.add(fp)

        st_meta = _read_safetensors_meta(lora_path)
        triggers, display_name, civitai_url = _extract_triggers_and_display(lora_path, st_meta)

        # Merge catalog linkage metadata when native metadata is generic/missing
        if linked:
            if display_name == lora_path.stem and linked.get("display_name"):
                display_name = linked["display_name"]
            if not triggers and linked.get("triggers"):
                triggers = list(linked["triggers"])[:4]
            if not civitai_url and linked.get("civitai_url"):
                civitai_url = linked["civitai_url"]

        style_note = (
            profile_notes.get(rel_posix.lower())
            or profile_notes.get(lora_path.name.lower())
            or _extract_sidecar_style_note(lora_path)
            or (str(linked.get("style_note") or "") if linked else "")
        )
        slot = assign_slot(rel_posix, slot_rules, fallback_hint=linked_cat)
        family = extract_family_key(lora_path.name)

        # Tier 1 -> Tier 2 -> Tier 3 -> Tier 4 preview resolution
        old_item = old_by_fp.get(fp)
        preview_paths: List[str] = []
        preview_source = "none"
        tone_vec: Optional[List[float]] = None

        # Fast reuse if previous valid preview & tone already cached
        if old_item is not None:
            old_pp = [p for p in (old_item.get("preview_paths") or []) if p and (str(p).startswith("<") or Path(p).is_file())]
            if old_pp and isinstance(old_item.get("tone_vec"), list) and len(old_item["tone_vec"]) >= 12:
                preview_paths = old_pp
                preview_source = str(old_item.get("preview_source") or "local")
                tone_vec = old_item["tone_vec"]

        if not preview_paths:
            # Tier 1: local same-folder preview image
            imgs, local_pp = _discover_preview_images(lora_path, st_meta)
            if imgs:
                preview_paths = local_pp
                preview_source = "local"
                tone_vec = [round(float(x), 4) for x in compute_tone_descriptor(imgs[0]).tolist()]
            # Tier 2: sibling Krea2 catalog cover linkage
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
            "slot": slot,
            "family": family,
            "triggers": triggers,
            "style_note": style_note,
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
        "schema_version": 2,
        "profile_name": profile_name,
        "lora_subfolder": effective_sub,
        "exclude_subfolders": exclude_subfolders,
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
        f"【RefStyle 本地风格库扫描完成】档案：{profile_name}（耗时 {elapsed}s · 0 显存占用）{subfolder_fallback_note}",
        f"共收录：{len(new_items)} 款（新增 {added_count} / 复用 {reused_count} / 改名迁移 {moved_count} / 移除 {removed_count}）",
        f"分类分布：{slot_summary or '无'}",
    ]
    if catalog_info.get("linked"):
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
        "total": len(new_items),
        "added": added_count,
        "reused": reused_count,
        "moved": moved_count,
        "removed": removed_count,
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
    slot_exclusive: bool = True,
    exclude_loras: str = "",
) -> Dict[str, Any]:
    """
    Prepare the complete local style LoRA catalog (`L01..LN`) plus a stratified,
    palette-ranked Top-16 preview candidate list for the online VLM visual review.
    Zero local vision model weights, zero GPU VRAM.
    """
    meta = load_index(profile_name)
    items: List[Dict[str, Any]] = meta.get("items") or []
    exclude_tokens = _parse_csv_list(exclude_loras)

    ref_tone = compute_tone_descriptor(reference_image)

    catalog_items: List[Dict[str, Any]] = []
    preview_pool: List[Dict[str, Any]] = []

    for idx, it in enumerate(items):
        if _match_excluded(it, exclude_tokens):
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
            "slot": slot,
            "slot_label": config_manager.SLOT_LABELS_ZH.get(slot, slot),
            "family": it.get("family") or extract_family_key(it["filename"]),
            "tone_similarity": round(t_sim, 4),
            "triggers": it.get("triggers") or [],
            "style_note": it.get("style_note") or "",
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
        "slot_exclusive": slot_exclusive,
        "metadata_hit": False,
        "local_coverage": 0,
        "needs_fallback": len(catalog_items) == 0,
        "matches": [],
        "top_candidates": top_candidates[:16],
        "catalog_items": catalog_items,
        "style_analysis": {},
        "trigger_prompt": "",
        "report": (
            f"本地档案「{profile_name}」暂无风格 LoRA，将直接使用在线视觉模型拆解画风并检索 C 站。"
            if not catalog_items
            else f"已加载本地档案「{profile_name}」共 {len(catalog_items)} 款风格 LoRA，等待在线视觉审查。"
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


def render_candidate_contact_sheet(candidates: Sequence[Dict[str, Any]], max_items: int = 16) -> Image.Image:
    """Create a numbered visual contact sheet of local candidate previews for online VLM review."""
    items = list(candidates)[:max_items]
    if not items:
        return Image.new("RGB", (256, 256), (20, 24, 34))
    cols = min(4, max(1, len(items)))
    rows = (len(items) + cols - 1) // cols
    tw, th = (210, 210) if len(items) > 9 else (256, 256)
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

    def _add_lora(lname: str, sm: float, sc: float) -> None:
        clean = str(lname or "").strip()
        if not clean or clean.lower() == "none" or (abs(sm) < 1e-4 and abs(sc) < 1e-4):
            return
        norm = clean.replace("\\", "/")
        if _should_exclude(norm, exclude_tokens):
            return
        base_low = Path(norm).name.lower()
        if base_low in seen_names:
            return
        seen_names.add(base_low)
        extracted.append((clean, float(sm), float(sc)))

    if wf_raw:
        try:
            wf = json.loads(wf_raw) if isinstance(wf_raw, str) else wf_raw
            for node in (wf.get("nodes") or []):
                if not isinstance(node, dict) or int(node.get("mode") or 0) in (2, 4):
                    continue
                ntype = str(node.get("type") or "")
                wv = node.get("widgets_values") or []
                if "Power Lora Loader" in ntype:
                    for item in wv:
                        if isinstance(item, dict) and item.get("on") and item.get("lora"):
                            sm = float(item.get("strength", 0.0))
                            sc = float(item.get("strengthTwo", sm))
                            _add_lora(str(item["lora"]), sm, sc)
                elif ntype == "LoraLoader" and len(wv) >= 3:
                    _add_lora(str(wv[0]), float(wv[1]), float(wv[2]))
                elif ntype == "LoraLoaderModelOnly" and len(wv) >= 2:
                    _add_lora(str(wv[0]), float(wv[1]), float(wv[1]))
        except Exception:
            pass

    if not extracted and pr_raw:
        try:
            pr = json.loads(pr_raw) if isinstance(pr_raw, str) else pr_raw
            for node in (pr.values() if isinstance(pr, dict) else []):
                if not isinstance(node, dict):
                    continue
                ctype = str(node.get("class_type") or "")
                inp = node.get("inputs") or {}
                if "Power Lora Loader" in ctype:
                    for k, v in inp.items():
                        if str(k).startswith("lora_") and isinstance(v, dict) and v.get("on") and v.get("lora"):
                            sm = float(v.get("strength", 0.0))
                            sc = float(v.get("strengthTwo", sm))
                            _add_lora(str(v["lora"]), sm, sc)
                elif ctype in ("LoraLoader", "LoraLoaderModelOnly") and inp.get("lora_name"):
                    sm = float(inp.get("strength_model", 0.0))
                    sc = float(inp.get("strength_clip", sm))
                    _add_lora(str(inp["lora_name"]), sm, sc)
        except Exception:
            pass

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
