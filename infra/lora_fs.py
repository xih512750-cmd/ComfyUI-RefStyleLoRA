"""
Filesystem, Safetensors Header, Sidecar & Sibling-Catalog Discovery for ComfyUI-RefStyleLoRA.

Infrastructure-only layer:
  - ComfyUI `models/loras/` directory discovery & path resolution
  - Sibling `ComfyUI-Krea2-LoRA-Catalog` optional cover/note linkage
  - Fast file fingerprinting, safetensors metadata/base-model detection, sidecar readers
  - Profile index JSON load/list & per-profile external style notes persistence
  - Fast disk change detection & full installed-LoRA dedup scanner
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import struct
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import requests
from PIL import Image

from . import config

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
LORA_EXTS = (".safetensors",)
_HTTP_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ComfyUI-RefStyleLoRA/2.0"
_VISUAL_STYLE_KEEP_HINTS = ("fisheye", "鱼眼", "wide_angle", "wide-angle", "广角")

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
    "textured", "texture", "chromatic", "lens", "soft", "sharp", "crisp", "muted", "saturated",
    "cinematic", "dramatic", "ethereal", "dreamy", "semi-realistic", "2.5d", "3d", "cel-shaded",
    "hatching", "crosshatching", "poster", "editorial", "illustration", "concept", "matte", "glossy",
)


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
    return config.PLUGIN_DIR.parent.parent / "models"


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


def resolve_lora_full_path(rel_path: str) -> Optional[str]:
    """Resolve a ComfyUI relative LoRA path to an absolute file path on disk."""
    try:
        import folder_paths  # type: ignore

        full = folder_paths.get_full_path("loras", rel_path)
        if full and os.path.isfile(full):
            return full
        norm = rel_path.replace("/", os.sep).replace("\\", os.sep)
        full = folder_paths.get_full_path("loras", norm)
        if full and os.path.isfile(full):
            return full
    except Exception:
        pass
    for root in get_loras_root_dirs():
        cand = root / rel_path.replace("\\", "/")
        if cand.is_file():
            return str(cand)
    return None


def get_thumbs_cache_dir() -> Path:
    d = config.get_index_cache_dir() / "thumbs"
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
    custom_nodes_dir = config.PLUGIN_DIR.parent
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
# Fast File Fingerprinting, Safetensors Header & Base-Model Detection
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
        toks = [t for t in re.split(r"[\s._/-]+", cname) if len(t) >= 3]
        return any(t in hay for t in toks) if toks else True

    if det == tid:
        return True
    if det == "unknown":
        return True
    return False


# ---------------------------------------------------------------------------
# Sidecar Previews, Triggers, Training Tags, Notes & Slot/Family Rules
# ---------------------------------------------------------------------------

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
    cfg = config.load_raw_config()
    proxies = config.get_requests_proxies(cfg)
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


def _extract_safetensors_style_tags(st_meta: Dict[str, Any], max_tags: int = 8) -> List[str]:
    """
    Mine pure rendering/style training tags from Kohya/OneTrainer/ai-toolkit
    `__metadata__["ss_tag_frequency"]` (0 extra disk IO, 0 tokens).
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


def get_profile_cache_path(profile_name: str) -> Path:
    safe = re.sub(r"[^\w\u4e00-\u9fff\-]+", "_", (profile_name or "default_style").strip()).strip("_") or "default_style"
    return config.get_index_cache_dir() / f"{safe}.json"


def get_profile_cache_paths(profile_name: str) -> Tuple[Path, Path]:
    """Compatibility helper returning (json_path, json_path) since v2 uses pure JSON cache."""
    p = get_profile_cache_path(profile_name)
    return p, p


def load_index(profile_name: str) -> Dict[str, Any]:
    json_path = get_profile_cache_path(profile_name)
    if not json_path.is_file():
        return {"profile_name": profile_name, "items": []}
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"profile_name": profile_name, "items": []}
    except Exception:
        return {"profile_name": profile_name, "items": []}


def list_profiles() -> List[Dict[str, Any]]:
    cache_dir = config.get_index_cache_dir()
    out: List[Dict[str, Any]] = []
    for jp in sorted(cache_dir.glob("*.json")):
        try:
            meta = json.loads(jp.read_text(encoding="utf-8"))
            items = meta.get("items") or []
            noted = sum(
                1 for x in items
                if str(x.get("style_note") or "").strip() and not str(x.get("style_note") or "").startswith("训练词:")
            )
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


def _get_profile_notes_path(profile_name: str) -> Path:
    safe = re.sub(r"[^\w\u4e00-\u9fff\-]+", "_", (profile_name or "default").strip()).strip("_") or "default"
    return config.get_lora_notes_dir() / f"{safe}.json"


def _load_profile_style_notes(profile_name: str) -> Dict[str, str]:
    """Load optional external per-LoRA style notes from ComfyUI/user/.../lora_notes/<profile>.json."""
    notes_dir = config.get_lora_notes_dir()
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


def _parse_csv_list(raw: str) -> List[str]:
    return [x.strip() for x in re.split(r"[,;\n]+", raw or "") if x.strip()]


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
    base_spec = config.resolve_base_model_spec(base_model, custom_base_model)
    if int(meta.get("schema_version") or 0) < 4 or str(meta.get("base_model") or "") != base_spec["id"]:
        return True
    if base_spec["mode"] == "nai_prompt":
        return False

    cfg = config.load_raw_config()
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
