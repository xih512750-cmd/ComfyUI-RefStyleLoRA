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
import hashlib
import io
import json
import re
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import requests
from aiohttp import web
from PIL import Image

try:
    from . import benchmark_engine, builtin_characters, character_engine, civitai_fallback, config_manager, gallery_engine, memory_engine, outfit_presets, prompt_engine, self_check, studio_engine, style_engine
except ImportError:
    import benchmark_engine  # type: ignore
    import builtin_characters  # type: ignore
    import character_engine  # type: ignore
    import civitai_fallback  # type: ignore
    import config_manager  # type: ignore
    import gallery_engine  # type: ignore
    import memory_engine  # type: ignore
    import outfit_presets  # type: ignore
    import prompt_engine  # type: ignore
    import self_check  # type: ignore
    import studio_engine  # type: ignore
    import style_engine  # type: ignore

_ROUTES_REGISTERED = False
_BUILD_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
_BUILD_PROVENANCE_ID = "e8478709cbd04b662557c67d"
_UPDATE_CACHE: Dict[str, Any] = {"ts": 0.0, "data": None}
_MAX_ANALYSIS_CACHE_ENTRIES = 60


def _compute_match_cache_key(
    raw_bytes: bytes,
    *,
    base_model_id: str,
    custom_base_model: str,
    profile_name: str,
    disk_sig: str,
    enable_character_match: bool,
    slot_exclusive: bool,
    max_loras: int,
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
            "v": config_manager.PLUGIN_VERSION,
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
        p = config_manager.get_analysis_cache_dir() / f"{cache_key}.json"
        if not p.is_file():
            return None
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not data.get("ok"):
            return None
        # Touch mtime for LRU ordering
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
        cdir = config_manager.get_analysis_cache_dir()
        p = cdir / f"{cache_key}.json"
        tmp = p.with_suffix(".json.tmp")
        to_store = dict(payload)
        to_store["cached_at"] = int(time.time())
        tmp.write_text(json.dumps(to_store, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
        # Prune oldest beyond LRU cap
        files = sorted(cdir.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)
        for old in files[_MAX_ANALYSIS_CACHE_ENTRIES:]:
            try:
                old.unlink()
            except Exception:
                pass
    except Exception:
        pass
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
        api_base_low = str(active_p.get("api_base") or "").strip().lower()
        is_local_ep = any(h in api_base_low for h in ("127.0.0.1", "localhost", "0.0.0.0", "[::1]"))
        is_ollama = str(active_p.get("protocol") or "openai").lower() == "ollama"
        provider_ready = bool(active_p.get("has_key", False)) or is_ollama or (is_local_ep and bool(active_p.get("model")))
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
                    "analysis_hash_cache",
                    "prompt_lora_purifier",
                    "local_lmstudio_preset",
                    "outfits_45",
                    "external_library_bridge",
                    "fewshot_memory",
                    "benchmark_covers",
                    "hd_precision_mode",
                    "dual_provider_routing",
                    "env_self_check",
                    "minimal_workflows",
                    "unlimited_outfit_gacha",
                    "qa_civitai_gap_search",
                    "concurrent_3way_match",
                    "async_civitai_nonblocking",
                    "negative_prompt_wiring",
                    "auto_refine_loop",
                    "history_snapshot_stack",
                    "pitfall_sweetspot_memory",
                    "corridor_pack_share",
                ],
                "gallery_counts": gallery_engine.get_gallery_counts(),
                "memory_summary": {
                    k: v for k, v in memory_engine.list_memory_summary().items() if k != "items"
                },
                "outfit_count": outfit_presets.list_outfits_for_ui().get("total", 45),
                "dual_provider": {
                    "style_provider_override": str(cfg_safe.get("style_provider_override") or ""),
                    "character_provider_override": str(cfg_safe.get("character_provider_override") or ""),
                },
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
    force_refresh = bool(body.get("force_refresh", False))
    hd_precision_mode = bool(body.get("hd_precision_mode", False))
    defer_civitai = bool(body.get("defer_civitai", False))
    include_prompt_reverse = bool(body.get("include_prompt_reverse", False))
    rev_style_mode = str(body.get("style_mode") or base_spec.get("default_prompt_mode") or "natural_en").strip()
    rev_lora_first_purify = bool(body.get("lora_first_purify", True))
    rev_strip_outfit = bool(body.get("strip_outfit", False))
    rev_aspect_id = str(body.get("aspect_id") or "").strip()
    rev_framing_hint = str(body.get("framing_hint") or "").strip()
    rev_extra_instruction = str(body.get("extra_instruction") or "").strip()
    style_provider_eff = provider_override or str(cfg_default.get("style_provider_override") or "").strip() or None
    char_provider_eff = provider_override or str(cfg_default.get("character_provider_override") or "").strip() or None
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
            # Fast incremental auto-scan on first use, base-model switch, or disk LoRA changes (~2ms check, 0 VRAM)
            disk_sig = ""
            if base_spec.get("mode") != "nai_prompt":
                cfg = config_manager.load_raw_config()
                def_sub = str(cfg.get("default_lora_subfolder") or "")
                def_exc = str(cfg.get("default_exclude_subfolders") or "")
                need_scan = style_engine.has_disk_lora_changes(
                    profile_name=profile_name,
                    lora_subfolder=def_sub,
                    exclude_subfolders=def_exc,
                    base_model=base_model,
                    custom_base_model=custom_base_model,
                )
                if need_scan:
                    style_engine.build_or_update_index(
                        profile_name=profile_name,
                        lora_subfolder=def_sub,
                        exclude_subfolders=def_exc,
                        force_rebuild=False,
                        base_model=base_model,
                        custom_base_model=custom_base_model,
                    )
                disk_sig = str((style_engine.load_index(profile_name) or {}).get("disk_sig") or "")

            # Same-image SHA256 local LRU cache (0 Token instant hit when tweaking character/aspect/weights!)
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
            rev_res: Optional[Dict[str, Any]] = None
            want_char = bool(enable_character_match and not manual_query)
            want_rev = bool(include_prompt_reverse and not manual_query and base_spec.get("mode") != "nai_prompt")

            if want_char or want_rev:
                # 2-way or 3-way concurrent execution (Style LoRAs + Character ID + Purified Prompt Reverse!)
                workers = 1 + (1 if want_char else 0) + (1 if want_rev else 0)
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    ctx_style = contextvars.copy_context()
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
                            character_engine.identify_and_match_characters,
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
                            prompt_engine.reverse_prompt_from_image,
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
                    provider_override=style_provider_eff,
                    manual_query=manual_query,
                    base_model=base_model,
                    custom_base_model=custom_base_model,
                    coverage_threshold_mode=coverage_threshold_mode,
                    coverage_threshold=coverage_threshold,
                    hd_precision_mode=hd_precision_mode,
                    defer_civitai=defer_civitai,
                )

            # Merge matched LoRA triggers cleanly onto concurrent reversed prompt + re-apply LoRA-first purifier
            if rev_res and rev_res.get("ok") and rev_res.get("prompt"):
                trigs = str(local_res.get("trigger_prompt") or "").strip()
                p_txt = str(rev_res["prompt"]).strip()
                if rev_lora_first_purify and (local_res.get("matches") or []):
                    p_txt, hits = prompt_engine.purify_prompt_for_loras(p_txt, triggers=trigs, style_mode=rev_style_mode)
                    rev_res["purified_medium"] = True
                    rev_res["stripped_medium_hits"] = int(rev_res.get("stripped_medium_hits") or 0) + hits
                if trigs:
                    to_add = [t.strip() for t in trigs.split(",") if t.strip() and t.strip().lower() not in p_txt.lower()]
                    if to_add:
                        p_txt = f"{', '.join(to_add)}, {p_txt}"
                rev_res["prompt"] = p_txt

            payload = _serialize_match_for_ui(local_res)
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
    lora_first_purify = bool(body.get("lora_first_purify", False))
    strip_outfit = bool(body.get("strip_outfit", False))
    aspect_id = str(body.get("aspect_id") or "").strip()
    framing_hint = str(body.get("framing_hint") or "").strip()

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
                lora_first_purify=lora_first_purify,
                strip_outfit=strip_outfit,
                aspect_id=aspect_id,
                framing_hint=framing_hint,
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
    lora_first_purify = bool(body.get("lora_first_purify", False))
    strip_outfit = bool(body.get("strip_outfit", False))
    aspect_id = str(body.get("aspect_id") or "").strip()
    framing_hint = str(body.get("framing_hint") or "").strip()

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
                lora_first_purify=lora_first_purify,
                strip_outfit=strip_outfit,
                aspect_id=aspect_id,
                framing_hint=framing_hint,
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
    search_civitai_on_gap = bool(body.get("search_civitai_on_gap", True))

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
                search_civitai_on_gap=search_civitai_on_gap,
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
        data = character_engine.list_all_characters_for_ui()
        return web.json_response({"ok": True, **data})
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_outfits_list(request: web.Request) -> web.Response:
    try:
        return web.json_response(outfit_presets.list_outfits_for_ui())
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_outfits_generate(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return _json_err("请求体必须是 JSON 对象")
    except Exception:
        return _json_err("无效的 JSON 请求体")

    def _run_gen() -> Dict[str, Any]:
        tracker = civitai_fallback.TokenUsageTracker()
        tok = civitai_fallback.set_current_token_tracker(tracker)
        try:
            res = outfit_presets.generate_unlimited_outfit(
                str(body.get("theme_id") or "daily"),
                custom_hint=str(body.get("custom_hint") or ""),
                character_hint=str(body.get("character_hint") or ""),
                base_model=str(body.get("base_model") or "krea2"),
                style_mode=str(body.get("style_mode") or "natural_en"),
                avoid_recent=body.get("avoid_recent") if isinstance(body.get("avoid_recent"), list) else None,
                use_api=bool(body.get("use_api", True)),
                provider_override=str(body.get("provider_override") or "").strip() or None,
            )
            res["token_usage"] = tracker.snapshot()
            return res
        finally:
            civitai_fallback.reset_current_token_tracker(tok)

    try:
        res = await asyncio.to_thread(_run_gen)
        return web.json_response(res)
    except Exception as e:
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

    keywords = body.get("keywords") if isinstance(body.get("keywords"), list) else []
    existing_local = body.get("existing_local_matches") if isinstance(body.get("existing_local_matches"), list) else []
    profile_name = str(body.get("profile_name") or "default_style").strip()
    base_model = str(body.get("base_model") or "krea2").strip()
    custom_base_model = str(body.get("custom_base_model") or "").strip()
    style_prompt = str(body.get("style_prompt") or "").strip()
    max_loras = int(body.get("max_loras", 8))
    max_single_weight = float(body.get("max_single_weight", 1.00))
    max_total_weight = float(body.get("max_total_weight", 3.50))
    clip_weight_ratio = float(body.get("clip_weight_ratio", 0.6))
    provider_override = str(body.get("provider_override") or "").strip() or None
    cache_key = re.sub(r"[^a-f0-9]", "", str(body.get("cache_key") or "").strip().lower())[:32]

    def _run_async_civ() -> Dict[str, Any]:
        tracker = civitai_fallback.TokenUsageTracker()
        tok = civitai_fallback.set_current_token_tracker(tracker)
        try:
            reconciled_local, civ_res = civitai_fallback.run_deferred_civitai_search(
                ref_im,
                keywords=keywords,
                existing_local_matches=existing_local,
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
            updated_matches = _serialize_match_for_ui(reconciled_local).get("matches") or []
            # Merge completed Civitai leaderboard + recalled local LoRAs back into the SHA256 cache entry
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
            civitai_fallback.reset_current_token_tracker(tok)

    try:
        res = await asyncio.to_thread(_run_async_civ)
        return web.json_response(res)
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_gallery_find_missing_lora(request: web.Request) -> web.Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return _json_err("请求体必须是 JSON 对象")
    except Exception:
        return _json_err("无效的 JSON 请求体")
    fn = str(body.get("filename") or "").strip()
    if not fn:
        return _json_err("缺少缺失 LoRA 文件名。")
    try:
        res = await asyncio.to_thread(
            studio_engine.find_missing_lora_on_civitai,
            fn,
            display_name=str(body.get("display_name") or ""),
            base_model=str(body.get("base_model") or "krea2"),
            custom_base_model=str(body.get("custom_base_model") or ""),
        )
        return web.json_response(res)
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_gallery_export_pack(request: web.Request) -> web.Response:
    blocked = _check_loopback(request)
    if blocked is not None:
        return blocked
    pack_name = str(request.query.get("name") or "").strip()
    raw_ids = str(request.query.get("ids") or "").strip()
    card_ids = [x.strip() for x in raw_ids.split(",") if x.strip()] if raw_ids else None
    try:
        data, fname, count = await asyncio.to_thread(gallery_engine.export_user_gallery_pack, card_ids, pack_name)
        from urllib.parse import quote as _url_quote
        headers = {
            "Content-Disposition": f"attachment; filename=\"refstyle_pack.refstyle.zip\"; filename*=UTF-8''{_url_quote(fname)}",
            "X-RefStyle-Card-Count": str(count),
        }
        return web.Response(body=data, content_type="application/zip", headers=headers)
    except ValueError as ve:
        return _json_err(str(ve), status=400)
    except Exception as e:
        return _json_err(str(e), status=500)


async def handle_gallery_import_pack(request: web.Request) -> web.Response:
    blocked = _check_loopback(request)
    if blocked is not None:
        return blocked
    try:
        ct = str(request.content_type or "").lower()
        if "json" in ct:
            body = await request.json()
            raw_b64 = str((body or {}).get("pack_b64") or "").strip()
            if "base64," in raw_b64:
                raw_b64 = raw_b64.split("base64,", 1)[1]
            zip_bytes = base64.b64decode(raw_b64)
        else:
            zip_bytes = await request.read()
    except Exception as e:
        return _json_err(f"读取分享包数据失败：{e}", status=400)
    res = await asyncio.to_thread(gallery_engine.import_user_gallery_pack, zip_bytes)
    if not res.get("ok"):
        return _json_err(res.get("error") or "导入失败", status=400)
    return web.json_response(res)


async def handle_memory_constraints(request: web.Request) -> web.Response:
    bm = str(request.query.get("base_model") or "krea2").strip()
    try:
        return web.json_response(await asyncio.to_thread(memory_engine.get_memory_constraints, bm))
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
        memory_engine.flag_lora_pitfall,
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
    res = await asyncio.to_thread(memory_engine.delete_lora_pitfall, pid)
    if not res.get("ok"):
        return _json_err(res.get("error") or "删除避坑失败", status=404)
    return web.json_response(res)


async def handle_external_library_import(request: web.Request) -> web.Response:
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
        character_engine.import_external_library_content,
        str(body.get("filename") or "custom.json"),
        str(body.get("content") or ""),
        str(body.get("lib_type") or "auto"),
    )
    if not res.get("ok"):
        return _json_err(res.get("error") or "导入失败", status=400)
    return web.json_response(res)


async def handle_memory_list(request: web.Request) -> web.Response:
    try:
        return web.json_response(memory_engine.list_memory_summary())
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
        memory_engine.save_verified_recipe,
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
    res = await asyncio.to_thread(memory_engine.delete_verified_recipe, mem_id)
    if not res.get("ok"):
        return _json_err(res.get("error") or "删除失败", status=404)
    return web.json_response(res)


async def handle_benchmark_status(request: web.Request) -> web.Response:
    prof = str(request.query.get("profile_name") or "").strip()
    bm = str(request.query.get("base_model") or "krea2").strip()
    cbm = str(request.query.get("custom_base_model") or "").strip()
    res = await asyncio.to_thread(benchmark_engine.get_benchmark_status, prof, bm, cbm)
    return web.json_response(res)


async def handle_benchmark_save_capture(request: web.Request) -> web.Response:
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
        benchmark_engine.save_benchmark_capture,
        str(body.get("profile_name") or "default_style"),
        str(body.get("lora_filename") or ""),
        str(body.get("image_b64") or ""),
    )
    if not res.get("ok"):
        return _json_err(res.get("error") or "保存基准封面失败", status=400)
    return web.json_response(res)


async def handle_benchmark_clear(request: web.Request) -> web.Response:
    blocked = _check_loopback(request)
    if blocked is not None:
        return blocked
    try:
        body = await request.json()
        prof = str(body.get("profile_name") or "default_style") if isinstance(body, dict) else "default_style"
    except Exception:
        prof = "default_style"
    res = await asyncio.to_thread(benchmark_engine.clear_benchmarks, prof)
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
        routes.post("/refstyle/civitai_search_async")(handle_civitai_search_async)
        routes.post("/refstyle/prompt_reverse")(handle_prompt_reverse)
        routes.post("/refstyle/prompt_optimize")(handle_prompt_optimize)
        routes.post("/refstyle/character_lookup")(handle_character_lookup)
        routes.get("/refstyle/builtin_characters")(handle_builtin_characters)
        routes.get("/refstyle/outfits")(handle_outfits_list)
        routes.post("/refstyle/outfits/generate")(handle_outfits_generate)
        routes.post("/refstyle/external_library/import")(handle_external_library_import)
        routes.get("/refstyle/memory/list")(handle_memory_list)
        routes.post("/refstyle/memory/save")(handle_memory_save)
        routes.delete("/refstyle/memory/{mem_id}")(handle_memory_delete)
        routes.get("/refstyle/memory/constraints")(handle_memory_constraints)
        routes.post("/refstyle/memory/flag_pitfall")(handle_memory_flag_pitfall)
        routes.delete("/refstyle/memory/pitfall/{pitfall_id}")(handle_memory_delete_pitfall)
        routes.get("/refstyle/benchmark/status")(handle_benchmark_status)
        routes.post("/refstyle/benchmark/save_capture")(handle_benchmark_save_capture)
        routes.post("/refstyle/benchmark/clear")(handle_benchmark_clear)
        routes.get("/refstyle/gallery/list")(handle_gallery_list)
        routes.get("/refstyle/gallery/thumb/{scope}/{filename}")(handle_gallery_thumb)
        routes.post("/refstyle/gallery/parse_preview")(handle_gallery_parse_preview)
        routes.post("/refstyle/gallery/add")(handle_gallery_add)
        routes.delete("/refstyle/gallery/user/{card_id}")(handle_gallery_delete_user)
        routes.post("/refstyle/gallery/find_missing_lora")(handle_gallery_find_missing_lora)
        routes.get("/refstyle/gallery/export_pack")(handle_gallery_export_pack)
        routes.post("/refstyle/gallery/import_pack")(handle_gallery_import_pack)
        routes.get("/refstyle/self_check")(handle_self_check)
        routes.get("/refstyle/check_update")(handle_check_update)
        routes.get("/refstyle/preview")(handle_preview)
        _ROUTES_REGISTERED = True
        return True
    except Exception:
        return False
