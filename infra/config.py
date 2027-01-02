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
import re
import stat
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

PLUGIN_DIR = Path(__file__).resolve().parent.parent
PLUGIN_VERSION = "2.3.0"
GITHUB_REPO_SLUG = "xih512750-cmd/ComfyUI-RefStyleLoRA"
TEMPLATE_CONFIG_PATH = PLUGIN_DIR / "config.example.json"
LEGACY_LOCAL_CONFIG_PATH = PLUGIN_DIR / "config.json"

_BUILD_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
_BUILD_PROVENANCE_ID = "e8478709cbd04b662557c67d"

SECRET_FIELD_NAMES = ("api_key", "civitai_api_key")

# Canonical Multi-Base-Model Presets (v1.2.0)
# Each preset controls:
#   - mode: "lora" (local LoRA + online fallback) or "nai_prompt" (direct NAI artist string + Danbooru recipe)
#   - civitai_base: exact Civitai `baseModels` filter ("All" when platform has few native tags)
#   - default_prompt_mode: default Prompt Workbench format (`natural_en` / `moss_tags` / `nai_artist` / `danbooru_tags`)
#   - enable_krea2_catalog: ONLY True for `krea2` (and optionally filename-matched in `all`) so other base models stay clean
#   - extra_search_platforms: whether to surface HuggingFace + LiblibAI links alongside Civitai
BASE_MODEL_PRESETS: List[Dict[str, Any]] = [
    {
        "id": "krea2",
        "label": "Krea 2",
        "display_name": "Krea 2",
        "mode": "lora",
        "civitai_base": "Krea 2",
        "civitai_bases": ["Krea 2", "Krea 2 Turbo"],
        "default_prompt_mode": "natural_en",
        "enable_krea2_catalog": True,
        "extra_search_platforms": False,
        "aliases": ["krea 2", "krea2", "krea-2", "krea_2", "krea", "krea 2 turbo"],
    },
    {
        "id": "moss",
        "label": "MOSS-Image",
        "display_name": "MOSS-Image",
        "mode": "lora",
        "civitai_base": "MOSS Image",
        "civitai_bases": ["MOSS Image"],
        "default_prompt_mode": "moss_tags",
        "enable_krea2_catalog": False,
        "extra_search_platforms": True,
        "aliases": ["moss-image", "moss image", "moss_image", "mossimage", "moss", "openmoss"],
    },
    {
        "id": "nai",
        "label": "NAI (NovelAI V4/V4.5 · 画师串)",
        "display_name": "NAI (NovelAI V4/V4.5)",
        "mode": "nai_prompt",
        "civitai_base": "All",
        "civitai_bases": [],
        "default_prompt_mode": "nai_artist",
        "enable_krea2_catalog": False,
        "extra_search_platforms": False,
        "aliases": ["nai", "novelai", "nai v4", "nai v4.5", "novelai v4", "novelai v4.5", "nai (novelai v4/v4.5)"],
    },
    {
        "id": "illustrious",
        "label": "Illustrious (IL)",
        "display_name": "Illustrious",
        "mode": "lora",
        "civitai_base": "Illustrious",
        "civitai_bases": ["Illustrious"],
        "default_prompt_mode": "danbooru_tags",
        "enable_krea2_catalog": False,
        "extra_search_platforms": False,
        "aliases": ["illustrious", "ilxl", "illustrious-xl", "illustrious (il)"],
    },
    {
        "id": "noobai",
        "label": "NoobAI",
        "display_name": "NoobAI",
        "mode": "lora",
        "civitai_base": "NoobAI",
        "civitai_bases": ["NoobAI"],
        "default_prompt_mode": "danbooru_tags",
        "enable_krea2_catalog": False,
        "extra_search_platforms": False,
        "aliases": ["noobai", "noob-ai", "noob_ai", "noobxl", "noob"],
    },
    {
        "id": "pony",
        "label": "Pony",
        "display_name": "Pony",
        "mode": "lora",
        "civitai_base": "Pony",
        "civitai_bases": ["Pony"],
        "default_prompt_mode": "danbooru_tags",
        "enable_krea2_catalog": False,
        "extra_search_platforms": False,
        "aliases": ["pony", "pony diffusion", "pdxl"],
    },
    {
        "id": "flux",
        "label": "Flux.1 D",
        "display_name": "Flux.1 D",
        "mode": "lora",
        "civitai_base": "Flux.1 D",
        "civitai_bases": ["Flux.1 D", "Flux.1 S"],
        "default_prompt_mode": "natural_en",
        "enable_krea2_catalog": False,
        "extra_search_platforms": False,
        "aliases": ["flux.1 d", "flux.1", "flux1", "flux", "flux.1 dev", "flux-dev", "flux.1 s"],
    },
    {
        "id": "sdxl",
        "label": "SDXL 1.0",
        "display_name": "SDXL 1.0",
        "mode": "lora",
        "civitai_base": "SDXL 1.0",
        "civitai_bases": ["SDXL 1.0"],
        "default_prompt_mode": "danbooru_tags",
        "enable_krea2_catalog": False,
        "extra_search_platforms": False,
        "aliases": ["sdxl 1.0", "sdxl", "sd_xl", "sd-xl"],
    },
    {
        "id": "zimage",
        "label": "Z-Image / Qwen",
        "display_name": "Z-Image / Qwen",
        "mode": "lora",
        "civitai_base": "ZImageTurbo",
        "civitai_bases": ["ZImageTurbo", "ZImageBase", "Qwen", "Qwen 2.1"],
        "default_prompt_mode": "natural_en",
        "enable_krea2_catalog": False,
        "extra_search_platforms": True,
        "aliases": ["z-image / qwen", "z-image", "z_image", "zimage", "zimageturbo", "zimagebase", "qwen", "qwen-image", "qwen_image"],
    },
    {
        "id": "sd15",
        "label": "SD 1.5",
        "display_name": "SD 1.5",
        "mode": "lora",
        "civitai_base": "SD 1.5",
        "civitai_bases": ["SD 1.5"],
        "default_prompt_mode": "danbooru_tags",
        "enable_krea2_catalog": False,
        "extra_search_platforms": False,
        "aliases": ["sd 1.5", "sd1.5", "sd15", "sd_1.5", "sd-1.5"],
    },
    {
        "id": "all",
        "label": "All (全部底模)",
        "display_name": "All",
        "mode": "lora",
        "civitai_base": "All",
        "civitai_bases": [],
        "default_prompt_mode": "natural_en",
        "enable_krea2_catalog": False,
        "extra_search_platforms": False,
        "aliases": ["all", "全部", "全部底模", "all (全部底模)"],
    },
    {
        "id": "custom",
        "label": "自定义底模...",
        "display_name": "Custom",
        "mode": "lora",
        "civitai_base": "All",
        "civitai_bases": [],
        "default_prompt_mode": "natural_en",
        "enable_krea2_catalog": False,
        "extra_search_platforms": True,
        "aliases": ["custom", "自定义", "自定义底模"],
    },
]

_PRESET_BY_ID: Dict[str, Dict[str, Any]] = {p["id"]: p for p in BASE_MODEL_PRESETS}
_PRESET_ALIAS_MAP: Dict[str, str] = {}
for _p in BASE_MODEL_PRESETS:
    _PRESET_ALIAS_MAP[_p["id"].lower()] = _p["id"]
    _PRESET_ALIAS_MAP[_p["display_name"].lower()] = _p["id"]
    _PRESET_ALIAS_MAP[_p["label"].lower()] = _p["id"]
    for _al in _p.get("aliases") or []:
        _PRESET_ALIAS_MAP[_al.lower()] = _p["id"]

# Node dropdown choices: preserves all v1.0/v1.1 exact strings so saved ComfyUI workflows stay 100% compatible
BASE_MODEL_NODE_CHOICES: List[str] = [
    "Krea 2",
    "MOSS-Image",
    "NAI (NovelAI V4/V4.5)",
    "Illustrious",
    "NoobAI",
    "Pony",
    "Flux.1 D",
    "SDXL 1.0",
    "Z-Image / Qwen",
    "SD 1.5",
    "All",
]


def resolve_base_model_spec(base_model: str = "krea2", custom_name: str = "") -> Dict[str, Any]:
    """
    Resolve a base model ID, friendly label, legacy Civitai string, or custom model name
    into a normalized specification dict.
    """
    raw = str(base_model or "").strip()
    custom_clean = str(custom_name or "").strip()

    if not raw:
        return copy.deepcopy(_PRESET_BY_ID["krea2"])

    low = raw.lower()
    matched_id = _PRESET_ALIAS_MAP.get(low)
    if matched_id is None:
        # Unknown string passed directly (e.g. "HiDream", "Chroma", "Lumina 2") -> treat as custom
        matched_id = "custom"
        if not custom_clean:
            custom_clean = raw

    spec = copy.deepcopy(_PRESET_BY_ID[matched_id])
    if matched_id == "custom":
        cname = custom_clean or "Custom"
        spec["display_name"] = cname
        spec["custom_name"] = cname
        if cname.lower() not in ("custom", "all", ""):
            spec["civitai_base"] = cname
            spec["civitai_bases"] = [cname]
        else:
            spec["civitai_base"] = "All"
            spec["civitai_bases"] = []
        spec["extra_search_platforms"] = True
    else:
        spec["custom_name"] = ""
    return spec


def default_profile_for_base_model(
    base_model: str = "krea2",
    custom_name: str = "",
    configured_default_profile: str = "default_style",
) -> str:
    """
    Keep Krea 2 / All seamlessly mapped to the user's configured default profile,
    while isolating other base models into clean dedicated profile caches (`style_<base_id>`).
    """
    spec = resolve_base_model_spec(base_model, custom_name)
    bid = spec["id"]
    if bid in ("krea2", "all"):
        return (configured_default_profile or "default_style").strip() or "default_style"
    if bid == "custom":
        slug = re.sub(r"[^\w\u4e00-\u9fff\-]+", "_", spec["display_name"].lower()).strip("_") or "custom"
        return f"style_custom_{slug[:28]}"
    return f"style_{bid}"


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


def get_analysis_cache_dir() -> Path:
    """External per-image analysis LRU cache directory (outside plugin git repo)."""
    d = get_comfy_user_config_dir() / "analysis_cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_external_library_dir() -> Path:
    """External user JSON/CSV character & outfit library bridge directory (outside plugin repo)."""
    d = get_comfy_user_config_dir() / "external_libraries"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_benchmarks_dir() -> Path:
    """External standardized same-prompt/same-seed LoRA benchmark covers directory."""
    d = get_comfy_user_config_dir() / "benchmarks"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_recipe_memory_dir() -> Path:
    """External Few-Shot ground-truth recipe memory directory."""
    d = get_comfy_user_config_dir() / "recipe_memory"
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
    providers = tpl.setdefault("providers", {})
    # Ensure local zero-cost vision presets are always available even for upgraded legacy configs
    providers.setdefault(
        "ollama",
        {
            "label": "本机 Ollama (Qwen3-VL 等本地视觉模型 · 免Key/0费用)",
            "protocol": "ollama",
            "api_base": "http://127.0.0.1:11434",
            "model": "qwen3-vl:latest",
            "api_key": "",
        },
    )
    providers.setdefault(
        "lmstudio",
        {
            "label": "本机 LM Studio (OpenAI 兼容 · Qwen2.5-VL 等本地视觉 · 免Key/0费用)",
            "protocol": "openai",
            "api_base": "http://127.0.0.1:1234/v1",
            "model": "qwen2.5-vl-7b-instruct",
            "api_key": "",
        },
    )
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
        "style_provider_override",
        "character_provider_override",
        "thinking_mode",
        "allow_soft_nsfw_search",
        "default_base_model",
        "default_custom_base_model",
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
