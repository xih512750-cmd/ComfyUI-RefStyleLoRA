"""
ComfyUI PNG Workflow/Prompt Metadata Exact Style LoRA Extractor.

Domain layer: depends ONLY on stdlib, Pillow, `infra.config`, and `infra.lora_fs`.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

from ..infra import config, lora_fs


def extract_comfyui_png_loras(
    raw_bytes: bytes,
    profile_name: str = "default_style",
) -> Optional[Dict[str, Any]]:
    """
    If the reference image is an original ComfyUI PNG containing embedded workflow/prompt
    metadata, extract the exact enabled style LoRAs & weights (filtering character/tool LoRAs).
    """
    try:
        im = Image.open(io.BytesIO(raw_bytes))
        info = getattr(im, "info", {}) or {}
    except Exception:
        return None

    wf_raw = info.get("workflow")
    pr_raw = info.get("prompt")
    if not wf_raw and not pr_raw:
        return None

    cfg = config.load_raw_config()
    exclude_tokens = lora_fs._parse_csv_list(str(cfg.get("default_exclude_subfolders") or ""))
    slot_rules = cfg.get("slot_rules") or config.DEFAULT_SLOT_RULES

    meta = lora_fs.load_index(profile_name)
    idx_by_name: Dict[str, Dict[str, Any]] = {}
    for item in meta.get("items") or []:
        idx_by_name[item["filename"].lower()] = item
        idx_by_name[item["rel_posix"].lower()] = item

    extracted: List[Tuple[str, float, float]] = []
    seen_names = set()

    def _add_lora(lname: str, sm: float, sc: float) -> None:
        clean = str(lname or "").strip()
        if not clean or clean.lower() == "none" or (abs(sm) < 1e-4 and abs(sc) < 1e-4):
            return
        norm = clean.replace("\\", "/")
        if lora_fs._should_exclude(norm, exclude_tokens):
            return
        base_low = Path(norm).name.lower()
        if base_low in seen_names:
            return
        seen_names.add(base_low)
        extracted.append((clean, float(sm), float(sc)))

    if wf_raw:
        try:
            wf = json.loads(wf_raw) if isinstance(wf_raw, str) else wf_raw
            for node in (wf.get("nodes") or []):
                if not isinstance(node, dict) or int(node.get("mode") or 0) in (2, 4):
                    continue
                ntype = str(node.get("type") or "")
                wv = node.get("widgets_values") or []
                if "Power Lora Loader" in ntype:
                    for item in wv:
                        if isinstance(item, dict) and item.get("on") and item.get("lora"):
                            sm = float(item.get("strength", 0.0))
                            sc = float(item.get("strengthTwo", sm))
                            _add_lora(str(item["lora"]), sm, sc)
                elif ntype == "LoraLoader" and len(wv) >= 3:
                    _add_lora(str(wv[0]), float(wv[1]), float(wv[2]))
                elif ntype == "LoraLoaderModelOnly" and len(wv) >= 2:
                    _add_lora(str(wv[0]), float(wv[1]), float(wv[1]))
        except Exception:
            pass

    if not extracted and pr_raw:
        try:
            pr = json.loads(pr_raw) if isinstance(pr_raw, str) else pr_raw
            for node in (pr.values() if isinstance(pr, dict) else []):
                if not isinstance(node, dict):
                    continue
                ctype = str(node.get("class_type") or "")
                inp = node.get("inputs") or {}
                if "Power Lora Loader" in ctype:
                    for k, v in inp.items():
                        if str(k).startswith("lora_") and isinstance(v, dict) and v.get("on") and v.get("lora"):
                            sm = float(v.get("strength", 0.0))
                            sc = float(v.get("strengthTwo", sm))
                            _add_lora(str(v["lora"]), sm, sc)
                elif ctype in ("LoraLoader", "LoraLoaderModelOnly") and inp.get("lora_name"):
                    sm = float(inp.get("strength_model", 0.0))
                    sc = float(inp.get("strength_clip", sm))
                    _add_lora(str(inp["lora_name"]), sm, sc)
        except Exception:
            pass

    if not extracted:
        return None

    matches: List[Dict[str, Any]] = []
    merged_triggers: List[str] = []
    for k, (lname, sm, sc) in enumerate(extracted):
        norm = lname.replace("\\", "/")
        base = Path(norm).name
        hit = idx_by_name.get(norm.lower()) or idx_by_name.get(base.lower())
        if hit:
            slot = hit.get("slot", "general")
            triggers = list(hit.get("triggers") or [])
            for t in triggers:
                if t not in merged_triggers:
                    merged_triggers.append(t)
            matches.append({
                "index": k,
                "rel_path": hit["rel_path"],
                "filename": hit["filename"],
                "display_name": hit["display_name"],
                "slot": slot,
                "slot_label": config.SLOT_LABELS_ZH.get(slot, slot),
                "strength_model": round(sm, 2),
                "strength_clip": round(sc, 2),
                "triggers": triggers,
                "civitai_url": hit.get("civitai_url"),
                "preview_paths": hit.get("preview_paths") or [],
                "vlm_reason": "从 ComfyUI PNG 原图元数据精确还原",
            })
        else:
            slot = lora_fs.assign_slot(norm, slot_rules)
            matches.append({
                "index": k,
                "rel_path": lname,
                "filename": base,
                "display_name": Path(base).stem,
                "slot": slot,
                "slot_label": config.SLOT_LABELS_ZH.get(slot, slot),
                "strength_model": round(sm, 2),
                "strength_clip": round(sc, 2),
                "triggers": [],
                "civitai_url": None,
                "preview_paths": [],
                "vlm_reason": "从 PNG 元数据提取（本地索引暂未收录该文件）",
            })

    lines = [
        f"【⚡ PNG 元数据直读 · 100% 精准还原】共提取 {len(matches)} 款画风 LoRA（已自动过滤角色/工具 LoRA）",
        "-" * 42,
    ]
    for i, m in enumerate(matches, 1):
        lines.append(
            f"{i}. [{m['slot_label']}] {m['display_name']}\n"
            f"   文件: {m['rel_path']}\n"
            f"   原始权重: Model={m['strength_model']:.2f} / CLIP={m['strength_clip']:.2f}"
        )

    return {
        "profile_name": profile_name,
        "slot_exclusive": False,
        "metadata_hit": True,
        "local_coverage": 100,
        "needs_fallback": False,
        "matches": matches,
        "top_candidates": matches,
        "catalog_items": [],
        "style_analysis": {},
        "trigger_prompt": ", ".join(merged_triggers),
        "report": "\n".join(lines),
    }
