"""
ComfyUI-RefStyleLoRA — Reference-Image Style LoRA Matcher & Weight Solver.

Dual-mode ComfyUI plugin:
  - Sidebar Panel (web/js/refstyle_sidebar.js): Drop/paste a reference image ->
    0.4s local CSD ViT-L/14 style matching -> 4-slot anti-fighting cards with live
    weight sliders -> one-click inject into canvas Power Lora Loader / LoraLoader.
  - Optional Workflow Nodes (RefStyleLoRAIndexer, RefStyleLoRAMatcher):
    for fully automated batch pipelines and shareable workflows.
"""

from .nodes import NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS
from .server_routes import register_routes

__version__ = "1.0.0"
__author__ = "抖音 · 歳歳念知音"
__copyright__ = "仅供学习交流，转载请注明出处"
__provenance_sig__ = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
__provenance_id__ = "e8478709cbd04b662557c67d"

WEB_DIRECTORY = "./web"

# Register PromptServer HTTP routes when running inside ComfyUI
register_routes()

__all__ = [
    "NODE_CLASS_MAPPINGS",
    "NODE_DISPLAY_NAME_MAPPINGS",
    "WEB_DIRECTORY",
]
