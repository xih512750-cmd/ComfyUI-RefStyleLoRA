"""
Thin ComfyUI PromptServer HTTP API Routes for ComfyUI-RefStyleLoRA (Online-First v2).

API adapter layer: strictly handles HTTP validation, loopback security guards,
preview path whitelisting, and `asyncio.to_thread` delegation to `services/*`,
`domain/*`, and `infra/*`.

Security Enforcements:
1. All config read/write/test/download/memory-write/update/self-check endpoints enforce
   `config.is_loopback_remote(request.remote)` (HTTP 403 for non-localhost unless allowed).
2. GET /refstyle/config NEVER returns plaintext API keys — only `has_key` & `key_masked`.
3. GET /refstyle/preview strictly confines file serving inside whitelisted directories.
"""

from __future__ import annotations

import asyncio
import base64
import io
import re
from pathlib import Path
from typing import Any, Dict, Optional

from aiohttp import web
from PIL import Image

from ..domain import prompt_rules, style_rerank
from ..infra import config, lora_fs, updater, vlm_client
from ..services import (
    character_service,
    civitai_service,
    index_service,
    match_pipeline,
    memory_service,
    refine_service,
    self_check,
)

_ROUTES_REGISTERED = False
_BUILD_PROVENANCE_B64 = config._BUILD_PROVENANCE_B64
_BUILD_PROVENANCE_ID = config._BUILD_PROVENANCE_ID


def _json_err(message: str, status: int = 400) -> web.Response:
    safe_msg = vlm_client._sanitize_error_msg(message)
    return web.json_response({"ok": False, "error": safe_msg}, status=status)


def _check_loopback(request: web.Request) -> Optional[web.Response]:
    if not config.is_loopback_remote(request.remote):
        return _json_err(
            "安全策略拦截：非本机回环地址禁止读取或修改 API 配置（如需远程配置请设置环境变量 REFSTYLE_ALLOW_REMOTE_CONFIG=1）。",
            status=403,
        )
    return None


def _is_safe_lora_preview_path(target: Path) -> bool:
    try:
        resolved = target.resolve(strict=True)
    except Exception:
        return False
    if resolved.suffix.lower() not in lora_fs.IMAGE_EXTS:
        return False
    for root in lora_fs.get_allowed_preview_roots():
        try:
            resolved.relative_to(root.resolve())
            return True
        except Exception:
            continue
    return False


def _decode_b64_pil(raw_b64: str) -> Image.Image:
    s = str(raw_b64 or "").strip()
    if "base64," in s:
        s = s.split("base64,", 1)[1]
    return Image.open(io.BytesIO(base64.b64decode(s))).convert("RGB")


def _is_provider_entry_ready(p: Dict[str, Any]) -> bool:
    if not isinstance(p, dict):
        return False
    proto = str(p.get("protocol") or "openai").strip().lower()
    api_base_low = str(p.get("api_base") or "").strip().lower()
    is_local_ep = any(h in api_base_low for h in ("127.0.0.1", "localhost", "0.0.0.0", "[::1]"))
    has_base_and_model = bool(api_base_low) and bool(str(p.get("model") or "").strip())
    if proto == "ollama":
        return bool(api_base_low)
    if is_local_ep and has_base_and_model:
        return True
    return bool(p.get("has_key", False)) and has_base_and_model


async def handle_status(request: web.Request) -> web.Response:
    try:
        cfg_safe = config.get_sanitized_config()
        active_pid = cfg_safe.get("active_provider", "deepseek")
        style_pid = str(cfg_safe.get("style_provider_override") or "").strip()
        providers = cfg_safe.get("providers") or {}
        active_p = providers.get(active_pid) or {}
        style_p = providers.get(style_pid) or {} if style_pid else {}
        active_ready = _is_provider_entry_ready(active_p)
        style_ready = _is_provider_entry_ready(style_p) if style_pid else False
        provider_ready = active_ready or style_ready
        eff_pid = style_pid if (style_ready and not active_ready) else active_pid
        eff_p = style_p if (style_ready and not active_ready) else active_p
        return web.json_response(
            {
                "ok": True,
                "version": config.PLUGIN_VERSION,
                "online_only": True,
                "features": [
                    "guided_4step_workbench",
                    "one_click_self_update",
                    "free_mix_no_slot_lock",
                    "character_span_highlight",
                    "civitai_1click_install",
                    "visual_diff_refine",
                    "analysis_hash_cache",
                    "prompt_lora_purifier",
                    "local_lmstudio_preset",
                    "native_gemini_rest",
                    "fewshot_memory",
                    "always_hd_precision",
                    "permanent_100_civitai_compare",
                    "dual_provider_routing",
                    "env_self_check",
                    "minimal_workflows",
                    "qa_civitai_gap_search",
                    "concurrent_3way_match",
                    "async_civitai_nonblocking",
                    "negative_prompt_wiring",
                    "auto_refine_loop",
                    "history_snapshot_stack",
                    "pitfall_sweetspot_memory",
                    "lora_conflict_audit",
                ],
                "memory_summary": {
                    k: v for k, v in memory_service.list_memory_summary().items() if k != "items"
                },
                "has_companion_refdirector": (config.PLUGIN_DIR.parent / "ComfyUI-RefDirector").is_dir(),
                "dual_provider": {
                    "style_provider_override": style_pid,
                    "character_provider_override": str(cfg_safe.get("character_provider_override") or ""),
                },
                "provider_status": {
                    "active_provider": eff_pid,
                    "label": eff_p.get("label", eff_pid),
                    "model": eff_p.get("model", ""),
                    "protocol": eff_p.get("protocol", "openai"),
                    "has_key": bool(eff_p.get("has_key", False)),
                    "ready": provider_ready,
                    "thinking_mode": cfg_safe.get("thinking_mode", "high"),
                },
                "catalog_linkage": lora_fs.get_catalog_linkage_status(),
                "profiles": lora_fs.list_profiles(),
                "base_models": style_rerank.CIVITAI_BASE_MODELS,
                "base_model_presets": config.BASE_MODEL_PRESETS,
                "defaults": {
                    "base_model": cfg_safe.get("default_base_model", "krea2"),
                    "custom_base_model": cfg_safe.get("default_custom_base_model", ""),
                    "profile_name": cfg_safe.get("default_profile", "default_style"),
                    "lora_subfolder": cfg_safe.get("default_lora_subfolder", ""),
                    "exclude_subfolders": cfg_safe.get("default_exclude_subfolders", ""),
                    "active_provider": active_pid,
                    "thinking_mode": cfg_safe.get("thinking_mode", "high"),
                },
                "is_loopback": config.is_loopback_remote(request.remote),
            },
            headers={"X-RefStyle-Build": _BUILD_PROVENANCE_ID},
        )
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_get_config(request: web.Request) -> web.Response:
    blocked = _check_loopback(request)
    if blocked is not None:
        return blocked
    try:
        return web.json_response({"ok": True, "config": config.get_sanitized_config()})
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_post_config(request: web.Request) -> web.Response:
    blocked = _check_loopback(request)
    if blocked is not None:
        return blocked
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return _json_err("请求体必须是 JSON 对象")
        updated = config.save_user_config_patch(body)
        return web.json_response({"ok": True, "config": updated})
    except ValueError as ve:
        return _json_err(str(ve), status=400)
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_test_api(request: web.Request) -> web.Response:
    blocked = _check_loopback(request)
    if blocked is not None:
        return blocked
    override_config: Optional[Dict[str, Any]] = None
    try:
        body = await request.json()
        provider = str((body or {}).get("provider") or "").strip() or None
        if isinstance((body or {}).get("override_config"), dict):
            override_config = body["override_config"]
    except Exception:
        provider = None
    res = await asyncio.to_thread(vlm_client.test_vlm_connection, provider, override_config)
    return web.json_response(res)


async def handle_index(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            body = {}
    except Exception:
        body = {}

    cfg = config.load_raw_config()
    base_model = str(body.get("base_model") or cfg.get("default_base_model") or "krea2").strip()
    custom_base_model = str(body.get("custom_base_model") or cfg.get("default_custom_base_model") or "").strip()
    configured_def_prof = str(cfg.get("default_profile") or "default_style").strip()
    explicit_profile = str(body.get("profile_name") or "").strip()
    profile_name = explicit_profile or config.default_profile_for_base_model(
        base_model, custom_base_model, configured_def_prof
    )
    lora_subfolder = str(body.get("lora_subfolder") if "lora_subfolder" in body else cfg.get("default_lora_subfolder") or "").strip()
    exclude_subfolders = str(body.get("exclude_subfolders") if "exclude_subfolders" in body else cfg.get("default_exclude_subfolders") or "").strip()
    force_rebuild = bool(body.get("force_rebuild", False))
    fetch_remote_thumbs = bool(body.get("fetch_remote_thumbs", False))

    try:
        res = await asyncio.to_thread(
            index_service.build_or_update_index,
            profile_name=profile_name,
            lora_subfolder=lora_subfolder,
            exclude_subfolders=exclude_subfolders,
            force_rebuild=force_rebuild,
            fetch_remote_thumbs=fetch_remote_thumbs,
            base_model=base_model,
            custom_base_model=custom_base_model,
        )
        res["ok"] = True
        res["profiles"] = lora_fs.list_profiles()
        return web.json_response(res)
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_match(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return _json_err("请求体必须是 JSON 对象")
    except Exception:
        return _json_err("无效的 JSON 请求体")

    img_b64 = str(body.get("image_b64") or "").strip()
    if not img_b64:
        return _json_err("请先拖入、选择或粘贴一张参考图。")
    if "base64," in img_b64:
        img_b64 = img_b64.split("base64,", 1)[1]
    try:
        raw_bytes = base64.b64decode(img_b64)
        ref_im = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    except Exception as e:
        return _json_err(f"参考图解码失败：{e}")

    try:
        result = await asyncio.to_thread(match_pipeline.execute_match_request, raw_bytes, ref_im, body)
        return web.json_response(result)
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_prompt_reverse(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return _json_err("请求体必须是 JSON 对象")
    except Exception:
        return _json_err("无效的 JSON 请求体")

    img_b64 = str(body.get("image_b64") or "").strip()
    if not img_b64:
        return _json_err("请先在上方拖入、选择或粘贴一张参考图再反推提示词。")
    try:
        ref_im = _decode_b64_pil(img_b64)
    except Exception as e:
        return _json_err(f"参考图解码失败：{e}")

    cfg_rev = config.load_raw_config()
    provider_override = str(body.get("provider_override") or "").strip() or str(cfg_rev.get("style_provider_override") or "").strip() or None

    def _run_rev() -> Dict[str, Any]:
        tracker = vlm_client.TokenUsageTracker()
        tok = vlm_client.set_current_token_tracker(tracker)
        try:
            r = prompt_rules.reverse_prompt_from_image(
                ref_im,
                style_mode=str(body.get("style_mode") or "natural_en").strip(),
                reverse_scope=str(body.get("reverse_scope") or "full").strip(),
                triggers=str(body.get("triggers") or "").strip(),
                extra_instruction=str(body.get("extra_instruction") or "").strip(),
                provider_override=provider_override,
                base_model=str(body.get("base_model") or "").strip(),
                custom_base_model=str(body.get("custom_base_model") or "").strip(),
                lora_first_purify=bool(body.get("lora_first_purify", False)),
                strip_outfit=bool(body.get("strip_outfit", False)),
                aspect_id=str(body.get("aspect_id") or "").strip(),
                framing_hint=str(body.get("framing_hint") or "").strip(),
                mark_character_spans=bool(body.get("mark_character_spans", True)),
            )
            r["token_usage"] = tracker.snapshot()
            return r
        finally:
            vlm_client.reset_current_token_tracker(tok)

    return web.json_response(await asyncio.to_thread(_run_rev))


async def handle_prompt_optimize(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return _json_err("请求体必须是 JSON 对象")
    except Exception:
        return _json_err("无效的 JSON 请求体")

    cfg_opt = config.load_raw_config()
    provider_override = str(body.get("provider_override") or "").strip() or str(cfg_opt.get("style_provider_override") or "").strip() or None

    ref_im: Optional[Image.Image] = None
    img_b64 = str(body.get("image_b64") or "").strip()
    if img_b64:
        try:
            ref_im = _decode_b64_pil(img_b64)
        except Exception:
            ref_im = None

    def _run_opt() -> Dict[str, Any]:
        tracker = vlm_client.TokenUsageTracker()
        tok = vlm_client.set_current_token_tracker(tracker)
        try:
            r = prompt_rules.optimize_prompt(
                str(body.get("draft_prompt") or "").strip(),
                action=str(body.get("action") or "enhance").strip(),
                style_mode=str(body.get("style_mode") or "natural_en").strip(),
                reference_image=ref_im,
                triggers=str(body.get("triggers") or "").strip(),
                user_instruction=str(body.get("user_instruction") or "").strip(),
                provider_override=provider_override,
                base_model=str(body.get("base_model") or "").strip(),
                custom_base_model=str(body.get("custom_base_model") or "").strip(),
                lora_first_purify=bool(body.get("lora_first_purify", False)),
                strip_outfit=bool(body.get("strip_outfit", False)),
                aspect_id=str(body.get("aspect_id") or "").strip(),
                framing_hint=str(body.get("framing_hint") or "").strip(),
            )
            r["token_usage"] = tracker.snapshot()
            return r
        finally:
            vlm_client.reset_current_token_tracker(tok)

    return web.json_response(await asyncio.to_thread(_run_opt))


async def handle_lora_conflict_audit(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return _json_err("请求体必须是 JSON 对象")
    except Exception:
        return _json_err("无效的 JSON 请求体")

    res = prompt_rules.audit_lora_conflicts(
        body.get("active_loras") if isinstance(body.get("active_loras"), list) else [],
        gen_mode=str(body.get("gen_mode") or "replicate").strip(),
        mood_override=str(body.get("mood_override") or "auto").strip(),
        strip_outfit=bool(body.get("strip_outfit", False)),
        has_custom_outfit=bool(body.get("has_custom_outfit", False)),
        fine_expression=bool(body.get("fine_expression", True)),
        lore_hint=str(body.get("lore_hint") or "").strip(),
        max_total_style_weight=float(body.get("max_total_style_weight", 3.50) or 3.50),
    )
    return web.json_response(res)


async def handle_character_lookup(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return _json_err("请求体必须是 JSON 对象")
    except Exception:
        return _json_err("无效的 JSON 请求体")

    query = str(body.get("query") or "").strip()
    if not query:
        return _json_err("请输入角色名（如：妄想天使、知更鸟、守岸人）。")
    base_model = str(body.get("base_model") or body.get("civitai_base_model") or "Krea 2").strip()
    custom_base_model = str(body.get("custom_base_model") or "").strip()
    base_spec = config.resolve_base_model_spec(base_model, custom_base_model)
    char_base_arg = base_spec["id"] if base_spec["id"] != "custom" else base_spec["display_name"]
    force_civitai = bool(body.get("force_civitai", False))
    provider_override = str(body.get("provider_override") or "").strip() or None

    def _run_char() -> Dict[str, Any]:
        tracker = vlm_client.TokenUsageTracker()
        tok = vlm_client.set_current_token_tracker(tracker)
        try:
            r = character_service.lookup_character_by_name(
                query,
                civitai_base_model=char_base_arg,
                provider_override=provider_override,
                force_civitai=force_civitai,
            )
            r["token_usage"] = tracker.snapshot()
            return r
        finally:
            vlm_client.reset_current_token_tracker(tok)

    return web.json_response(await asyncio.to_thread(_run_char))


async def handle_enrich_notes(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            body = {}
    except Exception:
        body = {}

    cfg = config.load_raw_config()
    base_model = str(body.get("base_model") or cfg.get("default_base_model") or "krea2").strip()
    custom_base_model = str(body.get("custom_base_model") or cfg.get("default_custom_base_model") or "").strip()
    configured_def_prof = str(cfg.get("default_profile") or "default_style").strip()
    explicit_profile = str(body.get("profile_name") or "").strip()
    profile_name = explicit_profile or config.default_profile_for_base_model(
        base_model, custom_base_model, configured_def_prof
    )
    overwrite_existing = bool(body.get("overwrite_existing", False))
    provider_override = str(body.get("provider_override") or "").strip() or str(cfg.get("style_provider_override") or "").strip() or None

    def _run_enrich() -> Dict[str, Any]:
        tracker = vlm_client.TokenUsageTracker()
        tok = vlm_client.set_current_token_tracker(tracker)
        try:
            r = index_service.enrich_profile_style_notes(
                profile_name=profile_name,
                base_model=base_model,
                custom_base_model=custom_base_model,
                overwrite_existing=overwrite_existing,
                provider_override=provider_override,
            )
            r["profiles"] = lora_fs.list_profiles()
            r["token_usage"] = tracker.snapshot()
            return r
        finally:
            vlm_client.reset_current_token_tracker(tok)

    try:
        return web.json_response(await asyncio.to_thread(_run_enrich))
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_download_lora(request: web.Request) -> web.Response:
    blocked = _check_loopback(request)
    if blocked is not None:
        return blocked
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return _json_err("请求体必须是 JSON 对象")
    except Exception:
        return _json_err("无效的 JSON 请求体")

    def _run_dl() -> Dict[str, Any]:
        tracker = vlm_client.TokenUsageTracker()
        tok = vlm_client.set_current_token_tracker(tracker)
        try:
            r = civitai_service.download_and_install_civitai_lora(
                download_url=str(body.get("download_url") or ""),
                version_id=int(body.get("version_id") or 0),
                model_id=int(body.get("model_id") or 0),
                name=str(body.get("name") or ""),
                filename=str(body.get("filename") or ""),
                civitai_base_model=str(body.get("civitai_base_model") or ""),
                trained_words=body.get("trained_words") or [],
                preview_b64=str(body.get("preview_b64") or ""),
                preview_url=str(body.get("preview_url") or ""),
                civitai_url=str(body.get("civitai_url") or ""),
                category=str(body.get("category") or "style"),
                profile_name=str(body.get("profile_name") or ""),
                base_model=str(body.get("base_model") or "krea2"),
                custom_base_model=str(body.get("custom_base_model") or ""),
                target_subdir=str(body.get("target_subdir") or ""),
                auto_enrich_note=bool(body.get("auto_enrich_note", True)),
                provider_override=str(body.get("provider_override") or "").strip() or None,
            )
            r["profiles"] = lora_fs.list_profiles()
            r["token_usage"] = tracker.snapshot()
            return r
        finally:
            vlm_client.reset_current_token_tracker(tok)

    try:
        return web.json_response(await asyncio.to_thread(_run_dl))
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_download_status(request: web.Request) -> web.Response:
    blocked = _check_loopback(request)
    if blocked is not None:
        return blocked
    vid = request.query.get("version_id", "").strip()
    return web.json_response(civitai_service.get_download_progress(vid))


async def handle_refine_diff(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return _json_err("请求体必须是 JSON 对象")
    except Exception:
        return _json_err("无效的 JSON 请求体")

    ref_b64 = str(body.get("ref_image_b64") or "").strip()
    gen_b64 = str(body.get("gen_image_b64") or "").strip()
    if not ref_b64:
        return _json_err("请先在上方放入目标参考图。")
    if not gen_b64:
        return _json_err("请先抓取或拖入刚生成的成图。")
    try:
        ref_im = _decode_b64_pil(ref_b64)
        gen_im = _decode_b64_pil(gen_b64)
    except Exception as e:
        return _json_err(f"图像解码失败：{e}")

    cfg_ref = config.load_raw_config()
    provider_override = str(body.get("provider_override") or "").strip() or str(cfg_ref.get("style_provider_override") or "").strip() or None

    def _run_refine() -> Dict[str, Any]:
        tracker = vlm_client.TokenUsageTracker()
        tok = vlm_client.set_current_token_tracker(tracker)
        try:
            r = refine_service.visual_diff_refine(
                ref_im,
                gen_im,
                current_loras=body.get("current_loras") if isinstance(body.get("current_loras"), list) else [],
                current_prompt=str(body.get("current_prompt") or ""),
                profile_name=str(body.get("profile_name") or "").strip(),
                base_model=str(body.get("base_model") or "krea2").strip(),
                custom_base_model=str(body.get("custom_base_model") or "").strip(),
                style_mode=str(body.get("style_mode") or "natural_en").strip(),
                user_feedback=str(body.get("user_feedback") or "").strip(),
                max_single_weight=float(body.get("max_single_weight", 1.00)),
                max_total_weight=float(body.get("max_total_weight", 3.50)),
                provider_override=provider_override,
                search_civitai_on_gap=bool(body.get("search_civitai_on_gap", True)),
            )
            r["token_usage"] = tracker.snapshot()
            return r
        finally:
            vlm_client.reset_current_token_tracker(tok)

    try:
        return web.json_response(await asyncio.to_thread(_run_refine))
    except Exception as e:
        print(f"[RefStyleLoRA] /refstyle/refine_diff error: {vlm_client._sanitize_error_msg(str(e))}")
        return _json_err(str(e), status=500)


async def handle_civitai_search_async(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return _json_err("请求体必须是 JSON 对象")
    except Exception:
        return _json_err("无效的 JSON 请求体")

    img_b64 = str(body.get("image_b64") or "").strip()
    if not img_b64:
        return _json_err("缺少参考图数据。")
    try:
        ref_im = _decode_b64_pil(img_b64)
    except Exception as e:
        return _json_err(f"图像解码失败：{e}")

    cfg_civ = config.load_raw_config()
    provider_override = str(body.get("provider_override") or "").strip() or str(cfg_civ.get("style_provider_override") or "").strip() or None
    cache_key = re.sub(r"[^a-f0-9]", "", str(body.get("cache_key") or "").strip().lower())[:32]

    try:
        res = await asyncio.to_thread(
            match_pipeline.execute_deferred_civitai_request,
            ref_im,
            keywords=body.get("keywords") if isinstance(body.get("keywords"), list) else [],
            existing_local_matches=body.get("existing_local_matches") if isinstance(body.get("existing_local_matches"), list) else [],
            profile_name=str(body.get("profile_name") or "default_style").strip(),
            base_model=str(body.get("base_model") or "krea2").strip(),
            custom_base_model=str(body.get("custom_base_model") or "").strip(),
            style_prompt=str(body.get("style_prompt") or "").strip(),
            max_loras=int(body.get("max_loras", 8)),
            max_single_weight=float(body.get("max_single_weight", 1.00)),
            max_total_weight=float(body.get("max_total_weight", 3.50)),
            clip_weight_ratio=float(body.get("clip_weight_ratio", 0.6)),
            provider_override=provider_override,
            cache_key=cache_key,
        )
        return web.json_response(res)
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_memory_constraints(request: web.Request) -> web.Response:
    bm = str(request.query.get("base_model") or "krea2").strip()
    try:
        return web.json_response(await asyncio.to_thread(memory_service.get_memory_constraints, bm))
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_memory_flag_pitfall(request: web.Request) -> web.Response:
    blocked = _check_loopback(request)
    if blocked is not None:
        return blocked
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return _json_err("请求体必须是 JSON 对象")
    except Exception:
        return _json_err("无效的 JSON 请求体")
    res = await asyncio.to_thread(
        memory_service.flag_lora_pitfall,
        str(body.get("lora_filename") or ""),
        display_name=str(body.get("display_name") or ""),
        base_model=str(body.get("base_model") or "krea2"),
        reason=str(body.get("reason") or ""),
        conflict_with=str(body.get("conflict_with") or ""),
        style_context=str(body.get("style_context") or ""),
        max_safe_weight=float(body.get("max_safe_weight") or 0.0),
    )
    if not res.get("ok"):
        return _json_err(res.get("error") or "记录避坑失败", status=400)
    return web.json_response(res)


async def handle_memory_delete_pitfall(request: web.Request) -> web.Response:
    blocked = _check_loopback(request)
    if blocked is not None:
        return blocked
    pid = str(request.match_info.get("pitfall_id") or "").strip()
    res = await asyncio.to_thread(memory_service.delete_lora_pitfall, pid)
    if not res.get("ok"):
        return _json_err(res.get("error") or "删除避坑失败", status=404)
    return web.json_response(res)


async def handle_memory_list(request: web.Request) -> web.Response:
    try:
        return web.json_response(memory_service.list_memory_summary())
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_memory_save(request: web.Request) -> web.Response:
    blocked = _check_loopback(request)
    if blocked is not None:
        return blocked
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return _json_err("请求体必须是 JSON 对象")
    except Exception:
        return _json_err("无效的 JSON 请求体")
    res = await asyncio.to_thread(
        memory_service.save_verified_recipe,
        str(body.get("image_b64") or ""),
        body.get("loras") if isinstance(body.get("loras"), list) else [],
        base_model=str(body.get("base_model") or "krea2"),
        title=str(body.get("title") or ""),
        style_summary=str(body.get("style_summary") or ""),
        source=str(body.get("source") or "manual"),
    )
    if not res.get("ok"):
        return _json_err(res.get("error") or "保存失败", status=400)
    return web.json_response(res)


async def handle_memory_delete(request: web.Request) -> web.Response:
    blocked = _check_loopback(request)
    if blocked is not None:
        return blocked
    mem_id = str(request.match_info.get("mem_id") or "").strip()
    res = await asyncio.to_thread(memory_service.delete_verified_recipe, mem_id)
    if not res.get("ok"):
        return _json_err(res.get("error") or "删除失败", status=404)
    return web.json_response(res)


async def handle_self_check(request: web.Request) -> web.Response:
    blocked = _check_loopback(request)
    if blocked is not None:
        return blocked
    raw_net = str(request.query.get("network", "1")).strip().lower()
    check_net = raw_net not in ("0", "false", "no")
    try:
        res = await asyncio.to_thread(self_check.run_environment_self_check, check_net)
        return web.json_response(res)
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_check_update(request: web.Request) -> web.Response:
    force = str(request.query.get("force", "")).strip().lower() in ("1", "true", "yes")
    res = await asyncio.to_thread(updater.check_github_update_sync, force)
    return web.json_response(res)


async def handle_apply_update(request: web.Request) -> web.Response:
    blocked = _check_loopback(request)
    if blocked is not None:
        return blocked
    try:
        body = await request.json()
    except Exception:
        body = {}
    force = bool((body or {}).get("force", False))
    res = await asyncio.to_thread(updater.apply_github_update_sync, force)
    return web.json_response(res, status=200 if res.get("ok") else 400)


async def handle_preview(request: web.Request) -> web.Response:
    raw_path = request.query.get("path", "").strip()
    if not raw_path:
        return web.Response(status=400, text="missing path")
    target = Path(raw_path)
    if not _is_safe_lora_preview_path(target):
        return web.Response(status=403, text="forbidden preview path")
    return web.FileResponse(path=target)


def register_routes() -> bool:
    """Attach HTTP routes to ComfyUI PromptServer if running inside ComfyUI."""
    global _ROUTES_REGISTERED
    if _ROUTES_REGISTERED:
        return True
    try:
        from server import PromptServer  # type: ignore

        ps = getattr(PromptServer, "instance", None)
        if ps is None or getattr(ps, "routes", None) is None:
            return False
        routes = ps.routes
        routes.get("/refstyle/status")(handle_status)
        routes.get("/refstyle/config")(handle_get_config)
        routes.post("/refstyle/config")(handle_post_config)
        routes.post("/refstyle/test_api")(handle_test_api)
        routes.post("/refstyle/index")(handle_index)
        routes.post("/refstyle/enrich_notes")(handle_enrich_notes)
        routes.post("/refstyle/download_lora")(handle_download_lora)
        routes.get("/refstyle/download_status")(handle_download_status)
        routes.post("/refstyle/refine_diff")(handle_refine_diff)
        routes.post("/refstyle/match")(handle_match)
        routes.post("/refstyle/civitai_search_async")(handle_civitai_search_async)
        routes.post("/refstyle/prompt_reverse")(handle_prompt_reverse)
        routes.post("/refstyle/prompt_optimize")(handle_prompt_optimize)
        routes.post("/refstyle/lora_conflict_audit")(handle_lora_conflict_audit)
        routes.post("/refstyle/character_lookup")(handle_character_lookup)
        routes.get("/refstyle/memory/list")(handle_memory_list)
        routes.post("/refstyle/memory/save")(handle_memory_save)
        routes.delete("/refstyle/memory/{mem_id}")(handle_memory_delete)
        routes.get("/refstyle/memory/constraints")(handle_memory_constraints)
        routes.post("/refstyle/memory/flag_pitfall")(handle_memory_flag_pitfall)
        routes.delete("/refstyle/memory/pitfall/{pitfall_id}")(handle_memory_delete_pitfall)
        routes.get("/refstyle/self_check")(handle_self_check)
        routes.get("/refstyle/check_update")(handle_check_update)
        routes.post("/refstyle/apply_update")(handle_apply_update)
        routes.get("/refstyle/preview")(handle_preview)
        _ROUTES_REGISTERED = True
        return True
    except Exception:
        return False
