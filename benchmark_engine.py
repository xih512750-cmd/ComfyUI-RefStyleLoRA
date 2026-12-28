"""
Standardized Same-Prompt / Same-Seed LoRA Benchmark Cover Engine for ComfyUI-RefStyleLoRA.

Eliminates 100% of single-cover theme/color bias during visual style LoRA review by storing
standardized same-composition / same-seed preview covers per local LoRA outside the plugin repo
(`ComfyUI/user/default/ComfyUI-RefStyleLoRA/benchmarks/<profile>/<hash_stem>.webp`).
"""

from __future__ import annotations

import base64
import hashlib
import io
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from PIL import Image, ImageOps

try:
    from . import config_manager, style_engine
except ImportError:
    import config_manager  # type: ignore
    import style_engine  # type: ignore

_BUILD_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
_BUILD_PROVENANCE_ID = "e8478709cbd04b662557c67d"

DEFAULT_BENCHMARK_PROMPT = (
    "1girl, solo, upper body portrait standing beside a sunlit wooden café window at golden hour, "
    "looking calmly at viewer, detailed layered hair catching rim light, soft shadows, atmospheric depth, clean composition"
)
DEFAULT_BENCHMARK_SEED = 20261228
DEFAULT_BENCHMARK_STRENGTH = 0.75


def _safe_profile_dir(profile_name: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_\-\u4e00-\u9fff]+", "_", str(profile_name or "default_style")).strip("_") or "default_style"
    d = config_manager.get_benchmarks_dir() / safe
    d.mkdir(parents=True, exist_ok=True)
    return d


def benchmark_filename_for_lora(filename_or_rel: str) -> str:
    raw = str(filename_or_rel or "").replace("\\", "/").strip()
    base = Path(raw).stem
    safe_stem = re.sub(r"[^a-zA-Z0-9_\-]+", "_", base).strip("_")[:48] or "lora"
    h = hashlib.sha1(Path(raw).name.lower().encode("utf-8")).hexdigest()[:8]
    return f"{safe_stem}_{h}.webp"


def resolve_benchmark_path(profile_name: str, filename_or_rel: str) -> Optional[Path]:
    """Return existing standardized benchmark WebP cover path for a LoRA, or None."""
    fn = benchmark_filename_for_lora(filename_or_rel)
    # Check current profile first, then fallback to default_style
    for prof in (profile_name, "default_style"):
        if not prof:
            continue
        p = _safe_profile_dir(prof) / fn
        if p.is_file():
            return p
    return None


def get_benchmark_status(
    profile_name: str = "default_style",
    base_model: str = "krea2",
    custom_base_model: str = "",
) -> Dict[str, Any]:
    cfg = config_manager.load_raw_config()
    eff_prof = str(profile_name or "").strip() or config_manager.default_profile_for_base_model(
        base_model, custom_base_model, str(cfg.get("default_profile") or "default_style")
    )
    meta = style_engine.load_index(eff_prof)
    items = list(meta.get("items") or [])
    done_list: List[Dict[str, Any]] = []
    missing_list: List[Dict[str, Any]] = []

    for it in items:
        fn = str(it.get("filename") or "").strip()
        rel = str(it.get("rel_path") or fn).strip()
        if not fn:
            continue
        bp = resolve_benchmark_path(eff_prof, fn)
        entry = {
            "filename": fn,
            "rel_path": rel,
            "display_name": str(it.get("display_name") or Path(fn).stem),
            "triggers": list(it.get("triggers") or [])[:3],
            "slot_label": str(it.get("slot_label") or ""),
            "has_benchmark": bp is not None,
        }
        if bp is not None:
            done_list.append(entry)
        else:
            missing_list.append(entry)

    return {
        "ok": True,
        "profile_name": eff_prof,
        "total_count": len(items),
        "done_count": len(done_list),
        "missing_count": len(missing_list),
        "missing_items": missing_list,
        "default_prompt": DEFAULT_BENCHMARK_PROMPT,
        "default_seed": DEFAULT_BENCHMARK_SEED,
        "default_strength": DEFAULT_BENCHMARK_STRENGTH,
    }


def save_benchmark_capture(
    profile_name: str,
    lora_filename: str,
    image_b64: str,
) -> Dict[str, Any]:
    """Save a rendered same-prompt/same-seed benchmark cover for `lora_filename` as crisp 512px WebP."""
    fn = str(lora_filename or "").strip()
    if not fn:
        return {"ok": False, "error": "缺少 LoRA 文件名。"}
    s = str(image_b64 or "").strip()
    if not s:
        return {"ok": False, "error": "缺少基准渲染图数据。"}
    if "base64," in s:
        s = s.split("base64,", 1)[1]
    try:
        raw = base64.b64decode(s)
        with Image.open(io.BytesIO(raw)) as im:
            rgb = ImageOps.exif_transpose(im).convert("RGB")
            rgb.thumbnail((512, 512), Image.Resampling.LANCZOS)
            out_path = _safe_profile_dir(profile_name) / benchmark_filename_for_lora(fn)
            rgb.save(out_path, "WEBP", quality=86, method=6)
    except Exception as e:
        return {"ok": False, "error": f"保存基准封面失败：{e}"}
    return {
        "ok": True,
        "profile_name": profile_name,
        "lora_filename": fn,
        "benchmark_path": str(out_path),
        "saved_at": int(time.time()),
    }


def clear_benchmarks(profile_name: str) -> Dict[str, Any]:
    d = _safe_profile_dir(profile_name)
    removed = 0
    for f in d.glob("*.webp"):
        try:
            f.unlink()
            removed += 1
        except Exception:
            pass
    return {"ok": True, "profile_name": profile_name, "removed": removed}
