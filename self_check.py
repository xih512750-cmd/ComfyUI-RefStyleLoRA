"""
One-Click Environment & Connectivity Self-Check for ComfyUI-RefStyleLoRA.

Usable BOTH:
  1) Inside ComfyUI via `GET /refstyle/self_check` (paired with frontend live canvas-node diagnostics)
  2) Standalone CLI: `python self_check.py` (with `--no-network` for instant offline check)

Zero secrets ever printed or returned; 0 GPU VRAM.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import requests

try:
    from . import (
        config_manager,
        memory_engine,
        style_engine,
    )
except ImportError:
    _THIS_DIR = Path(__file__).resolve().parent
    if str(_THIS_DIR) not in sys.path:
        sys.path.insert(0, str(_THIS_DIR))
    import config_manager  # type: ignore
    import memory_engine  # type: ignore
    import style_engine  # type: ignore

_BUILD_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
_BUILD_PROVENANCE_ID = "e8478709cbd04b662557c67d"

_HTTP_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ComfyUI-RefStyleLoRA-SelfCheck/1.8"


def _item(
    cid: str,
    title: str,
    status: str,
    detail: str,
    hint: str = "",
) -> Dict[str, str]:
    """status in ('ok', 'warn', 'err')"""
    return {
        "id": cid,
        "title": title,
        "status": status,
        "detail": detail,
        "hint": hint,
    }


def run_environment_self_check(check_network: bool = True) -> Dict[str, Any]:
    t0 = time.perf_counter()
    checks: List[Dict[str, str]] = []

    # 1. Local models/loras/ readability & safetensors count
    try:
        roots = style_engine.get_loras_root_dirs()
        readable_roots = [r for r in roots if r.is_dir() and os.access(str(r), os.R_OK)]
        lora_count = 0
        for r in readable_roots:
            for p in r.rglob("*.safetensors"):
                if p.is_file():
                    lora_count += 1
        if readable_roots and lora_count > 0:
            checks.append(
                _item(
                    "lora_dirs",
                    "本地 LoRA 目录",
                    "ok",
                    f"已检测到 {len(readable_roots)} 个可读目录，共 {lora_count} 个 .safetensors 模型。",
                )
            )
        elif readable_roots:
            checks.append(
                _item(
                    "lora_dirs",
                    "本地 LoRA 目录",
                    "warn",
                    f"目录可读（{readable_roots[0].name}），但当前为 0 个 .safetensors 模型。",
                    "0 本地 LoRA 也可正常使用：既可纯离线逛 72 套风格走廊，也可识图后自动搜 C 站榜单并一键安装入库。",
                )
            )
        else:
            checks.append(
                _item(
                    "lora_dirs",
                    "本地 LoRA 目录",
                    "err",
                    "未检测到可读的 ComfyUI models/loras 目录。",
                    "请确认插件已放置在 ComfyUI/custom_nodes/ComfyUI-RefStyleLoRA/，并检查目录读取权限。",
                )
            )
    except Exception as e:
        checks.append(_item("lora_dirs", "本地 LoRA 目录", "err", f"扫描异常：{e}", "请检查 ComfyUI 路径权限。"))

    # 2. External user data dir (secrets / cache / gallery / memory) writeability
    try:
        udir = config_manager.get_comfy_user_config_dir()
        udir.mkdir(parents=True, exist_ok=True)
        probe = udir / ".write_probe.tmp"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        checks.append(
            _item(
                "user_storage",
                "外置配置与缓存存储",
                "ok",
                "仓外配置目录可正常读写（升级覆盖插件绝不丢失 API Key、收藏走廊与实战记忆）。",
            )
        )
    except Exception as e:
        checks.append(
            _item(
                "user_storage",
                "外置配置与缓存存储",
                "err",
                f"无法写入外置配置目录：{e}",
                "请检查 ComfyUI/user/ 目录是否只读或被安全软件拦截。",
            )
        )

    # 3. Vision API configuration & reachability
    cfg_raw = config_manager.load_raw_config()
    cfg_safe = config_manager.get_sanitized_config()
    active_pid = str(cfg_safe.get("active_provider") or "deepseek")
    active_p_safe = (cfg_safe.get("providers") or {}).get(active_pid) or {}
    active_p_raw = (cfg_raw.get("providers") or {}).get(active_pid) or {}
    protocol = str(active_p_safe.get("protocol") or "openai").lower()
    api_base = str(active_p_safe.get("api_base") or "").strip().rstrip("/")
    model_name = str(active_p_safe.get("model") or "").strip()
    is_local_ep = any(h in api_base.lower() for h in ("127.0.0.1", "localhost", "0.0.0.0", "[::1]"))
    has_key = bool(active_p_safe.get("has_key"))
    is_ready_cfg = has_key or protocol == "ollama" or (is_local_ep and bool(model_name))

    if not is_ready_cfg:
        checks.append(
            _item(
                "vision_api",
                "视觉模型 API",
                "warn",
                f"当前服务商「{active_pid}」尚未配置 API Key（离线风格走廊与 136 内置角色仍可 0 费用直接使用）。",
                "如需识别自定义参考图：点「⚙️ 设置」填入 DeepSeek / Gemini Key，或直接选本机 Ollama / LM Studio 免 Key 运行。",
            )
        )
    elif check_network:
        try:
            sess = requests.Session()
            explicit_proxy = config_manager.get_requests_proxies(cfg_raw)
            is_cn_domestic = any(
                h in api_base.lower()
                for h in ("api.deepseek.com", "api.siliconflow.cn", "open.bigmodel.cn", "dashscope.aliyuncs.com")
            )
            if is_local_ep:
                sess.trust_env = False
                proxies = None
            elif is_cn_domestic and explicit_proxy is None:
                sess.trust_env = False
                proxies = None
            else:
                proxies = explicit_proxy

            use_native_gem = (
                protocol in ("gemini", "google", "gemini_native")
                or (
                    "generativelanguage.googleapis.com" in api_base.lower()
                    and "/openai" not in api_base.lower()
                    and "/chat/completions" not in api_base.lower()
                )
            )
            if protocol == "ollama":
                ping_url = f"{api_base}/api/tags"
            elif use_native_gem:
                gbase = api_base.rstrip("/")
                if not gbase.lower().endswith(("/v1beta", "/v1")):
                    gbase = f"{gbase}/v1beta"
                ping_url = f"{gbase}/models"
            else:
                ping_url = f"{api_base}/models"
            headers = {"User-Agent": _HTTP_UA}
            raw_k = str(active_p_raw.get("api_key") or "").strip()
            if raw_k and protocol != "ollama":
                if use_native_gem:
                    headers["x-goog-api-key"] = raw_k
                else:
                    headers["Authorization"] = f"Bearer {raw_k}"

            pt0 = time.perf_counter()
            r = sess.get(ping_url, headers=headers, proxies=proxies, timeout=6)
            lat_ms = int((time.perf_counter() - pt0) * 1000)
            sess.close()
            if r.status_code in (200, 404, 405):
                checks.append(
                    _item(
                        "vision_api",
                        "视觉模型 API 连通性",
                        "ok",
                        f"服务商「{active_pid}」({model_name or '未填模型'}) 端点可达（HTTP {r.status_code} · {lat_ms}ms）。",
                    )
                )
            elif r.status_code in (401, 403):
                checks.append(
                    _item(
                        "vision_api",
                        "视觉模型 API 连通性",
                        "err",
                        f"服务商「{active_pid}」返回鉴权失败（HTTP {r.status_code}）。",
                        "请检查设置中的 API Key 是否过期、余额是否充足，或换用其他服务商/本机 Ollama。",
                    )
                )
            else:
                checks.append(
                    _item(
                        "vision_api",
                        "视觉模型 API 连通性",
                        "warn",
                        f"服务商「{active_pid}」返回 HTTP {r.status_code}（{lat_ms}ms）。",
                        "可点设置里的「🔌 测试识图」做一次完整多模态测试确认。",
                    )
                )
        except Exception as e:
            checks.append(
                _item(
                    "vision_api",
                    "视觉模型 API 连通性",
                    "err",
                    f"无法连接「{active_pid}」({api_base})：{type(e).__name__}",
                    "若选本机 Ollama/LM Studio 请先启动软件并开启服务；若为海外 API（如 Gemini）请检查代理设置。",
                )
            )
    else:
        checks.append(
            _item(
                "vision_api",
                "视觉模型 API",
                "ok",
                f"已配置「{active_pid}」({model_name})，跳过联网探测。",
            )
        )

    # 4. Civitai network & proxy reachability
    if check_network:
        try:
            proxies = config_manager.get_requests_proxies(cfg_raw)
            ct0 = time.perf_counter()
            r = requests.get(
                "https://civitai.com/api/v1/models",
                params={"limit": 1, "types": "LORA"},
                headers={"User-Agent": _HTTP_UA},
                proxies=proxies,
                timeout=7,
            )
            clat = int((time.perf_counter() - ct0) * 1000)
            if r.status_code == 200:
                checks.append(
                    _item(
                        "civitai_net",
                        "C 站网络与代理",
                        "ok",
                        f"Civitai REST API 畅通（HTTP 200 · {clat}ms），补搜榜单与一键下载入库正常。",
                    )
                )
            else:
                checks.append(
                    _item(
                        "civitai_net",
                        "C 站网络与代理",
                        "warn",
                        f"Civitai 返回 HTTP {r.status_code}（{clat}ms）。",
                        "C 站偶尔限流波动，若频繁 403/503 可在「⚙️ 设置」填入 Civitai Key 或切换代理节点。",
                    )
                )
        except Exception as e:
            checks.append(
                _item(
                    "civitai_net",
                    "C 站网络与代理",
                    "warn",
                    f"当前无法直连 Civitai：{type(e).__name__}（不影响本地 LoRA 识别与离线风格走廊）。",
                    "如需 C 站自动补搜与一键安装，请开启系统代理或在「⚙️ 设置 → HTTP 代理」填入如 http://127.0.0.1:7890。",
                )
            )
    else:
        checks.append(_item("civitai_net", "C 站网络与代理", "ok", "已跳过联网探测（离线模式）。"))

    # 5. Few-Shot memory flywheel & companion plugin linkage
    try:
        mem = memory_engine.list_memory_summary()
        link = style_engine.get_catalog_linkage_status()
        has_dir = (config_manager.PLUGIN_DIR.parent / "ComfyUI-RefDirector").is_dir()
        link_txt = f"图鉴已联动({link.get('entries', 0)}款)" if link.get("linked") else "独立运行(未装图鉴)"
        dir_txt = "已安装姐妹插件 RefDirector(自动共享密钥)" if has_dir else "独立极简识风版"
        checks.append(
            _item(
                "ecosystem",
                "实战记忆飞轮与生态联动",
                "ok",
                f"永久超清精审 · 永久100%异步C站对比｜实战记忆 {mem['total_anchors']} 条（用户 {mem['user_memory_count']} 条）｜{link_txt}｜{dir_txt}",
            )
        )
    except Exception as e:
        checks.append(_item("ecosystem", "实战记忆飞轮与生态联动", "warn", f"生态自检异常：{e}"))

    err_cnt = sum(1 for x in checks if x["status"] == "err")
    warn_cnt = sum(1 for x in checks if x["status"] == "warn")
    overall = "err" if err_cnt else ("warn" if warn_cnt else "ok")
    elapsed = round(time.perf_counter() - t0, 2)
    return {
        "ok": True,
        "overall": overall,
        "version": config_manager.PLUGIN_VERSION,
        "elapsed_sec": elapsed,
        "checks": checks,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="ComfyUI-RefStyleLoRA One-Click Environment Self-Check")
    parser.add_argument("--no-network", action="store_true", help="Skip online API & Civitai reachability checks")
    args = parser.parse_args()

    res = run_environment_self_check(check_network=not args.no_network)
    print(f"=== ComfyUI-RefStyleLoRA v{res['version']} 环境自检报告（耗时 {res['elapsed_sec']}s）===")
    icon_map = {"ok": "[OK]  ", "warn": "[WARN]", "err": "[ERR] "}
    for c in res["checks"]:
        print(f"{icon_map.get(c['status'], '[INFO]')} {c['title']}: {c['detail']}")
        if c.get("hint"):
            print(f"        -> 排查指引: {c['hint']}")
    print(f"总体状态: {res['overall'].upper()}")


if __name__ == "__main__":
    main()
