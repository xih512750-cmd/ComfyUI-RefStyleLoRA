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
from typing import Any, Dict, List, Optional, Tuple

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
        "Output a prompt optimized for OpenMOSS MOSS-Image (5B DiT + Qwen3.5-9B text encoder): "
        "combine concise structured tags (`Quality -> Score -> Meta -> Year -> Character -> Series -> @artist -> General`) "
        "with rich natural-language sentences describing spatial layout, lighting, materials, color palette, and brushwork "
        "(MOSS-Image excels at descriptive natural prose; wrap any literal in-image text in double quotes). "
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


# Deterministic post-processing patterns to strip conflicting medium/rendering labels
# when style LoRAs are active ("LoRA-First Zero-Medium Purification").
_MEDIUM_STRIP_PATTERNS: Tuple[re.Pattern, ...] = tuple(
    re.compile(p, flags=re.IGNORECASE)
    for p in (
        # English compound medium/style phrases (longest first)
        r"\b(?:rendered\s+in|in\s+the\s+style\s+of|in\s+a)\s+(?:crisp\s+|clean\s+|vibrant\s+|polished\s+|exquisite\s+|glossy\s+|luminous\s+)?(?:2d\s+|2\.5d\s+)?(?:japanese\s+)?(?:anime|manga|painterly|semi-painterly|cel-shaded|watercolor|oil\s+painting|digital\s+painting)[^.,;]{0,40}",
        r"\b(?:(?:high-detail|ultra-detailed|crisp|clean|modern|vibrant|polished|hand-drawn|flat|2d|2\.5d)\s+){0,3}"
        r"(?:japanese\s+)?(?:anime|manga)\s+(?:key\s+visual|cg\s+)?(?:illustration|art\s+style|art|style|painting|drawing|key\s+art|film\s+still)\b",
        r"\b(?:semi-realistic|painterly|digital|fantasy|traditional)\s+(?:anime\s+)?(?:oil\s+|watercolor\s+|acrylic\s+|gouache\s+)?(?:painting|illustration|digital\s+art|artwork|cg\s+art|cg)\b",
        r"\b(?:flat\s+)?(?:cel[-\s]?shad(?:ed|ing)|flat\s+color(?:ing)?|impasto\s+brushwork|thick\s+impasto|oil\s+painting\s+style|watercolor\s+style|watercolor\s+wash|gouache\s+style|pencil\s+sketch\s+style|graphite\s+sketch(?:ing)?|charcoal\s+crosshatching|ink\s+lineart|anime\s+lineart|digital\s+painting|digital\s+illustration|digital\s+art|2d\s+illustration|2\.5d\s+render|3d\s+cg\s+render)\b",
        # Chinese medium/style labels (with optional leading adjectives & compound combos like 赛璐璐平涂上色)
        r"(?:精致|高清|极清|唯美|细腻|日系){0,2}(?:二次元|动漫|漫画|轻小说|赛璐璐|平涂|厚涂|水彩|油画|素描|铅笔|半写实|2\.5D)+(?:风格|画风|插画|手绘|上色|线稿|CG|质感插画|渲染风格)?",
    )
)

_ASPECT_FRAMING_GUIDES: Dict[str, str] = {
    "9:16": "vertical 9:16 tall portrait frame (emphasize strong vertical flow, clean headroom, avoid cramping limbs near horizontal borders)",
    "2:3": "vertical 2:3 classic portrait frame (balanced upright subject framing)",
    "3:4": "vertical 3:4 editorial portrait frame (clean upper-to-three-quarter framing)",
    "1:1": "balanced 1:1 square frame (centered focal composition)",
    "4:3": "horizontal 4:3 classic frame (balanced environmental breathing room)",
    "3:2": "horizontal 3:2 cinematic photographic frame (natural left/right spatial depth)",
    "16:9": "widescreen 16:9 horizontal cinematic frame (expansive lateral composition, rule-of-thirds placement)",
    "21:9": "ultra-wide 21:9 anamorphic cinema frame (sweeping panoramic horizontal staging)",
}


def purify_prompt_for_loras(
    text: str,
    triggers: str = "",
    style_mode: str = "natural_en",
) -> Tuple[str, int]:
    """
    Deterministically strip conflicting art-medium/style labels (e.g. 'anime illustration',
    'cel shading', 'watercolor', 'oil painting') so mounted style LoRAs hold full rendering authority,
    while strictly protecting all active LoRA trigger words verbatim.
    Returns (purified_text, removed_hits_count).
    """
    s = str(text or "").strip()
    if not s:
        return s, 0

    # 1. Protect active LoRA trigger words with unique tokens so triggers like 'linanime' or 'modare_style' are NEVER touched
    trig_tokens = [t.strip() for t in re.split(r"[,;\n]+", str(triggers or "")) if t.strip()]
    trig_tokens.sort(key=len, reverse=True)
    placeholders: List[Tuple[str, str]] = []
    protected = s
    for idx, trig in enumerate(trig_tokens):
        ph = f"__RSLTRIG{idx}__"
        pat = re.compile(re.escape(trig), flags=re.IGNORECASE)
        if pat.search(protected):
            protected = pat.sub(ph, protected)
            placeholders.append((ph, trig))

    # 2. Strip medium/style conflict phrases
    removed_hits = 0
    for pat in _MEDIUM_STRIP_PATTERNS:
        protected, n = pat.subn("", protected)
        removed_hits += n

    # 3. Restore protected trigger words verbatim
    for ph, trig in placeholders:
        protected = protected.replace(ph, trig)

    # 4. Clean orphaned punctuation / dangling prepositions/connectors without harming prose
    for _ in range(3):
        protected = re.sub(r"(?:^|[,，;；.]\s*)(?:with|and|in|of|featuring|using)\b(?=\s*(?:[,，;；.]|$|\b(?:with|and|in|of)\b))", "", protected, flags=re.IGNORECASE)
        protected = re.sub(r"\s+\b(?:with|and|in|of|featuring|using)\b\s*([,.;])", r"\1", protected, flags=re.IGNORECASE)
        protected = re.sub(r"\b(?:with|and|in|of)\s+(?:and|with|in|of)\b", "", protected, flags=re.IGNORECASE)
        protected = re.sub(r"\s*,\s*(?:,\s*)+", ", ", protected)
        protected = re.sub(r"\s*，\s*(?:，\s*)+", "，", protected)
    protected = re.sub(r"\s+([,.;:!?])", r"\1", protected)
    protected = re.sub(r",\s*\.", ".", protected)
    protected = re.sub(r"\.\s*\.", ".", protected)
    protected = re.sub(r"\s{2,}", " ", protected)
    protected = protected.strip(" ,，;；")

    # Safety fallback: never wipe out the entire prompt if the input was ONLY medium words
    if len(protected) < 8:
        return s, 0
    return protected, removed_hits


def _build_framing_aspect_rule(aspect_id: str = "", framing_hint: str = "") -> str:
    ar = str(aspect_id or "").strip()
    fr = str(framing_hint or "").strip()
    if not ar and not fr:
        return ""
    ar_desc = _ASPECT_FRAMING_GUIDES.get(ar, f"{ar} aspect-ratio frame" if ar else "")
    fr_low = fr.lower()
    is_tight = any(
        k in fr_low
        for k in ("close-up", "closeup", "bust", "portrait", "headshot", "face", "特写", "头像", "大头")
    )
    is_upper = any(
        k in fr_low
        for k in ("upper body", "waist-up", "half-body", "medium shot", "半身", "腰部以上")
    )
    omit_rule = ""
    if is_tight:
        omit_rule = (
            " STRICTLY OMIT all out-of-frame lower-body/limb descriptions (NO legs, feet, shoes, skirts, pants, "
            "or full-body stance outside the close-up crop) to prevent anatomical distortion."
        )
    elif is_upper:
        omit_rule = (
            " STRICTLY OMIT all out-of-frame lower-body descriptions below the waist/hips "
            "(NO shoes, socks, ankles, or legs outside the upper-body crop) to prevent limb errors."
        )
    parts = []
    if ar_desc:
        parts.append(f"Target canvas framing: {ar_desc}.")
    if fr:
        parts.append(f"Lock this exact shot framing in the VERY FIRST phrase: {fr}.")
    return (
        "\n- FRAMING & CANVAS ALIGNMENT LOCK: "
        + " ".join(parts)
        + omit_rule
    )


def reverse_prompt_from_image(
    reference_image: Image.Image,
    style_mode: str = "natural_en",
    reverse_scope: str = "full",
    triggers: str = "",
    extra_instruction: str = "",
    provider_override: Optional[str] = None,
    base_model: str = "",
    custom_base_model: str = "",
    lora_first_purify: bool = False,
    strip_outfit: bool = False,
    aspect_id: str = "",
    framing_hint: str = "",
) -> Dict[str, Any]:
    """Reverse-engineer a high-quality prompt from `reference_image` with optional LoRA-first purification,
    outfit yielding, and framing/aspect lock."""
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
            "and atmosphere so the user can apply this exact look to a DIFFERENT character."
        )
    else:
        scope_rule = (
            "SCOPE (Full Image): Faithfully capture key visual details — subject appearance/expression, dynamic pose, "
            "camera angle & framing, background environment, lighting & shadow direction, color harmony, optical effects, "
            "and surface material cues."
        )

    lora_purify_rule = ""
    if lora_first_purify and fmt != "nai_artist":
        lora_purify_rule = (
            "\n- LORA-FIRST ZERO-MEDIUM RULE (CRITICAL): Active style LoRAs are mounted and will control the art medium "
            "and brushwork. DO NOT write generic rendering/medium/style words (such as 'anime illustration', '2D anime style', "
            "'cel shading', 'watercolor', 'oil painting', 'impasto brushwork', 'digital painting', 'semi-realistic anime', "
            "'2.5D CG', 'sketch style'). Describe ONLY composition, camera framing, lighting direction/quality, color palette, "
            "material textures, environment, and subject pose/expression — keep ONLY the active LoRA trigger words provided below."
        )

    outfit_rule = ""
    if strip_outfit and reverse_scope != "style_only":
        outfit_rule = (
            "\n- OUTFIT YIELD RULE (CRITICAL): A separate character LoRA or custom outfit will provide the clothing. "
            "STRICTLY OMIT the reference image's original clothing, uniform, dress, coat, cape, gloves, socks, shoes, hats, "
            "and outfit color descriptions so they NEVER clash or bleed colors with the target character's outfit."
        )

    framing_rule = _build_framing_aspect_rule(aspect_id=aspect_id, framing_hint=framing_hint)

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
- {scope_rule}{lora_purify_rule}{outfit_rule}{framing_rule}{trig_rule}{extra_rule}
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
        stripped_hits = 0
        if lora_first_purify and fmt != "nai_artist":
            out_prompt, stripped_hits = purify_prompt_for_loras(out_prompt, triggers=trig_clean, style_mode=fmt)
        return {
            "ok": True,
            "prompt": out_prompt,
            "style_mode": fmt,
            "reverse_scope": reverse_scope,
            "purified_medium": bool(lora_first_purify and fmt != "nai_artist"),
            "stripped_medium_hits": stripped_hits,
            "stripped_outfit": bool(strip_outfit and reverse_scope != "style_only"),
            "aligned_aspect": str(aspect_id or "").strip(),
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
    lora_first_purify: bool = False,
    strip_outfit: bool = False,
    aspect_id: str = "",
    framing_hint: str = "",
) -> Dict[str, Any]:
    """
    Optimize, expand, style-fuse, translate, or condense a user's prompt draft right inside ComfyUI,
    with optional LoRA-first medium purification, outfit yielding, and framing/aspect lock.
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
            "Preserve ALL user-specified characters, actions, and plot elements faithfully, while enriching "
            "cinematic composition/camera angle, expressive lighting & shadow contrast, material textures, and color harmony."
        ),
        "fuse_ref": (
            "TASK: Rewrite and enrich the user's draft prompt so that the user's subject/character/action is rendered "
            "in the EXACT visual atmosphere, lighting direction, shadow contrast, color palette, and optical effects "
            "of the attached Reference Image. Keep the user's character & story from the draft, and transplant ONLY the "
            "visual aesthetic/lighting/atmosphere from the Reference Image!"
        ),
        "translate_en": (
            "TASK: Faithfully translate the user's draft into idiomatic, natural AI-art English prompt wording. "
            "Keep exact meaning and every detail; do NOT invent unrelated characters, outfits, or extra scenes."
        ),
        "concise": (
            "TASK: Condense and purify the user's prompt. Remove redundant filler words, contradictory modifiers, "
            "and fluff while keeping every important visual subject, composition, lighting, and atmosphere cue sharp and high-impact."
        ),
    }
    act_rule = action_rules.get(act, action_rules["enhance"])

    lora_purify_rule = ""
    if lora_first_purify and fmt != "nai_artist" and act != "translate_en":
        lora_purify_rule = (
            "\n- LORA-FIRST ZERO-MEDIUM RULE: Active style LoRAs handle the rendering style and brushwork. "
            "STRIP any generic medium/style words ('anime illustration', 'cel shading', 'watercolor', 'oil painting', "
            "'digital art', '2D anime style', 'semi-realistic', 'sketch style') while keeping composition, lighting, "
            "color palette, material surfaces, pose, and active LoRA trigger words intact."
        )

    outfit_rule = ""
    if strip_outfit and act != "translate_en":
        outfit_rule = (
            "\n- OUTFIT YIELD RULE: Remove original clothing/uniform/dress/shoe/hat descriptions from the prompt "
            "so they do not conflict with the active character LoRA or custom outfit."
        )

    framing_rule = _build_framing_aspect_rule(aspect_id=aspect_id, framing_hint=framing_hint) if act != "translate_en" else ""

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
- {fmt_rule}{lora_purify_rule}{outfit_rule}{framing_rule}{trig_rule}{inst_rule}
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
        stripped_hits = 0
        if lora_first_purify and fmt != "nai_artist" and act != "translate_en":
            out_prompt, stripped_hits = purify_prompt_for_loras(out_prompt, triggers=trig_clean, style_mode=fmt)
        return {
            "ok": True,
            "prompt": out_prompt,
            "action": act,
            "style_mode": fmt,
            "purified_medium": bool(lora_first_purify and fmt != "nai_artist" and act != "translate_en"),
            "stripped_medium_hits": stripped_hits,
            "stripped_outfit": bool(strip_outfit and act != "translate_en"),
            "aligned_aspect": str(aspect_id or "").strip(),
            "elapsed_sec": round(time.perf_counter() - t0, 2),
        }
    except Exception as e:
        return {
            "ok": False,
            "prompt": "",
            "error": civitai_fallback._sanitize_error_msg(str(e)),
            "elapsed_sec": round(time.perf_counter() - t0, 2),
        }
