"""
Unified Prompt Workbench Engine for ComfyUI-RefStyleLoRA:
  1. Image-to-Prompt Reverse Captioning (`reverse_prompt_from_image`):
     - `full`: complete subject + pose + outfit + composition + lighting + art style
     - `style_only`: pure art style, lighting, color palette, camera & atmosphere (strip character identity for easy character swap)
  2. Prompt Optimization / Expansion / Reference-Style Fusion / Translation / Refinement (`optimize_prompt`):
     - `enhance`: expand rough Chinese/English ideas into rich, production-grade AI art prompts
     - `fuse_ref`: rewrite the user's draft scene/character to match the Reference Image's exact lighting, brushwork, color & atmosphere
     - `translate_en`: faithful, natural AI-art English translation without unwanted additions
     - `concise`: tighten & deduplicate bloated prompts for sharper token adherence

Output formats (`style_mode`):
  - `natural_en`: rich natural-language English prompt (ideal for Krea 2 / Flux / Qwen / Z-Image)
  - `natural_zh`: rich natural-language Chinese prompt (ideal for Krea 2 Qwen3-VL / readable editing)
  - `danbooru_tags`: clean comma-separated Danbooru English tags (ideal for SDXL / Illustrious / NoobAI / Pony)

Reuses `civitai_fallback.call_vlm_with_images` (100% shares secure secrets, direct-first routing, key redaction).
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, Optional

from PIL import Image

try:
    from . import civitai_fallback, config_manager
except ImportError:
    import civitai_fallback  # type: ignore
    import config_manager  # type: ignore


_BUILD_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
_BUILD_PROVENANCE_ID = "e8478709cbd04b662557c67d"

_FORMAT_GUIDES = {
    "natural_en": (
        "Output ONE cohesive, vivid natural-language English prompt optimized for modern diffusion models "
        "(Krea 2 / Flux / Qwen / Z-Image / MOSS-Image Qwen text encoder). Describe subject, expression/pose, "
        "clothing materials, camera angle/composition, lighting/shadows, color palette, and rendering brushwork smoothly in natural prose."
    ),
    "natural_zh": (
        "输出一段连贯、画面感极强的中文自然语言提示词（适配 Krea 2 / Qwen / MOSS-Image 等支持中文的底模，也便于直接阅读修改）。"
        "依次自然融合主体动作神态、服装材质、镜头构图、环境场景、光影阴影、色彩氛围与画风笔触。"
    ),
    "moss_tags": (
        "Output a structured prompt tailored for OpenMOSS MOSS-Image (5B DiT + Qwen text encoder) following the official "
        "tag order: Quality -> Score -> Meta -> Year -> Character -> Series -> @artist -> General visual tags "
        "(e.g. `masterpiece, best quality, high aesthetic, newest, 1girl, character_name, series_name, @artist_style, ...`), "
        "optionally ending with 1 concise natural-language lighting & composition sentence for Qwen encoder nuance. "
        "Omit Character/Series when style-only scope is requested."
    ),
    "nai_artist": (
        "Output a ready-to-paste NovelAI V4 / V4.5 (NAI) positive prompt using authentic NAI syntax: "
        "start with artist blend tags (`artist:<name>` with subtle NAI weighting like `1.15::artist:xxx::` or `{artist:yyy}`), "
        "followed by quality & aesthetics (`very aesthetic, masterpiece, no text`), then structured Danbooru tags for subject/character, "
        "outfit, pose, background, lighting, color palette, and rendering style separated by `, `."
    ),
    "danbooru_tags": (
        "Output a clean comma-separated list of standard Danbooru/Booru English tags optimized for SDXL / Illustrious / NoobAI / Pony "
        "(e.g. `masterpiece, best quality, 1girl, ...`). Group logically: quality -> subject/appearance -> pose/expression -> "
        "outfit -> background/composition -> lighting/color -> rendering style. Use lowercase tags separated by `, `."
    ),
}


def _clean_prompt_output(raw: str) -> str:
    txt = (raw or "").strip()
    # Strip markdown fences or leading labels if the model added them
    m = re.search(r"```(?:\w+)?\s*(.*?)\s*```", txt, flags=re.S)
    if m:
        txt = m.group(1).strip()
    txt = re.sub(r"^(?:prompt|positive prompt|提示词|正面提示词)\s*[:：]\s*", "", txt, flags=re.I).strip()
    # Strip wrapping quotes
    if len(txt) >= 2 and ((txt[0] == '"' and txt[-1] == '"') or (txt[0] == "'" and txt[-1] == "'")):
        txt = txt[1:-1].strip()
    return txt


def _resolve_workbench_thinking_mode() -> str:
    """Use fast low-thinking (or disabled if user chose disabled) so prompt edits return in ~3-8s."""
    cfg = config_manager.load_raw_config()
    tm = str(cfg.get("thinking_mode", "high")).strip().lower()
    return "disabled" if tm == "disabled" else "low"


def reverse_prompt_from_image(
    reference_image: Image.Image,
    style_mode: str = "natural_en",
    reverse_scope: str = "full",
    triggers: str = "",
    extra_instruction: str = "",
    provider_override: Optional[str] = None,
    base_model: str = "",
    custom_base_model: str = "",
) -> Dict[str, Any]:
    """Reverse-engineer a high-quality prompt from `reference_image`."""
    t0 = time.perf_counter()
    base_spec = config_manager.resolve_base_model_spec(base_model, custom_base_model) if base_model else None
    fmt = style_mode if style_mode in _FORMAT_GUIDES else (
        base_spec["default_prompt_mode"] if base_spec else "natural_en"
    )
    fmt_rule = _FORMAT_GUIDES[fmt]
    target_model_desc = base_spec["display_name"] if base_spec else "Krea 2 / Flux / MOSS / NAI / SDXL / Illustrious"

    if reverse_scope == "style_only":
        scope_rule = (
            "IMPORTANT SCOPE (Style & Atmosphere ONLY): STRICTLY EXCLUDE the character's identity, hair/eye color, "
            "gender, outfit, and specific foreground character pose. Extract ONLY the camera/composition feel, "
            "environment lighting, shadow contrast, color palette, optical effects (bloom/chromatic aberration/bokeh), "
            "and artistic rendering/brushwork style so the user can apply this exact look to a DIFFERENT character."
        )
    else:
        scope_rule = (
            "SCOPE (Full Image): Faithfully capture EVERY key visual detail of the image — character appearance/hair/eyes/expression, "
            "dynamic pose, clothing & accessory materials, camera angle & framing, background environment, "
            "lighting & shadow direction, color harmony, optical effects, and rendering art style."
        )

    trig_clean = (triggers or "").strip()
    trig_rule = (
        f"\n- Naturally incorporate these active style/LoRA/artist tags near the start (do not duplicate): {trig_clean}"
        if trig_clean
        else ""
    )
    extra_clean = (extra_instruction or "").strip()
    extra_rule = f"\n- Additional user requirement: {extra_clean}" if extra_clean else ""

    prompt = f"""You are a master AI image prompt engineer specializing in {target_model_desc}.
Carefully analyze the provided image and write a ready-to-use positive image generation prompt tailored for {target_model_desc}.

Rules:
- {fmt_rule}
- {scope_rule}{trig_rule}{extra_rule}
- Output ONLY the final prompt text itself. No explanations, no titles, no markdown code fences, no bullet lists."""

    try:
        raw = civitai_fallback.call_vlm_with_images(
            prompt,
            [reference_image],
            provider_override=provider_override,
            max_tokens=1536,
            timeout=90,
            thinking_mode=_resolve_workbench_thinking_mode(),
        )
        out_prompt = _clean_prompt_output(raw)
        if not out_prompt:
            raise ValueError("模型返回提示词为空")
        return {
            "ok": True,
            "prompt": out_prompt,
            "style_mode": fmt,
            "reverse_scope": reverse_scope,
            "elapsed_sec": round(time.perf_counter() - t0, 2),
        }
    except Exception as e:
        return {
            "ok": False,
            "prompt": "",
            "error": civitai_fallback._sanitize_error_msg(str(e)),
            "elapsed_sec": round(time.perf_counter() - t0, 2),
        }


def optimize_prompt(
    draft_prompt: str,
    action: str = "enhance",
    style_mode: str = "natural_en",
    reference_image: Optional[Image.Image] = None,
    triggers: str = "",
    user_instruction: str = "",
    provider_override: Optional[str] = None,
    base_model: str = "",
    custom_base_model: str = "",
) -> Dict[str, Any]:
    """
    Optimize, expand, style-fuse, translate, or condense a user's prompt draft right inside ComfyUI.
    """
    t0 = time.perf_counter()
    draft = (draft_prompt or "").strip()
    if not draft:
        return {"ok": False, "prompt": "", "error": "请先在提示词框内输入草稿内容（或先点「反推」/「读取画布」）。"}

    base_spec = config_manager.resolve_base_model_spec(base_model, custom_base_model) if base_model else None
    fmt = style_mode if style_mode in _FORMAT_GUIDES else (
        base_spec["default_prompt_mode"] if base_spec else "natural_en"
    )
    fmt_rule = _FORMAT_GUIDES[fmt]
    target_model_desc = base_spec["display_name"] if base_spec else "Krea 2 / Flux / MOSS / NAI / SDXL / Illustrious"
    act = (action or "enhance").strip().lower()

    if act == "fuse_ref" and reference_image is None:
        return {"ok": False, "prompt": "", "error": "「融合参考图画风」需要先在上方拖入或粘贴一张参考图。"}

    action_rules = {
        "enhance": (
            "TASK: Expand and upgrade the user's draft idea into a vivid, professional AI generation prompt. "
            "Preserve ALL user-specified characters, actions, clothing, and plot elements faithfully, while enriching "
            "cinematic composition/camera angle, expressive lighting & shadow contrast, material textures, color harmony, "
            "and crisp rendering style details."
        ),
        "fuse_ref": (
            "TASK: Rewrite and enrich the user's draft prompt so that the user's subject/character/action is rendered "
            "in the EXACT visual style, lighting direction, shadow contrast, color palette, optical effects, and brushwork "
            "of the attached Reference Image. Keep the user's character & story from the draft, and transplant ONLY the "
            "visual aesthetic/lighting/atmosphere from the Reference Image!"
        ),
        "translate_en": (
            "TASK: Faithfully translate the user's draft into idiomatic, natural AI-art English prompt wording. "
            "Keep exact meaning and every detail; do NOT invent unrelated characters, outfits, or extra scenes."
        ),
        "concise": (
            "TASK: Condense and purify the user's prompt. Remove redundant filler words, contradictory modifiers, "
            "and fluff while keeping every important visual subject, composition, lighting, and style cue sharp and high-impact."
        ),
    }
    act_rule = action_rules.get(act, action_rules["enhance"])

    trig_clean = (triggers or "").strip()
    trig_rule = (
        f"\n- Keep or naturally weave in these active LoRA trigger words without duplication: {trig_clean}"
        if trig_clean
        else ""
    )
    inst_clean = (user_instruction or "").strip()
    inst_rule = f"\n- Specific user edit instruction (MUST follow): {inst_clean}" if inst_clean else ""

    prompt = f"""You are an expert AI image prompt writer and editor specializing in {target_model_desc}.

{act_rule}

Output format rule:
- {fmt_rule}{trig_rule}{inst_rule}
- Output ONLY the final polished prompt text. No explanations, no headers, no quotes, no markdown fences.

User's current prompt draft:
{draft}"""

    images = [reference_image] if (act == "fuse_ref" and reference_image is not None) else []
    try:
        raw = civitai_fallback.call_vlm_with_images(
            prompt,
            images,
            provider_override=provider_override,
            max_tokens=1536,
            timeout=90,
            thinking_mode=_resolve_workbench_thinking_mode(),
        )
        out_prompt = _clean_prompt_output(raw)
        if not out_prompt:
            raise ValueError("模型返回优化结果为空")
        return {
            "ok": True,
            "prompt": out_prompt,
            "action": act,
            "style_mode": fmt,
            "elapsed_sec": round(time.perf_counter() - t0, 2),
        }
    except Exception as e:
        return {
            "ok": False,
            "prompt": "",
            "error": civitai_fallback._sanitize_error_msg(str(e)),
            "elapsed_sec": round(time.perf_counter() - t0, 2),
        }
