"""Backward-compatibility re-export shim for ComfyUI-RefStyleLoRA v2.2.x self-updater & external imports.
Internal layered modules import directly from `.infra.config`; never import this shim internally.
"""
from .infra.config import *  # noqa: F401,F403
