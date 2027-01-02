"""
Safe GitHub Release Auto-Check & 1-Click Self-Updater for ComfyUI-RefStyleLoRA (v2.2.1).

Single source of truth for GitHub update checking and safe atomic ZIP self-update.
Security & Reliability Guarantees:
1. Check uses zero-rate-limit `github.com/<repo>/releases/latest` 302 redirect + REST API enrichment.
2. Download strictly pins trusted official GitHub hosts only (no arbitrary URLs from request body).
3. Validates ZIP integrity (`testzip`), rejects symlinks & Zip-Slip path traversal, and verifies
   plugin marker files (supports BOTH layered layout and legacy flat layout) before modifying disk.
4. Atomic per-file replacement (`os.replace`) with full automatic rollback on write failure.
5. Strictly preserves user credentials (`ComfyUI/user/default/ComfyUI-RefStyleLoRA/secrets.json`),
   verified memory recipes, custom LoRA notes, and any local `.git/` / `config.json` / `index_cache/`.
"""

from __future__ import annotations

import io
import os
import re
import shutil
import stat
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import requests

from . import config, vlm_client

_BUILD_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
_BUILD_PROVENANCE_ID = "e8478709cbd04b662557c67d"

_UPDATE_CACHE: Dict[str, Any] = {"ts": 0.0, "data": None}
_UPDATE_CACHE_TTL_OK_SEC = 3600.0
_UPDATE_CACHE_TTL_FAIL_SEC = 120.0
_UPDATE_LOCK = threading.Lock()
_APPLIED_VERSION: str = ""

_TRUSTED_HOSTS = {
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
    "codeload.github.com",
}
_PRESERVE_TOP_NAMES = {"secrets.json", "config.json", "index_cache", "user_data", ".git", "__pycache__"}
_PLUGIN_DIR_NAME = "ComfyUI-RefStyleLoRA"
_REQUIRED_MARKERS: Tuple[Tuple[str, ...], ...] = (
    ("__init__.py", "infra/config.py", "api/routes.py"),
    ("__init__.py", "config_manager.py", "server_routes.py"),
)


def parse_semver(ver: str) -> Tuple[int, int, int]:
    nums = [int(x) for x in re.findall(r"\d+", str(ver or ""))[:3]]
    while len(nums) < 3:
        nums.append(0)
    return (nums[0], nums[1], nums[2])


def _is_trusted_github_url(url: str) -> bool:
    try:
        u = urlparse(str(url or "").strip())
        host = (u.hostname or "").lower()
        return u.scheme == "https" and host in _TRUSTED_HOSTS
    except Exception:
        return False


def _build_proxy_candidates() -> List[Any]:
    cfg = config.load_raw_config()
    custom_p = config.get_requests_proxies(cfg)
    if custom_p:
        return [custom_p, None, {"http": "", "https": ""}]
    return [None, {"http": "", "https": ""}]


def _extract_release_tag_from_redirect(
    repo: str, headers: Dict[str, str], proxy_candidates: List[Any]
) -> Optional[Tuple[str, str]]:
    web_latest = f"https://github.com/{repo}/releases/latest"
    for prx in proxy_candidates:
        try:
            r = requests.get(web_latest, headers=headers, proxies=prx, timeout=6, allow_redirects=False)
            if r.status_code in (301, 302, 303, 307, 308):
                loc = str(r.headers.get("Location") or "").strip()
                m = re.search(r"/releases/tag/([^/?#]+)", loc)
                if m:
                    tag = m.group(1).strip()
                    full_url = loc if loc.startswith("http") else f"https://github.com/{repo}/releases/tag/{tag}"
                    return tag, full_url
        except Exception:
            continue
    return None


def _fetch_release_api_meta(
    repo: str, headers: Dict[str, str], proxy_candidates: List[Any], timeout: int = 5
) -> Optional[Dict[str, Any]]:
    api_url = f"https://api.github.com/repos/{repo}/releases/latest"
    api_headers = dict(headers)
    api_headers["Accept"] = "application/vnd.github+json"
    for prx in proxy_candidates:
        try:
            r = requests.get(api_url, headers=api_headers, proxies=prx, timeout=timeout)
            if r.status_code == 200:
                data = r.json() or {}
                if isinstance(data, dict) and data.get("tag_name"):
                    return data
        except Exception:
            continue
    return None


def check_github_update_sync(force: bool = False) -> Dict[str, Any]:
    """Rate-limit-proof GitHub latest release check (1h cache on success, 2m on failure)."""
    cur_ver = config.PLUGIN_VERSION
    eff_cur_ver = _APPLIED_VERSION or cur_ver
    now = time.monotonic()
    cached = _UPDATE_CACHE["data"]
    if not force and cached is not None:
        ttl = _UPDATE_CACHE_TTL_OK_SEC if cached.get("checked") else _UPDATE_CACHE_TTL_FAIL_SEC
        if (now - float(_UPDATE_CACHE["ts"])) < ttl:
            res_c = dict(cached)
            res_c["pending_restart_version"] = _APPLIED_VERSION
            return res_c

    repo = config.GITHUB_REPO_SLUG
    fallback_url = f"https://github.com/{repo}/releases"
    proxy_candidates = _build_proxy_candidates()
    headers = {"User-Agent": f"{_PLUGIN_DIR_NAME}/{cur_ver}"}

    base_res: Dict[str, Any] = {
        "ok": True,
        "checked": False,
        "current_version": cur_ver,
        "pending_restart_version": _APPLIED_VERSION,
        "latest_version": eff_cur_ver,
        "latest_tag": f"v{eff_cur_ver}",
        "has_update": False,
        "release_name": "",
        "release_url": fallback_url,
        "release_summary": "",
        "download_url": "",
    }

    tag = ""
    release_url = fallback_url
    release_name = ""
    summary = ""
    asset_zip_url = ""

    redir = _extract_release_tag_from_redirect(repo, headers, proxy_candidates)
    if redir:
        tag, release_url = redir
        release_name = tag

    api_data = None
    if not tag:
        api_data = _fetch_release_api_meta(repo, headers, proxy_candidates, timeout=6)
    elif parse_semver(tag.lstrip("vV").strip()) > parse_semver(eff_cur_ver):
        api_data = _fetch_release_api_meta(repo, headers, proxy_candidates, timeout=4)

    if api_data:
        api_tag = str(api_data.get("tag_name") or "").strip()
        if api_tag:
            tag = api_tag
        if api_data.get("html_url"):
            release_url = str(api_data["html_url"]).strip()
        if api_data.get("name"):
            release_name = str(api_data["name"]).strip()
        body_raw = str(api_data.get("body") or "").strip()
        if body_raw:
            summary = re.sub(r"[#*`>]+", "", body_raw)
            summary = re.sub(r"\s+", " ", summary).strip()[:160]
        for asset in api_data.get("assets") or []:
            if not isinstance(asset, dict):
                continue
            aname = str(asset.get("name") or "")
            aurl = str(asset.get("browser_download_url") or "")
            if aname.lower().endswith(".zip") and _is_trusted_github_url(aurl):
                asset_zip_url = aurl
                break

    if not tag:
        _UPDATE_CACHE["ts"] = now
        _UPDATE_CACHE["data"] = base_res
        return dict(base_res)

    latest_ver = tag.lstrip("vV").strip()
    if not asset_zip_url:
        asset_zip_url = f"https://github.com/{repo}/releases/download/{tag}/{_PLUGIN_DIR_NAME}-{tag}.zip"

    result = {
        "ok": True,
        "checked": True,
        "current_version": cur_ver,
        "pending_restart_version": _APPLIED_VERSION,
        "latest_version": latest_ver,
        "latest_tag": tag,
        "has_update": parse_semver(latest_ver) > parse_semver(eff_cur_ver),
        "release_name": release_name or tag,
        "release_url": release_url,
        "release_summary": summary,
        "download_url": asset_zip_url,
    }
    _UPDATE_CACHE["ts"] = now
    _UPDATE_CACHE["data"] = result
    return dict(result)


def _download_trusted_zip(
    urls: List[str], headers: Dict[str, str], proxy_candidates: List[Any]
) -> Tuple[Optional[bytes], str]:
    last_err = "网络连接失败"
    for url in urls:
        if not _is_trusted_github_url(url):
            continue
        for prx in proxy_candidates:
            try:
                r = requests.get(url, headers=headers, proxies=prx, timeout=60, allow_redirects=True)
                if r.status_code != 200:
                    last_err = f"HTTP {r.status_code}"
                    continue
                if not _is_trusted_github_url(r.url):
                    last_err = "拦截到非 GitHub 官方跳转域名"
                    continue
                raw = r.content or b""
                if len(raw) < 4096 or len(raw) > 60 * 1024 * 1024:
                    last_err = f"压缩包体积异常（{len(raw)} bytes）"
                    continue
                return raw, ""
            except Exception as e:
                last_err = vlm_client._sanitize_error_msg(str(e))
                continue
    return None, last_err


def _has_valid_plugin_markers(stage_dir: Path) -> bool:
    return any(all((stage_dir / mk).is_file() for mk in marker_set) for marker_set in _REQUIRED_MARKERS)


def _extract_and_validate_zip(zip_bytes: bytes, stage_dir: Path) -> Tuple[List[Path], str]:
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes), "r")
    except Exception as e:
        return [], f"压缩包格式损坏：{e}"

    with zf:
        bad = zf.testzip()
        if bad is not None:
            return [], f"压缩包 CRC 校验失败：{bad}"
        infos = [zi for zi in zf.infolist() if not zi.is_dir()]
        if not infos:
            return [], "压缩包为空。"

        norm_parts_list: List[List[str]] = []
        for zi in infos:
            if stat.S_ISLNK((zi.external_attr >> 16) & 0o170000):
                return [], f"安全拦截：拒绝符号链接条目 {zi.filename}"
            raw_n = zi.filename.replace("\\", "/")
            if raw_n.startswith("/") or ":" in raw_n:
                return [], f"安全拦截：非法绝对路径 {zi.filename}"
            parts = [p for p in raw_n.split("/") if p and p != "."]
            if any(p == ".." for p in parts):
                return [], f"安全拦截：检测到路径穿越 {zi.filename}"
            if not parts:
                continue
            norm_parts_list.append(parts)

        if not norm_parts_list:
            return [], "压缩包中无有效文件。"

        top_dirs = {p[0] for p in norm_parts_list if len(p) > 1}
        strip_prefix = len(top_dirs) == 1 and all(len(p) > 1 for p in norm_parts_list)

        extracted: List[Path] = []
        stage_res = stage_dir.resolve()
        for zi, parts in zip(infos, norm_parts_list):
            rel_parts = parts[1:] if strip_prefix else parts
            if not rel_parts or rel_parts[0] in _PRESERVE_TOP_NAMES:
                continue
            dst = (stage_dir / Path(*rel_parts)).resolve()
            if not dst.is_relative_to(stage_res):
                return [], f"安全拦截：目标路径越界 {zi.filename}"
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(zi))
            extracted.append(dst)

    if not _has_valid_plugin_markers(stage_dir):
        return [], "压缩包校验失败：缺少核心插件文件（__init__.py / infra/config.py / api/routes.py 或旧版对应文件；已中止覆盖，原插件完好无损）。"
    return extracted, ""


def apply_zip_update_to_dir(zip_bytes: bytes, target_dir: Path) -> Tuple[int, str]:
    """Validate zip_bytes and atomically overwrite target_dir with automatic rollback on error."""
    target_res = target_dir.resolve()
    tmp_root = Path(tempfile.mkdtemp(prefix=f"{_PLUGIN_DIR_NAME}_upd_"))
    stage_dir = tmp_root / "stage"
    backup_dir = tmp_root / "backup"
    stage_dir.mkdir(parents=True, exist_ok=True)
    backup_dir.mkdir(parents=True, exist_ok=True)
    written_rels: List[Path] = []
    backed_up_rels: List[Path] = []

    try:
        extracted, err = _extract_and_validate_zip(zip_bytes, stage_dir)
        if err:
            return 0, err

        for src in extracted:
            rel = src.relative_to(stage_dir)
            if rel.parts and rel.parts[0] in _PRESERVE_TOP_NAMES:
                continue
            dst = (target_dir / rel).resolve()
            if not dst.is_relative_to(target_res):
                raise RuntimeError(f"目标路径越界：{rel}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.is_file():
                bkp = backup_dir / rel
                bkp.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst, bkp)
                backed_up_rels.append(rel)
            tmp_dst = dst.with_name(dst.name + ".upd_tmp")
            shutil.copy2(src, tmp_dst)
            os.replace(tmp_dst, dst)
            written_rels.append(rel)
        return len(written_rels), ""
    except Exception as e:
        for rel in backed_up_rels:
            try:
                bkp = backup_dir / rel
                dst = target_dir / rel
                if bkp.is_file():
                    shutil.copy2(bkp, dst)
            except Exception:
                pass
        return 0, f"写入更新失败（已自动回滚原版本）：{vlm_client._sanitize_error_msg(str(e))}"
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


def apply_github_update_sync(force: bool = False) -> Dict[str, Any]:
    """Download latest official GitHub Release ZIP and safely overwrite the local plugin folder."""
    global _APPLIED_VERSION
    if not _UPDATE_LOCK.acquire(blocking=False):
        return {"ok": False, "error": "已有更新任务正在执行中，请稍候..."}
    try:
        info = check_github_update_sync(force=True)
        if not info.get("checked"):
            return {
                "ok": False,
                "release_url": info.get("release_url", f"https://github.com/{config.GITHUB_REPO_SLUG}/releases"),
                "error": "暂时无法连接 GitHub 获取最新版本，请检查网络或代理后重试，或手动打开 Release 页面下载。",
            }
        cur_ver = config.PLUGIN_VERSION
        latest_ver = str(info.get("latest_version") or cur_ver)
        latest_tag = str(info.get("latest_tag") or f"v{latest_ver}")
        release_url = str(info.get("release_url") or f"https://github.com/{config.GITHUB_REPO_SLUG}/releases")

        if not force and not info.get("has_update"):
            return {
                "ok": True,
                "updated": False,
                "already_latest": True,
                "from_version": cur_ver,
                "to_version": latest_ver,
                "release_url": release_url,
                "message": f"✅ 当前已是最新版本 v{latest_ver}，无需重复更新！",
            }

        repo = config.GITHUB_REPO_SLUG
        candidate_urls = [
            str(info.get("download_url") or ""),
            f"https://github.com/{repo}/releases/download/{latest_tag}/{_PLUGIN_DIR_NAME}-{latest_tag}.zip",
            f"https://github.com/{repo}/archive/refs/tags/{latest_tag}.zip",
        ]
        dedup_urls: List[str] = []
        for u in candidate_urls:
            if u and u not in dedup_urls and _is_trusted_github_url(u):
                dedup_urls.append(u)

        headers = {"User-Agent": f"{_PLUGIN_DIR_NAME}/{cur_ver}"}
        zip_bytes, dl_err = _download_trusted_zip(dedup_urls, headers, _build_proxy_candidates())
        if zip_bytes is None:
            return {
                "ok": False,
                "release_url": release_url,
                "error": f"下载新版压缩包失败（{dl_err}），可点右侧「查看日志 ↗」手动下载覆盖。",
            }

        count, apply_err = apply_zip_update_to_dir(zip_bytes, config.PLUGIN_DIR)
        if apply_err:
            return {"ok": False, "release_url": release_url, "error": apply_err}

        _APPLIED_VERSION = latest_ver
        _UPDATE_CACHE["data"] = {**info, "has_update": False, "pending_restart_version": latest_ver}
        _UPDATE_CACHE["ts"] = time.monotonic()

        return {
            "ok": True,
            "updated": True,
            "from_version": cur_ver,
            "to_version": latest_ver,
            "files_updated": count,
            "release_url": release_url,
            "message": f"✅ 已自动更新至 v{latest_ver}（共覆盖 {count} 个文件，仓外 API Key 与个人记忆完好保留）！请彻底重启 ComfyUI 并按 Ctrl + Shift + R 强刷网页生效。",
        }
    finally:
        _UPDATE_LOCK.release()
