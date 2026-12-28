"""
Zero-VRAM Ground-Truth Few-Shot Recipe Memory Engine for ComfyUI-RefStyleLoRA.

Unifies three real ground-truth (Image -> Verified LoRA Stack + Real Weights) pools:
  1. User's explicitly saved verified recipes (`ComfyUI/user/.../recipe_memory/recipes.json`)
     — saved with 1 click ("⭐ 记住配方" on Match Results or after Visual QC Refinement)
  2. User's ⭐ collected Style Corridor cards (`ComfyUI/user/.../gallery/user_gallery.json`)
  3. Built-in 72 curated Style Corridor cards that carry verified LoRA recipes

During style recognition, retrieves the Top 2-3 visually closest real recipes using
fast cached pure-PIL tone + physics descriptors (<15ms, 0 VRAM) and formats them as
concise Few-Shot calibration anchors for VLM weight & synergy calibration!
"""

from __future__ import annotations

import base64
import io
import json
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageOps

try:
    from . import config_manager, gallery_engine, style_engine
except ImportError:
    import config_manager  # type: ignore
    import gallery_engine  # type: ignore
    import style_engine  # type: ignore

_BUILD_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
_BUILD_PROVENANCE_ID = "e8478709cbd04b662557c67d"

MAX_USER_RECIPES = 120


def _recipes_json_path() -> Path:
    return config_manager.get_recipe_memory_dir() / "recipes.json"


def _thumbs_dir() -> Path:
    d = config_manager.get_recipe_memory_dir() / "thumbs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _vec_cache_path() -> Path:
    return config_manager.get_recipe_memory_dir() / "gallery_vec_cache.json"


def _load_user_recipes() -> List[Dict[str, Any]]:
    p = _recipes_json_path()
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        items = data.get("items") if isinstance(data, dict) else data
        return list(items) if isinstance(items, list) else []
    except Exception:
        return []


def _save_user_recipes(items: List[Dict[str, Any]]) -> None:
    p = _recipes_json_path()
    tmp = p.with_suffix(".json.tmp")
    payload = {"schema_version": 1, "updated_at": int(time.time()), "items": items[-MAX_USER_RECIPES:]}
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def _compute_image_descriptor(im: Image.Image) -> List[float]:
    tone = style_engine.compute_tone_descriptor(im)
    return [round(float(x), 4) for x in tone.tolist()]


def _load_vec_cache() -> Dict[str, List[float]]:
    p = _vec_cache_path()
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_vec_cache(cache: Dict[str, List[float]]) -> None:
    try:
        p = _vec_cache_path()
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
    except Exception:
        pass


def save_verified_recipe(
    image_b64: str,
    loras: Sequence[Dict[str, Any]],
    *,
    base_model: str = "krea2",
    title: str = "",
    style_summary: str = "",
    source: str = "manual",
) -> Dict[str, Any]:
    """Save a verified ground-truth (reference/output image -> LoRA stack & weights) into Few-Shot memory."""
    s = str(image_b64 or "").strip()
    if not s:
        return {"ok": False, "error": "缺少图片数据，无法保存实战记忆。"}
    if "base64," in s:
        s = s.split("base64,", 1)[1]
    clean_loras: List[Dict[str, Any]] = []
    for l in loras or []:
        if not isinstance(l, dict):
            continue
        fn = str(l.get("filename") or Path(str(l.get("rel_path") or "")).name).strip()
        if not fn:
            continue
        disp = str(l.get("display_name") or Path(fn).stem).strip()
        w = round(float(l.get("strength_model", l.get("strength", 0.55))), 2)
        if w <= 0.0:
            continue
        clean_loras.append({
            "filename": fn,
            "display_name": disp,
            "strength": w,
            "slot": str(l.get("slot") or "general"),
        })
    if not clean_loras:
        return {"ok": False, "error": "当前没有启用的风格 LoRA，无需保存实战记忆。"}

    try:
        raw = base64.b64decode(s)
        with Image.open(io.BytesIO(raw)) as im:
            rgb = ImageOps.exif_transpose(im).convert("RGB")
            vec = _compute_image_descriptor(rgb)
            thumb = rgb.copy()
            thumb.thumbnail((320, 320), Image.Resampling.LANCZOS)
    except Exception as e:
        return {"ok": False, "error": f"图片解码失败：{e}"}

    mem_id = f"mem_{int(time.time())}_{uuid.uuid4().hex[:6]}"
    thumb_name = f"{mem_id}.webp"
    thumb.save(_thumbs_dir() / thumb_name, "WEBP", quality=80, method=5)

    base_spec = config_manager.resolve_base_model_spec(base_model)
    auto_title = title.strip()[:48] or " + ".join(x["display_name"][:14] for x in clean_loras[:3])
    entry = {
        "id": mem_id,
        "title": auto_title,
        "base_model": base_spec["id"],
        "loras": clean_loras[:8],
        "style_summary": str(style_summary or "").strip()[:160],
        "source": str(source or "manual"),
        "thumb": thumb_name,
        "tone_vec": vec,
        "created_at": int(time.time()),
    }
    items = _load_user_recipes()
    items.append(entry)
    _save_user_recipes(items)
    return {"ok": True, "item": entry, "total_user_memories": len(items)}


def delete_verified_recipe(mem_id: str) -> Dict[str, Any]:
    mid = str(mem_id or "").strip()
    items = _load_user_recipes()
    kept = []
    removed = None
    for it in items:
        if str(it.get("id") or "") == mid:
            removed = it
        else:
            kept.append(it)
    if removed is None:
        return {"ok": False, "error": "未找到对应实战记忆。"}
    _save_user_recipes(kept)
    th = str(removed.get("thumb") or "").strip()
    if th:
        tp = _thumbs_dir() / Path(th).name
        try:
            if tp.is_file():
                tp.unlink()
        except Exception:
            pass
    return {"ok": True, "deleted_id": mid, "total_user_memories": len(kept)}


def list_memory_summary() -> Dict[str, Any]:
    user_items = _load_user_recipes()
    _, b_cards = gallery_engine._load_builtin_catalog()
    u_cards = gallery_engine._load_user_cards()
    builtin_with_loras = sum(1 for c in b_cards if c.get("loras"))
    user_gal_with_loras = sum(1 for c in u_cards if c.get("loras"))
    return {
        "ok": True,
        "user_memory_count": len(user_items),
        "gallery_anchor_count": builtin_with_loras + user_gal_with_loras,
        "total_anchors": len(user_items) + builtin_with_loras + user_gal_with_loras,
        "items": list(reversed(user_items)),
    }


def _collect_memory_pool(base_model_id: str) -> List[Dict[str, Any]]:
    """Collect all ground-truth recipes matching `base_model_id` (or all if 'all')."""
    bm = str(base_model_id or "krea2").strip().lower()
    pool: List[Dict[str, Any]] = []

    # 1) User-saved verified recipes (highest priority weight boost)
    for it in _load_user_recipes():
        it_bm = str(it.get("base_model") or "krea2").strip().lower()
        if bm != "all" and it_bm != bm:
            continue
        if not it.get("loras") or not it.get("tone_vec"):
            continue
        pool.append({
            "id": it["id"],
            "title": it.get("title") or "用户验证配方",
            "loras": it["loras"],
            "style_summary": it.get("style_summary") or "",
            "tone_vec": it["tone_vec"],
            "priority_bonus": 0.06,
            "origin": "用户实战记忆",
        })

    # 2) User-collected gallery cards + built-in corridor cards with verified LoRAs
    vec_cache = _load_vec_cache()
    cache_dirty = False

    def _ingest_gallery_card(card: Dict[str, Any], scope: str, bonus: float, origin_label: str) -> None:
        nonlocal cache_dirty
        loras = card.get("loras") or []
        if not loras:
            return
        c_bm = str(card.get("base_model") or "krea2").strip().lower()
        if bm != "all" and c_bm != bm:
            return
        thumb = str(card.get("thumb") or "").strip()
        if not thumb:
            return
        ck = f"{scope}:{thumb}"
        vec = vec_cache.get(ck)
        if not (isinstance(vec, list) and len(vec) >= 12):
            tp = gallery_engine.resolve_gallery_thumb_path(scope, thumb)
            if tp is None or not tp.is_file():
                return
            try:
                with Image.open(tp) as im:
                    vec = _compute_image_descriptor(im.convert("RGB"))
                vec_cache[ck] = vec
                cache_dirty = True
            except Exception:
                return
        pool.append({
            "id": str(card.get("id") or ck),
            "title": str(card.get("title") or ""),
            "loras": [
                {
                    "filename": str(l.get("filename") or ""),
                    "display_name": str(l.get("display_name") or l.get("filename") or ""),
                    "strength": round(float(l.get("strength", 0.5)), 2),
                }
                for l in loras if isinstance(l, dict) and l.get("filename")
            ],
            "style_summary": str(card.get("summary") or ""),
            "tone_vec": vec,
            "priority_bonus": bonus,
            "origin": origin_label,
        })

    for uc in gallery_engine._load_user_cards():
        _ingest_gallery_card(uc, "user", 0.04, "个人走廊收藏")
    _, b_cards = gallery_engine._load_builtin_catalog()
    for bc in b_cards:
        _ingest_gallery_card(bc, "builtin", 0.0, "走廊实战标尺")

    if cache_dirty:
        _save_vec_cache(vec_cache)
    return pool


def retrieve_fewshot_cases(
    reference_image: Image.Image,
    base_model: str = "krea2",
    top_k: int = 3,
    min_similarity: float = 0.62,
) -> List[Dict[str, Any]]:
    """Retrieve Top-K visually closest ground-truth LoRA recipes (<15ms, 0 VRAM)."""
    base_spec = config_manager.resolve_base_model_spec(base_model)
    pool = _collect_memory_pool(base_spec["id"])
    if not pool:
        return []

    ref_tone = style_engine.compute_tone_descriptor(reference_image)
    scored: List[Tuple[float, float, Dict[str, Any]]] = []
    for item in pool:
        try:
            sim = style_engine.compute_tone_harmony(ref_tone, np.asarray(item["tone_vec"], dtype=np.float32))
        except Exception:
            continue
        if sim < min_similarity:
            continue
        rank_sc = sim + float(item.get("priority_bonus") or 0.0)
        scored.append((rank_sc, sim, item))

    scored.sort(key=lambda x: -x[0])
    results: List[Dict[str, Any]] = []
    seen_recipe_sig = set()
    for _, sim, item in scored:
        sig = tuple(sorted(str(l.get("filename") or "").lower() for l in item["loras"]))
        if sig in seen_recipe_sig:
            continue
        seen_recipe_sig.add(sig)
        out = dict(item)
        out["similarity"] = round(float(sim), 3)
        results.append(out)
        if len(results) >= top_k:
            break
    return results


def format_fewshot_prompt_block(cases: Sequence[Dict[str, Any]]) -> str:
    """Format retrieved ground-truth Few-Shot cases into a concise VLM calibration anchor block."""
    if not cases:
        return ""
    lines = ["【相似历史实战标准答案（Few-Shot 权重与协同标尺，仅供同类参考，仍以当前图肉眼画风为准）】"]
    for i, c in enumerate(cases, 1):
        l_str = " + ".join(
            f"{l.get('display_name') or l.get('filename')} ({l.get('filename')}, w={float(l.get('strength', 0.5)):.2f})"
            for l in (c.get("loras") or [])[:5]
        )
        summ = f" | 画风:{c['style_summary']}" if c.get("style_summary") else ""
        lines.append(
            f"  案例{i} [{c.get('origin', '实战')} · 色调相似{int(round(float(c.get('similarity', 0)) * 100))}%] "
            f"{c.get('title', '')}{summ}\n    → 实测配方: {l_str}"
        )
    return "\n".join(lines)


# ===========================================================================
# v1.8.1 Negative Pitfall Memory (👎 Avoid / Conflict) + Sweet-Spot Weight Calibration
# ===========================================================================

MAX_PITFALLS = 120


def _constraints_json_path() -> Path:
    return config_manager.get_recipe_memory_dir() / "constraints.json"


def _load_pitfalls() -> List[Dict[str, Any]]:
    p = _constraints_json_path()
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        items = data.get("pitfalls") if isinstance(data, dict) else []
        return list(items) if isinstance(items, list) else []
    except Exception:
        return []


def _save_pitfalls(items: List[Dict[str, Any]]) -> None:
    p = _constraints_json_path()
    tmp = p.with_suffix(".json.tmp")
    payload = {"schema_version": 1, "updated_at": int(time.time()), "pitfalls": items[-MAX_PITFALLS:]}
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def flag_lora_pitfall(
    lora_filename: str,
    *,
    display_name: str = "",
    base_model: str = "krea2",
    reason: str = "",
    conflict_with: str = "",
    style_context: str = "",
    max_safe_weight: float = 0.0,
) -> Dict[str, Any]:
    """Record a negative pitfall constraint (👎 避坑/降权) so future VLM reviews avoid repeating it."""
    fn = Path(str(lora_filename or "").replace("\\", "/")).name.strip()
    if not fn:
        return {"ok": False, "error": "缺少 LoRA 文件名。"}
    bm = config_manager.resolve_base_model_spec(base_model)["id"]
    disp = str(display_name or Path(fn).stem).strip()[:48]
    rsn = str(reason or "实测在该画风下易串风或过拟合，请慎用或压低权重").strip()[:140]
    cw = Path(str(conflict_with or "").replace("\\", "/")).name.strip() if conflict_with else ""
    msw = round(max(0.0, min(1.2, float(max_safe_weight or 0.0))), 2)

    items = _load_pitfalls()
    for ex in items:
        if (
            str(ex.get("lora_filename") or "").lower() == fn.lower()
            and str(ex.get("base_model") or "") == bm
            and str(ex.get("conflict_with") or "").lower() == cw.lower()
        ):
            ex["reason"] = rsn
            ex["max_safe_weight"] = msw
            ex["style_context"] = str(style_context or "").strip()[:80]
            ex["updated_at"] = int(time.time())
            _save_pitfalls(items)
            return {"ok": True, "updated": True, "item": ex, "total_pitfalls": len(items)}

    entry = {
        "id": f"pit_{int(time.time())}_{uuid.uuid4().hex[:6]}",
        "lora_filename": fn,
        "display_name": disp,
        "base_model": bm,
        "reason": rsn,
        "conflict_with": cw,
        "style_context": str(style_context or "").strip()[:80],
        "max_safe_weight": msw,
        "created_at": int(time.time()),
    }
    items.append(entry)
    _save_pitfalls(items)
    return {"ok": True, "updated": False, "item": entry, "total_pitfalls": len(items)}


def delete_lora_pitfall(pitfall_id: str) -> Dict[str, Any]:
    pid = str(pitfall_id or "").strip()
    items = _load_pitfalls()
    kept = [x for x in items if str(x.get("id") or "") != pid]
    if len(kept) == len(items):
        return {"ok": False, "error": "未找到该避坑记录。"}
    _save_pitfalls(kept)
    return {"ok": True, "deleted_id": pid, "total_pitfalls": len(kept)}


def compute_sweetspot_weights(base_model: str = "krea2") -> Dict[str, Dict[str, Any]]:
    """Aggregate empirical sweet-spot weight statistics per LoRA across user memory + gallery cards."""
    bm = config_manager.resolve_base_model_spec(base_model)["id"]
    buckets: Dict[str, Dict[str, Any]] = {}

    def _add(fn: str, disp: str, w: float, mult: float) -> None:
        clean_fn = Path(str(fn or "").replace("\\", "/")).name.strip()
        if not clean_fn or w <= 0.05 or w > 1.5:
            return
        k = clean_fn.lower()
        b = buckets.setdefault(
            k,
            {"filename": clean_fn, "display_name": disp or Path(clean_fn).stem, "vals": [], "wsum": 0.0, "msum": 0.0},
        )
        b["vals"].append(round(float(w), 2))
        b["wsum"] += float(w) * mult
        b["msum"] += mult

    for it in _load_user_recipes():
        if bm != "all" and str(it.get("base_model") or "krea2").lower() != bm:
            continue
        for l in it.get("loras") or []:
            _add(str(l.get("filename") or ""), str(l.get("display_name") or ""), float(l.get("strength") or 0.0), 2.0)

    for uc in gallery_engine._load_user_cards():
        if bm != "all" and str(uc.get("base_model") or "krea2").lower() != bm:
            continue
        for l in uc.get("loras") or []:
            _add(str(l.get("filename") or ""), str(l.get("display_name") or ""), float(l.get("strength") or 0.0), 1.5)

    _, b_cards = gallery_engine._load_builtin_catalog()
    for bc in b_cards:
        if bm != "all" and str(bc.get("base_model") or "krea2").lower() != bm:
            continue
        for l in bc.get("loras") or []:
            _add(str(l.get("filename") or ""), str(l.get("display_name") or ""), float(l.get("strength") or 0.0), 1.0)

    out: Dict[str, Dict[str, Any]] = {}
    for k, b in buckets.items():
        vals = b["vals"]
        avg = round(b["wsum"] / max(b["msum"], 1e-6), 2)
        vmin = round(min(vals), 2)
        vmax = round(max(vals), 2)
        if vmin == vmax:
            lo = round(max(0.15, avg - 0.10), 2)
            hi = round(min(1.00, avg + 0.10), 2)
        else:
            lo, hi = vmin, vmax
        out[k] = {
            "filename": b["filename"],
            "display_name": b["display_name"],
            "samples": len(vals),
            "avg": avg,
            "min": lo,
            "max": hi,
            "range_str": f"{lo:.2f}–{hi:.2f}",
        }
    return out


def get_memory_constraints(base_model: str = "krea2") -> Dict[str, Any]:
    bm = config_manager.resolve_base_model_spec(base_model)["id"]
    pitfalls = [
        p for p in _load_pitfalls()
        if bm == "all" or str(p.get("base_model") or "krea2").lower() == bm
    ]
    sweetspots = compute_sweetspot_weights(bm)
    return {
        "ok": True,
        "base_model": bm,
        "pitfall_count": len(pitfalls),
        "sweetspot_count": len(sweetspots),
        "pitfalls": list(reversed(pitfalls)),
        "sweetspots": sweetspots,
    }


def format_constraints_prompt_block(
    base_model: str = "krea2",
    candidate_filenames: Optional[Sequence[str]] = None,
) -> str:
    """Format compact pitfall warnings & empirical sweet-spot weight anchors for candidate LoRAs."""
    data = get_memory_constraints(base_model)
    cand_low = {Path(str(x or "").replace("\\", "/")).name.lower() for x in (candidate_filenames or []) if str(x or "").strip()}
    lines: List[str] = []

    matched_pits = []
    for p in data["pitfalls"]:
        fn_low = str(p.get("lora_filename") or "").lower()
        if cand_low and fn_low not in cand_low:
            continue
        matched_pits.append(p)
    if matched_pits:
        lines.append("【用户负向避坑约束（必须严格遵守，避免重蹈覆辙）】")
        for p in matched_pits[:12]:
            cap = f"（最高安全权重 <= {p['max_safe_weight']:.2f}）" if float(p.get("max_safe_weight") or 0) > 0 else "（除非极度契合否则尽量避开）"
            cw = f" [避免与 {p['conflict_with']} 同挂]" if p.get("conflict_with") else ""
            lines.append(f"  - 避坑 {p['lora_filename']}{cap}{cw}：{p.get('reason', '')}")

    matched_ss = []
    for k, ss in data["sweetspots"].items():
        if cand_low and k not in cand_low:
            continue
        if ss["samples"] >= 2 or (cand_low and k in cand_low):
            matched_ss.append(ss)
    matched_ss.sort(key=lambda x: -x["samples"])
    if matched_ss:
        lines.append("【实测甜点权重区间（历史出图验证的安全区间，分配权重请尽量落入区间内防炸图）】")
        parts = [f"{s['filename']}: {s['range_str']} (均值{s['avg']:.2f})" for s in matched_ss[:14]]
        lines.append("  " + " | ".join(parts))

    return "\n".join(lines)
