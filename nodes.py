"""
ComfyUI Native Workflow Nodes for ComfyUI-RefStyleLoRA (Online-First v2).

Provides 2 optional automation nodes sharing the exact same engine as the Sidebar UI:
  1. RefStyleLoRAIndexer  — Fast zero-VRAM incremental style LoRA catalog scan
                            (with automatic Krea2 catalog cover/note linkage fallback)
  2. RefStyleLoRAMatcher  — Reference-image online 6-dim visual style review, LoRA mounting,
                            Civitai Top-5 fallback & watermarked comparison card

Security:
  - ZERO API key input widgets anywhere on nodes -> generated PNG metadata & exported
    workflow JSON files NEVER contain user credentials.
"""

from __future__ import annotations

import os
from typing import Any, Dict, Optional, Tuple

try:
    from . import civitai_fallback, config_manager, prompt_engine, style_engine
except ImportError:
    import civitai_fallback  # type: ignore
    import config_manager  # type: ignore
    import prompt_engine  # type: ignore
    import style_engine  # type: ignore


_BUILD_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
_BUILD_PROVENANCE_ID = "e8478709cbd04b662557c67d"


def _resolve_lora_full_path(rel_path: str) -> Optional[str]:
    try:
        import folder_paths  # type: ignore

        full = folder_paths.get_full_path("loras", rel_path)
        if full and os.path.isfile(full):
            return full
        norm = rel_path.replace("/", os.sep).replace("\\", os.sep)
        full = folder_paths.get_full_path("loras", norm)
        if full and os.path.isfile(full):
            return full
    except Exception:
        pass
    for root in style_engine.get_loras_root_dirs():
        cand = root / rel_path.replace("\\", "/")
        if cand.is_file():
            return str(cand)
    return None


class RefStyleLoRAIndexer:
    """Fast zero-VRAM incremental style LoRA scanner with auto catalog linkage."""

    CATEGORY = "RefStyleLoRA"
    FUNCTION = "run_index"
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("INDEX_STATUS",)
    OUTPUT_NODE = True

    @classmethod
    def INPUT_TYPES(cls) -> Dict[str, Any]:
        cfg = config_manager.get_sanitized_config()
        return {
            "required": {
                "profile_name": ("STRING", {"default": cfg.get("default_profile", "default_style"), "multiline": False}),
                "lora_subfolder": ("STRING", {"default": cfg.get("default_lora_subfolder", ""), "multiline": False}),
                "exclude_subfolders": (
                    "STRING",
                    {
                        "default": cfg.get(
                            "default_exclude_subfolders",
                            "01_角色, 08_功能与工具, _preview_images, character, characters, pose, slider, tool, tools",
                        ),
                        "multiline": False,
                    },
                ),
                "force_rebuild": ("BOOLEAN", {"default": False}),
            },
            "optional": {
                "base_model": (config_manager.BASE_MODEL_NODE_CHOICES, {"default": "Krea 2"}),
                "custom_base_model": ("STRING", {"default": "", "multiline": False}),
            },
        }

    def run_index(
        self,
        profile_name: str,
        lora_subfolder: str,
        exclude_subfolders: str,
        force_rebuild: bool,
        base_model: str = "Krea 2",
        custom_base_model: str = "",
    ) -> Tuple[str]:
        res = style_engine.build_or_update_index(
            profile_name=profile_name,
            lora_subfolder=lora_subfolder,
            exclude_subfolders=exclude_subfolders,
            force_rebuild=force_rebuild,
            base_model=base_model,
            custom_base_model=custom_base_model,
        )
        return (res["report"],)


class RefStyleLoRAMatcher:
    """
    Match a reference image's rendering style using Online 6-Dimension Visual Review
    against your local style LoRA library (0 local vision weights / 0 VRAM), mount the
    selected LoRAs onto MODEL (and optional CLIP), and auto-fallback to Civitai Top 5.
    """

    CATEGORY = "RefStyleLoRA"
    FUNCTION = "match_and_apply"
    RETURN_TYPES = ("MODEL", "CLIP", "STRING", "STRING", "STRING", "IMAGE")
    RETURN_NAMES = ("MODEL", "CLIP", "TRIGGER_PROMPT", "LOCAL_REPORT", "CIVITAI_FALLBACK", "MATCH_PREVIEW")

    @classmethod
    def INPUT_TYPES(cls) -> Dict[str, Any]:
        cfg = config_manager.get_sanitized_config()
        provider_choices = ["default"] + list((cfg.get("providers") or {}).keys())
        if len(provider_choices) == 1:
            provider_choices += ["deepseek", "gemini", "dsh", "ollama", "siliconflow", "zhipu", "custom"]
        return {
            "required": {
                "model": ("MODEL",),
                "reference_image": ("IMAGE",),
                "profile_name": ("STRING", {"default": cfg.get("default_profile", "default_style"), "multiline": False}),
                "max_loras": ("INT", {"default": 8, "min": 1, "max": 8, "step": 1}),
                "max_single_weight": ("FLOAT", {"default": 1.00, "min": 0.10, "max": 1.50, "step": 0.05}),
                "max_total_weight": ("FLOAT", {"default": 3.50, "min": 0.30, "max": 5.00, "step": 0.05}),
                "min_weight": ("FLOAT", {"default": 0.15, "min": 0.05, "max": 0.80, "step": 0.05}),
                "clip_weight_ratio": ("FLOAT", {"default": 0.60, "min": 0.0, "max": 1.0, "step": 0.05}),
                "slot_exclusive": ("BOOLEAN", {"default": True}),
                "weight_scale": ("FLOAT", {"default": 1.00, "min": 0.10, "max": 2.00, "step": 0.05}),
                "civitai_base_model": (civitai_fallback.CIVITAI_BASE_MODELS, {"default": "Krea 2"}),
            },
            "optional": {
                "clip": ("CLIP",),
                "base_prompt": ("STRING", {"default": "", "multiline": True, "forceInput": False}),
                "exclude_loras": ("STRING", {"default": "", "multiline": False}),
                "custom_base_model": ("STRING", {"default": "", "multiline": False}),
                "api_provider": (provider_choices, {"default": "default"}),
                "coverage_threshold_mode": (["manual", "auto"], {"default": "manual"}),
                "coverage_threshold": ("INT", {"default": 100, "min": 0, "max": 100, "step": 5}),
                "hd_precision_mode": ("BOOLEAN", {"default": True}),
                "lora_first_purify": ("BOOLEAN", {"default": True}),
            },
        }

    def match_and_apply(
        self,
        model: Any,
        reference_image: Any,
        profile_name: str,
        max_loras: int,
        max_single_weight: float,
        max_total_weight: float,
        min_weight: float,
        clip_weight_ratio: float,
        slot_exclusive: bool,
        weight_scale: float,
        civitai_base_model: str,
        clip: Any = None,
        base_prompt: str = "",
        exclude_loras: str = "",
        custom_base_model: str = "",
        api_provider: str = "default",
        coverage_threshold_mode: str = "manual",
        coverage_threshold: int = 100,
        hd_precision_mode: bool = True,
        lora_first_purify: bool = True,
    ) -> Tuple[Any, Any, str, str, str, Any]:
        ref_pil = style_engine.comfy_tensor_to_pil(reference_image)
        eff_base = custom_base_model.strip() or civitai_base_model
        base_spec = config_manager.resolve_base_model_spec(eff_base, custom_base_model)

        if base_spec.get("mode") != "nai_prompt":
            json_p = style_engine.get_profile_cache_path(profile_name)
            need_scan = not json_p.is_file()
            if not need_scan:
                cached = style_engine.load_index(profile_name)
                if int(cached.get("schema_version") or 0) < 4 or str(cached.get("base_model") or "") != base_spec["id"]:
                    need_scan = True
            if need_scan:
                cfg = config_manager.load_raw_config()
                style_engine.build_or_update_index(
                    profile_name=profile_name,
                    lora_subfolder=str(cfg.get("default_lora_subfolder") or ""),
                    exclude_subfolders=str(cfg.get("default_exclude_subfolders") or ""),
                    force_rebuild=False,
                    base_model=eff_base,
                    custom_base_model=custom_base_model,
                )

        local_catalog = style_engine.prepare_local_catalog(
            ref_pil,
            profile_name=profile_name,
            slot_exclusive=slot_exclusive,
            exclude_loras=exclude_loras,
            base_model=eff_base,
            custom_base_model=custom_base_model,
        )

        local_res, civ_res = civitai_fallback.run_online_pipeline(
            ref_pil,
            local_catalog,
            civitai_base_model=civitai_base_model,
            max_loras=max_loras,
            max_single_weight=max_single_weight,
            max_total_weight=max_total_weight,
            min_weight=min_weight,
            clip_weight_ratio=clip_weight_ratio,
            slot_exclusive=slot_exclusive,
            weight_scale=weight_scale,
            provider_override=None if api_provider == "default" else api_provider,
            base_model=eff_base,
            custom_base_model=custom_base_model,
            coverage_threshold_mode=coverage_threshold_mode,
            coverage_threshold=coverage_threshold,
            hd_precision_mode=hd_precision_mode,
        )
        civitai_report = civ_res.get("report", "")

        cur_model = model
        cur_clip = clip
        applied_notes = []

        if local_res.get("matches"):
            import comfy.sd  # type: ignore
            import comfy.utils  # type: ignore

            for m in local_res["matches"]:
                s_model = float(m["strength_model"])
                s_clip = float(m["strength_clip"]) if cur_clip is not None else 0.0
                if abs(s_model) < 1e-4 and abs(s_clip) < 1e-4:
                    continue
                full_path = _resolve_lora_full_path(m["rel_path"])
                if not full_path:
                    applied_notes.append(f"⚠️ 跳过缺失文件：{m['rel_path']}")
                    continue
                lora_sd = comfy.utils.load_torch_file(full_path, safe_load=True)
                cur_model, cur_clip = comfy.sd.load_lora_for_models(
                    cur_model, cur_clip, lora_sd, s_model, s_clip
                )

        local_report = local_res["report"]
        if applied_notes:
            local_report = local_report + "\n" + "\n".join(applied_notes)

        trigger_prompt = local_res.get("trigger_prompt", "")
        base_clean = (base_prompt or "").strip()
        if base_clean and lora_first_purify and local_res.get("matches"):
            base_clean, _ = prompt_engine.purify_prompt_for_loras(
                base_clean,
                triggers=trigger_prompt,
                style_mode=str(base_spec.get("default_prompt_mode") or "natural_en"),
            )
        if base_clean and trigger_prompt:
            final_prompt = f"{trigger_prompt}, {base_clean}"
        elif base_clean:
            final_prompt = base_clean
        else:
            final_prompt = trigger_prompt

        preview_pil = style_engine.render_match_preview_card(
            ref_pil, local_res.get("matches") or [], float(local_res.get("local_coverage", 0))
        )
        preview_tensor = style_engine.pil_to_comfy_tensor(preview_pil)

        return (
            cur_model,
            cur_clip,
            final_prompt,
            local_report,
            civitai_report,
            preview_tensor,
        )


NODE_CLASS_MAPPINGS = {
    "RefStyleLoRAIndexer": RefStyleLoRAIndexer,
    "RefStyleLoRAMatcher": RefStyleLoRAMatcher,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "RefStyleLoRAIndexer": "RefStyle LoRA 扫描建库",
    "RefStyleLoRAMatcher": "RefStyle 在线画风 LoRA 识别与挂载",
}
