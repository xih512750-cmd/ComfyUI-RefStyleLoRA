"""
Visual Diff QA & Auto-Refinement Loop Service (90% -> 98%+) for ComfyUI-RefStyleLoRA.

Services layer (level 3): depends on `infra.*`, `domain.prompt_rules`, `domain.style_rerank`,
`services.contact_sheet`, `services.memory_service`, and `services.civitai_service`.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import quote

from PIL import Image, ImageDraw

from ..domain import prompt_rules, style_rerank
from ..infra import config, lora_fs, vlm_client
from . import civitai_service, contact_sheet, memory_service

_BUILD_PROVENANCE_B64 = config._BUILD_PROVENANCE_B64
_BUILD_PROVENANCE_ID = config._BUILD_PROVENANCE_ID


def _build_side_by_side_detail_pair(ref_im: Image.Image, gen_im: Image.Image) -> Image.Image:
    """Create a labeled side-by-side 48% high-gradient detail comparison image (LEFT=Ref, RIGHT=Gen)."""
    ref_crop = contact_sheet._fit_cover(
        contact_sheet.extract_reference_detail_crop(ref_im, crop_frac=0.48, target_max=512),
        (460, 460),
    )
    gen_crop = contact_sheet._fit_cover(
        contact_sheet.extract_reference_detail_crop(gen_im, crop_frac=0.48, target_max=512),
        (460, 460),
    )
    pad = 12
    header_h = 34
    w = 460 * 2 + pad * 3
    h = 460 + header_h + pad * 2
    canvas = Image.new("RGB", (w, h), (15, 20, 32))
    draw = ImageDraw.Draw(canvas)
    font = contact_sheet._load_ui_font(16)
    draw.text((pad + 4, 8), "LEFT: TARGET REFERENCE DETAIL (48% CROP)", fill=(125, 211, 252), font=font)
    draw.text((pad * 2 + 460 + 4, 8), "RIGHT: GENERATED OUTPUT DETAIL (48% CROP)", fill=(253, 224, 71), font=font)
    canvas.paste(ref_crop, (pad, header_h + pad // 2))
    canvas.paste(gen_crop, (pad * 2 + 460, header_h + pad // 2))
    return canvas


def _build_refine_prompt(
    *,
    base_disp: str,
    fmt_rule: str,
    current_loras_text: str,
    spare_catalog_text: str,
    current_prompt: str,
    user_feedback: str,
    max_single_weight: float,
    max_total_weight: float,
    constraints_block: str = "",
) -> str:
    fb_block = f"\nUser's specific critique (HIGHEST PRIORITY to fix): {user_feedback}" if user_feedback else ""
    spare_block = (
        f"\nAvailable SPARE local style LoRAs in user's library (you may optionally recommend `add` using exact code `Sxx` ONLY if clearly needed to close a specific visual gap):\n{spare_catalog_text}"
        if spare_catalog_text
        else "\n(No additional spare local style LoRAs available — focus on adjusting current LoRA weights, patching prompts, and recommending Civitai search keywords if a missing style LoRA is needed.)"
    )
    cons_block = f"\n\n{constraints_block}" if constraints_block else ""
    return f"""You are an elite AI art director and ComfyUI visual QA specialist for {base_disp}.
You are given THREE images:
- Image 1: TARGET REFERENCE IMAGE (the ideal look the user wants to match).
- Image 2: CURRENT GENERATED OUTPUT from ComfyUI (the draft result to improve from ~85-90% toward 98%+).
- Image 3: Side-by-side 48% macro detail crops (LEFT = Target Reference detail, RIGHT = Generated Output detail) showing lineart, brushwork, grain, highlights, and texture up close.

Current mounted LoRAs (with their exact codes & current weights):
{current_loras_text or "(None mounted)"}
{spare_block}{cons_block}

Current Positive Prompt used to generate Image 2:
{current_prompt or "(Empty)"}
{fb_block}

Your Job — Diagnose every visual gap honestly and output a surgical refinement plan:
1. Score the visual similarity honestly (`similarity_score`: 0-100). Do NOT flatter; pinpoint exact differences in lighting/rim light, color temperature/saturation, brushwork/lineart weight, shadow depth/hue, composition/framing, and texture/optical bloom.
2. For each currently mounted LoRA (`C01..`), decide whether to `keep`, `adjust` (raise/lower weight in `[0.15, {max_single_weight:.2f}]`), or `remove` (if it makes the image overly 3D/muddy/wrong style). Optionally `add` 1-2 spare LoRAs (`Sxx`) ONLY if they directly solve a missing visual element. Keep total weight of kept+adjusted+added style LoRAs <= {max_total_weight:.2f}. Never hallucinate codes!
3. Also assess whether the user's LOCAL LoRA library can fully close the visual gap (`local_library_sufficient`: true/false). If the reference image clearly uses a distinctive medium, artist brushwork, lighting effect, or lens/film aesthetic that NONE of the local LoRAs (`Cxx` / `Sxx`) truly replicate, set `local_library_sufficient: false`, explain briefly in `civitai_gap_reason`, and output 2-4 crisp Civitai English style search keywords in `civitai_gap_keywords` (e.g. `["anime in real", "film bloom", "watercolor impasto", "fisheye lens"]`, avoiding generic noise words like lone `"cinematic"`).
4. Produce a drop-in `refined_prompt` that preserves the intended subject/character while fixing the diagnosed lighting, color, brushwork, shadow, and optical gaps. Follow this exact output format for `refined_prompt`:
   {fmt_rule}
5. Also output `negative_prompt_patch` (list of 0-8 concise English negative tags to suppress defects observed in Image 2, such as `"3d render"`, `"glossy plastic skin"`, `"overexposed"`, `"muddy shadows"`, `"thick black outlines"` — empty list if none needed).

Return STRICT JSON ONLY (no markdown outside JSON):
{{
  "similarity_score": 84,
  "verdict_summary": "一句话核心诊断（中文，直指最影响还原度的1-2个差距）",
  "local_library_sufficient": false,
  "civitai_gap_reason": "本地库缺少能还原参考图通透水彩晕染与冷暖胶片光晕的对应画风 LoRA（若本地足够则留空）",
  "civitai_gap_keywords": ["watercolor anime", "film bloom", "soft rim lighting"],
  "diffs": [
    {{"dim": "光影", "status": "偏弱", "finding": "具体差距说明（中文，<=28字）"}},
    {{"dim": "色彩", "status": "偏移", "finding": "..."}},
    {{"dim": "笔触", "status": "到位", "finding": "..."}},
    {{"dim": "阴影", "status": "偏弱", "finding": "..."}},
    {{"dim": "构图", "status": "到位", "finding": "..."}},
    {{"dim": "质感", "status": "过强", "finding": "..."}}
  ],
  "lora_adjustments": [
    {{"code": "C01", "action": "adjust", "new_weight": 0.65, "reason": "增强逆光溢出与层次"}},
    {{"code": "C02", "action": "keep", "new_weight": 0.45, "reason": "线稿锐度已到位"}},
    {{"code": "S03", "action": "add", "new_weight": 0.35, "reason": "补足暗部冷暖胶片光晕"}}
  ],
  "prompt_patch_notes": [
    "+ 强化右侧暖金逆光轮廓光与暗部冷蓝反光",
    "- 弱化过度光滑的3D高光表述，改为通透赛璐璐平涂+轻厚涂"
  ],
  "negative_prompt_patch": ["3d render", "cgi", "glossy plastic skin", "overexposed"],
  "refined_prompt": "Full ready-to-paste improved positive prompt...",
  "recommended_next_step": "建议锁定当前随机种子（固定构图）直接复跑一轮对比效果。"
}}"""


def _safe_float(val: Any, default: float = 0.0) -> float:
    """Parse numeric values tolerantly (handles '84%', '84/100', '0.65 (推荐)', '+0.15', None)."""
    if val is None or isinstance(val, bool):
        return float(default)
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if not s:
        return float(default)
    m = re.search(r"[-+]?\d+(?:\.\d+)?", s)
    if not m:
        return float(default)
    try:
        return float(m.group(0))
    except Exception:
        return float(default)


def visual_diff_refine(
    ref_image: Image.Image,
    gen_image: Image.Image,
    *,
    current_loras: Sequence[Dict[str, Any]],
    current_prompt: str = "",
    profile_name: str = "",
    base_model: str = "krea2",
    custom_base_model: str = "",
    style_mode: str = "natural_en",
    user_feedback: str = "",
    max_single_weight: float = 1.00,
    max_total_weight: float = 3.50,
    provider_override: Optional[str] = None,
    search_civitai_on_gap: bool = True,
) -> Dict[str, Any]:
    """
    Compare Reference Image vs Generated Image side-by-side (including 48% macro detail crops),
    return concrete local LoRA adjustments + positive/negative prompt patches, AND automatically
    search + visually rank Civitai candidates when local LoRAs leave an uncovered visual gap!
    """
    t0 = time.perf_counter()
    cfg = config.load_raw_config()
    eff_provider = (provider_override or "").strip() or str(cfg.get("style_provider_override") or "").strip() or None
    base_spec = config.resolve_base_model_spec(base_model, custom_base_model)
    base_disp = str(base_spec.get("display_name") or "Krea 2")
    fmt = style_mode if style_mode in prompt_rules._FORMAT_GUIDES else base_spec.get("default_prompt_mode", "natural_en")
    fmt_rule = prompt_rules._FORMAT_GUIDES[fmt]

    configured_def_prof = str(cfg.get("default_profile") or "default_style").strip()
    eff_profile = (profile_name or "").strip() or config.default_profile_for_base_model(
        base_model, custom_base_model, configured_def_prof
    )

    cur_map: Dict[str, Dict[str, Any]] = {}
    cur_lines: List[str] = []
    mounted_keys = set()
    for idx, item in enumerate(current_loras or [], 1):
        if not isinstance(item, dict):
            continue
        code = f"C{idx:02d}"
        rel_p = str(item.get("rel_path") or item.get("rel_posix") or item.get("filename") or "").strip()
        fn = str(item.get("filename") or Path(rel_p).name if rel_p else "").strip()
        if not rel_p and not fn:
            continue
        norm_item = dict(item)
        norm_item["rel_path"] = rel_p or fn
        norm_item["filename"] = fn or Path(rel_p).name
        w = round(_safe_float(norm_item.get("strength_model"), 0.5), 2)
        slot = str(norm_item.get("slot") or "general")
        slot_lbl = str(norm_item.get("slot_label") or config.SLOT_LABELS_ZH.get(slot, slot))
        disp = str(norm_item.get("display_name") or Path(norm_item["filename"]).stem)
        note = str(norm_item.get("style_note") or norm_item.get("vlm_reason") or "").strip()[:90]
        cur_map[code] = norm_item
        mounted_keys.add(norm_item["rel_path"].replace("\\", "/").lower())
        mounted_keys.add(norm_item["filename"].lower())
        cur_lines.append(
            f"{code} [{slot}/{slot_lbl}] {disp} (当前权重={w:.2f})" + (f" | {note}" if note else "")
        )

    spare_map: Dict[str, Dict[str, Any]] = {}
    spare_lines: List[str] = []
    if base_spec.get("mode") != "nai_prompt":
        try:
            meta = lora_fs.load_index(eff_profile)
            items = meta.get("items") or []
            s_idx = 0
            for it in items:
                rel_p = str(it.get("rel_posix") or it.get("rel_path") or it.get("filename") or "").strip()
                if not rel_p:
                    continue
                if rel_p.replace("\\", "/").lower() in mounted_keys or Path(rel_p).name.lower() in mounted_keys:
                    continue
                s_idx += 1
                if s_idx > 80:
                    break
                code = f"S{s_idx:02d}"
                slot = str(it.get("slot") or "general")
                slot_lbl = config.SLOT_LABELS_ZH.get(slot, slot)
                disp = str(it.get("display_name") or it.get("filename") or rel_p)
                note = str(it.get("style_note") or "").strip()[:85]
                trigs = ", ".join((it.get("triggers") or [])[:3])
                spare_map[code] = it
                extra = " | ".join(x for x in (f"触发词:{trigs}" if trigs else "", note) if x)
                spare_lines.append(f"{code} [{slot}/{slot_lbl}] {disp}" + (f" | {extra}" if extra else ""))
        except Exception:
            pass

    all_cand_fns = [v.get("filename", "") for v in cur_map.values()] + [v.get("filename", "") for v in spare_map.values()]
    constraints_block = ""
    try:
        constraints_block = memory_service.format_constraints_prompt_block(str(base_spec.get("id") or "krea2"), all_cand_fns)
    except Exception:
        constraints_block = ""

    detail_pair = _build_side_by_side_detail_pair(ref_image, gen_image)
    prompt = _build_refine_prompt(
        base_disp=base_disp,
        fmt_rule=fmt_rule,
        current_loras_text="\n".join(cur_lines),
        spare_catalog_text="\n".join(spare_lines),
        current_prompt=current_prompt.strip(),
        user_feedback=user_feedback.strip(),
        max_single_weight=max_single_weight,
        max_total_weight=max_total_weight,
        constraints_block=constraints_block,
    )

    tm = str(cfg.get("thinking_mode", "high")).strip().lower()
    raw = vlm_client.call_vlm_with_images(
        prompt,
        [ref_image, gen_image, detail_pair],
        provider_override=eff_provider,
        max_tokens=8192,
        timeout=150,
        thinking_mode=tm,
        image_max_side=1024,
        image_quality=86,
        expect_json=True,
    )
    parsed: Optional[Dict[str, Any]] = None
    first_parse_err: Optional[Exception] = None
    try:
        parsed = vlm_client._extract_json_from_text(raw)
    except Exception as e:
        first_parse_err = e

    # Automatic 1-shot recovery if the model returned non-JSON/truncated output under high thinking
    if not isinstance(parsed, dict) or not parsed:
        retry_tm = "low" if tm == "high" else "disabled"
        try:
            raw2 = vlm_client.call_vlm_with_images(
                prompt,
                [ref_image, gen_image, detail_pair],
                provider_override=eff_provider,
                max_tokens=8192,
                timeout=150,
                thinking_mode=retry_tm,
                image_max_side=1024,
                image_quality=85,
                expect_json=True,
            )
            parsed = vlm_client._extract_json_from_text(raw2)
        except Exception as e2:
            err_detail = str(e2 if not first_parse_err else first_parse_err)
            raise ValueError(f"视觉质检模型返回格式无效，请重试（{vlm_client._sanitize_error_msg(err_detail)}）") from e2

    if not isinstance(parsed, dict) or not parsed:
        raise ValueError("视觉质检模型返回空 JSON，请重试或切换思考强度为「轻度/关闭」。")

    sim_score = max(0, min(100, int(round(_safe_float(parsed.get("similarity_score"), 0.0)))))
    verdict = str(parsed.get("verdict_summary") or "").strip()

    diffs: List[Dict[str, str]] = []
    for d in parsed.get("diffs") or []:
        if not isinstance(d, dict):
            continue
        dim = str(d.get("dim") or "").strip()
        finding = str(d.get("finding") or "").strip()
        if dim and finding:
            diffs.append({
                "dim": dim,
                "status": str(d.get("status") or "待优化").strip(),
                "finding": finding,
            })

    raw_adjs = parsed.get("lora_adjustments") or []
    handled_codes = set()
    adjustments: List[Dict[str, Any]] = []
    next_style_loras: List[Dict[str, Any]] = []
    next_char_loras: List[Dict[str, Any]] = []

    def _clamp_w(val: float) -> float:
        return round(max(0.15, min(float(max_single_weight), float(val))) * 20.0) / 20.0

    for adj in raw_adjs:
        if not isinstance(adj, dict):
            continue
        code = str(adj.get("code") or "").strip().upper()
        action = str(adj.get("action") or "keep").strip().lower()
        reason = str(adj.get("reason") or "").strip()
        if not code or code in handled_codes:
            continue

        if code in cur_map:
            handled_codes.add(code)
            orig = dict(cur_map[code])
            old_w = round(_safe_float(orig.get("strength_model"), 0.5), 2)
            is_char = str(orig.get("slot") or "") == "character"
            if action == "remove":
                adjustments.append({
                    "code": code,
                    "action": "remove",
                    "filename": orig.get("filename"),
                    "display_name": orig.get("display_name") or orig.get("filename"),
                    "old_weight": old_w,
                    "new_weight": 0.0,
                    "delta": round(-old_w, 2),
                    "reason": reason or "与参考图画风方向冲突，建议移除",
                    "is_character": is_char,
                })
                continue

            new_w = old_w if action == "keep" else _clamp_w(_safe_float(adj.get("new_weight"), old_w))
            delta = round(new_w - old_w, 2)
            eff_action = "keep" if abs(delta) < 0.01 else "adjust"
            orig_ratio = (
                _safe_float(orig.get("strength_clip"), 0.0) / max(old_w, 0.05)
                if orig.get("strength_clip") is not None
                else (1.0 if is_char else 0.6)
            )
            updated_item = dict(orig)
            updated_item["strength_model"] = new_w
            updated_item["strength_clip"] = round(new_w * orig_ratio, 2)
            updated_item["checked"] = True
            if reason:
                updated_item["vlm_reason"] = f"[精修] {reason}"
            if is_char:
                next_char_loras.append(updated_item)
            else:
                next_style_loras.append(updated_item)
            adjustments.append({
                "code": code,
                "action": eff_action,
                "filename": updated_item.get("filename"),
                "display_name": updated_item.get("display_name") or updated_item.get("filename"),
                "old_weight": old_w,
                "new_weight": new_w,
                "delta": delta,
                "reason": reason or ("保持当前权重" if eff_action == "keep" else "微调权重以贴近参考图"),
                "is_character": is_char,
            })

        elif code in spare_map and action == "add":
            handled_codes.add(code)
            sp = spare_map[code]
            new_w = _clamp_w(_safe_float(adj.get("new_weight"), 0.40))
            prev_paths = sp.get("preview_paths") or []
            first_prev = next((p for p in prev_paths if p and not str(p).startswith("<") and Path(p).is_file()), "")
            slot = str(sp.get("slot") or "general")
            sp_rel = str(sp.get("rel_path") or sp.get("rel_posix") or sp.get("filename") or "")
            sp_fn = str(sp.get("filename") or Path(sp_rel).name)
            added_item = {
                "rel_path": sp_rel,
                "rel_posix": str(sp.get("rel_posix") or sp_rel.replace("\\", "/")),
                "filename": sp_fn,
                "display_name": str(sp.get("display_name") or Path(sp_fn).stem),
                "slot": slot,
                "slot_label": config.SLOT_LABELS_ZH.get(slot, slot),
                "triggers": list(sp.get("triggers") or []),
                "preview_path": first_prev,
                "preview_url": (f"/refstyle/preview?path={quote(first_prev)}" if first_prev else ""),
                "style_note": str(sp.get("style_note") or ""),
                "strength_model": new_w,
                "strength_clip": round(new_w * 0.6, 2),
                "vlm_reason": f"[精修新增] {reason}" if reason else "[精修新增] 补齐画面差距",
                "checked": True,
            }
            next_style_loras.append(added_item)
            adjustments.append({
                "code": code,
                "action": "add",
                "filename": added_item["filename"],
                "display_name": added_item["display_name"],
                "old_weight": 0.0,
                "new_weight": new_w,
                "delta": new_w,
                "reason": reason or "补齐缺失的画风/光影层次",
                "is_character": False,
            })

    for code, orig in cur_map.items():
        if code not in handled_codes:
            is_char = str(orig.get("slot") or "") == "character"
            item_copy = dict(orig)
            item_copy["checked"] = True
            if is_char:
                next_char_loras.append(item_copy)
            else:
                next_style_loras.append(item_copy)

    total_style_w = sum(float(x.get("strength_model") or 0.0) for x in next_style_loras)
    if total_style_w > max_total_weight and total_style_w > 0:
        scale = float(max_total_weight) / total_style_w
        for x in next_style_loras:
            nw = _clamp_w(float(x.get("strength_model") or 0.3) * scale)
            ratio = float(x.get("strength_clip") or 0.0) / max(float(x.get("strength_model") or 0.3), 0.05)
            x["strength_model"] = nw
            x["strength_clip"] = round(nw * ratio, 2)

    refined_prompt = prompt_rules._clean_prompt_output(str(parsed.get("refined_prompt") or ""))
    patch_notes = [str(x).strip() for x in (parsed.get("prompt_patch_notes") or []) if str(x).strip()]
    neg_patch_raw = parsed.get("negative_prompt_patch")
    if isinstance(neg_patch_raw, str):
        neg_patch_list = [x.strip() for x in re.split(r"[,;\n]+", neg_patch_raw) if x.strip()][:10]
    elif isinstance(neg_patch_raw, list):
        neg_patch_list = [str(x).strip() for x in neg_patch_raw if str(x).strip()][:10]
    else:
        neg_patch_list = []
    neg_patch_str = ", ".join(neg_patch_list)
    next_step = str(parsed.get("recommended_next_step") or "建议锁定当前随机种子再跑一轮对比效果。").strip()

    local_sufficient = bool(parsed.get("local_library_sufficient", sim_score >= 86))
    gap_reason = str(parsed.get("civitai_gap_reason") or "").strip()
    gap_kws = [str(x).strip() for x in (parsed.get("civitai_gap_keywords") or []) if str(x).strip()][:4]
    civitai_gap: Dict[str, Any] = {
        "ok": True,
        "triggered": False,
        "base_model": base_disp,
        "gap_reason": gap_reason,
        "keywords": gap_kws,
        "results": [],
        "report": "",
    }
    should_search_civ = (
        bool(search_civitai_on_gap)
        and base_spec.get("mode") != "nai_prompt"
        and (not local_sufficient or sim_score < 85)
        and bool(gap_kws)
    )
    if should_search_civ:
        civ_base = str(base_spec.get("civitai_base") or "All")
        civ_bases = list(base_spec.get("civitai_bases") or ([] if civ_base.lower() == "all" else [civ_base]))
        extra_links = style_rerank.build_platform_search_links(gap_kws, base_spec)
        try:
            civ_res = civitai_service.search_and_rerank_civitai(
                ref_image,
                keywords=gap_kws,
                base_model=civ_base,
                top_k=5,
                style_prompt=gap_reason,
                base_models_list=civ_bases,
                existing_local_matches=next_style_loras,
                provider_override=eff_provider,
                use_vlm_rerank=True,
            )
            civ_res["triggered"] = True
            civ_res["base_model"] = base_disp
            civ_res["gap_reason"] = gap_reason
            civ_res["keywords"] = gap_kws
            civ_res["search_links"] = extra_links
            temp_local = {
                "profile_name": eff_profile,
                "base_model": base_spec["id"],
                "matches": next_style_loras,
                "trigger_prompt": "",
                "report": "",
            }
            reconciled_local, civ_res = civitai_service.reconcile_civitai_with_local_library(
                temp_local,
                civ_res,
                max_loras=8,
                max_single_weight=max_single_weight,
                max_total_weight=max_total_weight,
                clip_weight_ratio=0.6,
            )
            next_style_loras = list(reconciled_local.get("matches") or next_style_loras)
            civitai_gap = civ_res
        except Exception as e:
            civitai_gap = {
                "ok": False,
                "triggered": True,
                "base_model": base_disp,
                "gap_reason": gap_reason,
                "keywords": gap_kws,
                "results": [],
                "search_links": extra_links,
                "report": f"C 站补差检索异常：{vlm_client._sanitize_error_msg(str(e))}",
            }

    return {
        "ok": True,
        "similarity_score": sim_score,
        "verdict_summary": verdict or f"当前成图与目标参考图视觉契合度约 {sim_score}%。",
        "local_library_sufficient": local_sufficient,
        "civitai_gap_reason": gap_reason,
        "civitai_gap_keywords": gap_kws,
        "civitai_gap_recommendations": civitai_gap,
        "diffs": diffs,
        "lora_adjustments": adjustments,
        "updated_style_loras": next_style_loras,
        "updated_char_loras": next_char_loras,
        "prompt_patch_notes": patch_notes,
        "negative_prompt_patch": neg_patch_list,
        "negative_prompt_patch_str": neg_patch_str,
        "refined_prompt": refined_prompt or current_prompt,
        "recommended_next_step": next_step,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
    }
