"""
ComfyUI PromptServer HTTP API routes for ComfyUI-RefStyleLoRA sidebar panel (Online-First v2).

Security Enforcements:
1. All config read/write/test endpoints check `config_manager.is_loopback_remote(request.remote)`
   and return HTTP 403 for non-localhost requests unless REFSTYLE_ALLOW_REMOTE_CONFIG=1.
2. GET /refstyle/config NEVER returns plaintext API keys — only `has_key` & `key_masked`.
3. GET /refstyle/preview strictly confines file serving inside whitelisted directories
   (`models/loras/`, optional sibling `ComfyUI-Krea2-LoRA-Catalog/assets/preview_images/`,
   and `index_cache/thumbs/`).
4. Network jobs run via `asyncio.to_thread` so the ComfyUI UI stays non-blocking.
"""

from __future__ import annotations

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
import contextvars
import io
import re
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import requests
from aiohttp import web
from PIL import Image

try:
    from . import builtin_characters, character_engine, civitai_fallback, config_manager, gallery_engine, prompt_engine, studio_engine, style_engine
except ImportError:
    import builtin_characters  # type: ignore
    import character_engine  # type: ignore
    import civitai_fallback  # type: ignore
    import config_manager  # type: ignore
    import gallery_engine  # type: ignore
    import prompt_engine  # type: ignore
    import studio_engine  # type: ignore
    import style_engine  # type: ignore

_ROUTES_REGISTERED = False
_BUILD_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
_BUILD_PROVENANCE_ID = "e8478709cbd04b662557c67d"
_UPDATE_CACHE: Dict[str, Any] = {"ts": 0.0, "data": None}
_UPDATE_CACHE_TTL_OK_SEC = 3600.0
_UPDATE_CACHE_TTL_FAIL_SEC = 120.0


def _parse_semver(ver: str) -> Tuple[int, int, int]:
    nums = [int(x) for x in re.findall(r"\d+", str(ver or ""))[:3]]
    while len(nums) < 3:
        nums.append(0)
    return (nums[0], nums[1], nums[2])


def _extract_release_tag_from_redirect(repo: str, headers: Dict[str, str], proxy_candidates: list) -> Optional[Tuple[str, str]]:
    """
    Zero-rate-limit check via github.com/<repo>/releases/latest 302 Location header.
    Avoids GitHub's 60 req/hr unauthenticated REST API quota on shared proxy IPs.
    """
    web_latest = f"https://github.com/{repo}/releases/latest"
    for prx in proxy_candidates:
        try:
            r = requests.get(
                web_latest,
                headers=headers,
                proxies=prx,
                timeout=6,
                allow_redirects=False,
            )
            if r.status_code in (301, 302, 303, 307, 308):
                loc = str(r.headers.get("Location") or "").strip()
                m = re.search(r"/releases/tag/([^/?#]+)", loc)
                if m:
                    tag = m.group(1).strip()
                    full_url = loc if loc.startswith("http") else f"https://github.com/{repo}/releases/tag/{tag}"
                    return tag, full_url
        except Exception:
            continue
    return None


def _fetch_release_api_meta(repo: str, headers: Dict[str, str], proxy_candidates: list, timeout: int = 5) -> Optional[Dict[str, Any]]:
    api_url = f"https://api.github.com/repos/{repo}/releases/latest"
    api_headers = dict(headers)
    api_headers["Accept"] = "application/vnd.github+json"
    for prx in proxy_candidates:
        try:
            r = requests.get(api_url, headers=api_headers, proxies=prx, timeout=timeout)
            if r.status_code == 200:
                data = r.json() or {}
                if isinstance(data, dict) and data.get("tag_name"):
                    return data
        except Exception:
            continue
    return None


def _check_github_update_sync(force: bool = False) -> Dict[str, Any]:
    """
    Lightweight, rate-limit-proof GitHub latest release check (1h cache on success, 2m on failure).
    1) Primary: github.com/.../releases/latest 302 redirect (0 API quota, works on shared VPN IPs).
    2) Optional enrichment / fallback: api.github.com REST API (proxy + direct fallback).
    Gracefully returns checked=False on total offline so restricted users see zero errors.
    """
    cur_ver = config_manager.PLUGIN_VERSION
    now = time.monotonic()
    cached = _UPDATE_CACHE["data"]
    if not force and cached is not None:
        ttl = _UPDATE_CACHE_TTL_OK_SEC if cached.get("checked") else _UPDATE_CACHE_TTL_FAIL_SEC
        if (now - float(_UPDATE_CACHE["ts"])) < ttl:
            return dict(cached)

    repo = config_manager.GITHUB_REPO_SLUG
    fallback_url = f"https://github.com/{repo}/releases"
    cfg = config_manager.load_raw_config()
    proxies = config_manager.get_requests_proxies(cfg)
    proxy_candidates = [proxies, {"http": "", "https": ""}]
    headers = {"User-Agent": f"ComfyUI-RefStyleLoRA/{cur_ver}"}

    base_res: Dict[str, Any] = {
        "ok": True,
        "checked": False,
        "current_version": cur_ver,
        "latest_version": cur_ver,
        "has_update": False,
        "release_name": "",
        "release_url": fallback_url,
        "release_summary": "",
    }

    tag = ""
    release_url = fallback_url
    release_name = ""
    summary = ""

    # Primary: zero-rate-limit redirect probe
    redir = _extract_release_tag_from_redirect(repo, headers, proxy_candidates)
    if redir:
        tag, release_url = redir
        release_name = tag

    # Fallback (or optional title/summary enrichment when an update exists)
    api_data = None
    if not tag:
        api_data = _fetch_release_api_meta(repo, headers, proxy_candidates, timeout=6)
    elif _parse_semver(tag.lstrip("vV").strip()) > _parse_semver(cur_ver):
        api_data = _fetch_release_api_meta(repo, headers, proxy_candidates, timeout=4)

    if api_data:
        api_tag = str(api_data.get("tag_name") or "").strip()
        if api_tag:
            tag = api_tag
        if api_data.get("html_url"):
            release_url = str(api_data["html_url"]).strip()
        if api_data.get("name"):
            release_name = str(api_data["name"]).strip()
        body_raw = str(api_data.get("body") or "").strip()
        if body_raw:
            summary = re.sub(r"[#*`>]+", "", body_raw)
            summary = re.sub(r"\s+", " ", summary).strip()[:160]

    if not tag:
        _UPDATE_CACHE["ts"] = now
        _UPDATE_CACHE["data"] = base_res
        return dict(base_res)

    latest_clean = tag.lstrip("vV").strip() or cur_ver
    has_update = _parse_semver(latest_clean) > _parse_semver(cur_ver)
    res = {
        "ok": True,
        "checked": True,
        "current_version": cur_ver,
        "latest_version": latest_clean,
        "has_update": has_update,
        "release_name": release_name or tag or f"v{latest_clean}",
        "release_url": release_url or fallback_url,
        "release_summary": summary,
    }
    _UPDATE_CACHE["ts"] = now
    _UPDATE_CACHE["data"] = res
    return dict(res)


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
    for root in style_engine.get_allowed_preview_roots():
        try:
            resolved.relative_to(root.resolve())
            return True
        except Exception:
            continue
    return False


def _serialize_match_for_ui(res: Dict[str, Any]) -> Dict[str, Any]:
    """Serialize match result with safe preview URLs for sidebar rendering."""
    out: Dict[str, Any] = {
        "ok": True,
        "profile_name": res.get("profile_name", ""),
        "base_model": res.get("base_model", "krea2"),
        "base_model_label": res.get("base_model_label", "Krea 2"),
        "base_model_mode": res.get("base_model_mode", "lora"),
        "slot_exclusive": bool(res.get("slot_exclusive", True)),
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


async def handle_status(request: web.Request) -> web.Response:
    try:
        cfg_safe = config_manager.get_sanitized_config()
        active_pid = cfg_safe.get("active_provider", "deepseek")
        providers = cfg_safe.get("providers") or {}
        active_p = providers.get(active_pid) or {}
        is_ollama = str(active_p.get("protocol") or "openai").lower() == "ollama"
        provider_ready = bool(active_p.get("has_key", False)) or is_ollama
        return web.json_response(
            {
                "ok": True,
                "version": config_manager.PLUGIN_VERSION,
                "online_only": True,
                "features": [
                    "civitai_1click_install",
                    "visual_diff_refine",
                    "multi_image_director",
                    "style_gallery_modal",
                ],
                "gallery_counts": gallery_engine.get_gallery_counts(),
                "provider_status": {
                    "active_provider": active_pid,
                    "label": active_p.get("label", active_pid),
                    "model": active_p.get("model", ""),
                    "protocol": active_p.get("protocol", "openai"),
                    "has_key": bool(active_p.get("has_key", False)),
                    "ready": provider_ready,
                    "thinking_mode": cfg_safe.get("thinking_mode", "high"),
                },
                "catalog_linkage": style_engine.get_catalog_linkage_status(),
                "builtin_character_count": len(builtin_characters.BUILTIN_NATIVE_CHARACTERS),
                "builtin_character_counts": {
                    "total": len(builtin_characters.BUILTIN_NATIVE_CHARACTERS),
                    "high": sum(1 for c in builtin_characters.BUILTIN_NATIVE_CHARACTERS if c.get("fidelity", "high") == "high"),
                    "medium": sum(1 for c in builtin_characters.BUILTIN_NATIVE_CHARACTERS if c.get("fidelity") == "medium"),
                },
                "profiles": style_engine.list_profiles(),
                "base_models": civitai_fallback.CIVITAI_BASE_MODELS,
                "base_model_presets": config_manager.BASE_MODEL_PRESETS,
                "defaults": {
                    "base_model": cfg_safe.get("default_base_model", "krea2"),
                    "custom_base_model": cfg_safe.get("default_custom_base_model", ""),
                    "profile_name": cfg_safe.get("default_profile", "default_style"),
                    "lora_subfolder": cfg_safe.get("default_lora_subfolder", ""),
                    "exclude_subfolders": cfg_safe.get("default_exclude_subfolders", ""),
                    "active_provider": active_pid,
                    "thinking_mode": cfg_safe.get("thinking_mode", "high"),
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
    base_model = str(body.get("base_model") or cfg.get("default_base_model") or "krea2").strip()
    custom_base_model = str(body.get("custom_base_model") or cfg.get("default_custom_base_model") or "").strip()
    configured_def_prof = str(cfg.get("default_profile") or "default_style").strip()
    explicit_profile = str(body.get("profile_name") or "").strip()
    profile_name = explicit_profile or config_manager.default_profile_for_base_model(
        base_model, custom_base_model, configured_def_prof
    )
    lora_subfolder = str(body.get("lora_subfolder") if "lora_subfolder" in body else cfg.get("default_lora_subfolder") or "").strip()
    exclude_subfolders = str(body.get("exclude_subfolders") if "exclude_subfolders" in body else cfg.get("default_exclude_subfolders") or "").strip()
    force_rebuild = bool(body.get("force_rebuild", False))
    fetch_remote_thumbs = bool(body.get("fetch_remote_thumbs", False))

    try:
        res = await asyncio.to_thread(
            style_engine.build_or_update_index,
            profile_name=profile_name,
            lora_subfolder=lora_subfolder,
            exclude_subfolders=exclude_subfolders,
            force_rebuild=force_rebuild,
            fetch_remote_thumbs=fetch_remote_thumbs,
            base_model=base_model,
            custom_base_model=custom_base_model,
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
    base_model = str(
        body.get("base_model")
        or body.get("civitai_base_model")
        or cfg_default.get("default_base_model")
        or "krea2"
    ).strip()
    custom_base_model = str(
        body.get("custom_base_model")
        or cfg_default.get("default_custom_base_model")
        or ""
    ).strip()
    base_spec = config_manager.resolve_base_model_spec(base_model, custom_base_model)
    configured_def_prof = str(cfg_default.get("default_profile") or "default_style").strip()
    explicit_profile = str(body.get("profile_name") or "").strip()
    profile_name = explicit_profile or config_manager.default_profile_for_base_model(
        base_model, custom_base_model, configured_def_prof
    )
    max_loras = int(body.get("max_loras", 8))
    max_single_weight = float(body.get("max_single_weight", 1.00))
    max_total_weight = float(body.get("max_total_weight", 3.50))
    min_weight = float(body.get("min_weight", 0.15))
    clip_weight_ratio = float(body.get("clip_weight_ratio", 0.6))
    slot_exclusive = bool(body.get("slot_exclusive", True))
    weight_scale = float(body.get("weight_scale", 1.0))
    exclude_loras = str(body.get("exclude_loras") or "")
    civitai_base_model = str(base_spec.get("display_name") or base_spec.get("civitai_base") or "Krea 2").strip()
    char_base_arg = base_spec["id"] if base_spec["id"] != "custom" else base_spec["display_name"]
    provider_override = str(body.get("provider_override") or "").strip() or None
    manual_query = str(body.get("manual_query") or "").strip()
    read_png_metadata = bool(body.get("read_png_metadata", False))
    enable_character_match = bool(body.get("enable_character_match", True))
    coverage_threshold_mode = str(body.get("coverage_threshold_mode") or "auto").strip().lower()
    if coverage_threshold_mode not in ("auto", "manual"):
        coverage_threshold_mode = "auto"
    try:
        coverage_threshold = max(0, min(100, int(body.get("coverage_threshold", 65))))
    except Exception:
        coverage_threshold = 65

    def _run_sync() -> Dict[str, Any]:
        tracker = civitai_fallback.TokenUsageTracker()
        tok = civitai_fallback.set_current_token_tracker(tracker)
        try:
            # Fast incremental auto-scan on first use or base-model switch (pure JSON, <0.2s, 0 VRAM)
            if base_spec.get("mode") != "nai_prompt":
                json_p = style_engine.get_profile_cache_path(profile_name)
                need_scan = not json_p.is_file()
                if not need_scan:
                    cached_meta = style_engine.load_index(profile_name)
                    if (
                        int(cached_meta.get("schema_version") or 0) < 4
                        or str(cached_meta.get("base_model") or "") != base_spec["id"]
                    ):
                        need_scan = True
                if need_scan:
                    cfg = config_manager.load_raw_config()
                    style_engine.build_or_update_index(
                        profile_name=profile_name,
                        lora_subfolder=str(cfg.get("default_lora_subfolder") or ""),
                        exclude_subfolders=str(cfg.get("default_exclude_subfolders") or ""),
                        force_rebuild=False,
                        base_model=base_model,
                        custom_base_model=custom_base_model,
                    )

            # Optional exact ComfyUI PNG metadata fast-path
            if read_png_metadata and base_spec.get("mode") != "nai_prompt":
                meta_res = style_engine.extract_comfyui_png_loras(raw_bytes, profile_name=profile_name)
                if meta_res is not None:
                    meta_res["base_model"] = base_spec["id"]
                    meta_res["base_model_label"] = base_spec["display_name"]
                    meta_res["base_model_mode"] = base_spec["mode"]
                    payload = _serialize_match_for_ui(meta_res)
                    payload["civitai"] = {
                        "ok": True,
                        "triggered": False,
                        "results": [],
                        "report": "⚡ 已从原图 ComfyUI PNG 元数据 100% 精准还原风格 LoRA 配方。",
                    }
                    if enable_character_match:
                        payload["character_match"] = character_engine.identify_and_match_characters(
                            ref_im,
                            civitai_base_model=char_base_arg,
                            provider_override=provider_override,
                        )
                    payload["token_usage"] = tracker.snapshot()
                    return payload

            local_catalog = style_engine.prepare_local_catalog(
                ref_im,
                profile_name=profile_name,
                slot_exclusive=slot_exclusive,
                exclude_loras=exclude_loras,
                base_model=base_model,
                custom_base_model=custom_base_model,
            )

            char_res: Optional[Dict[str, Any]] = None
            if enable_character_match and not manual_query:
                # Run online 6-dim style review (or NAI recipe) + character ID concurrently sharing one TokenUsageTracker
                ctx_style = contextvars.copy_context()
                ctx_char = contextvars.copy_context()
                with ThreadPoolExecutor(max_workers=2) as pool:
                    f_style = pool.submit(
                        ctx_style.run,
                        civitai_fallback.run_online_pipeline,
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
                        provider_override=provider_override,
                        manual_query=manual_query,
                        base_model=base_model,
                        custom_base_model=custom_base_model,
                        coverage_threshold_mode=coverage_threshold_mode,
                        coverage_threshold=coverage_threshold,
                    )
                    f_char = pool.submit(
                        ctx_char.run,
                        character_engine.identify_and_match_characters,
                        ref_im,
                        civitai_base_model=char_base_arg,
                        provider_override=provider_override,
                    )
                    local_res, civitai_res = f_style.result()
                    char_res = f_char.result()
            else:
                local_res, civitai_res = civitai_fallback.run_online_pipeline(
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
                    provider_override=provider_override,
                    manual_query=manual_query,
                    base_model=base_model,
                    custom_base_model=custom_base_model,
                    coverage_threshold_mode=coverage_threshold_mode,
                    coverage_threshold=coverage_threshold,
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
    base_model = str(body.get("base_model") or "").strip()
    custom_base_model = str(body.get("custom_base_model") or "").strip()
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
                base_model=base_model,
                custom_base_model=custom_base_model,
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
    base_model = str(body.get("base_model") or "").strip()
    custom_base_model = str(body.get("custom_base_model") or "").strip()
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
                base_model=base_model,
                custom_base_model=custom_base_model,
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
        return _json_err("请输入角色名（如：妄想天使、知更鸟、守岸人）。")
    base_model = str(body.get("base_model") or body.get("civitai_base_model") or "Krea 2").strip()
    custom_base_model = str(body.get("custom_base_model") or "").strip()
    base_spec = config_manager.resolve_base_model_spec(base_model, custom_base_model)
    char_base_arg = base_spec["id"] if base_spec["id"] != "custom" else base_spec["display_name"]
    force_civitai = bool(body.get("force_civitai", False))
    provider_override = str(body.get("provider_override") or "").strip() or None

    def _run_char() -> Dict[str, Any]:
        tracker = civitai_fallback.TokenUsageTracker()
        tok = civitai_fallback.set_current_token_tracker(tracker)
        try:
            r = character_engine.lookup_character_by_name(
                query,
                civitai_base_model=char_base_arg,
                provider_override=provider_override,
                force_civitai=force_civitai,
            )
            r["token_usage"] = tracker.snapshot()
            return r
        finally:
            civitai_fallback.reset_current_token_tracker(tok)

    res = await asyncio.to_thread(_run_char)
    return web.json_response(res)


async def handle_enrich_notes(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            body = {}
    except Exception:
        body = {}

    cfg = config_manager.load_raw_config()
    base_model = str(body.get("base_model") or cfg.get("default_base_model") or "krea2").strip()
    custom_base_model = str(body.get("custom_base_model") or cfg.get("default_custom_base_model") or "").strip()
    configured_def_prof = str(cfg.get("default_profile") or "default_style").strip()
    explicit_profile = str(body.get("profile_name") or "").strip()
    profile_name = explicit_profile or config_manager.default_profile_for_base_model(
        base_model, custom_base_model, configured_def_prof
    )
    overwrite_existing = bool(body.get("overwrite_existing", False))
    provider_override = str(body.get("provider_override") or "").strip() or None

    def _run_enrich() -> Dict[str, Any]:
        tracker = civitai_fallback.TokenUsageTracker()
        tok = civitai_fallback.set_current_token_tracker(tracker)
        try:
            r = civitai_fallback.auto_generate_style_notes_vlm(
                profile_name=profile_name,
                base_model=base_model,
                custom_base_model=custom_base_model,
                overwrite_existing=overwrite_existing,
                provider_override=provider_override,
            )
            r["profiles"] = style_engine.list_profiles()
            r["token_usage"] = tracker.snapshot()
            return r
        finally:
            civitai_fallback.reset_current_token_tracker(tok)

    try:
        res = await asyncio.to_thread(_run_enrich)
        return web.json_response(res)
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
        tracker = civitai_fallback.TokenUsageTracker()
        tok = civitai_fallback.set_current_token_tracker(tracker)
        try:
            r = studio_engine.download_and_install_civitai_lora(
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
            r["profiles"] = style_engine.list_profiles()
            r["token_usage"] = tracker.snapshot()
            return r
        finally:
            civitai_fallback.reset_current_token_tracker(tok)

    try:
        res = await asyncio.to_thread(_run_dl)
        return web.json_response(res)
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_download_status(request: web.Request) -> web.Response:
    blocked = _check_loopback(request)
    if blocked is not None:
        return blocked
    vid = request.query.get("version_id", "").strip()
    return web.json_response(studio_engine.get_download_progress(vid))


def _decode_b64_pil(raw_b64: str) -> Image.Image:
    s = str(raw_b64 or "").strip()
    if "base64," in s:
        s = s.split("base64,", 1)[1]
    return Image.open(io.BytesIO(base64.b64decode(s))).convert("RGB")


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

    current_loras = body.get("current_loras") if isinstance(body.get("current_loras"), list) else []
    current_prompt = str(body.get("current_prompt") or "")
    profile_name = str(body.get("profile_name") or "").strip()
    base_model = str(body.get("base_model") or "krea2").strip()
    custom_base_model = str(body.get("custom_base_model") or "").strip()
    style_mode = str(body.get("style_mode") or "natural_en").strip()
    user_feedback = str(body.get("user_feedback") or "").strip()
    max_single_weight = float(body.get("max_single_weight", 1.00))
    max_total_weight = float(body.get("max_total_weight", 3.50))
    provider_override = str(body.get("provider_override") or "").strip() or None

    def _run_refine() -> Dict[str, Any]:
        tracker = civitai_fallback.TokenUsageTracker()
        tok = civitai_fallback.set_current_token_tracker(tracker)
        try:
            r = studio_engine.visual_diff_refine(
                ref_im,
                gen_im,
                current_loras=current_loras,
                current_prompt=current_prompt,
                profile_name=profile_name,
                base_model=base_model,
                custom_base_model=custom_base_model,
                style_mode=style_mode,
                user_feedback=user_feedback,
                max_single_weight=max_single_weight,
                max_total_weight=max_total_weight,
                provider_override=provider_override,
            )
            r["token_usage"] = tracker.snapshot()
            return r
        finally:
            civitai_fallback.reset_current_token_tracker(tok)

    try:
        res = await asyncio.to_thread(_run_refine)
        return web.json_response(res)
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_director_compose(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return _json_err("请求体必须是 JSON 对象")
    except Exception:
        return _json_err("无效的 JSON 请求体")

    style_b64 = str(body.get("style_image_b64") or "").strip()
    if not style_b64:
        return _json_err("请先放入「图 A · 画风参考图」。")
    try:
        style_im = _decode_b64_pil(style_b64)
        comp_im = _decode_b64_pil(body["comp_image_b64"]) if str(body.get("comp_image_b64") or "").strip() else None
        char_im = _decode_b64_pil(body["char_image_b64"]) if str(body.get("char_image_b64") or "").strip() else None
    except Exception as e:
        return _json_err(f"导演台参考图解码失败：{e}")

    def _run_dir() -> Dict[str, Any]:
        tracker = civitai_fallback.TokenUsageTracker()
        tok = civitai_fallback.set_current_token_tracker(tracker)
        try:
            r = studio_engine.multi_image_director_compose(
                style_im,
                comp_image=comp_im,
                char_image=char_im,
                keep_char_outfit=bool(body.get("keep_char_outfit", True)),
                active_character_prompt=str(body.get("active_character_prompt") or ""),
                triggers=str(body.get("triggers") or ""),
                director_note=str(body.get("director_note") or ""),
                framing_instruction=str(body.get("framing_instruction") or ""),
                style_mode=str(body.get("style_mode") or "natural_en"),
                run_style_match=bool(body.get("run_style_match", True)),
                enable_character_match=bool(body.get("enable_character_match", True)),
                profile_name=str(body.get("profile_name") or ""),
                base_model=str(body.get("base_model") or "krea2"),
                custom_base_model=str(body.get("custom_base_model") or ""),
                max_loras=int(body.get("max_loras", 8)),
                max_single_weight=float(body.get("max_single_weight", 1.00)),
                max_total_weight=float(body.get("max_total_weight", 3.50)),
                slot_exclusive=bool(body.get("slot_exclusive", True)),
                exclude_loras=str(body.get("exclude_loras") or ""),
                ar_tier=str(body.get("ar_tier") or "1k"),
                provider_override=str(body.get("provider_override") or "").strip() or None,
            )
            out: Dict[str, Any] = {
                "ok": True,
                "decoupled_plan": r["decoupled_plan"],
                "composed_prompt": r["composed_prompt"],
                "style_mode": r["style_mode"],
                "recommended_aspect": r["recommended_aspect"],
                "elapsed_sec": r["elapsed_sec"],
                "token_usage": tracker.snapshot(),
            }
            if r.get("style_match") is not None:
                sm = _serialize_match_for_ui(r["style_match"])
                sm["civitai"] = r.get("civitai") or {}
                if r.get("character_match") is not None:
                    sm["character_match"] = r["character_match"]
                out["match_payload"] = sm
            elif r.get("character_match") is not None:
                out["character_match"] = r["character_match"]
            return out
        finally:
            civitai_fallback.reset_current_token_tracker(tok)

    try:
        res = await asyncio.to_thread(_run_dir)
        return web.json_response(res)
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_gallery_list(request: web.Request) -> web.Response:
    try:
        res = await asyncio.to_thread(gallery_engine.list_gallery_for_ui)
        return web.json_response(res)
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_gallery_thumb(request: web.Request) -> web.Response:
    scope = str(request.match_info.get("scope") or "").strip()
    filename = str(request.match_info.get("filename") or "").strip()
    target = gallery_engine.resolve_gallery_thumb_path(scope, filename)
    if target is None:
        return web.Response(status=404, text="gallery thumb not found")
    return web.FileResponse(
        path=target,
        headers={"Cache-Control": "public, max-age=86400"},
    )


async def handle_gallery_parse_preview(request: web.Request) -> web.Response:
    blocked = _check_loopback(request)
    if blocked is not None:
        return blocked
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return _json_err("请求体必须是 JSON 对象")
    except Exception:
        return _json_err("无效的 JSON 请求体")
    img_b64 = str(body.get("image_b64") or "").strip()
    if not img_b64:
        return _json_err("请先拖入或选择一张图片。")
    strip_char = bool(body.get("strip_character_loras", True))
    try:
        res = await asyncio.to_thread(gallery_engine.parse_uploaded_image_metadata, img_b64, strip_char)
        return web.json_response(res)
    except Exception as e:
        return _json_err(f"元数据解析失败：{e}", status=400)


async def handle_gallery_add(request: web.Request) -> web.Response:
    blocked = _check_loopback(request)
    if blocked is not None:
        return blocked
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return _json_err("请求体必须是 JSON 对象")
    except Exception:
        return _json_err("无效的 JSON 请求体")
    img_b64 = str(body.get("image_b64") or "").strip()
    if not img_b64:
        return _json_err("请先拖入或选择一张图片。")
    try:
        res = await asyncio.to_thread(
            gallery_engine.add_user_gallery_card,
            img_b64,
            title=str(body.get("title") or ""),
            category=str(body.get("category") or "电影光影与胶片"),
            summary=str(body.get("summary") or ""),
            tags=body.get("tags") if isinstance(body.get("tags"), list) else None,
            strip_character_loras=bool(body.get("strip_character_loras", True)),
            custom_prompt=str(body.get("custom_prompt") or ""),
            custom_loras=body.get("custom_loras") if isinstance(body.get("custom_loras"), list) else None,
            base_model=str(body.get("base_model") or ""),
        )
        return web.json_response(res)
    except Exception as e:
        return _json_err(f"收藏到风格走廊失败：{e}", status=400)


async def handle_gallery_delete_user(request: web.Request) -> web.Response:
    blocked = _check_loopback(request)
    if blocked is not None:
        return blocked
    card_id = str(request.match_info.get("card_id") or "").strip()
    try:
        res = await asyncio.to_thread(gallery_engine.delete_user_gallery_card, card_id)
        if not res.get("ok"):
            return _json_err(res.get("error") or "删除失败", status=404)
        return web.json_response(res)
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_builtin_characters(request: web.Request) -> web.Response:
    try:
        data = builtin_characters.list_builtin_characters_for_ui()
        return web.json_response({"ok": True, **data})
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_check_update(request: web.Request) -> web.Response:
    force = str(request.query.get("force", "")).strip().lower() in ("1", "true", "yes")
    res = await asyncio.to_thread(_check_github_update_sync, force)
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
        routes.post("/refstyle/enrich_notes")(handle_enrich_notes)
        routes.post("/refstyle/download_lora")(handle_download_lora)
        routes.get("/refstyle/download_status")(handle_download_status)
        routes.post("/refstyle/refine_diff")(handle_refine_diff)
        routes.post("/refstyle/director_compose")(handle_director_compose)
        routes.post("/refstyle/match")(handle_match)
        routes.post("/refstyle/prompt_reverse")(handle_prompt_reverse)
        routes.post("/refstyle/prompt_optimize")(handle_prompt_optimize)
        routes.post("/refstyle/character_lookup")(handle_character_lookup)
        routes.get("/refstyle/builtin_characters")(handle_builtin_characters)
        routes.get("/refstyle/gallery/list")(handle_gallery_list)
        routes.get("/refstyle/gallery/thumb/{scope}/{filename}")(handle_gallery_thumb)
        routes.post("/refstyle/gallery/parse_preview")(handle_gallery_parse_preview)
        routes.post("/refstyle/gallery/add")(handle_gallery_add)
        routes.delete("/refstyle/gallery/user/{card_id}")(handle_gallery_delete_user)
        routes.get("/refstyle/check_update")(handle_check_update)
        routes.get("/refstyle/preview")(handle_preview)
        _ROUTES_REGISTERED = True
        return True
    except Exception:
        return False
