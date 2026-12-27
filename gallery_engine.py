"""
Built-in & User-Collected Visual Style Gallery Engine for ComfyUI-RefStyleLoRA (v1.7.0).

Features:
- 0-API, 0-Token, 0-VRAM offline cold-start visual gallery (72 curated Krea 2 style cards)
- Live local LoRA installation detection across ComfyUI's models/loras/ (portable basename match)
- One-click user collection ("⭐ 收藏我的本地图到走廊"): parses ComfyUI PNG metadata
  (Krea2MultiLoraLoader / Power Lora Loader / LoraLoader / CLIPTextEncode / EmptyLatentImage)
  and A1111 parameters, strips character LoRAs on request, saves compressed WebP + JSON
  outside the plugin repo in ComfyUI/user/default/ComfyUI-RefStyleLoRA/gallery/ so upgrades
  never overwrite user collections.
"""

from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageOps

try:
    from . import config_manager
except ImportError:
    import config_manager  # type: ignore

_BUILD_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
_BUILD_PROVENANCE_ID = "e8478709cbd04b662557c67d"

PLUGIN_DIR = Path(__file__).resolve().parent
BUILTIN_GALLERY_DIR = PLUGIN_DIR / "assets" / "style_gallery"
BUILTIN_CATALOG_PATH = BUILTIN_GALLERY_DIR / "gallery_catalog.json"

DEFAULT_CATEGORIES: List[str] = [
    "电影光影与胶片",
    "梦幻通透与星光",
    "锐利线稿与平涂",
    "厚涂华丽插画",
    "暗潮墨线与高反差",
    "广角鱼眼与破壁",
]

MAX_UPLOAD_IMAGE_BYTES = 28 * 1024 * 1024  # 28 MB (accommodates 4K PNGs)
SAFE_THUMB_RE = re.compile(r"^[a-zA-Z0-9_\-]+\.webp$")
SAFE_USER_ID_RE = re.compile(r"^ug_[a-zA-Z0-9_\-]{6,40}$")

# Character / non-style LoRA hints when auto-stripping character LoRAs during user PNG import
_CHAR_PATH_HINTS = (
    "/01_角色/", "01_角色/", "/character/", "/characters/", "/char/", "角色\\", "角色/",
)
_IGNORE_TOOL_HINTS = (
    "refusal_reduction", "better-expression", "face_slider",
    "krea2_style_reference", "08_功能与工具",
)


def get_user_gallery_dir() -> Path:
    d = config_manager.get_comfy_user_config_dir() / "gallery"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_user_thumbs_dir() -> Path:
    d = get_user_gallery_dir() / "thumbs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_user_gallery_json_path() -> Path:
    return get_user_gallery_dir() / "user_gallery.json"


def _normalize_lora_basename(raw: str) -> str:
    base = Path(str(raw or "").replace("\\", "/")).name.strip()
    base = re.sub(r"\s*\(\d+\)(?=\.safetensors$)", "", base, flags=re.IGNORECASE)
    return base


def _build_installed_lora_lookup() -> Dict[str, str]:
    """Map normalized lowercase basename -> exact ComfyUI relative path on this machine."""
    lookup: Dict[str, str] = {}
    try:
        import folder_paths  # type: ignore

        lora_files = list(folder_paths.get_filename_list("loras") or [])
    except Exception:
        lora_files = []

    for rel in lora_files:
        raw_base = os.path.basename(rel).lower()
        norm_base = _normalize_lora_basename(rel).lower()
        # Prefer 3d渲染2d or shorter clean path when duplicates exist
        if raw_base not in lookup or ("3d渲染2d" in rel and "3d渲染2d" not in lookup[raw_base]):
            lookup[raw_base] = rel
        if norm_base not in lookup or ("3d渲染2d" in rel and "3d渲染2d" not in lookup[norm_base]):
            lookup[norm_base] = rel
    return lookup


def _load_builtin_catalog() -> Tuple[List[str], List[Dict[str, Any]]]:
    if not BUILTIN_CATALOG_PATH.is_file():
        return list(DEFAULT_CATEGORIES), []
    try:
        data = json.loads(BUILTIN_CATALOG_PATH.read_text(encoding="utf-8"))
        cats = data.get("categories") or list(DEFAULT_CATEGORIES)
        cards = data.get("cards") or []
        return list(cats), list(cards)
    except Exception:
        return list(DEFAULT_CATEGORIES), []


def _load_user_cards() -> List[Dict[str, Any]]:
    p = get_user_gallery_json_path()
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        cards = data.get("cards") if isinstance(data, dict) else data
        return list(cards) if isinstance(cards, list) else []
    except Exception:
        return []


def _save_user_cards(cards: List[Dict[str, Any]]) -> None:
    p = get_user_gallery_json_path()
    payload = {
        "schema_version": 1,
        "updated_at": int(time.time()),
        "cards": cards,
    }
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _annotate_card_for_ui(card: Dict[str, Any], installed_lookup: Dict[str, str]) -> Dict[str, Any]:
    out = dict(card)
    scope = "user" if str(out.get("scope") or "") == "user" else "builtin"
    out["scope"] = scope
    thumb = str(out.get("thumb") or "").strip()
    out["thumb_url"] = f"/refstyle/gallery/thumb/{scope}/{thumb}" if thumb else ""

    enriched_loras: List[Dict[str, Any]] = []
    installed_cnt = 0
    for l in out.get("loras") or []:
        if not isinstance(l, dict):
            continue
        fn = str(l.get("filename") or "").strip()
        if not fn:
            continue
        low_raw = fn.lower()
        low_norm = _normalize_lora_basename(fn).lower()
        local_rel = installed_lookup.get(low_raw) or installed_lookup.get(low_norm) or ""
        is_inst = bool(local_rel)
        if is_inst:
            installed_cnt += 1
        enriched_loras.append({
            "filename": fn,
            "display_name": str(l.get("display_name") or re.sub(r"\.safetensors$", "", fn, flags=re.IGNORECASE)),
            "strength": round(float(l.get("strength", 0.5)), 2),
            "installed": is_inst,
            "local_rel_path": local_rel or fn,
        })

    out["loras"] = enriched_loras
    out["installed_lora_count"] = installed_cnt
    out["total_lora_count"] = len(enriched_loras)
    return out


def get_gallery_counts() -> Dict[str, int]:
    _, b_cards = _load_builtin_catalog()
    u_cards = _load_user_cards()
    return {
        "builtin_count": len(b_cards),
        "user_count": len(u_cards),
        "total_count": len(b_cards) + len(u_cards),
    }


def list_gallery_for_ui() -> Dict[str, Any]:
    cats, b_cards = _load_builtin_catalog()
    u_cards = _load_user_cards()
    installed_lookup = _build_installed_lora_lookup()

    # Show newest user collections first, then curated built-in cards
    user_annotated = [_annotate_card_for_ui(c, installed_lookup) for c in reversed(u_cards)]
    builtin_annotated = [_annotate_card_for_ui(c, installed_lookup) for c in b_cards]

    return {
        "ok": True,
        "categories": cats,
        "builtin_count": len(builtin_annotated),
        "user_count": len(user_annotated),
        "total_count": len(user_annotated) + len(builtin_annotated),
        "cards": user_annotated + builtin_annotated,
    }


def resolve_gallery_thumb_path(scope: str, filename: str) -> Optional[Path]:
    if scope not in ("builtin", "user"):
        return None
    if not filename or not SAFE_THUMB_RE.match(filename):
        return None
    base_dir = BUILTIN_GALLERY_DIR if scope == "builtin" else get_user_thumbs_dir()
    base_resolved = base_dir.resolve()
    target = (base_resolved / filename).resolve()
    try:
        target.relative_to(base_resolved)
    except ValueError:
        return None
    if not target.is_file():
        return None
    return target


def _closest_aspect_1k(w: int, h: int) -> Tuple[str, int, int]:
    presets = [
        ("2:3", 2 / 3, 832, 1248),
        ("3:4", 3 / 4, 896, 1152),
        ("9:16", 9 / 16, 768, 1344),
        ("1:1", 1.0, 1024, 1024),
        ("4:3", 4 / 3, 1152, 896),
        ("3:2", 3 / 2, 1248, 832),
        ("16:9", 16 / 9, 1344, 768),
        ("21:9", 21 / 9, 1536, 640),
    ]
    r = max(1, w) / max(1, h)
    best = min(presets, key=lambda p: abs(math.log(r / p[1])))
    return best[0], best[2], best[3]


def _guess_base_model_from_unet(unet_name: str) -> str:
    low = str(unet_name or "").lower()
    if not low:
        return "krea2"
    if "krea" in low:
        return "krea2"
    if "moss" in low:
        return "moss"
    if "illustrious" in low or "wai_" in low or "ilxl" in low:
        return "illustrious"
    if "noob" in low:
        return "noobai"
    if "pony" in low:
        return "pony"
    if "flux" in low:
        return "flux"
    if "z_image" in low or "zimage" in low or "qwen" in low:
        return "zimage"
    if "sdxl" in low or "xl" in low:
        return "sdxl"
    if "sd15" in low or "1.5" in low:
        return "sd15"
    return "krea2"


def _looks_like_char_lora(raw_path: str) -> bool:
    norm = str(raw_path or "").replace("\\", "/").lower()
    if any(h in norm for h in _CHAR_PATH_HINTS):
        return True
    base = Path(norm).name
    if base.startswith("ww_") or "angels_of_delusion" in base:
        return True
    return False


def _looks_like_ignored_tool_lora(raw_path: str) -> bool:
    norm = str(raw_path or "").replace("\\", "/").lower()
    if "fisheye" in norm:
        return False
    return any(h in norm for h in _IGNORE_TOOL_HINTS)


def _decode_image_bytes(image_b64: str) -> bytes:
    s = str(image_b64 or "").strip()
    if not s:
        raise ValueError("未提供图片数据。")
    if "base64," in s:
        s = s.split("base64,", 1)[1]
    raw = base64.b64decode(s)
    if len(raw) > MAX_UPLOAD_IMAGE_BYTES:
        raise ValueError(f"图片文件超过上限（最大 {MAX_UPLOAD_IMAGE_BYTES // (1024 * 1024)} MB）。")
    return raw


def parse_uploaded_image_metadata(
    image_b64: str,
    strip_character_loras: bool = True,
) -> Dict[str, Any]:
    """Inspect uploaded PNG/JPG/WebP metadata without saving yet (for instant UI preview)."""
    raw = _decode_image_bytes(image_b64)
    with Image.open(io.BytesIO(raw)) as im:
        w, h = im.size
        info = dict(im.info or {})

    ar_id, rec_w, rec_h = _closest_aspect_1k(w, h)
    loras_map: Dict[str, Dict[str, Any]] = {}
    skipped_chars: List[str] = []
    pos_prompts: List[str] = []
    unet_name = ""
    meta_source = "none"

    # 1. ComfyUI prompt JSON metadata
    raw_prompt = info.get("prompt")
    if isinstance(raw_prompt, str) and raw_prompt.strip():
        try:
            pobj = json.loads(raw_prompt)
            if isinstance(pobj, dict):
                meta_source = "comfyui_png"
                for _, node in pobj.items():
                    if not isinstance(node, dict):
                        continue
                    ct = str(node.get("class_type") or "")
                    inp = node.get("inputs") or {}
                    if not isinstance(inp, dict):
                        continue
                    if ct in ("UNETLoader", "CheckpointLoaderSimple") and not unet_name:
                        unet_name = str(inp.get("unet_name") or inp.get("ckpt_name") or "")

                    entries: List[Tuple[str, float]] = []
                    if "Power Lora Loader" in ct:
                        for _, v in inp.items():
                            if isinstance(v, dict) and v.get("on") and v.get("lora"):
                                entries.append((str(v["lora"]), float(v.get("strength", 1.0))))
                    elif ct == "Krea2MultiLoraLoader":
                        for i in range(1, 10):
                            if inp.get(f"lora_{i}_on") and inp.get(f"lora_{i}") not in (None, "", "None"):
                                entries.append((str(inp[f"lora_{i}"]), float(inp.get(f"strength_{i}", 0.6))))
                    elif "LoraLoader" in ct:
                        ln = inp.get("lora_name")
                        if ln and ln != "None":
                            entries.append((str(ln), float(inp.get("strength_model", 1.0))))

                    for raw_lp, strength in entries:
                        if abs(strength) < 0.05:
                            continue
                        clean_fn = _normalize_lora_basename(raw_lp)
                        if strip_character_loras and _looks_like_char_lora(raw_lp):
                            skipped_chars.append(clean_fn)
                            continue
                        if _looks_like_ignored_tool_lora(raw_lp):
                            continue
                        key = clean_fn.lower()
                        st_r = round(max(-1.5, min(1.5, strength)), 2)
                        if key not in loras_map or abs(st_r) > abs(loras_map[key]["strength"]):
                            loras_map[key] = {
                                "filename": clean_fn,
                                "display_name": re.sub(r"\.safetensors$", "", clean_fn, flags=re.IGNORECASE),
                                "strength": st_r,
                            }

                    if "CLIPTextEncode" in ct or "PrimitiveString" in ct:
                        txt = inp.get("text") or inp.get("value")
                        if isinstance(txt, str):
                            ts = txt.strip()
                            if (
                                len(ts) > 15
                                and "马赛克" not in ts[:40]
                                and "worst quality" not in ts[:60].lower()
                                and "lowres" not in ts[:60].lower()
                                and "低分辨率" not in ts[:40]
                            ):
                                pos_prompts.append(ts)
        except Exception:
            pass

    # 2. Fallback: A1111 / Forge `parameters` text chunk
    raw_params = info.get("parameters")
    if meta_source == "none" and isinstance(raw_params, str) and raw_params.strip():
        meta_source = "a1111_parameters"
        head = raw_params.split("Negative prompt:", 1)[0].strip()
        if head:
            pos_prompts.append(head)
        for m in re.finditer(r"<lora:([^:>]+):([+-]?\d+(?:\.\d+)?)>", raw_params):
            lname = m.group(1).strip()
            lstr = round(float(m.group(2)), 2)
            fn = lname if lname.lower().endswith(".safetensors") else f"{lname}.safetensors"
            key = fn.lower()
            if key not in loras_map:
                loras_map[key] = {"filename": fn, "display_name": lname, "strength": lstr}

    loras_list = sorted(loras_map.values(), key=lambda x: -abs(x["strength"]))[:8]
    installed_lookup = _build_installed_lora_lookup()
    for l in loras_list:
        low = l["filename"].lower()
        local_rel = installed_lookup.get(low) or installed_lookup.get(_normalize_lora_basename(low)) or ""
        l["installed"] = bool(local_rel)
        l["local_rel_path"] = local_rel or l["filename"]

    best_prompt = max(pos_prompts, key=len) if pos_prompts else ""
    if len(best_prompt) > 1800:
        best_prompt = best_prompt[:1800].rsplit(",", 1)[0].strip()

    return {
        "ok": True,
        "meta_source": meta_source,
        "natural_width": w,
        "natural_height": h,
        "aspect_id": ar_id,
        "width": rec_w,
        "height": rec_h,
        "base_model": _guess_base_model_from_unet(unet_name),
        "loras": loras_list,
        "skipped_char_loras": sorted(set(skipped_chars)),
        "prompt": best_prompt,
    }


def add_user_gallery_card(
    image_b64: str,
    title: str = "",
    category: str = "电影光影与胶片",
    summary: str = "",
    tags: Optional[List[str]] = None,
    strip_character_loras: bool = True,
    custom_prompt: str = "",
    custom_loras: Optional[List[Dict[str, Any]]] = None,
    base_model: str = "",
) -> Dict[str, Any]:
    raw = _decode_image_bytes(image_b64)
    parsed = parse_uploaded_image_metadata(image_b64, strip_character_loras=strip_character_loras)

    card_id = f"ug_{int(time.time())}_{uuid.uuid4().hex[:6]}"
    thumb_name = f"{card_id}.webp"
    thumb_path = get_user_thumbs_dir() / thumb_name

    # Re-encode to clean metadata-free WebP thumbnail (max 560px)
    with Image.open(io.BytesIO(raw)) as im:
        rgb = ImageOps.exif_transpose(im).convert("RGB")
        rgb.thumbnail((560, 560), Image.Resampling.LANCZOS)
        rgb.save(thumb_path, "WEBP", quality=84, method=6)

    clean_title = str(title or "").strip()[:48]
    if not clean_title:
        clean_title = f"我的收藏 · {time.strftime('%m-%d %H:%M')}"

    clean_cat = str(category or "").strip() or DEFAULT_CATEGORIES[0]
    clean_summary = str(summary or "").strip()[:140]
    if not clean_summary:
        if parsed["loras"]:
            names = " + ".join(x["display_name"][:16] for x in parsed["loras"][:3])
            clean_summary = f"个人收藏配方：{names}"
        else:
            clean_summary = "个人收藏参考图与提示词配方"

    final_prompt = str(custom_prompt or "").strip() or str(parsed.get("prompt") or "").strip()
    if isinstance(custom_loras, list) and custom_loras:
        final_loras = []
        for l in custom_loras[:8]:
            if not isinstance(l, dict):
                continue
            fn = _normalize_lora_basename(str(l.get("filename") or l.get("rel_path") or ""))
            if not fn:
                continue
            final_loras.append({
                "filename": fn,
                "display_name": str(l.get("display_name") or re.sub(r"\.safetensors$", "", fn, flags=re.IGNORECASE)),
                "strength": round(float(l.get("strength", 0.5)), 2),
            })
    else:
        final_loras = [
            {
                "filename": x["filename"],
                "display_name": x["display_name"],
                "strength": x["strength"],
            }
            for x in parsed["loras"]
        ]

    clean_tags = [str(t).strip()[:20] for t in (tags or []) if str(t).strip()][:6]
    if not clean_tags:
        clean_tags = ["个人收藏", clean_cat]

    # Build clean 3-block fields so user-collected cards also support structured character swapping
    style_template = f"{{CHARACTER}}, {final_prompt}" if final_prompt else "{CHARACTER}"

    card: Dict[str, Any] = {
        "id": card_id,
        "scope": "user",
        "title": clean_title,
        "category": clean_cat,
        "summary": clean_summary,
        "tags": clean_tags,
        "thumb": thumb_name,
        "base_model": str(base_model or parsed.get("base_model") or "krea2").strip(),
        "aspect_id": parsed["aspect_id"],
        "width": parsed["width"],
        "height": parsed["height"],
        "loras": final_loras,
        "triggers": [],
        "triggers_prefix": "",
        "original_character": "1girl, solo",
        "scene_pose_block": final_prompt,
        "style_template": style_template,
        "original_prompt": final_prompt,
        "meta_source": parsed["meta_source"],
        "created_at": int(time.time()),
    }

    existing = _load_user_cards()
    existing.append(card)
    _save_user_cards(existing)

    annotated = _annotate_card_for_ui(card, _build_installed_lora_lookup())
    return {
        "ok": True,
        "card": annotated,
        "meta_source": parsed["meta_source"],
        "skipped_char_loras": parsed["skipped_char_loras"],
    }


def delete_user_gallery_card(card_id: str) -> Dict[str, Any]:
    cid = str(card_id or "").strip()
    if not SAFE_USER_ID_RE.match(cid):
        return {"ok": False, "error": "非法的收藏卡片 ID"}

    existing = _load_user_cards()
    kept = []
    removed = None
    for c in existing:
        if str(c.get("id") or "") == cid:
            removed = c
        else:
            kept.append(c)

    if removed is None:
        return {"ok": False, "error": "未找到该收藏卡片"}

    _save_user_cards(kept)
    thumb = str(removed.get("thumb") or "").strip()
    if thumb and SAFE_THUMB_RE.match(thumb):
        tp = get_user_thumbs_dir() / thumb
        try:
            if tp.is_file():
                tp.unlink()
        except Exception:
            pass
    return {"ok": True, "deleted_id": cid}
