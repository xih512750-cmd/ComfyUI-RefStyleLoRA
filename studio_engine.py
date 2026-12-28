"""
v1.6.0 Studio Engines for ComfyUI-RefStyleLoRA:
  1. Civitai 1-Click Safe Download + Incremental Index + Auto AI 6-Dim Note Enrich (`download_and_install_civitai_lora`)
  2. Reference vs Generated Output Visual Diff Review & Auto-Refinement Loop (`visual_diff_refine`)
  3. Multi-Image Decoupled Director Studio (`multi_image_director_compose`):
     Image A (Style/Lighting/Color) + Image B (Composition/Pose/Camera) + Image C (Character Identity)

Security & Engineering Guarantees:
  - Civitai downloads strictly enforce HTTPS + official Civitai/CDN host allowlist;
    `civitai_api_key` is ONLY sent to `civitai.com` / `*.civitai.com`, never forwarded to S3/R2 signed redirects.
  - Files are strictly confined inside ComfyUI `models/loras/`, strictly `.safetensors`,
    verified for valid safetensors JSON header before atomic rename (rejects HTML login/403 pages cleanly).
  - Reuses `civitai_fallback.call_vlm_with_images` and `TokenUsageTracker` with zero secret exposure.
"""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
import contextvars
import io
import json
import math
import os
import re
import struct
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import quote, unquote, urljoin, urlparse

import requests
from PIL import Image, ImageDraw

try:
    from . import character_engine, civitai_fallback, config_manager, memory_engine, prompt_engine, style_engine
except ImportError:
    import character_engine  # type: ignore
    import civitai_fallback  # type: ignore
    import config_manager  # type: ignore
    import memory_engine  # type: ignore
    import prompt_engine  # type: ignore
    import style_engine  # type: ignore


_BUILD_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
_BUILD_PROVENANCE_ID = "e8478709cbd04b662557c67d"

_CIVITAI_API_HOSTS = ("civitai.com",)
_CIVITAI_CDN_HOST_SUFFIXES = (
    "civitai.com",
    "r2.cloudflarestorage.com",
    "cloudfront.net",
    "amazonaws.com",
    "backblazeb2.com",
    "b-cdn.net",
    "digitaloceanspaces.com",
)
_MAX_LORA_BYTES = int(2.5 * 1024 * 1024 * 1024)  # 2.5 GB safety ceiling
_MIN_LORA_BYTES = 16 * 1024  # 16 KB minimum valid LoRA

_DOWNLOAD_LOCK = threading.Lock()
_DOWNLOAD_PROGRESS: Dict[str, Dict[str, Any]] = {}


# ===========================================================================
# Pillar 3: Civitai 1-Click Safe Download + Auto Index + Auto AI Note Enrich
# ===========================================================================

def _set_dl_progress(key: str, **kwargs: Any) -> None:
    with _DOWNLOAD_LOCK:
        cur = dict(_DOWNLOAD_PROGRESS.get(key) or {})
        cur.update(kwargs)
        cur["updated_at"] = time.time()
        _DOWNLOAD_PROGRESS[key] = cur


def get_download_progress(version_id: Any) -> Dict[str, Any]:
    key = str(version_id or "").strip()
    if not key:
        return {"ok": True, "found": False, "status": "idle", "percent": 0}
    with _DOWNLOAD_LOCK:
        cur = _DOWNLOAD_PROGRESS.get(key)
        if not cur:
            return {"ok": True, "found": False, "status": "idle", "percent": 0}
        return {"ok": True, "found": True, **cur}


def _host_matches_suffixes(host: str, suffixes: Sequence[str]) -> bool:
    h = (host or "").strip().lower().rstrip(".")
    if not h:
        return False
    for sfx in suffixes:
        s = sfx.lower().lstrip(".")
        if h == s or h.endswith("." + s):
            return True
    return False


def _validate_civitai_download_url(url: str, *, allow_cdn: bool = False) -> Tuple[bool, str]:
    try:
        parsed = urlparse(url)
    except Exception:
        return False, "无效的下载链接格式"
    if parsed.scheme != "https":
        return False, "安全拦截：仅允许 HTTPS 协议的 Civitai 官方下载链接"
    host = (parsed.hostname or "").lower()
    allowed = _CIVITAI_CDN_HOST_SUFFIXES if allow_cdn else _CIVITAI_API_HOSTS
    if not _host_matches_suffixes(host, allowed):
        return False, f"安全拦截：不允许的下载域名 ({host})"
    return True, ""


def _sanitize_filename(raw_name: str, fallback_stem: str) -> str:
    name = unquote(str(raw_name or "").strip())
    name = name.replace("\\", "/").split("/")[-1]
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(" .")
    if not name:
        name = fallback_stem
    # Strip any non-safetensors extension or enforce .safetensors
    low = name.lower()
    if low.endswith(".safetensors"):
        stem = name[:-12].strip(" .") or fallback_stem
    elif "." in name:
        ext = Path(name).suffix.lower()
        if ext in (".ckpt", ".pt", ".pth", ".bin", ".zip", ".rar", ".exe", ".py"):
            raise ValueError(f"安全拦截：为防止反序列化风险，一键安装仅支持 .safetensors 格式（当前为 {ext}）。")
        stem = name
    else:
        stem = name
    stem = re.sub(r"\s+", "_", stem)[:110].strip("_.") or fallback_stem
    return f"{stem}.safetensors"


def _extract_cd_filename(content_disposition: str) -> str:
    cd = str(content_disposition or "")
    if not cd:
        return ""
    m_star = re.search(r"filename\*\s*=\s*(?:UTF-8''|utf-8'')([^;\r\n]+)", cd)
    if m_star:
        return unquote(m_star.group(1).strip().strip('"'))
    m = re.search(r'filename\s*=\s*"?([^";\r\n]+)"?', cd)
    if m:
        return m.group(1).strip()
    return ""


def _verify_valid_safetensors_file(path: Path) -> Tuple[bool, str]:
    """Verify file size and valid safetensors 8-byte little-endian JSON header (catches HTML/login responses)."""
    try:
        size = path.stat().st_size
        if size < _MIN_LORA_BYTES:
            return False, f"下载文件过小（{size} bytes），可能是权限受限页而非 LoRA 模型。"
        with open(path, "rb") as f:
            head8 = f.read(8)
            if len(head8) < 8:
                return False, "文件头部不完整。"
            header_len = struct.unpack("<Q", head8)[0]
            if header_len <= 2 or header_len > min(100_000_000, size - 8):
                if head8.lstrip()[:1] in (b"<", b"{"):
                    return False, "Civitai 返回了网页或 JSON 提示而非模型文件（该模型可能需要登录或填写 Civitai API Key）。"
                return False, "文件头不符合 .safetensors 规范（下载可能中断或受限）。"
            header_raw = f.read(min(header_len, 4_000_000))
            if not header_raw.lstrip().startswith(b"{"):
                return False, "safetensors 头部不是有效的 JSON 对象。"
            if header_len <= 4_000_000:
                parsed = json.loads(header_raw.decode("utf-8", errors="strict"))
                if not isinstance(parsed, dict) or not parsed:
                    return False, "safetensors 头部 JSON 结构无效。"
        return True, ""
    except Exception as e:
        return False, f"safetensors 完整性校验失败：{e}"


def _resolve_safe_install_dir(
    loras_root: Path,
    category: str,
    base_spec: Dict[str, Any],
    default_lora_subfolder: str,
    custom_subdir: str = "",
) -> Path:
    """Resolve and strictly confine destination directory inside ComfyUI `models/loras/`."""
    root_resolved = loras_root.resolve()
    base_id = re.sub(r"[^a-z0-9_-]+", "_", str(base_spec.get("id") or "common").lower()).strip("_") or "common"

    if custom_subdir:
        parts = [
            re.sub(r'[<>:"|?*\x00-\x1f]+', "_", p).strip(" .")
            for p in custom_subdir.replace("\\", "/").split("/")
            if p.strip() and p.strip() not in (".", "..")
        ]
        if not parts:
            raise ValueError("无效的目标子目录。")
        cand = (root_resolved / Path(*parts)).resolve()
    else:
        sub_clean = str(default_lora_subfolder or "").replace("\\", "/").strip().strip("/")
        sub_path = (root_resolved / sub_clean).resolve() if sub_clean else None
        if sub_path is not None:
            try:
                sub_path.relative_to(root_resolved)
            except Exception:
                sub_path = None

        if category == "character":
            # Prefer user's existing character folder if present
            char_cand = None
            if sub_path and (sub_path / "01_角色").is_dir():
                char_cand = sub_path / "01_角色" / "Civitai_下载"
            elif (root_resolved / "01_角色").is_dir():
                char_cand = root_resolved / "01_角色" / "Civitai_下载"
            else:
                char_cand = root_resolved / "RefStyle_Downloaded" / base_id / "characters"
            cand = char_cand.resolve()
        else:
            # For style LoRAs: if Krea2 or user has default_lora_subfolder configured, put inside it
            # so subsequent scans under `default_lora_subfolder` automatically discover it!
            if sub_path and sub_path.is_dir():
                cand = (sub_path / f"Civitai_下载_{base_id}").resolve()
            else:
                cand = (root_resolved / "RefStyle_Downloaded" / base_id / "style").resolve()

    # Absolute path-traversal guard
    cand.relative_to(root_resolved)
    cand.mkdir(parents=True, exist_ok=True)
    return cand


def _open_civitai_download_stream(
    initial_url: str,
    civ_key: str,
    proxies: Optional[Dict[str, str]],
) -> requests.Response:
    """
    Follow up to 6 redirects manually, enforcing HTTPS + Civitai/CDN allowlist on every hop
    and ONLY attaching Civitai API credentials on `civitai.com` hosts (never leaking to R2/S3).
    """
    cur_url = initial_url
    for hop in range(7):
        ok, err = _validate_civitai_download_url(cur_url, allow_cdn=(hop > 0))
        if not ok:
            raise ValueError(err)
        host = (urlparse(cur_url).hostname or "").lower()
        headers = {"User-Agent": civitai_fallback._HTTP_UA}
        if civ_key and _host_matches_suffixes(host, _CIVITAI_API_HOSTS):
            headers["Authorization"] = f"Bearer {civ_key}"

        resp = requests.get(
            cur_url,
            headers=headers,
            proxies=proxies,
            stream=True,
            allow_redirects=False,
            timeout=(20, 90),
        )
        if resp.status_code in (301, 302, 303, 307, 308):
            loc = str(resp.headers.get("Location") or "").strip()
            resp.close()
            if not loc:
                raise RuntimeError("Civitai 重定向响应缺少目标地址。")
            cur_url = urljoin(cur_url, loc)
            continue
        return resp
    raise RuntimeError("Civitai 下载重定向次数过多。")


def _save_preview_sidecar(
    dest_lora: Path,
    preview_b64: str,
    preview_url: str,
    proxies: Optional[Dict[str, str]],
) -> str:
    prev_path = dest_lora.with_suffix(".preview.jpg")
    if prev_path.is_file():
        return str(prev_path)
    try:
        if preview_b64:
            raw_b64 = preview_b64.split("base64,", 1)[1] if "base64," in preview_b64 else preview_b64
            im = Image.open(io.BytesIO(base64.b64decode(raw_b64))).convert("RGB")
            im.save(prev_path, format="JPEG", quality=88)
            return str(prev_path)
        if preview_url:
            ok, _ = _validate_civitai_download_url(preview_url, allow_cdn=False)
            if ok:
                im = civitai_fallback._download_preview_pil(preview_url, proxies)
                if im is not None:
                    im.save(prev_path, format="JPEG", quality=88)
                    return str(prev_path)
    except Exception:
        pass
    return ""


def download_and_install_civitai_lora(
    *,
    download_url: str = "",
    version_id: int = 0,
    model_id: int = 0,
    name: str = "",
    filename: str = "",
    civitai_base_model: str = "",
    trained_words: Optional[Sequence[str]] = None,
    preview_b64: str = "",
    preview_url: str = "",
    civitai_url: str = "",
    category: str = "style",
    profile_name: str = "",
    base_model: str = "krea2",
    custom_base_model: str = "",
    target_subdir: str = "",
    auto_enrich_note: bool = True,
    provider_override: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Download a Civitai LoRA (.safetensors) safely into ComfyUI `models/loras/`,
    write `.civitai.info` & `.preview.jpg`, immediately run incremental index update,
    and (for style LoRAs) auto-generate its permanent 6-dim Chinese style archive note!
    """
    t0 = time.perf_counter()
    vid = int(version_id or 0)
    mid = int(model_id or 0)
    prog_key = str(vid or re.sub(r"\W+", "_", name or "dl"))
    cat = "character" if str(category or "").strip().lower() == "character" else "style"

    # Build canonical safe download URL
    url = str(download_url or "").strip()
    if vid > 0 and not url:
        url = f"https://civitai.com/api/download/models/{vid}"
    elif vid > 0:
        # Ensure we use official download endpoint when URL matches civitai
        ok_u, _ = _validate_civitai_download_url(url, allow_cdn=False)
        if not ok_u:
            url = f"https://civitai.com/api/download/models/{vid}"
    ok_u, err_u = _validate_civitai_download_url(url, allow_cdn=False)
    if not ok_u:
        return {"ok": False, "error": err_u}

    loras_roots = style_engine.get_loras_root_dirs()
    if not loras_roots:
        return {"ok": False, "error": "未找到 ComfyUI models/loras/ 目录。"}
    loras_root = loras_roots[0]

    cfg = config_manager.load_raw_config()
    proxies = config_manager.get_requests_proxies(cfg)
    civ_key = str(cfg.get("civitai_api_key") or "").strip()
    base_spec = config_manager.resolve_base_model_spec(base_model, custom_base_model)
    configured_def_prof = str(cfg.get("default_profile") or "default_style").strip()
    eff_profile = (profile_name or "").strip() or config_manager.default_profile_for_base_model(
        base_model, custom_base_model, configured_def_prof
    )
    def_sub = str(cfg.get("default_lora_subfolder") or "").strip()
    def_exc = str(cfg.get("default_exclude_subfolders") or "").strip()

    try:
        dest_dir = _resolve_safe_install_dir(loras_root, cat, base_spec, def_sub, target_subdir)
    except Exception as e:
        return {"ok": False, "error": f"目标目录校验失败：{e}"}

    fallback_stem = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff_-]+", "_", name or f"civitai_lora_{vid or int(time.time())}").strip("_")
    if vid > 0 and str(vid) not in fallback_stem:
        fallback_stem = f"{fallback_stem[:85]}_v{vid}"

    _set_dl_progress(prog_key, status="connecting", percent=0, downloaded_mb=0.0, total_mb=0.0, message="正在连接 Civitai...")

    already_existed = False
    dest_path: Optional[Path] = None
    part_path: Optional[Path] = None

    try:
        # Check if an exact expected filename already exists before hitting network
        if filename:
            pre_name = _sanitize_filename(filename, fallback_stem)
            pre_dest = (dest_dir / pre_name).resolve()
            pre_dest.relative_to(loras_root.resolve())
            if pre_dest.is_file() and _verify_valid_safetensors_file(pre_dest)[0]:
                dest_path = pre_dest
                already_existed = True

        if not already_existed:
            resp = _open_civitai_download_stream(url, civ_key, proxies)
            try:
                if resp.status_code in (401, 403):
                    raise RuntimeError(
                        f"Civitai 返回 HTTP {resp.status_code}：该模型要求登录/授权下载，请点右上角「⚙️ 设置 → 目录、代理与 C 站 Key」填写 Civitai API Key 后重试。"
                    )
                if resp.status_code != 200:
                    raise RuntimeError(f"Civitai 下载失败（HTTP {resp.status_code}）。")

                ctype = str(resp.headers.get("Content-Type") or "").lower()
                if "text/html" in ctype:
                    raise RuntimeError(
                        "Civitai 返回了登录页面而非模型文件（该模型需授权下载，请在「⚙️ 设置」填写 Civitai API Key 后重试）。"
                    )

                cd_name = _extract_cd_filename(resp.headers.get("Content-Disposition") or "")
                chosen_name = _sanitize_filename(cd_name or filename or fallback_stem, fallback_stem)
                dest_path = (dest_dir / chosen_name).resolve()
                dest_path.relative_to(loras_root.resolve())

                if dest_path.is_file() and _verify_valid_safetensors_file(dest_path)[0]:
                    already_existed = True
                else:
                    total_bytes = int(resp.headers.get("Content-Length") or 0)
                    if total_bytes > _MAX_LORA_BYTES:
                        raise RuntimeError(f"文件体积超限（{total_bytes / (1024 ** 3):.2f} GB > 2.5 GB 安全上限）。")

                    part_path = dest_path.with_suffix(".safetensors.part")
                    downloaded = 0
                    last_report = 0.0
                    total_mb = round(total_bytes / (1024 * 1024), 1) if total_bytes > 0 else 0.0
                    _set_dl_progress(
                        prog_key,
                        status="downloading",
                        percent=1,
                        downloaded_mb=0.0,
                        total_mb=total_mb,
                        message="开始下载模型文件...",
                    )
                    with open(part_path, "wb") as f:
                        for chunk in resp.iter_content(chunk_size=512 * 1024):
                            if not chunk:
                                continue
                            downloaded += len(chunk)
                            if downloaded > _MAX_LORA_BYTES:
                                raise RuntimeError("下载体积超过 2.5 GB 安全上限，已中止。")
                            f.write(chunk)
                            now = time.monotonic()
                            if now - last_report >= 0.35:
                                last_report = now
                                dl_mb = round(downloaded / (1024 * 1024), 1)
                                pct = int(min(96, (downloaded * 100) / total_bytes)) if total_bytes > 0 else 50
                                _set_dl_progress(
                                    prog_key,
                                    status="downloading",
                                    percent=pct,
                                    downloaded_mb=dl_mb,
                                    total_mb=total_mb,
                                    message=f"下载中 {dl_mb}MB" + (f" / {total_mb}MB ({pct}%)" if total_mb > 0 else "..."),
                                )
            finally:
                resp.close()

            if not already_existed and part_path is not None and dest_path is not None:
                _set_dl_progress(prog_key, status="verifying", percent=97, message="校验 .safetensors 完整性...")
                valid, verr = _verify_valid_safetensors_file(part_path)
                if not valid:
                    part_path.unlink(missing_ok=True)
                    raise RuntimeError(verr)
                os.replace(part_path, dest_path)

        assert dest_path is not None
        size_mb = round(dest_path.stat().st_size / (1024 * 1024), 1)
        rel_posix = dest_path.relative_to(loras_root.resolve()).as_posix()

        # Write `.civitai.info` & `.preview.jpg` sidecars so baseModel, triggers & thumbnail work seamlessly
        tw_list = [str(w).strip() for w in (trained_words or []) if str(w).strip()]
        info_path = dest_path.with_suffix(".civitai.info")
        if not info_path.is_file():
            info_obj = {
                "id": vid,
                "modelId": mid,
                "name": name or dest_path.stem,
                "baseModel": civitai_base_model or base_spec.get("civitai_base") or base_spec.get("display_name") or "",
                "trainedWords": tw_list,
                "model": {
                    "name": name or dest_path.stem,
                    "type": "LORA",
                    "tags": ["character"] if cat == "character" else ["style"],
                },
                "images": ([{"url": preview_url, "nsfwLevel": 1}] if preview_url else []),
                "downloadUrl": url,
                "civitaiUrl": civitai_url,
            }
            try:
                info_path.write_text(json.dumps(info_obj, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass

        prev_saved = _save_preview_sidecar(dest_path, preview_b64, preview_url, proxies)

        # Auto incremental index + single-item AI 6-dim note enrich for style LoRAs
        style_note = ""
        slot = "character" if cat == "character" else "artist_style"
        slot_label = "角色·下载" if cat == "character" else "画师/特色画风"
        indexed_item: Optional[Dict[str, Any]] = None
        note_generated = False

        if cat == "style" and base_spec.get("mode") != "nai_prompt":
            _set_dl_progress(prog_key, status="indexing", percent=98, message="增量扫库入档中...")
            try:
                style_engine.build_or_update_index(
                    profile_name=eff_profile,
                    lora_subfolder=def_sub,
                    exclude_subfolders=def_exc,
                    force_rebuild=False,
                    base_model=base_model,
                    custom_base_model=custom_base_model,
                )
            except Exception:
                pass

            if auto_enrich_note:
                # Only run AI note enrich if active VLM provider is configured
                try:
                    _, pcfg, _ = config_manager.get_active_provider_config(provider_override)
                    has_vlm = bool(str(pcfg.get("api_key") or "").strip()) or str(pcfg.get("protocol") or "").lower() == "ollama"
                    if has_vlm:
                        _set_dl_progress(prog_key, status="enriching", percent=99, message="AI 极速补档六维风格说明...")
                        enr = civitai_fallback.auto_generate_style_notes_vlm(
                            profile_name=eff_profile,
                            base_model=base_model,
                            custom_base_model=custom_base_model,
                            overwrite_existing=False,
                            provider_override=provider_override,
                            only_rel_posix=rel_posix,
                        )
                        note_generated = bool(enr.get("ok") and int(enr.get("generated") or 0) > 0)
                except Exception:
                    pass

            # Read back the fresh indexed entry
            try:
                meta = style_engine.load_index(eff_profile)
                rel_low = rel_posix.lower()
                for it in meta.get("items") or []:
                    if str(it.get("rel_posix") or "").lower() == rel_low or str(it.get("filename") or "").lower() == dest_path.name.lower():
                        indexed_item = it
                        break
            except Exception:
                pass

        if indexed_item:
            style_note = str(indexed_item.get("style_note") or "")
            slot = str(indexed_item.get("slot") or slot)
            slot_label = config_manager.SLOT_LABELS_ZH.get(slot, slot_label)
            if indexed_item.get("triggers"):
                tw_list = list(indexed_item["triggers"])

        installed_lora = {
            "filename": rel_posix,
            "rel_posix": rel_posix,
            "display_name": name or dest_path.stem,
            "slot": slot,
            "slot_label": slot_label,
            "triggers": tw_list,
            "preview_path": prev_saved,
            "style_note": style_note,
            "size_mb": size_mb,
            "strength_model": 0.85 if cat == "character" else 0.65,
            "strength_clip": 0.85 if cat == "character" else 0.40,
            "vlm_reason": style_note or ("刚刚从 Civitai 一键安装入库" + ("（已完成 AI 六维补档）" if note_generated else "")),
            "category": cat,
            "already_existed": already_existed,
        }
        elapsed = round(time.perf_counter() - t0, 2)
        status_note = "本地已存在同名模型（已核验并同步入库）" if already_existed else f"下载入库完成（{size_mb}MB · {elapsed}s）"
        if note_generated:
            status_note += " + 已自动完成 AI 六维补档"

        _set_dl_progress(prog_key, status="done", percent=100, downloaded_mb=size_mb, total_mb=size_mb, message=status_note)
        return {
            "ok": True,
            "already_existed": already_existed,
            "note_generated": note_generated,
            "profile_name": eff_profile,
            "saved_path": str(dest_path),
            "rel_posix": rel_posix,
            "installed_lora": installed_lora,
            "elapsed_sec": elapsed,
            "report": f"✅ {status_note}：`{rel_posix}`",
        }
    except Exception as e:
        if part_path is not None and part_path.exists():
            try:
                part_path.unlink(missing_ok=True)
            except Exception:
                pass
        err_msg = civitai_fallback._sanitize_error_msg(str(e))
        _set_dl_progress(prog_key, status="error", percent=0, message=err_msg)
        return {"ok": False, "error": err_msg}


# ===========================================================================
# Pillar 1: Visual Diff Review & Auto-Refinement Loop (90% -> 98%+)
# ===========================================================================

def _build_side_by_side_detail_pair(ref_im: Image.Image, gen_im: Image.Image) -> Image.Image:
    """Create a labeled side-by-side 48% high-gradient detail comparison image (LEFT=Ref, RIGHT=Gen)."""
    ref_crop = style_engine._fit_cover(
        style_engine.extract_reference_detail_crop(ref_im, crop_frac=0.48, target_max=512),
        (460, 460),
    )
    gen_crop = style_engine._fit_cover(
        style_engine.extract_reference_detail_crop(gen_im, crop_frac=0.48, target_max=512),
        (460, 460),
    )
    pad = 12
    header_h = 34
    w = 460 * 2 + pad * 3
    h = 460 + header_h + pad * 2
    canvas = Image.new("RGB", (w, h), (15, 20, 32))
    draw = ImageDraw.Draw(canvas)
    font = style_engine._load_ui_font(16)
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
    cfg = config_manager.load_raw_config()
    base_spec = config_manager.resolve_base_model_spec(base_model, custom_base_model)
    base_disp = str(base_spec.get("display_name") or "Krea 2")
    fmt = style_mode if style_mode in prompt_engine._FORMAT_GUIDES else base_spec.get("default_prompt_mode", "natural_en")
    fmt_rule = prompt_engine._FORMAT_GUIDES[fmt]

    configured_def_prof = str(cfg.get("default_profile") or "default_style").strip()
    eff_profile = (profile_name or "").strip() or config_manager.default_profile_for_base_model(
        base_model, custom_base_model, configured_def_prof
    )

    # Index current LoRAs (C01..Ck)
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
        w = round(float(norm_item.get("strength_model") or 0.5), 2)
        slot = str(norm_item.get("slot") or "general")
        slot_lbl = str(norm_item.get("slot_label") or config_manager.SLOT_LABELS_ZH.get(slot, slot))
        disp = str(norm_item.get("display_name") or Path(norm_item["filename"]).stem)
        note = str(norm_item.get("style_note") or norm_item.get("vlm_reason") or "").strip()[:90]
        cur_map[code] = norm_item
        mounted_keys.add(norm_item["rel_path"].replace("\\", "/").lower())
        mounted_keys.add(norm_item["filename"].lower())
        cur_lines.append(
            f"{code} [{slot}/{slot_lbl}] {disp} (当前权重={w:.2f})" + (f" | {note}" if note else "")
        )

    # Load spare local style LoRAs (S01..Sm) from current profile so VLM can recommend additions
    spare_map: Dict[str, Dict[str, Any]] = {}
    spare_lines: List[str] = []
    if base_spec.get("mode") != "nai_prompt":
        try:
            meta = style_engine.load_index(eff_profile)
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
                slot_lbl = config_manager.SLOT_LABELS_ZH.get(slot, slot)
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
        constraints_block = memory_engine.format_constraints_prompt_block(str(base_spec.get("id") or "krea2"), all_cand_fns)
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
    raw = civitai_fallback.call_vlm_with_images(
        prompt,
        [ref_image, gen_image, detail_pair],
        provider_override=provider_override,
        max_tokens=6144,
        timeout=150,
        thinking_mode=tm,
        image_max_side=1024,
        image_quality=86,
    )
    parsed = civitai_fallback._extract_json_from_text(raw)
    if not isinstance(parsed, dict) or not parsed:
        raise ValueError("视觉质检模型返回格式无效，请重试。")

    sim_score = max(0, min(100, int(round(float(parsed.get("similarity_score") or 0)))))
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

    # Reconcile LoRA adjustments safely against real current & spare items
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
            old_w = round(float(orig.get("strength_model") or 0.5), 2)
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

            new_w = old_w if action == "keep" else _clamp_w(float(adj.get("new_weight") or old_w))
            delta = round(new_w - old_w, 2)
            eff_action = "keep" if abs(delta) < 0.01 else "adjust"
            orig_ratio = (
                float(orig.get("strength_clip") or 0.0) / max(old_w, 0.05)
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
            new_w = _clamp_w(float(adj.get("new_weight") or 0.40))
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
                "slot_label": config_manager.SLOT_LABELS_ZH.get(slot, slot),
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

    # Keep any mounted LoRAs not mentioned by VLM unchanged
    for code, orig in cur_map.items():
        if code not in handled_codes:
            is_char = str(orig.get("slot") or "") == "character"
            item_copy = dict(orig)
            item_copy["checked"] = True
            if is_char:
                next_char_loras.append(item_copy)
            else:
                next_style_loras.append(item_copy)

    # Enforce total style LoRA weight safety cap
    total_style_w = sum(float(x.get("strength_model") or 0.0) for x in next_style_loras)
    if total_style_w > max_total_weight and total_style_w > 0:
        scale = float(max_total_weight) / total_style_w
        for x in next_style_loras:
            nw = _clamp_w(float(x.get("strength_model") or 0.3) * scale)
            ratio = float(x.get("strength_clip") or 0.0) / max(float(x.get("strength_model") or 0.3), 0.05)
            x["strength_model"] = nw
            x["strength_clip"] = round(nw * ratio, 2)

    refined_prompt = prompt_engine._clean_prompt_output(str(parsed.get("refined_prompt") or ""))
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

    # v1.8.1 Visual Diff QA -> Civitai Gap Search & Visual Ranking Comparison!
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
        extra_links = civitai_fallback.build_platform_search_links(gap_kws, base_spec)
        try:
            civ_res = civitai_fallback.search_and_rerank_civitai(
                ref_image,
                keywords=gap_kws,
                base_model=civ_base,
                top_k=5,
                style_prompt=gap_reason,
                base_models_list=civ_bases,
                existing_local_matches=next_style_loras,
                provider_override=provider_override,
                use_vlm_rerank=True,
            )
            civ_res["triggered"] = True
            civ_res["base_model"] = base_disp
            civ_res["gap_reason"] = gap_reason
            civ_res["keywords"] = gap_kws
            civ_res["search_links"] = extra_links
            # Run 5-way local dedup & auto-recall so already-installed local LoRAs are recalled instead of re-downloaded!
            temp_local = {
                "profile_name": eff_profile,
                "base_model": base_spec["id"],
                "matches": next_style_loras,
                "trigger_prompt": "",
                "report": "",
            }
            reconciled_local, civ_res = civitai_fallback.reconcile_civitai_with_local_library(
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
                "report": f"C 站补差检索异常：{civitai_fallback._sanitize_error_msg(str(e))}",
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


def find_missing_lora_on_civitai(
    filename: str,
    *,
    display_name: str = "",
    base_model: str = "krea2",
    custom_base_model: str = "",
) -> Dict[str, Any]:
    """
    Search Civitai strictly for a specific missing Style Corridor LoRA by filename stem & display name,
    enabling 1-click "⬇️ 一键搜 C 站补齐" directly inside the Style Corridor modal.
    """
    fn = Path(str(filename or "").replace("\\", "/")).name.strip()
    if not fn:
        return {"ok": False, "error": "缺少 LoRA 文件名。"}
    base_spec = config_manager.resolve_base_model_spec(base_model, custom_base_model)
    civ_base = str(base_spec.get("civitai_base") or "All")
    civ_bases = list(base_spec.get("civitai_bases") or ([] if civ_base.lower() == "all" else [civ_base]))

    stem = re.sub(r"\.safetensors$", "", fn, flags=re.IGNORECASE)
    # Clean common suffixes/prefixes like `_v1.0`, `Krea2_`, `-ep10`, `-st8000`
    q_clean = re.sub(r"(?i)(?:^krea[_-]?2[_-]?|[_-]?krea[_-]?2(?:[_-]?v\d+(?:\.\d+)?)?|[_-]?v\d+(?:\.\d+)*|[_-]?(?:ep|st|r)\d+)$", "", stem)
    q_clean = re.sub(r"[_\-]+", " ", q_clean).strip()
    disp_clean = re.sub(r"^#\d+\s*", "", str(display_name or "")).strip()
    disp_en = " ".join(re.findall(r"[A-Za-z0-9][A-Za-z0-9\-']+", disp_clean))

    kws: List[str] = []
    for cand in (q_clean, stem.replace("_", " "), disp_en):
        c = str(cand or "").strip()
        if c and len(c) >= 2 and c.lower() not in {x.lower() for x in kws}:
            kws.append(c)
    if not kws:
        kws = [stem]

    candidates = civitai_fallback._fetch_civitai_candidates(
        kws[:3],
        base_model=civ_base,
        limit_per_kw=8,
        max_total_candidates=12,
        base_models_list=civ_bases,
    )
    target_norm = re.sub(r"[^a-z0-9]+", "", stem.lower())

    def _match_score(c: Dict[str, Any]) -> Tuple[int, int]:
        cfn = re.sub(r"\.safetensors$", "", str(c.get("filename") or ""), flags=re.IGNORECASE)
        cnm = str(c.get("name") or "")
        cfn_norm = re.sub(r"[^a-z0-9]+", "", cfn.lower())
        cnm_norm = re.sub(r"[^a-z0-9]+", "", cnm.lower())
        sc = 0
        if cfn.lower() == stem.lower():
            sc += 100
        elif target_norm and cfn_norm and (target_norm in cfn_norm or cfn_norm in target_norm):
            sc += 70
        elif target_norm and cnm_norm and (target_norm in cnm_norm or cnm_norm in target_norm):
            sc += 55
        else:
            t_tokens = set(re.findall(r"[a-z0-9]{3,}", stem.lower()))
            c_tokens = set(re.findall(r"[a-z0-9]{3,}", (cfn + " " + cnm).lower()))
            sc += 15 * len(t_tokens & c_tokens)
        return (sc, int(c.get("downloads") or 0))

    candidates.sort(key=_match_score, reverse=True)
    top3 = candidates[:3]
    links = civitai_fallback.build_platform_search_links(kws[:2], base_spec)
    return {
        "ok": True,
        "query_used": kws[:3],
        "base_model": base_spec["display_name"],
        "results": top3,
        "search_links": links,
    }


# ===========================================================================
# Pillar 2: Multi-Image Decoupled Director Studio (Style A + Pose B + Char C)
# ===========================================================================

def _compute_aligned_res_py(src_w: int, src_h: int, tier: str = "1k") -> Tuple[int, int]:
    target_px = 512 * 512 if tier == "sd15" else (1280 * 1280 if tier == "1.5k" else 1024 * 1024)
    ratio = max(0.35, min(2.8, float(src_w) / max(float(src_h), 1.0)))
    raw_w = math.sqrt(target_px * ratio)
    raw_h = raw_w / ratio
    w = max(512, min(2048, int(round(raw_w / 32.0) * 32)))
    h = max(512, min(2048, int(round(raw_h / 32.0) * 32)))
    return w, h


def _run_director_prompt_synthesis(
    *,
    style_image: Image.Image,
    comp_image: Optional[Image.Image],
    char_image: Optional[Image.Image],
    keep_char_outfit: bool,
    active_character_prompt: str,
    triggers: str,
    director_note: str,
    framing_instruction: str,
    style_mode: str,
    base_spec: Dict[str, Any],
    provider_override: Optional[str],
) -> Dict[str, Any]:
    fmt = style_mode if style_mode in prompt_engine._FORMAT_GUIDES else base_spec.get("default_prompt_mode", "natural_en")
    fmt_rule = prompt_engine._FORMAT_GUIDES[fmt]
    base_disp = str(base_spec.get("display_name") or "Krea 2")

    images: List[Image.Image] = [style_image]
    role_desc = [
        "- IMAGE 1 [STYLE SOURCE — 画风源]: Extract ONLY artistic style, brushwork, lineart weight, shading/cel vs impasto rendering, color palette, lighting direction/rim light, optical bloom/grain, and surface texture. STRICTLY IGNORE Image 1's character, gender, hair, outfit, pose, and objects!"
    ]

    if comp_image is not None:
        images.append(comp_image)
        idx_b = len(images)
        role_desc.append(
            f"- IMAGE {idx_b} [COMPOSITION & POSE SOURCE — 构图动作源]: Extract ONLY camera angle, shot framing, spatial layout, body pose, hand gestures, head tilt/gaze, and stage/environment geometry. STRICTLY IGNORE Image {idx_b}'s original art style, color grading, and (if a Character Source is specified below) original character identity!"
        )
    else:
        role_desc.append(
            "- [COMPOSITION & POSE]: No separate Image B uploaded — derive a clean, natural composition suitable for the character and director note below."
        )

    if char_image is not None:
        images.append(char_image)
        idx_c = len(images)
        outfit_rule = (
            "Preserve Image {idx}'s character hair, eyes, facial traits, iconic accessories, AND outfit design."
            if keep_char_outfit
            else "Preserve ONLY Image {idx}'s character identity (hair color/style, eye color, facial traits, iconic headgear/ears/halo); DO NOT copy Image {idx}'s outfit — instead adapt clothing to match the Composition Source or Director Note!"
        ).format(idx=idx_c)
        role_desc.append(
            f"- IMAGE {idx_c} [CHARACTER SOURCE — 角色源]: {outfit_rule} STRICTLY IGNORE Image {idx_c}'s background, pose, camera angle, and rendering art style!"
        )
    elif active_character_prompt.strip():
        role_desc.append(
            f"- [CHARACTER SOURCE — 已选本地/内置角色锚点]: Place THIS exact character as the subject (do NOT leak Image 1 or Image 2's original person): {active_character_prompt.strip()}"
        )
    else:
        role_desc.append(
            "- [CHARACTER SOURCE]: No separate Image C or preset character provided — keep the subject figure/archetype from the Composition Source (if provided) or Director Note, rendered purely in Image 1's art style."
        )

    extras: List[str] = []
    if triggers.strip():
        extras.append(f"- Naturally weave in these active LoRA / artist trigger words near the start without duplicating: {triggers.strip()}")
    if framing_instruction.strip():
        extras.append(f"- Framing / cleanliness requirement: {framing_instruction.strip()}")
    if director_note.strip():
        extras.append(f"- Director's custom creative override (MUST follow): {director_note.strip()}")
    extra_block = ("\n" + "\n".join(extras)) if extras else ""

    prompt = f"""You are a master AI art director performing STRICT MULTI-IMAGE DECOUPLED COMPOSITION for {base_disp}.
Combine ONLY the assigned attribute from each input source without any cross-contamination:

{chr(10).join(role_desc)}
{extra_block}

Output Format Rule for `composed_prompt`:
- {fmt_rule}

Return STRICT JSON ONLY (no extra text outside JSON):
{{
  "decoupled_plan": {{
    "style_from_a": "从图A提取的纯画风/光影/色彩/笔触摘要（中文，<=35字）",
    "composition_from_b": "从图B提取的构图/姿态/机位/场景摘要（中文，<=35字）",
    "character_from_c": "最终锁定的人物/角色与服装方案摘要（中文，<=35字）"
  }},
  "composed_prompt": "One cohesive, ready-to-generate prompt following the exact Output Format Rule above..."
}}"""

    raw = civitai_fallback.call_vlm_with_images(
        prompt,
        images,
        provider_override=provider_override,
        max_tokens=2048,
        timeout=120,
        thinking_mode=prompt_engine._resolve_workbench_thinking_mode(),
        image_max_side=1024,
        image_quality=85,
    )
    parsed = civitai_fallback._extract_json_from_text(raw)
    composed = prompt_engine._clean_prompt_output(str(parsed.get("composed_prompt") or ""))
    plan = parsed.get("decoupled_plan") if isinstance(parsed.get("decoupled_plan"), dict) else {}
    if not composed:
        # Fallback: if model returned plain prompt instead of JSON
        composed = prompt_engine._clean_prompt_output(raw)
    if not composed:
        raise ValueError("多图解耦导演台未能生成有效提示词，请重试。")
    return {
        "decoupled_plan": {
            "style_from_a": str(plan.get("style_from_a") or "已提取图 A 画风、光影与色彩").strip(),
            "composition_from_b": str(plan.get("composition_from_b") or ("已提取图 B 构图、姿态与机位" if comp_image else "由导演指令自动构图")).strip(),
            "character_from_c": str(plan.get("character_from_c") or ("已融合图 C 角色外观" if char_image else (active_character_prompt[:40] if active_character_prompt else "沿用主体角色"))).strip(),
        },
        "composed_prompt": composed,
        "style_mode": fmt,
    }


def multi_image_director_compose(
    style_image: Image.Image,
    *,
    comp_image: Optional[Image.Image] = None,
    char_image: Optional[Image.Image] = None,
    keep_char_outfit: bool = True,
    active_character_prompt: str = "",
    triggers: str = "",
    director_note: str = "",
    framing_instruction: str = "",
    style_mode: str = "natural_en",
    run_style_match: bool = True,
    enable_character_match: bool = True,
    profile_name: str = "",
    base_model: str = "krea2",
    custom_base_model: str = "",
    max_loras: int = 8,
    max_single_weight: float = 1.00,
    max_total_weight: float = 3.50,
    slot_exclusive: bool = True,
    exclude_loras: str = "",
    ar_tier: str = "1k",
    provider_override: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Full Multi-Image Decoupled Director pipeline:
      - Image A -> Style LoRAs / NAI Artist Blend (strictly isolated from B & C)
      - Image C -> Character LoRA / 136 Built-in Character / Civitai link (strictly isolated from A & B)
      - Images [A, B, C] -> Decoupled Director Prompt Synthesis
      - Image B (or A) -> Recommended aligned canvas aspect ratio
    """
    t0 = time.perf_counter()
    cfg = config_manager.load_raw_config()
    base_spec = config_manager.resolve_base_model_spec(base_model, custom_base_model)
    configured_def_prof = str(cfg.get("default_profile") or "default_style").strip()
    eff_profile = (profile_name or "").strip() or config_manager.default_profile_for_base_model(
        base_model, custom_base_model, configured_def_prof
    )
    civitai_base_disp = str(base_spec.get("display_name") or base_spec.get("civitai_base") or "Krea 2").strip()
    char_base_arg = base_spec["id"] if base_spec["id"] != "custom" else base_spec["display_name"]

    # Ensure profile index exists when running style match
    if run_style_match and base_spec.get("mode") != "nai_prompt":
        json_p = style_engine.get_profile_cache_path(eff_profile)
        need_scan = not json_p.is_file()
        if not need_scan:
            cached_meta = style_engine.load_index(eff_profile)
            if (
                int(cached_meta.get("schema_version") or 0) < 4
                or str(cached_meta.get("base_model") or "") != base_spec["id"]
            ):
                need_scan = True
        if need_scan:
            style_engine.build_or_update_index(
                profile_name=eff_profile,
                lora_subfolder=str(cfg.get("default_lora_subfolder") or ""),
                exclude_subfolders=str(cfg.get("default_exclude_subfolders") or ""),
                force_rebuild=False,
                base_model=base_model,
                custom_base_model=custom_base_model,
            )

    local_style_res: Optional[Dict[str, Any]] = None
    civitai_res: Optional[Dict[str, Any]] = None
    char_res: Optional[Dict[str, Any]] = None

    def _task_style() -> Tuple[Dict[str, Any], Dict[str, Any]]:
        local_catalog = style_engine.prepare_local_catalog(
            style_image,
            profile_name=eff_profile,
            slot_exclusive=slot_exclusive,
            exclude_loras=exclude_loras,
            base_model=base_model,
            custom_base_model=custom_base_model,
        )
        return civitai_fallback.run_online_pipeline(
            style_image,
            local_catalog,
            civitai_base_model=civitai_base_disp,
            max_loras=max_loras,
            max_single_weight=max_single_weight,
            max_total_weight=max_total_weight,
            slot_exclusive=slot_exclusive,
            provider_override=provider_override,
            base_model=base_model,
            custom_base_model=custom_base_model,
        )

    def _task_char() -> Optional[Dict[str, Any]]:
        if char_image is None or not enable_character_match:
            return None
        return character_engine.identify_and_match_characters(
            char_image,
            civitai_base_model=char_base_arg,
            provider_override=provider_override,
        )

    def _task_prompt() -> Dict[str, Any]:
        return _run_director_prompt_synthesis(
            style_image=style_image,
            comp_image=comp_image,
            char_image=char_image,
            keep_char_outfit=keep_char_outfit,
            active_character_prompt=active_character_prompt,
            triggers=triggers,
            director_note=director_note,
            framing_instruction=framing_instruction,
            style_mode=style_mode,
            base_spec=base_spec,
            provider_override=provider_override,
        )

    with ThreadPoolExecutor(max_workers=3) as pool:
        f_prompt = pool.submit(contextvars.copy_context().run, _task_prompt)
        f_style = pool.submit(contextvars.copy_context().run, _task_style) if run_style_match else None
        f_char = pool.submit(contextvars.copy_context().run, _task_char) if (char_image is not None and enable_character_match) else None

        prompt_res = f_prompt.result()
        if f_style is not None:
            local_style_res, civitai_res = f_style.result()
        if f_char is not None:
            char_res = f_char.result()

    # Auto-prepend newly discovered style/character triggers if not already inside composed_prompt
    composed = prompt_res["composed_prompt"]
    auto_trigs: List[str] = []
    if char_res and char_res.get("characters"):
        for ch in char_res["characters"]:
            if ch.get("status") == "found_local" and ch.get("local_lora"):
                for tw in ch["local_lora"].get("triggers") or []:
                    if tw and tw not in auto_trigs:
                        auto_trigs.append(tw)
            elif ch.get("status") == "builtin_native" and ch.get("builtin_char"):
                bc = ch["builtin_char"]
                anchor = bc.get("prompt_with_outfit") if keep_char_outfit else bc.get("prompt_identity_only")
                if anchor and anchor not in auto_trigs:
                    auto_trigs.append(anchor)
    if local_style_res:
        for m in local_style_res.get("matches") or []:
            for tw in m.get("triggers") or []:
                if tw and tw not in auto_trigs:
                    auto_trigs.append(tw)

    missing_trigs = [t for t in auto_trigs if t.lower() not in composed.lower()]
    if missing_trigs and prompt_res["style_mode"] != "nai_artist":
        composed = f"{', '.join(missing_trigs)}, {composed}"

    # Compute recommended aspect ratio from Image B (composition owner) or fallback to Image A
    aspect_src = comp_image if comp_image is not None else style_image
    aw, ah = _compute_aligned_res_py(aspect_src.width, aspect_src.height, ar_tier)

    return {
        "ok": True,
        "decoupled_plan": prompt_res["decoupled_plan"],
        "composed_prompt": composed,
        "style_mode": prompt_res["style_mode"],
        "recommended_aspect": {
            "source": "comp_b" if comp_image is not None else "style_a",
            "src_width": aspect_src.width,
            "src_height": aspect_src.height,
            "width": aw,
            "height": ah,
        },
        "style_match": local_style_res,
        "civitai": civitai_res,
        "character_match": char_res,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
    }
