"""
Local Style LoRA Index Building, Catalog Preparation & Style-Note Enrichment Service
for ComfyUI-RefStyleLoRA.

Services layer (level 1): depends on `infra.config`, `infra.lora_fs`, `domain.visual_metrics`,
`domain.style_rerank`, and `services.contact_sheet`.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

from ..domain import style_rerank, visual_metrics
from ..infra import config, lora_fs
from . import contact_sheet

# Re-export index cache read/list helpers for ergonomic service usage
get_profile_cache_path = lora_fs.get_profile_cache_path
get_profile_cache_paths = lora_fs.get_profile_cache_paths
load_index = lora_fs.load_index
list_profiles = lora_fs.list_profiles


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
    cfg = config.load_raw_config()
    base_spec = config.resolve_base_model_spec(base_model, custom_base_model)
    enable_krea2_cat = bool(base_spec.get("enable_krea2_catalog", False))

    slot_rules = cfg.get("slot_rules") or config.DEFAULT_SLOT_RULES
    profile_notes = lora_fs._load_profile_style_notes(profile_name)
    krea2_catalog_map, raw_catalog_info = lora_fs._load_catalog_linkage_map()
    catalog_info = (
        raw_catalog_info
        if enable_krea2_cat
        else {"linked": False, "entries": 0, "plugin_name": ""}
    )

    if not exclude_subfolders:
        exclude_subfolders = str(cfg.get("default_exclude_subfolders") or "")
    exclude_tokens = lora_fs._parse_csv_list(exclude_subfolders)

    json_path = lora_fs.get_profile_cache_path(profile_name)

    old_by_fp: Dict[str, Dict[str, Any]] = {}
    if not force_rebuild and json_path.is_file():
        try:
            old_meta = json.loads(json_path.read_text(encoding="utf-8"))
            if str(old_meta.get("base_model") or "krea2") == base_spec["id"]:
                for item in old_meta.get("items") or []:
                    fp = item.get("fingerprint")
                    if fp:
                        old_by_fp[fp] = item
        except Exception:
            old_by_fp = {}

    lora_roots = lora_fs.get_loras_root_dirs()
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
                if not p.is_file() or p.suffix.lower() not in lora_fs.LORA_EXTS:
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

        krea2_hit = (
            krea2_catalog_map.get(lora_path.name.lower())
            or krea2_catalog_map.get(lora_path.stem.lower())
            or krea2_catalog_map.get(lora_fs._normalize_match_key(lora_path.name))
        )
        linked = krea2_hit if enable_krea2_cat else None
        linked_cat = str(linked.get("category") or "") if linked else ""
        if lora_fs._should_exclude(rel_posix, exclude_tokens, linked_category=linked_cat):
            continue
        try:
            disk_sig_entries.append(f"{rel_posix.lower()}|{lora_path.stat().st_size}")
        except Exception:
            disk_sig_entries.append(rel_posix.lower())

        st_meta = lora_fs._read_safetensors_meta(lora_path)
        detected_base, raw_base_hint = lora_fs.detect_lora_base_model(
            lora_path, rel_posix, st_meta, krea2_catalog_hit=(krea2_hit is not None)
        )
        if not lora_fs.matches_target_base_model(
            detected_base, base_spec, rel_posix=rel_posix, filename=lora_path.name, raw_base_hint=raw_base_hint
        ):
            filtered_other_base_count += 1
            continue

        fp = lora_fs.compute_fast_fingerprint(lora_path)
        if fp in seen_fps:
            continue
        seen_fps.add(fp)

        triggers, display_name, civitai_url = lora_fs._extract_triggers_and_display(lora_path, st_meta)
        training_tags = lora_fs._extract_safetensors_style_tags(st_meta, max_tags=8)

        if linked:
            if display_name == lora_path.stem and linked.get("display_name"):
                display_name = linked["display_name"]
            if not triggers and linked.get("triggers"):
                triggers = list(linked["triggers"])[:4]
            if not civitai_url and linked.get("civitai_url"):
                civitai_url = linked["civitai_url"]

        user_or_ai_note = profile_notes.get(rel_posix.lower()) or profile_notes.get(lora_path.name.lower()) or ""
        sidecar_note = lora_fs._extract_sidecar_style_note(lora_path)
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
        slot = lora_fs.assign_slot(rel_posix, slot_rules, fallback_hint=linked_cat)
        family = lora_fs.extract_family_key(lora_path.name)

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
            imgs, local_pp = lora_fs._discover_preview_images(lora_path, st_meta)
            if imgs:
                preview_paths = local_pp
                preview_source = "local"
                tone_vec = [round(float(x), 4) for x in visual_metrics.compute_tone_descriptor(imgs[0]).tolist()]
            elif linked and linked.get("preview_path") and Path(linked["preview_path"]).is_file():
                try:
                    im = Image.open(linked["preview_path"]).convert("RGB")
                    preview_paths = [linked["preview_path"]]
                    preview_source = "catalog_link"
                    tone_vec = [round(float(x), 4) for x in visual_metrics.compute_tone_descriptor(im).tolist()]
                except Exception:
                    pass
            else:
                remote_url = lora_fs._extract_sidecar_remote_preview_url(lora_path)
                if remote_url and fetch_remote_thumbs:
                    got = lora_fs._cache_remote_preview_thumb(remote_url, fp)
                    if got is not None:
                        im, tpath = got
                        preview_paths = [tpath]
                        preview_source = "sidecar_cache"
                        tone_vec = [round(float(x), 4) for x in visual_metrics.compute_tone_descriptor(im).tolist()]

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
        f"{config.SLOT_LABELS_ZH.get(k, k)}:{v}" for k, v in sorted(slot_counts.items())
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
    base_spec = config.resolve_base_model_spec(base_model, custom_base_model)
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

    meta = lora_fs.load_index(profile_name)
    items: List[Dict[str, Any]] = meta.get("items") or []
    exclude_tokens = lora_fs._parse_csv_list(exclude_loras)

    ref_tone = visual_metrics.compute_tone_descriptor(reference_image)

    catalog_items: List[Dict[str, Any]] = []
    preview_pool: List[Dict[str, Any]] = []

    for idx, it in enumerate(items):
        if _match_excluded(it, exclude_tokens):
            continue
        if not lora_fs.matches_target_base_model(
            it.get("detected_base", "unknown"),
            base_spec,
            rel_posix=it.get("rel_posix", ""),
            filename=it.get("filename", ""),
            raw_base_hint=it.get("base_hint", ""),
        ):
            continue
        t_raw = it.get("tone_vec") or []
        if len(t_raw) >= 12:
            t_sim = visual_metrics.compute_tone_harmony(ref_tone, np.asarray(t_raw, dtype=np.float32))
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
            "slot_label": config.SLOT_LABELS_ZH.get(slot, slot),
            "family": it.get("family") or lora_fs.extract_family_key(it["filename"]),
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


def enrich_profile_style_notes(
    profile_name: str = "default_style",
    base_model: str = "krea2",
    custom_base_model: str = "",
    overwrite_existing: bool = False,
    provider_override: Optional[str] = None,
    only_rel_posix: Optional[str] = None,
) -> Dict[str, Any]:
    """Ensure local index exists and invoke domain VLM batch note generator with HD contact sheets."""
    cfg = config.load_raw_config()

    def _ensure_idx() -> None:
        build_or_update_index(
            profile_name=profile_name,
            lora_subfolder=str(cfg.get("default_lora_subfolder") or ""),
            exclude_subfolders=str(cfg.get("default_exclude_subfolders") or ""),
            force_rebuild=False,
            base_model=base_model,
            custom_base_model=custom_base_model,
        )

    return style_rerank.auto_generate_style_notes_vlm(
        profile_name=profile_name,
        base_model=base_model,
        custom_base_model=custom_base_model,
        overwrite_existing=overwrite_existing,
        provider_override=provider_override,
        only_rel_posix=only_rel_posix,
        ensure_index_fn=_ensure_idx,
        hd_sheet_fn=contact_sheet.render_hd_candidate_sheet,
    )
