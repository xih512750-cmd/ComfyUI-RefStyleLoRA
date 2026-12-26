"""
ComfyUI PromptServer HTTP API routes for ComfyUI-RefStyleLoRA sidebar panel.

Security Enforcements:
1. All config read/write/test endpoints check `config_manager.is_loopback_remote(request.remote)`
   and return HTTP 403 for non-localhost requests unless REFSTYLE_ALLOW_REMOTE_CONFIG=1.
2. GET /refstyle/config NEVER returns plaintext API keys — only `has_key` & `key_masked`.
3. GET /refstyle/preview strictly confines file serving inside ComfyUI's `models/loras/` roots.
4. Heavy GPU/network jobs run via `asyncio.to_thread` so the ComfyUI UI stays non-blocking.
"""

from __future__ import annotations

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
import contextvars
import io
from pathlib import Path
from typing import Any, Dict, Optional

from aiohttp import web
from PIL import Image

try:
    from . import character_engine, civitai_fallback, config_manager, prompt_engine, style_engine
except ImportError:
    import character_engine  # type: ignore
    import civitai_fallback  # type: ignore
    import config_manager  # type: ignore
    import prompt_engine  # type: ignore
    import style_engine  # type: ignore

_ROUTES_REGISTERED = False
_BUILD_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
_BUILD_PROVENANCE_ID = "e8478709cbd04b662557c67d"


def _json_err(message: str, status: int = 400) -> web.Response:
    safe_msg = civitai_fallback._sanitize_error_msg(message)
    return web.json_response({"ok": False, "error": safe_msg}, status=status)


def _check_loopback(request: web.Request) -> Optional[web.Response]:
    if not config_manager.is_loopback_remote(request.remote):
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
    if resolved.suffix.lower() not in style_engine.IMAGE_EXTS:
        return False
    for root in style_engine.get_loras_root_dirs():
        try:
            resolved.relative_to(root.resolve())
            return True
        except Exception:
            continue
    return False


def _serialize_match_for_ui(res: Dict[str, Any]) -> Dict[str, Any]:
    """Drop numpy arrays and add safe preview URLs for sidebar rendering."""
    out: Dict[str, Any] = {
        "ok": True,
        "profile_name": res.get("profile_name", ""),
        "slot_exclusive": bool(res.get("slot_exclusive", True)),
        "metadata_hit": bool(res.get("metadata_hit", False)),
        "fit_score": float(res.get("fit_score", 0.0)),
        "best_single_similarity": float(res.get("best_single_similarity", 0.0)),
        "blended_similarity": float(res.get("blended_similarity", 0.0)),
        "fallback_threshold": float(res.get("fallback_threshold", 0.55)),
        "needs_fallback": bool(res.get("needs_fallback", False)),
        "trigger_prompt": res.get("trigger_prompt", ""),
        "style_analysis": res.get("style_analysis") or {},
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


async def handle_status(request: web.Request) -> web.Response:
    try:
        cfg_safe = config_manager.get_sanitized_config()
        return web.json_response(
            {
                "ok": True,
                "csd": style_engine.get_csd_download_state(),
                "profiles": style_engine.list_profiles(),
                "base_models": civitai_fallback.CIVITAI_BASE_MODELS,
                "defaults": {
                    "profile_name": cfg_safe.get("default_profile", "default_style"),
                    "lora_subfolder": cfg_safe.get("default_lora_subfolder", ""),
                    "exclude_subfolders": cfg_safe.get("default_exclude_subfolders", ""),
                    "active_provider": cfg_safe.get("active_provider", "deepseek"),
                    "thinking_mode": cfg_safe.get("thinking_mode", "high"),
                },
                "providers_summary": {
                    pid: {
                        "label": p.get("label", pid),
                        "model": p.get("model", ""),
                        "has_key": bool(p.get("has_key", False)),
                        "protocol": p.get("protocol", "openai"),
                    }
                    for pid, p in (cfg_safe.get("providers") or {}).items()
                },
                "is_loopback": config_manager.is_loopback_remote(request.remote),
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
        return web.json_response({"ok": True, "config": config_manager.get_sanitized_config()})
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
        updated = config_manager.save_user_config_patch(body)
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
    res = await asyncio.to_thread(
        civitai_fallback.test_vlm_connection, provider, override_config
    )
    return web.json_response(res)


async def handle_index(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            body = {}
    except Exception:
        body = {}

    cfg = config_manager.load_raw_config()
    profile_name = str(body.get("profile_name") or cfg.get("default_profile") or "default_style").strip()
    lora_subfolder = str(body.get("lora_subfolder") if "lora_subfolder" in body else cfg.get("default_lora_subfolder") or "").strip()
    exclude_subfolders = str(body.get("exclude_subfolders") if "exclude_subfolders" in body else cfg.get("default_exclude_subfolders") or "").strip()
    force_rebuild = bool(body.get("force_rebuild", False))
    auto_download_csd = bool(body.get("auto_download_csd", True))

    try:
        res = await asyncio.to_thread(
            style_engine.build_or_update_index,
            profile_name=profile_name,
            lora_subfolder=lora_subfolder,
            exclude_subfolders=exclude_subfolders,
            force_rebuild=force_rebuild,
            auto_download_csd=auto_download_csd,
        )
        res["ok"] = True
        res["profiles"] = style_engine.list_profiles()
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

    cfg_default = config_manager.load_raw_config()
    profile_name = str(body.get("profile_name") or cfg_default.get("default_profile") or "default_style").strip()
    max_loras = int(body.get("max_loras", 8))
    max_single_weight = float(body.get("max_single_weight", 1.00))
    max_total_weight = float(body.get("max_total_weight", 3.50))
    min_weight = float(body.get("min_weight", 0.15))
    clip_weight_ratio = float(body.get("clip_weight_ratio", 0.6))
    slot_exclusive = bool(body.get("slot_exclusive", True))
    weight_scale = float(body.get("weight_scale", 1.0))
    exclude_loras = str(body.get("exclude_loras") or "")
    enable_online_api = bool(body.get("enable_online_api", False))
    online_mode = str(body.get("online_mode") or "fallback_only").strip()
    fallback_threshold = float(body.get("fallback_threshold", 0.55))
    civitai_base_model = str(body.get("civitai_base_model") or "Krea 2").strip()
    provider_override = str(body.get("provider_override") or "").strip() or None
    manual_query = str(body.get("manual_query") or "").strip()
    read_png_metadata = bool(body.get("read_png_metadata", False))
    enable_character_match = bool(body.get("enable_character_match", False))

    def _run_sync() -> Dict[str, Any]:
        tracker = civitai_fallback.TokenUsageTracker()
        tok = civitai_fallback.set_current_token_tracker(tracker)
        try:
            # Auto-build index on first use if profile doesn't exist yet
            json_p, tensor_p = style_engine.get_profile_cache_paths(profile_name)
            if not json_p.is_file() or not tensor_p.is_file():
                cfg = config_manager.load_raw_config()
                style_engine.build_or_update_index(
                    profile_name=profile_name,
                    lora_subfolder=str(cfg.get("default_lora_subfolder") or ""),
                    exclude_subfolders=str(cfg.get("default_exclude_subfolders") or ""),
                    force_rebuild=False,
                    auto_download_csd=True,
                )

            # Optional exact ComfyUI PNG metadata fast-path
            if read_png_metadata:
                meta_res = style_engine.extract_comfyui_png_loras(raw_bytes, profile_name=profile_name)
                if meta_res is not None:
                    payload = _serialize_match_for_ui(meta_res)
                    payload["civitai"] = {
                        "ok": True,
                        "triggered": False,
                        "results": [],
                        "report": "⚡ 已从原图 ComfyUI PNG 元数据 100% 精准还原风格 LoRA 配方（跳过视觉猜测）。",
                    }
                    if enable_character_match:
                        payload["character_match"] = character_engine.identify_and_match_characters(
                            ref_im,
                            civitai_base_model=civitai_base_model,
                            provider_override=provider_override,
                        )
                    payload["token_usage"] = tracker.snapshot()
                    return payload

            local_res = style_engine.match_reference_image(
                ref_im,
                profile_name=profile_name,
                max_loras=max_loras,
                max_single_weight=max_single_weight,
                max_total_weight=max_total_weight,
                min_weight=min_weight,
                clip_weight_ratio=clip_weight_ratio,
                slot_exclusive=slot_exclusive,
                weight_scale=weight_scale,
                exclude_loras=exclude_loras,
                fallback_threshold=fallback_threshold,
                auto_download_csd=True,
            )

            civitai_res: Dict[str, Any] = {"ok": True, "triggered": False, "results": [], "report": ""}
            char_res: Optional[Dict[str, Any]] = None

            run_online = bool(enable_online_api or manual_query)
            if run_online and enable_character_match:
                # Run style VLM + character VLM concurrently while sharing the exact same TokenUsageTracker
                ctx_style = contextvars.copy_context()
                ctx_char = contextvars.copy_context()
                with ThreadPoolExecutor(max_workers=2) as pool:
                    f_style = pool.submit(
                        ctx_style.run,
                        civitai_fallback.run_online_pipeline,
                        ref_im,
                        local_res,
                        online_mode=online_mode,
                        civitai_base_model=civitai_base_model,
                        max_loras=max_loras,
                        max_single_weight=max_single_weight,
                        max_total_weight=max_total_weight,
                        min_weight=min_weight,
                        clip_weight_ratio=clip_weight_ratio,
                        slot_exclusive=slot_exclusive,
                        weight_scale=weight_scale,
                        provider_override=provider_override,
                        manual_query=manual_query,
                    )
                    f_char = pool.submit(
                        ctx_char.run,
                        character_engine.identify_and_match_characters,
                        ref_im,
                        civitai_base_model=civitai_base_model,
                        provider_override=provider_override,
                    )
                    local_res, civitai_res = f_style.result()
                    char_res = f_char.result()
            else:
                if run_online:
                    local_res, civitai_res = civitai_fallback.run_online_pipeline(
                        ref_im,
                        local_res,
                        online_mode=online_mode,
                        civitai_base_model=civitai_base_model,
                        max_loras=max_loras,
                        max_single_weight=max_single_weight,
                        max_total_weight=max_total_weight,
                        min_weight=min_weight,
                        clip_weight_ratio=clip_weight_ratio,
                        slot_exclusive=slot_exclusive,
                        weight_scale=weight_scale,
                        provider_override=provider_override,
                        manual_query=manual_query,
                    )
                if enable_character_match:
                    char_res = character_engine.identify_and_match_characters(
                        ref_im,
                        civitai_base_model=civitai_base_model,
                        provider_override=provider_override,
                    )

            payload = _serialize_match_for_ui(local_res)
            payload["civitai"] = civitai_res
            if char_res is not None:
                payload["character_match"] = char_res
            payload["token_usage"] = tracker.snapshot()
            return payload
        finally:
            civitai_fallback.reset_current_token_tracker(tok)

    try:
        result = await asyncio.to_thread(_run_sync)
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
    if "base64," in img_b64:
        img_b64 = img_b64.split("base64,", 1)[1]
    try:
        ref_im = Image.open(io.BytesIO(base64.b64decode(img_b64))).convert("RGB")
    except Exception as e:
        return _json_err(f"参考图解码失败：{e}")

    style_mode = str(body.get("style_mode") or "natural_en").strip()
    reverse_scope = str(body.get("reverse_scope") or "full").strip()
    triggers = str(body.get("triggers") or "").strip()
    extra_instruction = str(body.get("extra_instruction") or "").strip()
    provider_override = str(body.get("provider_override") or "").strip() or None

    def _run_rev() -> Dict[str, Any]:
        tracker = civitai_fallback.TokenUsageTracker()
        tok = civitai_fallback.set_current_token_tracker(tracker)
        try:
            r = prompt_engine.reverse_prompt_from_image(
                ref_im,
                style_mode=style_mode,
                reverse_scope=reverse_scope,
                triggers=triggers,
                extra_instruction=extra_instruction,
                provider_override=provider_override,
            )
            r["token_usage"] = tracker.snapshot()
            return r
        finally:
            civitai_fallback.reset_current_token_tracker(tok)

    res = await asyncio.to_thread(_run_rev)
    return web.json_response(res)


async def handle_prompt_optimize(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return _json_err("请求体必须是 JSON 对象")
    except Exception:
        return _json_err("无效的 JSON 请求体")

    draft_prompt = str(body.get("draft_prompt") or "").strip()
    action = str(body.get("action") or "enhance").strip()
    style_mode = str(body.get("style_mode") or "natural_en").strip()
    triggers = str(body.get("triggers") or "").strip()
    user_instruction = str(body.get("user_instruction") or "").strip()
    provider_override = str(body.get("provider_override") or "").strip() or None

    ref_im: Optional[Image.Image] = None
    img_b64 = str(body.get("image_b64") or "").strip()
    if img_b64:
        if "base64," in img_b64:
            img_b64 = img_b64.split("base64,", 1)[1]
        try:
            ref_im = Image.open(io.BytesIO(base64.b64decode(img_b64))).convert("RGB")
        except Exception:
            ref_im = None

    def _run_opt() -> Dict[str, Any]:
        tracker = civitai_fallback.TokenUsageTracker()
        tok = civitai_fallback.set_current_token_tracker(tracker)
        try:
            r = prompt_engine.optimize_prompt(
                draft_prompt,
                action=action,
                style_mode=style_mode,
                reference_image=ref_im,
                triggers=triggers,
                user_instruction=user_instruction,
                provider_override=provider_override,
            )
            r["token_usage"] = tracker.snapshot()
            return r
        finally:
            civitai_fallback.reset_current_token_tracker(tok)

    res = await asyncio.to_thread(_run_opt)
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
        return _json_err("请输入角色名（如：知更鸟、守岸人、今汐）。")
    civitai_base_model = str(body.get("civitai_base_model") or "Krea 2").strip()
    provider_override = str(body.get("provider_override") or "").strip() or None

    def _run_char() -> Dict[str, Any]:
        tracker = civitai_fallback.TokenUsageTracker()
        tok = civitai_fallback.set_current_token_tracker(tracker)
        try:
            r = character_engine.lookup_character_by_name(
                query,
                civitai_base_model=civitai_base_model,
                provider_override=provider_override,
            )
            r["token_usage"] = tracker.snapshot()
            return r
        finally:
            civitai_fallback.reset_current_token_tracker(tok)

    res = await asyncio.to_thread(_run_char)
    return web.json_response(res)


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
        routes.post("/refstyle/match")(handle_match)
        routes.post("/refstyle/prompt_reverse")(handle_prompt_reverse)
        routes.post("/refstyle/prompt_optimize")(handle_prompt_optimize)
        routes.post("/refstyle/character_lookup")(handle_character_lookup)
        routes.get("/refstyle/preview")(handle_preview)
        _ROUTES_REGISTERED = True
        return True
    except Exception:
        return False
