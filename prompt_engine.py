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
from typing import Any, Dict, List, Optional, Sequence, Tuple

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


_CHAR_MARK_RE = re.compile(r"\[\[CHAR\]\](.*?)\[\[/CHAR\]\]", flags=re.IGNORECASE | re.DOTALL)
_CHAR_MARK_ANY_RE = re.compile(r"\[\[/?CHAR\]\]", flags=re.IGNORECASE)

_HEURISTIC_CHAR_EN_RE = re.compile(
    r"\b(?:1girl|2girls|3girls|1boy|2boys|solo|young\s+(?:woman|girl|man|boy)|anime\s+(?:girl|boy)|"
    r"girl|woman|boy|man|female|male|character|protagonist|maiden|heroine|"
    r"(?:long|short|medium|wavy|curly|straight|messy|flowing|silky|braided|twin|silver|white|black|blonde|golden|pink|blue|red|purple|violet|green|brown|teal|cyan|ash|lavender|crimson)\s+hair|"
    r"hair|twintails|twin\s+tails|pigtails|ponytail|side\s+tail|bangs|braids?|ahoge|bob\s+cut|hairpin|hairclip|hair\s+ribbon|hair\s+ornament|"
    r"(?:blue|red|green|violet|purple|amber|golden|yellow|pink|aqua|teal|crimson|emerald|ruby|heterochromatic|glowing|bright|sharp|gentle)\s+eyes?|"
    r"eyes?|pupils?|eyelashes|fox\s+ears?|cat\s+ears?|bunny\s+ears?|wolf\s+ears?|elf\s+ears?|pointed\s+ears?|animal\s+ears?|"
    r"horns?|halo|angel\s+wings?|demon\s+wings?|shark\s+tail|fox\s+tail|wolf\s+tail|cat\s+tail|tail|"
    r"wearing|dressed\s+in|clad\s+in|outfit|uniform|dress|gown|skirt|blouse|shirt|sweater|cardigan|hoodie|jacket|coat|cape|cloak|kimono|cheongsam|maid|bodysuit|shorts|"
    r"thigh[- ]highs?|stockings|socks|gloves|boots|shoes|heels|hat|beret|top\s+hat|veil|choker|necktie|scarf|ribbon|glasses|sunglasses|mask)\b",
    re.IGNORECASE,
)
_HEURISTIC_CHAR_ZH_RE = re.compile(
    r"(?:少女|女孩|男孩|青年|女性|角色|主角|头发|长发|短发|卷发|直发|双马尾|马尾|刘海|麻花辫|呆毛|发色|发饰|发卡|发带|蝴蝶结|"
    r"眼瞳|瞳色|双眼|眼睛|异色瞳|猫耳|狐耳|兔耳|狼耳|精灵耳|兽耳|恶魔角|龙角|头顶光环|光环|翅膀|尾巴|"
    r"身穿|穿着|身着|搭配着|连衣裙|长裙|短裙|礼服|校服|制服|水手服|女仆装|汉服|旗袍|和服|衬衫|毛衣|卫衣|外套|风衣|大衣|披风|斗篷|西装|丝袜|过膝袜|长筒袜|手套|靴子|高跟鞋|帽子|贝雷帽|面纱|眼镜|颈饰|领结|领带)"
)
_HEURISTIC_SCENE_ONLY_RE = re.compile(
    r"\b(?:backlighting|rim\s+light|sunlight|moonlight|lighting|shadows?|bokeh|depth\s+of\s+field|cinematic|camera|angle|lens|background|sky|clouds?|city|street|alley|room|balcony|forest|beach|ocean|sunset|sunrise|golden\s+hour|night|rain|petals|dust\s+motes|atmosphere|palette|composition|masterpiece|best\s+quality|very\s+aesthetic|no\s+text)\b",
    re.IGNORECASE,
)


def _strip_char_markers(text: str) -> str:
    return _CHAR_MARK_ANY_RE.sub("", str(text or ""))


def _merge_adjacent_segments(segments: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    merged: List[Dict[str, Any]] = []
    for seg in segments:
        t = str(seg.get("text") or "")
        if not t:
            continue
        is_c = bool(seg.get("is_char", False))
        if merged and merged[-1]["is_char"] == is_c:
            merged[-1]["text"] += t
        else:
            merged.append({"text": t, "is_char": is_c})
    return merged


def _detect_character_segments_fallback(
    text: str,
    triggers: str = "",
    style_mode: str = "natural_en",
) -> List[Dict[str, Any]]:
    """Deterministic fallback to highlight character-related clauses when VLM omits [[CHAR]] markers."""
    s = _strip_char_markers(text)
    if not s.strip():
        return []
    trig_set = {t.strip().lower() for t in re.split(r"[,;\n]+", str(triggers or "")) if t.strip()}
    # Split preserving delimiters (comma / Chinese comma / semicolon / period)
    parts = re.split(r"([,，;；.。]\s*)", s)
    raw_segs: List[Dict[str, Any]] = []
    i = 0
    while i < len(parts):
        chunk = parts[i]
        delim = parts[i + 1] if i + 1 < len(parts) else ""
        i += 2
        if not chunk and not delim:
            continue
        c_trim = chunk.strip()
        is_char = False
        if c_trim and c_trim.lower() not in trig_set and not any(c_trim.lower().startswith(p) for p in ("artist:", "1.", "0.", "{artist:")):
            has_char_cue = bool(_HEURISTIC_CHAR_EN_RE.search(c_trim) or _HEURISTIC_CHAR_ZH_RE.search(c_trim))
            if has_char_cue:
                # If a long clause is overwhelmingly environment/lighting with only a casual word, still guard short tags
                words = c_trim.split()
                if len(words) <= 18 or not (_HEURISTIC_SCENE_ONLY_RE.search(c_trim) and len(words) > 22):
                    is_char = True
        if chunk:
            raw_segs.append({"text": chunk, "is_char": is_char})
        if delim:
            # Keep punctuation attached to surrounding non-char text so replacing pink span keeps clean delimiters
            raw_segs.append({"text": delim, "is_char": False})
    return _merge_adjacent_segments(raw_segs)


def parse_and_purify_character_segments(
    raw_text: str,
    *,
    triggers: str = "",
    style_mode: str = "natural_en",
    purify: bool = False,
    allow_char_spans: bool = True,
) -> Tuple[str, List[Dict[str, Any]], List[str], str, int]:
    """
    Parse [[CHAR]]...[[/CHAR]] inline markers into clean plain text + synchronized segments.
    Guarantees:
      - Zero [[CHAR]] / [[/CHAR]] markers EVER leak into clean prompt
      - `''.join(seg['text'] for seg in segments) == clean_prompt`
      - Applies LoRA-first medium purification consistently across segments when `purify=True`
      - Falls back to deterministic character clause tagging when `allow_char_spans=True` and VLM omitted markers
    Returns: (clean_prompt, segments, character_spans, span_source, stripped_medium_hits)
    """
    txt = str(raw_text or "").strip()
    if not txt:
        return "", [], [], "none", 0

    raw_segs: List[Dict[str, Any]] = []
    used_vlm_marks = False
    if allow_char_spans and _CHAR_MARK_RE.search(txt):
        used_vlm_marks = True
        pos = 0
        for m in _CHAR_MARK_RE.finditer(txt):
            if m.start() > pos:
                raw_segs.append({"text": _strip_char_markers(txt[pos:m.start()]), "is_char": False})
            inner = _strip_char_markers(m.group(1))
            if inner:
                # Move leading/trailing commas/spaces outside the char highlight so replacement keeps clean commas
                lm = re.match(r"^([\s,，;；]+)", inner)
                rm = re.search(r"([\s,，;；]+)$", inner)
                l_pad = lm.group(1) if lm else ""
                r_pad = rm.group(1) if rm else ""
                core = inner[len(l_pad): len(inner) - len(r_pad) if r_pad else len(inner)]
                if l_pad:
                    raw_segs.append({"text": l_pad, "is_char": False})
                if core:
                    raw_segs.append({"text": core, "is_char": True})
                if r_pad:
                    raw_segs.append({"text": r_pad, "is_char": False})
            pos = m.end()
        if pos < len(txt):
            raw_segs.append({"text": _strip_char_markers(txt[pos:]), "is_char": False})
    else:
        raw_segs = [{"text": _strip_char_markers(txt), "is_char": False}]

    stripped_hits = 0
    if purify:
        purified_segs: List[Dict[str, Any]] = []
        for seg in raw_segs:
            st = seg["text"]
            if not st.strip():
                purified_segs.append(seg)
                continue
            lm = re.match(r"^([\s,，;；.。]+)", st)
            rm = re.search(r"([\s,，;；.。]+)$", st)
            l_pad = lm.group(1) if lm else ""
            r_pad = rm.group(1) if rm else ""
            core = st[len(l_pad): len(st) - len(r_pad) if r_pad else len(st)]
            if core:
                p_core, hits = purify_prompt_for_loras(core, triggers=triggers, style_mode=style_mode)
                stripped_hits += hits
                purified_segs.append({"text": f"{l_pad}{p_core}{r_pad}", "is_char": seg["is_char"]})
            else:
                purified_segs.append(seg)
        raw_segs = _merge_adjacent_segments(purified_segs)
    else:
        raw_segs = _merge_adjacent_segments(raw_segs)

    clean_prompt = "".join(s["text"] for s in raw_segs).strip()
    if not clean_prompt:
        clean_prompt = _strip_char_markers(txt).strip()
        raw_segs = [{"text": clean_prompt, "is_char": False}]
        used_vlm_marks = False

    # Re-trim outer whitespace on first/last segments so concatenation matches clean_prompt verbatim
    if raw_segs:
        raw_segs[0]["text"] = raw_segs[0]["text"].lstrip()
        raw_segs[-1]["text"] = raw_segs[-1]["text"].rstrip()
        raw_segs = [s for s in raw_segs if s["text"]]

    span_source = "vlm" if used_vlm_marks and any(s["is_char"] for s in raw_segs) else "none"
    if allow_char_spans and span_source == "none":
        fb_segs = _detect_character_segments_fallback(clean_prompt, triggers=triggers, style_mode=style_mode)
        if any(s["is_char"] for s in fb_segs):
            raw_segs = fb_segs
            span_source = "heuristic"

    # Final invariant: "".join(seg["text"]) == clean_prompt
    clean_prompt = "".join(s["text"] for s in raw_segs)
    char_spans = [s["text"].strip(" ,，;；") for s in raw_segs if s["is_char"] and s["text"].strip(" ,，;；")]
    return clean_prompt, raw_segs, char_spans, span_source, stripped_hits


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
    mark_character_spans: bool = True,
) -> Dict[str, Any]:
    """Reverse-engineer a high-quality prompt from `reference_image` with optional LoRA-first purification,
    outfit yielding, framing/aspect lock, and inline [[CHAR]] character-span tagging for colored UI swap/copy."""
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

    char_mark_rule = ""
    want_char_marks = bool(mark_character_spans and reverse_scope != "style_only")
    if want_char_marks:
        char_mark_rule = (
            "\n- CHARACTER SPAN TAGGING (CRITICAL FOR COLORED SWAP/COPY): Wrap ONLY the character-specific identity, "
            "gender/count (e.g. '1girl, solo'), character name, hair color/style/accessories, eye color/pupils, "
            "animal ears/horns/wings/halo/tail, and character-specific outfit/shoes inside inline markers "
            "`[[CHAR]]...[[/CHAR]]` (you may use 1–3 concise marked spans if character traits appear in separate spots). "
            "Keep ALL LoRA trigger words, camera/framing, pose/action if reusable, background environment, lighting, "
            "shadows, color palette, and atmosphere OUTSIDE `[[CHAR]]...[[/CHAR]]`. The prompt must read completely "
            "naturally once the markers are removed."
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
- {scope_rule}{char_mark_rule}{lora_purify_rule}{outfit_rule}{framing_rule}{trig_rule}{extra_rule}
- Output ONLY the final prompt text itself (with inline `[[CHAR]]...[[/CHAR]]` markers if requested above). No explanations, no titles, no markdown code fences, no bullet lists."""

    try:
        raw = civitai_fallback.call_vlm_with_images(
            prompt,
            [reference_image],
            provider_override=provider_override,
            max_tokens=1536,
            timeout=90,
            thinking_mode=_resolve_workbench_thinking_mode(),
        )
        raw_clean = _clean_prompt_output(raw)
        if not raw_clean:
            raise ValueError("模型返回提示词为空")
        do_purify = bool(lora_first_purify and fmt != "nai_artist")
        out_prompt, segments, char_spans, span_src, stripped_hits = parse_and_purify_character_segments(
            raw_clean,
            triggers=trig_clean,
            style_mode=fmt,
            purify=do_purify,
            allow_char_spans=want_char_marks,
        )
        return {
            "ok": True,
            "prompt": out_prompt,
            "prompt_segments": segments,
            "character_spans": char_spans,
            "char_span_source": span_src,
            "style_mode": fmt,
            "reverse_scope": reverse_scope,
            "purified_medium": do_purify,
            "stripped_medium_hits": stripped_hits,
            "stripped_outfit": bool(strip_outfit and reverse_scope != "style_only"),
            "aligned_aspect": str(aspect_id or "").strip(),
            "elapsed_sec": round(time.perf_counter() - t0, 2),
        }
    except Exception as e:
        return {
            "ok": False,
            "prompt": "",
            "prompt_segments": [],
            "character_spans": [],
            "char_span_source": "none",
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


# ===========================================================================
# v1.9.0 — Zero-Token LoRA Conflict Auditor & Visual Director Prompt Architect
# ===========================================================================

_DARK_CONTRAST_LORA_RE = re.compile(
    r"(?:chiaroscuro|drkm4ge|dark[_ -]?mood|dark[_ -]?style|noir|gothic|gloomy|abyss|shadow[_ -]?light|"
    r"high[_ -]?contrast|暗调|明暗对照|暗黑|深渊|黑金暗调)",
    re.IGNORECASE,
)
_EXPRESSION_LORA_RE = re.compile(
    r"(?:better[-_ ]?expression|expression|facial[-_ ]?expr|emotion[-_ ]?slider|表情)",
    re.IGNORECASE,
)
_CHAR_PATH_LORA_RE = re.compile(
    r"(?:^|[/\\])(?:01_角色|characters?|char)(?:[/\\]|$)|(?:_char_|character[-_ ]?lora)",
    re.IGNORECASE,
)
_DIRECTOR_BRACKET_LABEL_RE = re.compile(
    r"(?:^|\n)\s*(?:\d+\.\s*)?\[(?:Global\s*&\s*Guard|Subject[^\]]*|Environment[^\]]*|Foreground[^\]]*|Micro-Expression[^\]]*)\]\s*[:：]?\s*",
    re.IGNORECASE,
)
_ZERO_NO_PAREN_RE = re.compile(
    r"\(\s*(?:strictly\s+[^()]{0,40},\s*)?(?:ZERO|NO)\s+[^()]{2,90}\)",
    re.IGNORECASE,
)
_BRIGHT_LORE_HINT_RE = re.compile(
    r"(?:元气|活泼|开朗|阳光|明朗|搞怪|俏皮|治愈|甜美|灿烂|活力|欢快|可爱|cheerful|energetic|sunny|playful|bright|lively|bubbly|warm)",
    re.IGNORECASE,
)

DIRECTOR_MOOD_PRESETS: Dict[str, Dict[str, str]] = {
    "auto": {
        "label": "按人设自动校准",
        "en_rule": "Automatically calibrate lighting polarity, color temperature, and emotional atmosphere to authentically fit the target character's canon personality (prevent OOC!). If the reference image is dark/gloomy while the character is canonically bright, energetic, or playful, actively shift lighting to warm daylight / radiant high-saturation tones while preserving ONLY the reference's candid framing, lens depth, and brushwork feel.",
    },
    "follow_ref": {
        "label": "忠实随参考图氛围",
        "en_rule": "Faithfully preserve the reference image's exact lighting polarity, contrast ratio, color temperature, and emotional atmosphere.",
    },
    "bright_energetic": {
        "label": "明亮元气 · 日光高饱和",
        "en_rule": "Bright, radiant daylight or vibrant warm sunlit atmosphere with airy luminous highlights, crisp saturated colors, and energetic lively warmth (avoid gloomy shadows or heavy desaturated darkness).",
    },
    "gentle_healing": {
        "label": "温柔治愈 · 柔光暖调",
        "en_rule": "Soft, comforting afternoon sunlight or gentle pastel golden-hour glow, tender warm airiness, smooth shadow transitions, and intimate healing warmth.",
    },
    "lazy_cozy": {
        "label": "慵懒松弛 · 胶片日常",
        "en_rule": "Relaxed candid slice-of-life natural window light, soft cozy warm-neutral film ambiance, unhurried afternoon stillness and tactile everyday comfort.",
    },
    "cinematic_cool": {
        "label": "冷冽电影感 · 戏剧光影",
        "en_rule": "Atmospheric cinematic lighting with dramatic cool-warm rim light separation, moody depth, rich shadow sculpting, and filmic lens tension.",
    },
}


def _classify_lora_role(item: Dict[str, Any]) -> str:
    explicit = str(item.get("role") or item.get("category") or "").strip().lower()
    if explicit in ("character", "char"):
        return "character"
    slot = str(item.get("slot") or "").strip().lower()
    blob = " ".join(
        str(item.get(k) or "")
        for k in ("rel_path", "filename", "display_name", "style_note", "vlm_reason")
    )
    if _CHAR_PATH_LORA_RE.search(blob):
        return "character"
    if _EXPRESSION_LORA_RE.search(blob):
        return "expression"
    if _DARK_CONTRAST_LORA_RE.search(blob):
        return "dark_contrast"
    if slot in ("tool", "utility"):
        return "tool"
    return "style"


def audit_lora_conflicts(
    active_loras: Sequence[Dict[str, Any]],
    *,
    gen_mode: str = "replicate",
    mood_override: str = "auto",
    strip_outfit: bool = False,
    has_custom_outfit: bool = False,
    fine_expression: bool = True,
    lore_hint: str = "",
    max_total_style_weight: float = 3.50,
) -> Dict[str, Any]:
    """
    Zero-Token deterministic LoRA conflict & safety auditor (v1.9.0).
    Checks:
      1. Multiple character LoRAs active simultaneously (face-bleed risk)
      2. Character LoRA weight > 0.78 when swapping outfits / breaking anchors (pull-back to canon outfit)
      3. Dark/Chiaroscuro LoRA > 0.35 when target mood is bright / gentle / cozy
      4. Expression LoRA > 0.85 during subtle micro-expression scenes (grotesque face risk)
      5. Combined style LoRA weight > max_total_style_weight (overfit/burn risk)
    """
    enabled: List[Dict[str, Any]] = []
    for idx, raw in enumerate(active_loras or []):
        if not isinstance(raw, dict):
            continue
        if raw.get("checked") is False or raw.get("on") is False:
            continue
        w = float(raw.get("strength_model", raw.get("weight", 0.5)) or 0.0)
        if w <= 0.01:
            continue
        rel = str(raw.get("rel_path") or raw.get("filename") or raw.get("name") or "").strip()
        disp = str(raw.get("display_name") or raw.get("filename") or rel or f"LoRA#{idx + 1}").strip()
        role = _classify_lora_role(raw)
        enabled.append({
            "idx": idx,
            "source": str(raw.get("source") or ("char" if role == "character" else "style")),
            "rel_path": rel,
            "filename": str(raw.get("filename") or (rel.replace("\\", "/").split("/")[-1] if rel else disp)),
            "display_name": disp,
            "weight": round(w, 2),
            "role": role,
        })

    warnings: List[Dict[str, Any]] = []
    mode_norm = "diverge" if str(gen_mode or "").strip().lower() in ("diverge", "break_anchor", "打破锚点发散") else "replicate"
    mood_norm = str(mood_override or "auto").strip().lower()
    if mood_norm not in DIRECTOR_MOOD_PRESETS:
        mood_norm = "auto"

    # 1. Multi-character LoRA check (anti face-bleed)
    char_loras = [x for x in enabled if x["role"] == "character"]
    if len(char_loras) > 1:
        sorted_chars = sorted(char_loras, key=lambda x: x["weight"], reverse=True)
        keep_name = sorted_chars[0]["display_name"]
        for extra in sorted_chars[1:]:
            warnings.append({
                "id": f"multi_char:{extra['filename']}",
                "kind": "multi_char",
                "severity": "err",
                "title": f"多角色 LoRA 同时开启易串脸：{extra['display_name']}",
                "detail": f"当前同时开启了 {len(char_loras)} 个角色 LoRA，建议保留主角色《{keep_name}》并关闭《{extra['display_name']}》。",
                "source": extra["source"],
                "lora_key": extra["rel_path"] or extra["filename"],
                "lora_name": extra["display_name"],
                "current_weight": extra["weight"],
                "suggested_weight": 0.0,
                "action": "disable",
            })

    # 2. Break-anchor / outfit-swap character LoRA weight ceiling (0.68-0.78, recommended 0.72)
    breaking_outfit = bool(strip_outfit or has_custom_outfit or mode_norm == "diverge")
    if breaking_outfit:
        for ch in char_loras:
            if ch["weight"] > 0.78:
                warnings.append({
                    "id": f"char_weight_high:{ch['filename']}",
                    "kind": "char_weight_high",
                    "severity": "warn",
                    "title": f"打破原皮穿搭时角色 LoRA 权重偏高（{ch['weight']:.2f}）",
                    "detail": f"《{ch['display_name']}》高于 0.78 容易强行拉回原设服装；建议降至 0.68–0.78（一键推荐 0.72）。",
                    "source": ch["source"],
                    "lora_key": ch["rel_path"] or ch["filename"],
                    "lora_name": ch["display_name"],
                    "current_weight": ch["weight"],
                    "suggested_weight": 0.72,
                    "action": "adjust",
                })

    # 3. Bright / gentle / cozy mood vs Dark/Chiaroscuro LoRA clash
    wants_bright = mood_norm in ("bright_energetic", "gentle_healing", "lazy_cozy") or (
        mode_norm == "diverge" and mood_norm == "auto" and bool(_BRIGHT_LORE_HINT_RE.search(lore_hint or ""))
    )
    if wants_bright:
        dark_cap = 0.22 if mood_norm == "bright_energetic" else 0.26
        for dk in [x for x in enabled if x["role"] == "dark_contrast"]:
            if dk["weight"] > 0.35:
                warnings.append({
                    "id": f"dark_mood_clash:{dk['filename']}",
                    "kind": "dark_mood_clash",
                    "severity": "warn",
                    "title": f"明亮/柔光目标下暗调 LoRA 偏高（{dk['weight']:.2f}）",
                    "detail": f"《{dk['display_name']}》会压暗肤色与整体明度，与当前明亮/治愈基调冲突；建议降至 {dark_cap:.2f}。",
                    "source": dk["source"],
                    "lora_key": dk["rel_path"] or dk["filename"],
                    "lora_name": dk["display_name"],
                    "current_weight": dk["weight"],
                    "suggested_weight": dark_cap,
                    "action": "adjust",
                })

    # 4. Expression LoRA overdrive check (0.70-0.85, recommended 0.78)
    if fine_expression:
        for ex in [x for x in enabled if x["role"] == "expression"]:
            if ex["weight"] > 0.85:
                warnings.append({
                    "id": f"expr_weight_high:{ex['filename']}",
                    "kind": "expr_weight_high",
                    "severity": "warn",
                    "title": f"细腻微表情下表情 LoRA 权重过高（{ex['weight']:.2f}）",
                    "detail": f"《{ex['display_name']}》超过 0.85 容易出现表情崩坏/鬼脸风险；建议降至 0.70–0.85（推荐 0.78）。",
                    "source": ex["source"],
                    "lora_key": ex["rel_path"] or ex["filename"],
                    "lora_name": ex["display_name"],
                    "current_weight": ex["weight"],
                    "suggested_weight": 0.78,
                    "action": "adjust",
                })

    # 5. Total style LoRA weight safety cap
    style_items = [x for x in enabled if x["role"] in ("style", "dark_contrast")]
    style_sum = round(sum(x["weight"] for x in style_items), 2)
    cap_lim = max(1.0, float(max_total_style_weight or 3.5))
    if style_items and style_sum > cap_lim + 0.05:
        ratio = round(cap_lim / style_sum, 3)
        warnings.append({
            "id": "total_weight_high",
            "kind": "total_weight_high",
            "severity": "warn",
            "title": f"画风 LoRA 总权重偏高（{style_sum:.2f} > {cap_lim:.2f}）",
            "detail": f"叠加总权重超过安全上限易导致过拟合或笔触打架，建议整体按 {int(round(ratio * 100))}% 等比收敛。",
            "source": "style_all",
            "lora_key": "__ALL_STYLE__",
            "lora_name": "全部画风 LoRA",
            "current_weight": style_sum,
            "suggested_weight": cap_lim,
            "scale_ratio": ratio,
            "action": "scale_down",
        })

    sev = "ok"
    if any(w["severity"] == "err" for w in warnings):
        sev = "err"
    elif warnings:
        sev = "warn"

    return {
        "ok": True,
        "has_conflicts": bool(warnings),
        "severity": sev,
        "checked_count": len(enabled),
        "total_style_weight": style_sum,
        "warnings": warnings,
    }
