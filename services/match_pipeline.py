"""
End-to-End Match Orchestration Pipeline, Analysis SHA256 LRU Cache &
UI Match Serialization for ComfyUI-RefStyleLoRA.

Services layer (level 4): orchestrates `infra.*`, `domain.*`, and sibling `services.*`
(`contact_sheet`, `memory_service`, `index_service`, `civitai_service`, `character_service`)
so `api/routes.py` and `api/nodes.py` stay ultra-thin.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import contextvars
import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PIL import Image

from ..domain import png_metadata, prompt_rules, style_rerank
from ..infra import config, lora_fs, vlm_client
from . import character_service, civitai_service, contact_sheet, index_service, memory_service

_MAX_ANALYSIS_CACHE_ENTRIES = 60


# ---------------------------------------------------------------------------
# Analysis SHA256 LRU Cache & UI Serialization
# ---------------------------------------------------------------------------

def _compute_match_cache_key(
    raw_bytes: bytes,
    *,
    base_model_id: str,
    custom_base_model: str,
    profile_name: str,
    disk_sig: str,
    enable_character_match: bool,
    slot_exclusive: bool = False,
    max_loras: int = 8,
    max_single_weight: float,
    max_total_weight: float,
    exclude_loras: str,
    coverage_threshold_mode: str,
    coverage_threshold: int,
    provider_id: str,
    thinking_mode: str,
    hd_precision_mode: bool = False,
    char_provider_id: str = "",
    include_prompt_reverse: bool = False,
    style_mode: str = "natural_en",
) -> str:
    img_hash = hashlib.sha256(raw_bytes).hexdigest()
    meta_str = json.dumps(
        {
            "v": config.PLUGIN_VERSION,
            "img": img_hash,
            "bm": base_model_id,
            "cbm": custom_base_model,
            "prof": profile_name,
            "dsig": disk_sig,
            "char": bool(enable_character_match),
            "slot": bool(slot_exclusive),
            "ml": int(max_loras),
            "msw": round(float(max_single_weight), 2),
            "mtw": round(float(max_total_weight), 2),
            "exc": str(exclude_loras or "").strip().lower(),
            "cm": coverage_threshold_mode,
            "ct": int(coverage_threshold),
            "prov": provider_id,
            "cprov": char_provider_id,
            "tm": thinking_mode,
            "hd": bool(hd_precision_mode),
            "rev": bool(include_prompt_reverse),
            "sm": style_mode if include_prompt_reverse else "",
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(meta_str.encode("utf-8")).hexdigest()[:32]


def _load_match_cache(cache_key: str) -> Optional[Dict[str, Any]]:
    try:
        p = config.get_analysis_cache_dir() / f"{cache_key}.json"
        if not p.is_file():
            return None
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not data.get("ok"):
            return None
        try:
            p.touch()
        except Exception:
            pass
        return data
    except Exception:
        return None


def _save_match_cache(cache_key: str, payload: Dict[str, Any]) -> None:
    try:
        if not isinstance(payload, dict) or not payload.get("ok") or payload.get("vlm_error"):
            return
        cdir = config.get_analysis_cache_dir()
        p = cdir / f"{cache_key}.json"
        tmp = p.with_suffix(".json.tmp")
        to_store = dict(payload)
        to_store["cached_at"] = int(time.time())
        tmp.write_text(json.dumps(to_store, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
        files = sorted(cdir.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)
        for old in files[_MAX_ANALYSIS_CACHE_ENTRIES:]:
            try:
                old.unlink()
            except Exception:
                pass
    except Exception:
        pass


def serialize_match_for_ui(res: Dict[str, Any]) -> Dict[str, Any]:
    """Serialize match result with safe preview paths for sidebar rendering."""
    out: Dict[str, Any] = {
        "ok": True,
        "profile_name": res.get("profile_name", ""),
        "base_model": res.get("base_model", "krea2"),
        "base_model_label": res.get("base_model_label", "Krea 2"),
        "base_model_mode": res.get("base_model_mode", "lora"),
        "slot_exclusive": False,
        "metadata_hit": bool(res.get("metadata_hit", False)),
        "local_coverage": int(res.get("local_coverage", 0)),
        "fit_score": float(res.get("fit_score", 0.0)),
        "coverage_policy": res.get("coverage_policy"),
        "needs_fallback": bool(res.get("needs_fallback", False)),
        "vlm_error": str(res.get("vlm_error") or ""),
        "trigger_prompt": res.get("trigger_prompt", ""),
        "style_analysis": res.get("style_analysis") or {},
        "review_pipeline": res.get("review_pipeline"),
        "nai_recipe": res.get("nai_recipe"),
        "report": res.get("report", ""),
        "matches": [],
        "top_candidates": [],
    }
    for key in ("matches", "top_candidates"):
        cleaned = []
        for item in res.get(key) or []:
            c = dict(item)
            prev_paths = c.pop("preview_paths", []) or []
            first_real = next((p for p in prev_paths if p and not str(p).startswith("<") and Path(p).is_file()), "")
            c["preview_path"] = first_real
            cleaned.append(c)
        out[key] = cleaned
    return out


# ---------------------------------------------------------------------------
# Online Visual Review + Multi-Base-Model Pipeline (Shared by Nodes & Routes)
# ---------------------------------------------------------------------------

def run_online_pipeline(
    reference_image: Image.Image,
    local_result: Dict[str, Any],
    civitai_base_model: str = "Krea 2",
    max_loras: int = 8,
    max_single_weight: float = 1.00,
    max_total_weight: float = 3.50,
    min_weight: float = 0.15,
    clip_weight_ratio: float = 0.6,
    slot_exclusive: bool = False,
    weight_scale: float = 1.0,
    provider_override: Optional[str] = None,
    manual_query: str = "",
    base_model: str = "",
    custom_base_model: str = "",
    coverage_threshold_mode: str = "manual",
    coverage_threshold: int = 100,
    hd_precision_mode: bool = True,
    defer_civitai: bool = False,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Primary Online-First Visual Review + Multi-Base-Model Output Pipeline:
      1) Manual English style keywords -> direct Civitai search (no VLM key needed).
      2) NAI (`nai_prompt` mode) -> direct NAI V4/V4.5 artist string + Danbooru style tags.
      3) Standard LoRA base models -> Few-Shot memory grounding + contact sheets injected into
         `domain.style_rerank.hybrid_rerank_local_with_vlm`.
      4) Civitai Top-5 fallback (immediate or deferred) + 5-way local dedup/recall.
    """
    updated_local = local_result
    vlm_meta: Dict[str, Any] = {}
    base_spec = config.resolve_base_model_spec(base_model or civitai_base_model, custom_base_model)
    civ_base = str(base_spec.get("civitai_base") or "All")
    civ_bases = list(base_spec.get("civitai_bases") or ([] if civ_base.lower() == "all" else [civ_base]))
    base_disp = str(base_spec.get("display_name") or civ_base)
    base_id = str(base_spec.get("id") or "krea2")

    # 1) Optional manual keyword override (works even without VLM API key!)
    manual_kws = [x.strip() for x in re.split(r"[,;\n]+", manual_query or "") if x.strip()]
    if manual_kws:
        civitai_res = civitai_service.search_and_rerank_civitai(
            reference_image,
            keywords=manual_kws[:4],
            base_model=civ_base,
            top_k=5,
            base_models_list=civ_bases,
            existing_local_matches=updated_local.get("matches") or [],
            provider_override=provider_override,
            use_vlm_rerank=False,
        )
        civitai_res["triggered"] = True
        civitai_res["base_model"] = base_disp
        civitai_res["search_links"] = style_rerank.build_platform_search_links(manual_kws[:4], base_spec)
        return updated_local, civitai_res

    # 2) NAI (NovelAI V4/V4.5) Direct Artist-String Mode
    if base_spec.get("mode") == "nai_prompt":
        try:
            updated_local = style_rerank.analyze_style_for_nai_vlm(
                reference_image,
                local_result,
                provider_override=provider_override,
            )
            return updated_local, {
                "ok": True,
                "triggered": False,
                "results": [],
                "report": "✨ 已生成 NAI (NovelAI V4/V4.5) 专属画师串与标签配方，无需挂载本地 LoRA。",
            }
        except Exception as e:
            vlm_warning = vlm_client._sanitize_error_msg(str(e))
            updated_local = dict(updated_local)
            updated_local["vlm_error"] = vlm_warning
            updated_local["report"] = (
                f"NAI 画师串生成失败：{vlm_warning}\n"
                f"请点右上角「⚙️ 设置」配置 DeepSeek / Gemini / Ollama 视觉模型 API。"
            )
            return updated_local, {
                "ok": False,
                "triggered": False,
                "results": [],
                "report": f"NAI 画师串生成失败：{vlm_warning}",
            }

    # 3) Standard LoRA Base Models: inject Few-Shot memory + contact-sheet services into domain rerank
    catalog = list(local_result.get("catalog_items") or local_result.get("top_candidates") or [])
    fewshot_cases: List[Dict[str, Any]] = []
    fewshot_block = ""
    constraints_block = ""
    sweetspots_map: Dict[str, Dict[str, Any]] = {}
    if catalog:
        cand_fns = [str(c.get("filename") or "") for c in catalog]
        try:
            fewshot_cases = memory_service.retrieve_fewshot_cases(reference_image, base_model=base_id, top_k=3)
            fewshot_block = memory_service.format_fewshot_prompt_block(fewshot_cases)
            constraints_block = memory_service.format_constraints_prompt_block(base_model=base_id, candidate_filenames=cand_fns)
            sweetspots_map = memory_service.compute_sweetspot_weights(base_id)
        except Exception:
            fewshot_cases = []
            fewshot_block = ""
            constraints_block = ""
            sweetspots_map = {}

    try:
        updated_local, vlm_meta = style_rerank.hybrid_rerank_local_with_vlm(
            reference_image,
            local_result,
            max_loras=max_loras,
            max_single_weight=max_single_weight,
            max_total_weight=max_total_weight,
            min_weight=min_weight,
            clip_weight_ratio=clip_weight_ratio,
            slot_exclusive=slot_exclusive,
            weight_scale=weight_scale,
            provider_override=provider_override,
            coverage_threshold_mode=coverage_threshold_mode,
            coverage_threshold=coverage_threshold,
            base_model_id=base_id,
            hd_precision_mode=hd_precision_mode,
            fewshot_block=fewshot_block,
            constraints_block=constraints_block,
            sweetspots_map=sweetspots_map,
            fewshot_count=len(fewshot_cases),
            detail_crop_fn=contact_sheet.extract_reference_detail_crop,
            hd_sheet_fn=contact_sheet.render_hd_candidate_sheet,
            tile_loader_fn=contact_sheet._load_multi_sample_tile_pil,
        )
    except Exception as e:
        vlm_warning = vlm_client._sanitize_error_msg(str(e))
        updated_local = dict(updated_local)
        updated_local["vlm_error"] = vlm_warning
        updated_local["report"] = (
            f"在线视觉审查未完成：{vlm_warning}\n"
            f"请点右上角「⚙️ 设置」配置 DeepSeek / Gemini / Ollama 视觉模型 API（或使用下方免 VLM 关键词直搜 C 站）。"
        )
        return updated_local, {
            "ok": False,
            "triggered": True,
            "results": [],
            "report": f"在线视觉审查失败：{vlm_warning}",
        }

    if not vlm_meta.get("need_civitai", False):
        pol = vlm_meta.get("coverage_policy") or {}
        pol_hint = f"（{pol['reason']}）" if pol.get("reason") else ""
        return updated_local, {
            "ok": True,
            "triggered": False,
            "style_prompt": vlm_meta.get("style_prompt", ""),
            "results": [],
            "report": f"【在线视觉审查通过 · {base_disp}】本地匹配覆盖度 {vlm_meta.get('local_coverage', 0)}%{pol_hint}，无需额外在线补货。"
                      + (f"\n辅助画风词：{vlm_meta['style_prompt']}" if vlm_meta.get("style_prompt") else ""),
        }

    # 4) Local coverage low or empty -> search Civitai Top 5 + multi-platform search links
    keywords = vlm_meta.get("keywords") or []
    style_prompt = vlm_meta.get("style_prompt") or ""
    extra_links = style_rerank.build_platform_search_links(keywords, base_spec)
    if not keywords:
        return updated_local, {
            "ok": True,
            "triggered": True,
            "base_model": base_disp,
            "style_prompt": style_prompt,
            "results": [],
            "search_links": extra_links,
            "report": f"本地暂无足够的 {base_disp} 风格 LoRA，可通过下方平台直链检索补充。",
        }

    if defer_civitai:
        return updated_local, {
            "ok": True,
            "triggered": True,
            "deferred": True,
            "base_model": base_disp,
            "keywords": keywords,
            "style_prompt": style_prompt,
            "results": [],
            "search_links": extra_links,
            "report": f"⚡ 本地结果已抢先呈现！正在后台异步检索 C 站「{base_disp}」精选榜单（不阻塞当前操作）...",
        }

    try:
        civitai_res = civitai_service.search_and_rerank_civitai(
            reference_image,
            keywords=keywords,
            base_model=civ_base,
            top_k=5,
            style_prompt=style_prompt,
            base_models_list=civ_bases,
            existing_local_matches=updated_local.get("matches") or [],
            provider_override=provider_override,
            use_vlm_rerank=True,
        )
        civitai_res["triggered"] = True
        civitai_res["base_model"] = base_disp
        civitai_res["search_links"] = extra_links
        if base_spec.get("extra_search_platforms"):
            civitai_res["platform_note"] = (
                f"已严格锁定「{base_disp}」底模检索（绝不混入 Krea 2 / SDXL / Illustrious 不兼容模型）；也可点下方 HuggingFace / LiblibAI 补充搜索。"
            )
        updated_local, civitai_res = civitai_service.reconcile_civitai_with_local_library(
            updated_local,
            civitai_res,
            max_loras=max_loras,
            max_single_weight=max_single_weight,
            max_total_weight=max_total_weight,
            clip_weight_ratio=clip_weight_ratio,
        )
        return updated_local, civitai_res
    except Exception as e:
        return updated_local, {
            "ok": False,
            "triggered": True,
            "base_model": base_disp,
            "style_prompt": style_prompt,
            "results": [],
            "search_links": extra_links,
            "report": f"【C 站检索异常】{vlm_client._sanitize_error_msg(str(e))}（仍可点下方 HuggingFace / LiblibAI / Civitai 链接直接搜索）",
        }


# ---------------------------------------------------------------------------
# Full Sidebar Match Orchestration (Extracted from HTTP Route Layer)
# ---------------------------------------------------------------------------

def execute_match_request(
    raw_bytes: bytes,
    ref_im: Image.Image,
    params: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Execute the complete sidebar `/refstyle/match` request synchronously (called via `asyncio.to_thread`):
      - Auto incremental index check
      - Same-image SHA256 LRU cache lookup
      - Optional ComfyUI PNG metadata exact restore
      - 2-way or 3-way concurrent execution (Style LoRAs + Character ID + Purified Prompt Reverse)
      - Trigger merging & character-segment highlight synchronization
      - Token accounting & LRU cache persistence
    """
    cfg_default = config.load_raw_config()
    base_model = str(
        params.get("base_model")
        or params.get("civitai_base_model")
        or cfg_default.get("default_base_model")
        or "krea2"
    ).strip()
    custom_base_model = str(
        params.get("custom_base_model")
        or cfg_default.get("default_custom_base_model")
        or ""
    ).strip()
    base_spec = config.resolve_base_model_spec(base_model, custom_base_model)
    configured_def_prof = str(cfg_default.get("default_profile") or "default_style").strip()
    explicit_profile = str(params.get("profile_name") or "").strip()
    profile_name = explicit_profile or config.default_profile_for_base_model(
        base_model, custom_base_model, configured_def_prof
    )
    max_loras = int(params.get("max_loras", 8))
    max_single_weight = float(params.get("max_single_weight", 1.00))
    max_total_weight = float(params.get("max_total_weight", 3.50))
    min_weight = float(params.get("min_weight", 0.15))
    clip_weight_ratio = float(params.get("clip_weight_ratio", 0.6))
    slot_exclusive = False
    weight_scale = float(params.get("weight_scale", 1.0))
    exclude_loras = str(params.get("exclude_loras") or "")
    civitai_base_model = str(base_spec.get("display_name") or base_spec.get("civitai_base") or "Krea 2").strip()
    char_base_arg = base_spec["id"] if base_spec["id"] != "custom" else base_spec["display_name"]
    provider_override = str(params.get("provider_override") or "").strip() or None
    manual_query = str(params.get("manual_query") or "").strip()
    read_png_metadata = bool(params.get("read_png_metadata", False))
    enable_character_match = bool(params.get("enable_character_match", True))
    force_refresh = bool(params.get("force_refresh", False))
    hd_precision_mode = bool(params.get("hd_precision_mode", True))
    defer_civitai = bool(params.get("defer_civitai", False))
    include_prompt_reverse = bool(params.get("include_prompt_reverse", False))
    rev_style_mode = str(params.get("style_mode") or base_spec.get("default_prompt_mode") or "natural_en").strip()
    rev_lora_first_purify = bool(params.get("lora_first_purify", True))
    rev_strip_outfit = bool(params.get("strip_outfit", False))
    rev_aspect_id = str(params.get("aspect_id") or "").strip()
    rev_framing_hint = str(params.get("framing_hint") or "").strip()
    rev_extra_instruction = str(params.get("extra_instruction") or "").strip()
    style_provider_eff = provider_override or str(cfg_default.get("style_provider_override") or "").strip() or None
    char_provider_eff = provider_override or str(cfg_default.get("character_provider_override") or "").strip() or None
    skip_civitai = bool(params.get("skip_civitai", False))
    coverage_threshold_mode = str(params.get("coverage_threshold_mode") or "manual").strip().lower()
    if coverage_threshold_mode not in ("auto", "manual"):
        coverage_threshold_mode = "manual"
    try:
        coverage_threshold = 0 if skip_civitai else max(0, min(100, int(params.get("coverage_threshold", 100))))
    except Exception:
        coverage_threshold = 0 if skip_civitai else 100

    tracker = vlm_client.TokenUsageTracker()
    tok = vlm_client.set_current_token_tracker(tracker)
    try:
        disk_sig = ""
        if base_spec.get("mode") != "nai_prompt":
            cfg = config.load_raw_config()
            def_sub = str(cfg.get("default_lora_subfolder") or "")
            def_exc = str(cfg.get("default_exclude_subfolders") or "")
            need_scan = lora_fs.has_disk_lora_changes(
                profile_name=profile_name,
                lora_subfolder=def_sub,
                exclude_subfolders=def_exc,
                base_model=base_model,
                custom_base_model=custom_base_model,
            )
            if need_scan:
                index_service.build_or_update_index(
                    profile_name=profile_name,
                    lora_subfolder=def_sub,
                    exclude_subfolders=def_exc,
                    force_rebuild=False,
                    base_model=base_model,
                    custom_base_model=custom_base_model,
                )
            disk_sig = str((lora_fs.load_index(profile_name) or {}).get("disk_sig") or "")

        cache_key = ""
        if not manual_query and not read_png_metadata:
            active_pid_eff = str(style_provider_eff or cfg_default.get("active_provider") or "deepseek")
            char_pid_eff = str(char_provider_eff or cfg_default.get("active_provider") or "deepseek")
            tm_eff = str(cfg_default.get("thinking_mode") or "high")
            cache_key = _compute_match_cache_key(
                raw_bytes,
                base_model_id=str(base_spec.get("id") or "krea2"),
                custom_base_model=custom_base_model,
                profile_name=profile_name,
                disk_sig=disk_sig,
                enable_character_match=enable_character_match,
                slot_exclusive=slot_exclusive,
                max_loras=max_loras,
                max_single_weight=max_single_weight,
                max_total_weight=max_total_weight,
                exclude_loras=exclude_loras,
                coverage_threshold_mode=coverage_threshold_mode,
                coverage_threshold=coverage_threshold,
                provider_id=active_pid_eff,
                thinking_mode=tm_eff,
                hd_precision_mode=hd_precision_mode,
                char_provider_id=char_pid_eff,
                include_prompt_reverse=include_prompt_reverse,
                style_mode=rev_style_mode,
            )
            if not force_refresh:
                cached_payload = _load_match_cache(cache_key)
                if cached_payload is not None:
                    cached_payload["cache_hit"] = True
                    cached_payload["token_usage"] = {
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                        "reasoning_tokens": 0,
                        "total_tokens": 0,
                        "calls": 0,
                        "cached": True,
                    }
                    return cached_payload

        if read_png_metadata and base_spec.get("mode") != "nai_prompt":
            meta_res = png_metadata.extract_comfyui_png_loras(raw_bytes, profile_name=profile_name)
            if meta_res is not None:
                meta_res["base_model"] = base_spec["id"]
                meta_res["base_model_label"] = base_spec["display_name"]
                meta_res["base_model_mode"] = base_spec["mode"]
                payload = serialize_match_for_ui(meta_res)
                payload["civitai"] = {
                    "ok": True,
                    "triggered": False,
                    "results": [],
                    "report": "⚡ 已从原图 ComfyUI PNG 元数据 100% 精准还原风格 LoRA 配方。",
                }
                if enable_character_match:
                    payload["character_match"] = character_service.identify_and_match_characters(
                        ref_im,
                        civitai_base_model=char_base_arg,
                        provider_override=provider_override,
                    )
                payload["token_usage"] = tracker.snapshot()
                return payload

        local_catalog = index_service.prepare_local_catalog(
            ref_im,
            profile_name=profile_name,
            slot_exclusive=slot_exclusive,
            exclude_loras=exclude_loras,
            base_model=base_model,
            custom_base_model=custom_base_model,
        )

        char_res: Optional[Dict[str, Any]] = None
        rev_res: Optional[Dict[str, Any]] = None
        want_char = bool(enable_character_match and not manual_query)
        want_rev = bool(include_prompt_reverse and not manual_query and base_spec.get("mode") != "nai_prompt")

        if want_char or want_rev:
            workers = 1 + (1 if want_char else 0) + (1 if want_rev else 0)
            with ThreadPoolExecutor(max_workers=workers) as pool:
                ctx_style = contextvars.copy_context()
                f_style = pool.submit(
                    ctx_style.run,
                    run_online_pipeline,
                    ref_im,
                    local_catalog,
                    civitai_base_model=civitai_base_model,
                    max_loras=max_loras,
                    max_single_weight=max_single_weight,
                    max_total_weight=max_total_weight,
                    min_weight=min_weight,
                    clip_weight_ratio=clip_weight_ratio,
                    slot_exclusive=slot_exclusive,
                    weight_scale=weight_scale,
                    provider_override=style_provider_eff,
                    manual_query=manual_query,
                    base_model=base_model,
                    custom_base_model=custom_base_model,
                    coverage_threshold_mode=coverage_threshold_mode,
                    coverage_threshold=coverage_threshold,
                    hd_precision_mode=hd_precision_mode,
                    defer_civitai=defer_civitai,
                )
                f_char = None
                if want_char:
                    ctx_char = contextvars.copy_context()
                    f_char = pool.submit(
                        ctx_char.run,
                        character_service.identify_and_match_characters,
                        ref_im,
                        civitai_base_model=char_base_arg,
                        provider_override=char_provider_eff,
                        hd_precision_mode=hd_precision_mode,
                    )
                f_rev = None
                if want_rev:
                    ctx_rev = contextvars.copy_context()
                    f_rev = pool.submit(
                        ctx_rev.run,
                        prompt_rules.reverse_prompt_from_image,
                        ref_im,
                        style_mode=rev_style_mode,
                        reverse_scope="full",
                        triggers="",
                        extra_instruction=rev_extra_instruction,
                        provider_override=style_provider_eff,
                        base_model=base_model,
                        custom_base_model=custom_base_model,
                        lora_first_purify=rev_lora_first_purify,
                        strip_outfit=rev_strip_outfit,
                        aspect_id=rev_aspect_id,
                        framing_hint=rev_framing_hint,
                    )
                local_res, civitai_res = f_style.result()
                if f_char is not None:
                    char_res = f_char.result()
                if f_rev is not None:
                    try:
                        rev_res = f_rev.result()
                    except Exception as re_err:
                        rev_res = {"ok": False, "error": str(re_err)}
        else:
            local_res, civitai_res = run_online_pipeline(
                ref_im,
                local_catalog,
                civitai_base_model=civitai_base_model,
                max_loras=max_loras,
                max_single_weight=max_single_weight,
                max_total_weight=max_total_weight,
                min_weight=min_weight,
                clip_weight_ratio=clip_weight_ratio,
                slot_exclusive=slot_exclusive,
                weight_scale=weight_scale,
                provider_override=style_provider_eff,
                manual_query=manual_query,
                base_model=base_model,
                custom_base_model=custom_base_model,
                coverage_threshold_mode=coverage_threshold_mode,
                coverage_threshold=coverage_threshold,
                hd_precision_mode=hd_precision_mode,
                defer_civitai=defer_civitai,
            )

        if rev_res and rev_res.get("ok") and rev_res.get("prompt"):
            trigs = str(local_res.get("trigger_prompt") or "").strip()
            raw_segs = rev_res.get("prompt_segments") if isinstance(rev_res.get("prompt_segments"), list) else []
            p_txt = str(rev_res["prompt"]).strip()
            if rev_lora_first_purify and (local_res.get("matches") or []):
                if raw_segs:
                    marked = "".join(
                        f"[[CHAR]]{s.get('text', '')}[[/CHAR]]" if s.get("is_char") else str(s.get("text", ""))
                        for s in raw_segs
                    )
                    p_txt, raw_segs, c_spans, span_src, hits = prompt_rules.parse_and_purify_character_segments(
                        marked,
                        triggers=trigs,
                        style_mode=rev_style_mode,
                        purify=True,
                        allow_char_spans=True,
                    )
                    rev_res["prompt_segments"] = raw_segs
                    rev_res["character_spans"] = c_spans
                    rev_res["char_span_source"] = span_src
                    rev_res["purified_medium"] = True
                    rev_res["stripped_medium_hits"] = int(rev_res.get("stripped_medium_hits") or 0) + hits
                else:
                    p_txt, hits = prompt_rules.purify_prompt_for_loras(p_txt, triggers=trigs, style_mode=rev_style_mode)
                    rev_res["purified_medium"] = True
                    rev_res["stripped_medium_hits"] = int(rev_res.get("stripped_medium_hits") or 0) + hits
            if trigs:
                to_add = [t.strip() for t in trigs.split(",") if t.strip() and t.strip().lower() not in p_txt.lower()]
                if to_add:
                    prefix = f"{', '.join(to_add)}, "
                    p_txt = f"{prefix}{p_txt}"
                    if isinstance(rev_res.get("prompt_segments"), list) and rev_res["prompt_segments"]:
                        rev_res["prompt_segments"] = prompt_rules._merge_adjacent_segments(
                            [{"text": prefix, "is_char": False}] + list(rev_res["prompt_segments"])
                        )
            rev_res["prompt"] = p_txt

        payload = serialize_match_for_ui(local_res)
        payload["civitai"] = civitai_res
        if char_res is not None:
            payload["character_match"] = char_res
        if rev_res is not None:
            payload["reversed_prompt_result"] = rev_res
        payload["cache_hit"] = False
        payload["cache_key"] = cache_key
        payload["token_usage"] = tracker.snapshot()
        if cache_key and not payload.get("vlm_error"):
            _save_match_cache(cache_key, payload)
        return payload
    finally:
        vlm_client.reset_current_token_tracker(tok)


def execute_deferred_civitai_request(
    ref_im: Image.Image,
    *,
    keywords: Sequence[str],
    existing_local_matches: Sequence[Dict[str, Any]],
    profile_name: str = "default_style",
    base_model: str = "krea2",
    custom_base_model: str = "",
    style_prompt: str = "",
    max_loras: int = 8,
    max_single_weight: float = 1.00,
    max_total_weight: float = 3.50,
    clip_weight_ratio: float = 0.6,
    provider_override: Optional[str] = None,
    cache_key: str = "",
) -> Dict[str, Any]:
    """Run deferred Civitai ranking + recall and patch the SHA256 match cache entry if present."""
    tracker = vlm_client.TokenUsageTracker()
    tok = vlm_client.set_current_token_tracker(tracker)
    try:
        reconciled_local, civ_res = civitai_service.run_deferred_civitai_search(
            ref_im,
            keywords=keywords,
            existing_local_matches=existing_local_matches,
            profile_name=profile_name,
            base_model=base_model,
            custom_base_model=custom_base_model,
            style_prompt=style_prompt,
            max_loras=max_loras,
            max_single_weight=max_single_weight,
            max_total_weight=max_total_weight,
            clip_weight_ratio=clip_weight_ratio,
            provider_override=provider_override,
        )
        updated_matches = serialize_match_for_ui(reconciled_local).get("matches") or []
        if cache_key and len(cache_key) >= 16:
            try:
                cached = _load_match_cache(cache_key)
                if cached is not None:
                    cached["civitai"] = civ_res
                    if civ_res.get("recalled_local_names") and updated_matches:
                        cached["matches"] = updated_matches
                    _save_match_cache(cache_key, cached)
            except Exception:
                pass
        return {
            "ok": True,
            "civitai": civ_res,
            "updated_matches": updated_matches,
            "recalled_local_names": civ_res.get("recalled_local_names") or [],
            "token_usage": tracker.snapshot(),
        }
    finally:
        vlm_client.reset_current_token_tracker(tok)
