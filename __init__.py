"""
ComfyUI-RefStyleLoRA — Lightweight Online-First Reference-Image Style & Character LoRA Workbench.

Zero local vision weights / 0 MB download / 0 VRAM:
  - Sidebar Panel (web/js/refstyle_sidebar.js): Drop/paste any reference image ->
    online 6-dimension visual style review + automatic sibling catalog cover linkage +
    parallel character LoRA matching & download links + unified prompt workbench ->
    one-click write to canvas Power Lora Loader / LoraLoader & prompt node.
  - Optional Workflow Nodes (RefStyleLoRAIndexer, RefStyleLoRAMatcher):
    for automated batch pipelines and shareable workflows.
"""

from .api.nodes import NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS
from .api.routes import register_routes

__version__ = "2.3.0"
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
