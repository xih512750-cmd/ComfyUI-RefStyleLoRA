"""Backward-compatibility re-export shim for ComfyUI-RefStyleLoRA v2.2.x self-updater & external imports.
Internal layered modules import directly from `.api.routes`; never import this shim internally.
"""
from .api.routes import *  # noqa: F401,F403
