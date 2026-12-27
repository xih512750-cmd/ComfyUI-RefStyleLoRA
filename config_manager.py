"""
Secure configuration and secret management for ComfyUI-RefStyleLoRA.

Security Guarantees:
1. Real API keys are stored OUTSIDE the plugin repo in:
     ComfyUI/user/default/ComfyUI-RefStyleLoRA/secrets.json
   so `git push`, sharing the plugin folder, or ComfyUI-Manager updates never
   leak or overwrite user credentials.
2. Environment variables take highest precedence:
     REFSTYLE_VLM_API_KEY
     REFSTYLE_VLM_API_BASE
     REFSTYLE_VLM_MODEL
     REFSTYLE_CIVITAI_API_KEY
     REFSTYLE_HTTP_PROXY
3. Public/UI reads (`get_sanitized_config`) NEVER expose plaintext API keys —
   only `has_key` + `key_masked` (e.g. `sk-****8a2f`).
4. Remote access guard: by default only loopback requests (127.0.0.1 / ::1) may
   read or modify settings unless `REFSTYLE_ALLOW_REMOTE_CONFIG=1` is set.
5. URL validation blocks malformed/non-http(s) schemes to reduce SSRF risks.
"""

from __future__ import annotations

import copy
import json
import os
import stat
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

PLUGIN_DIR = Path(__file__).resolve().parent
PLUGIN_VERSION = "1.1.0"
GITHUB_REPO_SLUG = "xih512750-cmd/ComfyUI-RefStyleLoRA"
TEMPLATE_CONFIG_PATH = PLUGIN_DIR / "config.example.json"
LEGACY_LOCAL_CONFIG_PATH = PLUGIN_DIR / "config.json"

_BUILD_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
_BUILD_PROVENANCE_ID = "e8478709cbd04b662557c67d"

SECRET_FIELD_NAMES = ("api_key", "civitai_api_key")

DEFAULT_SLOT_RULES: Dict[str, List[str]] = {
    "base_medium": [
        "03_", "04_", "二次元", "平涂", "线稿", "2.5d", "半写实",
        "anime", "flat", "lineart", "semi-real", "medium",
    ],
    "artist_style": [
        "02_", "05_", "画师", "艺术", "特色", "artist", "style",
        "painter", "watercolor", "impasto", "gothic", "chibi",
    ],
    "lighting_film": [
        "06_", "光影", "氛围", "胶片", "light", "film", "noir",
        "chiaroscuro", "atmosphere", "color",
    ],
    "enhancer_fx": [
        "07_", "增强", "材质", "特效", "enhance", "detail",
        "masterpiece", "texture", "fx",
    ],
}

SLOT_LABELS_ZH: Dict[str, str] = {
    "base_medium": "次元基底",
    "artist_style": "画师/特色画风",
    "lighting_film": "光影胶片",
    "enhancer_fx": "增强/材质特效",
    "general": "通用画风",
}


def get_comfy_user_config_dir() -> Path:
    """Resolve ComfyUI/user/default/ComfyUI-RefStyleLoRA outside the git repo."""
    try:
        import folder_paths  # type: ignore

        user_dir = getattr(folder_paths, "user_directory", None)
        if user_dir:
            return Path(user_dir) / "default" / "ComfyUI-RefStyleLoRA"
    except Exception:
        pass
    # Fallback relative to custom_nodes/<plugin>
    candidate_comfy_root = PLUGIN_DIR.parent.parent
    if (candidate_comfy_root / "user").is_dir():
        return candidate_comfy_root / "user" / "default" / "ComfyUI-RefStyleLoRA"
    return Path.home() / ".comfyui_refstyle_lora"


def get_secrets_path() -> Path:
    return get_comfy_user_config_dir() / "secrets.json"


def get_lora_notes_dir() -> Path:
    d = get_comfy_user_config_dir() / "lora_notes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_index_cache_dir() -> Path:
    cache_dir = PLUGIN_DIR / "index_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


def mask_secret(value: str) -> str:
    """Mask an API key for safe display in UI/logs."""
    s = (value or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "*" * len(s)
    return f"{s[:4]}{'*' * min(12, len(s) - 8)}{s[-4:]}"


def is_valid_http_url(url: str) -> bool:
    s = (url or "").strip()
    if not s:
        return True
    try:
        parsed = urlparse(s)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


def is_loopback_remote(remote_addr: Optional[str]) -> bool:
    """Return True if remote IP is localhost/loopback or remote config is explicitly allowed."""
    if os.environ.get("REFSTYLE_ALLOW_REMOTE_CONFIG", "").strip() in ("1", "true", "yes"):
        return True
    if not remote_addr:
        return False
    ip = remote_addr.strip().lower()
    if ip.startswith("::ffff:"):
        ip = ip[7:]
    return ip in ("127.0.0.1", "::1", "localhost")


def _read_json_safe(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _load_template() -> Dict[str, Any]:
    tpl = _read_json_safe(TEMPLATE_CONFIG_PATH)
    if "slot_rules" not in tpl:
        tpl["slot_rules"] = copy.deepcopy(DEFAULT_SLOT_RULES)
    if "providers" not in tpl:
        tpl["providers"] = {}
    return tpl


def load_raw_config() -> Dict[str, Any]:
    """
    INTERNAL USE ONLY — returns merged config WITH plaintext keys.
    NEVER send the output of this function to frontend JS, logs, or PNG metadata!
    """
    cfg = _load_template()
    # Legacy plugin-dir config.json (lower priority than external user secrets.json)
    legacy = _read_json_safe(LEGACY_LOCAL_CONFIG_PATH)
    if legacy:
        cfg = _deep_merge(cfg, legacy)
    # Primary external user secrets.json
    user_cfg = _read_json_safe(get_secrets_path())
    if user_cfg:
        cfg = _deep_merge(cfg, user_cfg)

    # Highest precedence: environment variables
    env_proxy = os.environ.get("REFSTYLE_HTTP_PROXY", "").strip()
    if env_proxy:
        cfg["http_proxy"] = env_proxy

    env_civ = os.environ.get("REFSTYLE_CIVITAI_API_KEY", "").strip()
    if env_civ:
        cfg["civitai_api_key"] = env_civ

    active = cfg.get("active_provider", "deepseek")
    providers = cfg.setdefault("providers", {})
    active_p = providers.setdefault(active, {"protocol": "openai", "api_base": "", "model": "", "api_key": ""})

    env_vlm_key = os.environ.get("REFSTYLE_VLM_API_KEY", "").strip()
    env_vlm_base = os.environ.get("REFSTYLE_VLM_API_BASE", "").strip()
    env_vlm_model = os.environ.get("REFSTYLE_VLM_MODEL", "").strip()
    if env_vlm_key:
        active_p["api_key"] = env_vlm_key
    if env_vlm_base:
        active_p["api_base"] = env_vlm_base
    if env_vlm_model:
        active_p["model"] = env_vlm_model

    return cfg


def get_active_provider_config(provider_override: Optional[str] = None) -> Tuple[str, Dict[str, Any], Dict[str, Any]]:
    """
    INTERNAL USE ONLY.
    Returns (provider_id, provider_dict_with_secret, full_cfg).
    """
    cfg = load_raw_config()
    pid = (provider_override or "").strip()
    if not pid or pid == "default":
        pid = cfg.get("active_provider", "deepseek")
    providers = cfg.get("providers") or {}
    if pid not in providers:
        pid = next(iter(providers.keys()), "deepseek")
    pdict = copy.deepcopy(providers.get(pid) or {})
    return pid, pdict, cfg


def get_sanitized_config() -> Dict[str, Any]:
    """
    SAFE FOR FRONTEND / UI / LOGS.
    Strips every plaintext API key and replaces with `has_key` + `key_masked`.
    """
    cfg = load_raw_config()
    safe = copy.deepcopy(cfg)
    safe.pop("_comment", None)

    civ_key = str(safe.pop("civitai_api_key", "") or "").strip()
    safe["civitai_has_key"] = bool(civ_key)
    safe["civitai_key_masked"] = mask_secret(civ_key)
    safe["civitai_key_source"] = (
        "env" if os.environ.get("REFSTYLE_CIVITAI_API_KEY", "").strip()
        else ("user_secrets" if civ_key else "none")
    )

    env_vlm_set = bool(os.environ.get("REFSTYLE_VLM_API_KEY", "").strip())
    active_pid = safe.get("active_provider", "deepseek")
    safe_providers: Dict[str, Any] = {}
    for pid, pdata in (safe.get("providers") or {}).items():
        if not isinstance(pdata, dict):
            continue
        p = copy.deepcopy(pdata)
        raw_k = str(p.pop("api_key", "") or "").strip()
        p["has_key"] = bool(raw_k)
        p["key_masked"] = mask_secret(raw_k)
        p["key_source"] = (
            "env" if (env_vlm_set and pid == active_pid)
            else ("user_secrets" if raw_k else "none")
        )
        safe_providers[pid] = p
    safe["providers"] = safe_providers
    safe["secrets_storage_path"] = str(get_secrets_path())
    return safe


def save_user_config_patch(patch: Dict[str, Any]) -> Dict[str, Any]:
    """
    Merge user settings from sidebar into external ComfyUI/user/.../secrets.json.
    Special handling for API keys:
      - Omitted or empty string `""` keeps existing saved key (prevents accidental wipe).
      - Explicit `"__CLEAR__"` clears the saved key.
      - Any other non-empty string updates the key.
    Returns sanitized config (never plaintext keys).
    """
    secrets_path = get_secrets_path()
    secrets_path.parent.mkdir(parents=True, exist_ok=True)
    existing = _read_json_safe(secrets_path)
    merged = _deep_merge(_load_template(), existing)
    merged.pop("_comment", None)

    # Validate URL fields before persisting
    if "http_proxy" in patch:
        proxy_val = str(patch["http_proxy"] or "").strip()
        if proxy_val and not is_valid_http_url(proxy_val):
            raise ValueError("Invalid http_proxy URL (must start with http:// or https://)")
        merged["http_proxy"] = proxy_val

    for scalar_key in (
        "active_provider",
        "thinking_mode",
        "allow_soft_nsfw_search",
        "default_profile",
        "default_lora_subfolder",
        "default_exclude_subfolders",
        "default_character_subfolders",
    ):
        if scalar_key in patch:
            merged[scalar_key] = patch[scalar_key]

    if "slot_rules" in patch and isinstance(patch["slot_rules"], dict):
        clean_rules: Dict[str, List[str]] = {}
        for slot, kws in patch["slot_rules"].items():
            if isinstance(kws, str):
                kw_list = [x.strip() for x in kws.split(",") if x.strip()]
            elif isinstance(kws, list):
                kw_list = [str(x).strip() for x in kws if str(x).strip()]
            else:
                continue
            clean_rules[str(slot).strip()] = kw_list
        if clean_rules:
            merged["slot_rules"] = clean_rules

    if "civitai_api_key" in patch:
        raw = str(patch["civitai_api_key"] or "").strip()
        if raw == "__CLEAR__":
            merged["civitai_api_key"] = ""
        elif raw:
            merged["civitai_api_key"] = raw

    if "providers" in patch and isinstance(patch["providers"], dict):
        providers = merged.setdefault("providers", {})
        for pid, ppatch in patch["providers"].items():
            if not isinstance(ppatch, dict):
                continue
            cur = providers.setdefault(pid, {"label": pid, "protocol": "openai", "api_base": "", "model": "", "api_key": ""})
            if "api_base" in ppatch:
                base_val = str(ppatch["api_base"] or "").strip()
                if base_val and not is_valid_http_url(base_val):
                    raise ValueError(f"Invalid api_base URL for provider '{pid}'")
                cur["api_base"] = base_val
            for f in ("label", "protocol", "model"):
                if f in ppatch:
                    cur[f] = str(ppatch[f] or "").strip()
            if "api_key" in ppatch:
                raw_k = str(ppatch["api_key"] or "").strip()
                if raw_k == "__CLEAR__":
                    cur["api_key"] = ""
                elif raw_k:
                    cur["api_key"] = raw_k

    # Atomic write with owner-only permissions on POSIX
    tmp_path = secrets_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(secrets_path)
    try:
        os.chmod(secrets_path, stat.S_IRUSR | stat.S_IWUSR)
    except Exception:
        pass

    return get_sanitized_config()


def get_requests_proxies(cfg: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, str]]:
    """Return requests-compatible proxies dict if configured, else None (lets requests use system proxy)."""
    c = cfg if cfg is not None else load_raw_config()
    p = str(c.get("http_proxy") or "").strip()
    if p:
        return {"http": p, "https": p}
    return None
