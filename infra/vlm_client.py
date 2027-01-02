"""
Unified Multimodal VLM HTTP Client & Token Usage Accounting for ComfyUI-RefStyleLoRA.

Supports:
  - OpenAI-compatible `/chat/completions` (DeepSeek, Gemini OpenAI-compat, OneAPI/NewAPI,
    OpenRouter, OpenAI o-series, SiliconFlow, Zhipu, LM Studio, custom)
  - Native Google Gemini REST (`:generateContent`) with thinkingBudget & MAX_TOKENS recovery
  - Native Ollama `/api/chat` (local Qwen3-VL / LLaVA without API key)
  - Direct-first routing for domestic CN APIs; proxy bypass for localhost/Ollama;
    defensive secret redaction on every error path.
"""

from __future__ import annotations

import base64
import contextvars
import io
import json
import re
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import requests
from PIL import Image

from . import config

_HTTP_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ComfyUI-RefStyleLoRA/1.2"


# ---------------------------------------------------------------------------
# Image Encoding, JSON Parsing & Secret Redaction Helpers
# ---------------------------------------------------------------------------

def _pil_to_jpeg_b64(img: Image.Image, max_side: int = 768, quality: int = 85) -> str:
    rgb = img.convert("RGB")
    w, h = rgb.size
    if max(w, h) > max_side:
        scale = max_side / max(w, h)
        rgb = rgb.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=quality, optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _sanitize_error_msg(msg: str) -> str:
    """Defensive guard: strip anything resembling sk-..., AIza..., or Bearer tokens from error messages."""
    return re.sub(r"(sk-|AIza|Bearer\s+)[A-Za-z0-9_\-]{8,}", r"\1***REDACTED***", str(msg))


def _extract_json_from_text(text: str) -> Dict[str, Any]:
    s = (text or "").strip()
    if not s:
        raise ValueError("VLM 返回内容为空（模型可能因思考配额耗尽或安全策略未输出正文）")

    # 1. Try fenced ```json ... ``` blocks first (prefer the last valid JSON object block)
    candidates: List[str] = []
    for m in re.finditer(r"```(?:json)?\s*([\s\S]*?)\s*```", s, flags=re.I):
        block = m.group(1).strip()
        if block.startswith("{"):
            candidates.append(block)
    if candidates:
        candidates.reverse()

    # 2. Add outermost {...} slice and full string
    start = s.find("{")
    end = s.rfind("}")
    if start >= 0 and end > start:
        candidates.append(s[start:end + 1])
    candidates.append(s)

    def _try_parse_dict(raw_str: str) -> Optional[Dict[str, Any]]:
        txt = raw_str.strip()
        if not txt:
            return None
        try:
            obj = json.loads(txt)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
        # Repair trailing commas before } or ] (common in Gemini/LLM JSON)
        cleaned = re.sub(r",\s*([}\]])", r"\1", txt)
        if cleaned != txt:
            try:
                obj = json.loads(cleaned)
                if isinstance(obj, dict):
                    return obj
            except Exception:
                pass
        return None

    for cand in candidates:
        parsed = _try_parse_dict(cand)
        if parsed is not None:
            return parsed

    # 3. Balanced raw_decode scan from every `{` occurrence (handles prose with stray braces)
    decoder = json.JSONDecoder()
    best_obj: Optional[Dict[str, Any]] = None
    best_len = -1
    pos = 0
    while True:
        idx = s.find("{", pos)
        if idx < 0:
            break
        try:
            obj, end_idx = decoder.raw_decode(s, idx)
            if isinstance(obj, dict) and (end_idx - idx) > best_len:
                best_obj = obj
                best_len = end_idx - idx
        except Exception:
            pass
        pos = idx + 1
    if best_obj is not None:
        return best_obj

    snippet = _sanitize_error_msg(s[:160].replace("\n", " "))
    raise ValueError(f"VLM 返回内容无法解析为 JSON（片段：{snippet}）")


# ---------------------------------------------------------------------------
# Thread-Safe Per-Request Token Usage Tracking
# ---------------------------------------------------------------------------

class TokenUsageTracker:
    """Thread-safe per-request token usage accumulator (supports concurrent style + character VLM calls)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.reasoning_tokens = 0
        self.total_tokens = 0
        self.calls = 0

    def record(
        self,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        reasoning_tokens: int = 0,
        total_tokens: int = 0,
    ) -> None:
        pt = max(0, int(prompt_tokens or 0))
        ct = max(0, int(completion_tokens or 0))
        rt = max(0, int(reasoning_tokens or 0))
        tt = max(0, int(total_tokens or 0)) or (pt + ct)
        with self._lock:
            self.prompt_tokens += pt
            self.completion_tokens += ct
            self.reasoning_tokens += rt
            self.total_tokens += tt
            self.calls += 1

    def snapshot(self) -> Dict[str, int]:
        with self._lock:
            return {
                "prompt_tokens": self.prompt_tokens,
                "completion_tokens": self.completion_tokens,
                "reasoning_tokens": self.reasoning_tokens,
                "total_tokens": self.total_tokens,
                "calls": self.calls,
            }


_CURRENT_TOKEN_TRACKER: contextvars.ContextVar[Optional[TokenUsageTracker]] = contextvars.ContextVar(
    "refstyle_token_tracker", default=None
)


def set_current_token_tracker(tracker: Optional[TokenUsageTracker]) -> contextvars.Token:
    return _CURRENT_TOKEN_TRACKER.set(tracker)


def reset_current_token_tracker(token: contextvars.Token) -> None:
    _CURRENT_TOKEN_TRACKER.reset(token)


def _record_usage_from_openai(data: Dict[str, Any]) -> None:
    tracker = _CURRENT_TOKEN_TRACKER.get()
    if tracker is None or not isinstance(data, dict):
        return
    u = data.get("usage")
    if not isinstance(u, dict):
        return
    ct_det = u.get("completion_tokens_details") or {}
    rt = int(ct_det.get("reasoning_tokens") or 0) if isinstance(ct_det, dict) else 0
    tracker.record(
        prompt_tokens=int(u.get("prompt_tokens") or 0),
        completion_tokens=int(u.get("completion_tokens") or 0),
        reasoning_tokens=rt,
        total_tokens=int(u.get("total_tokens") or 0),
    )


def _record_usage_from_ollama(data: Dict[str, Any]) -> None:
    tracker = _CURRENT_TOKEN_TRACKER.get()
    if tracker is None or not isinstance(data, dict):
        return
    pt = int(data.get("prompt_eval_count") or 0)
    ct = int(data.get("eval_count") or 0)
    if pt or ct:
        tracker.record(prompt_tokens=pt, completion_tokens=ct, total_tokens=pt + ct)


def _record_usage_from_gemini(data: Dict[str, Any]) -> None:
    tracker = _CURRENT_TOKEN_TRACKER.get()
    if tracker is None or not isinstance(data, dict):
        return
    u = data.get("usageMetadata")
    if not isinstance(u, dict):
        return
    pt = int(u.get("promptTokenCount") or 0)
    ct = int(u.get("candidatesTokenCount") or 0)
    rt = int(u.get("thoughtsTokenCount") or 0)
    tt = int(u.get("totalTokenCount") or (pt + ct + rt))
    if pt or ct or rt or tt:
        tracker.record(prompt_tokens=pt, completion_tokens=ct, reasoning_tokens=rt, total_tokens=tt)


def _extract_text_from_gemini_response(data: Dict[str, Any]) -> Tuple[str, str]:
    """Return (text_output, finish_reason) from a native Google Gemini generateContent response."""
    if not isinstance(data, dict):
        return "", ""
    err = data.get("error")
    if err:
        msg = err.get("message") if isinstance(err, dict) else str(err)
        raise RuntimeError(f"Gemini 接口返回错误：{_sanitize_error_msg(str(msg))}")
    cands = data.get("candidates") or []
    if not cands:
        pf = data.get("promptFeedback") or {}
        block = pf.get("blockReason") or ""
        if block:
            raise RuntimeError(f"Gemini 安全策略拦截了本次图片分析（blockReason={block}），可换用其他参考图或切换服务商。")
        raise RuntimeError("Gemini 响应中缺少 candidates 字段")
    cand0 = cands[0] if isinstance(cands[0], dict) else {}
    finish = str(cand0.get("finishReason") or "").upper()
    parts = ((cand0.get("content") or {}).get("parts")) or []
    non_thought: List[str] = []
    all_texts: List[str] = []
    for p in parts:
        if not isinstance(p, dict):
            continue
        t = str(p.get("text") or "")
        if not t:
            continue
        all_texts.append(t)
        if not p.get("thought"):
            non_thought.append(t)
    text_out = "".join(non_thought).strip() or "".join(all_texts).strip()
    if not text_out and finish in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"):
        raise RuntimeError(f"Gemini 安全策略拦截了输出（finishReason={finish}），建议切换服务商或微调参考图。")
    return text_out, finish


# ---------------------------------------------------------------------------
# Unified Multimodal VLM Client (OpenAI-compat + Native Gemini + Ollama)
# ---------------------------------------------------------------------------

def call_vlm_with_images(
    prompt: str,
    images: Sequence[Image.Image],
    provider_override: Optional[str] = None,
    max_tokens: int = 1024,
    timeout: int = 120,
    override_config: Optional[Dict[str, Any]] = None,
    thinking_mode: Optional[str] = None,
    image_max_side: Optional[int] = None,
    image_quality: int = 86,
    expect_json: bool = False,
) -> str:
    pid, pcfg, full_cfg = config.get_active_provider_config(provider_override)
    if override_config and isinstance(override_config, dict):
        for k in ("protocol", "api_base", "model"):
            if override_config.get(k) is not None and str(override_config.get(k)).strip():
                pcfg[k] = str(override_config[k]).strip()
        if str(override_config.get("api_key") or "").strip():
            pcfg["api_key"] = str(override_config["api_key"]).strip()
        if override_config.get("http_proxy") is not None:
            full_cfg["http_proxy"] = str(override_config.get("http_proxy") or "").strip()

    effective_thinking = str(
        thinking_mode if thinking_mode is not None else full_cfg.get("thinking_mode", "high")
    ).strip().lower()
    if effective_thinking not in ("high", "low", "disabled"):
        effective_thinking = "high"

    protocol = str(pcfg.get("protocol") or "openai").strip().lower()
    api_base = str(pcfg.get("api_base") or "").strip().rstrip("/")
    model = str(pcfg.get("model") or "").strip()
    api_key = str(pcfg.get("api_key") or "").strip()

    if not api_base:
        raise ValueError(f"服务商 '{pid}' 未配置 API 地址 (api_base)，请先在侧边栏「⚙️ 设置」中填写。")
    if not config.is_valid_http_url(api_base):
        raise ValueError(f"服务商 '{pid}' 的 API 地址无效（必须是 http:// 或 https://）。")
    if not model:
        raise ValueError(f"服务商 '{pid}' 未配置视觉模型名 (model)。")

    low_base = api_base.lower()
    low_model = model.lower()
    is_local_url = any(h in low_base for h in ("127.0.0.1", "localhost", "0.0.0.0", "[::1]"))
    if protocol != "ollama" and not is_local_url and not api_key:
        raise ValueError(f"服务商 '{pid}' 尚未配置 API Key，请先在侧边栏「⚙️ 设置」或环境变量 REFSTYLE_VLM_API_KEY 中配置。")

    # Auto-detect native Google Gemini REST when user enters Google's native base URL without `/openai`
    use_native_gemini = (
        protocol in ("gemini", "google", "gemini_native")
        or (
            "generativelanguage.googleapis.com" in low_base
            and "/openai" not in low_base
            and "/chat/completions" not in low_base
        )
    )

    # Local loopback endpoints MUST bypass system proxies (trust_env=False)
    is_cn_domestic = any(
        h in low_base
        for h in ("api.deepseek.com", "api.siliconflow.cn", "open.bigmodel.cn", "dashscope.aliyuncs.com")
    )
    explicit_proxy = config.get_requests_proxies(full_cfg)
    req_timeout = (15, max(25, int(timeout)))

    def _post_with_retry(url: str, payload: Dict[str, Any], headers: Dict[str, str]) -> requests.Response:
        last_exc: Optional[Exception] = None
        for attempt in range(3):
            sess = requests.Session()
            try:
                if is_local_url:
                    sess.trust_env = False
                    proxies = None
                elif is_cn_domestic and explicit_proxy is None:
                    # Domestic China APIs (DeepSeek/SiliconFlow/Zhipu/DashScope): go DIRECT first to
                    # avoid Clash/VPN stalls on CN hosts, and only fall back to system proxy on retry.
                    sess.trust_env = (attempt >= 1)
                    proxies = None
                else:
                    proxies = explicit_proxy
                resp = sess.post(url, json=payload, headers=headers, proxies=proxies, timeout=req_timeout)
                if resp.status_code in (429, 502, 503, 504) and attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                return resp
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
                last_exc = exc
                if attempt < 1:
                    time.sleep(1.0)
                    continue
                if isinstance(exc, requests.exceptions.Timeout):
                    raise RuntimeError(
                        f"接口响应超时（>{req_timeout[1]}s，服务商当前高峰排队较慢，请稍后重试或切换其他中转/模型）。"
                    ) from exc
                raise
            finally:
                sess.close()
        assert last_exc is not None
        raise last_exc

    def _raise_http_error(resp: requests.Response, label: str = "VLM") -> None:
        err_body = _sanitize_error_msg(resp.text[:380])
        low_err = err_body.lower()
        if any(k in low_err for k in ("does not support image", "not support image", "vision", "image_url", "multimodal")):
            raise RuntimeError(
                f"当前模型 '{model}' 不支持图片视觉输入（HTTP {resp.status_code}）。"
                f"请切换为支持识图的视觉模型（如 DeepSeek 的 deepseek-flash、Gemini 2.5 Flash、Ollama 的 qwen3-vl 等）。"
            )
        if resp.status_code in (401, 403):
            raise RuntimeError(f"鉴权失败 (HTTP {resp.status_code})，请检查 API Key 是否正确或额度/地区限制：{err_body}")
        if resp.status_code == 404:
            raise RuntimeError(f"接口路径或模型名不存在 (HTTP 404)，请检查 API Base URL 与模型名 '{model}'：{err_body}")
        if resp.status_code == 429:
            raise RuntimeError(f"服务商触发限流或配额不足 (HTTP 429)，请稍等片刻后重试：{err_body}")
        raise RuntimeError(f"{label} 接口调用失败 (HTTP {resp.status_code}): {err_body}")

    eff_max_side = int(image_max_side) if image_max_side else (1280 if len(images) > 1 else 960)
    b64_images = [_pil_to_jpeg_b64(im, max_side=eff_max_side, quality=image_quality) for im in images]

    # --- 1) Native Ollama `/api/chat` ---
    if protocol == "ollama":
        url = api_base if api_base.endswith("/api/chat") else f"{api_base}/api/chat"
        user_msg: Dict[str, Any] = {"role": "user", "content": prompt}
        if b64_images:
            user_msg["images"] = b64_images
        payload: Dict[str, Any] = {
            "model": model,
            "stream": False,
            "messages": [user_msg],
            "options": {"temperature": 0.2},
        }
        if expect_json:
            payload["format"] = "json"
        headers = {"Content-Type": "application/json", "User-Agent": _HTTP_UA}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        resp = _post_with_retry(url, payload, headers)
        if resp.status_code == 400 and "format" in payload:
            payload.pop("format", None)
            resp = _post_with_retry(url, payload, headers)
        if resp.status_code >= 400:
            _raise_http_error(resp, "Ollama")
        data = resp.json()
        _record_usage_from_ollama(data)
        return str(((data.get("message") or {}).get("content")) or "").strip()

    # --- 2) Native Google Gemini REST (`:generateContent`) ---
    if use_native_gemini:
        clean_base = re.sub(r"/(?:openai(?:/chat/completions)?|chat/completions|models)$", "", api_base, flags=re.I).rstrip("/")
        if ":generatecontent" in clean_base.lower():
            url = clean_base
        else:
            if not re.search(r"/v1(?:beta|alpha)?$", clean_base, flags=re.I):
                clean_base = f"{clean_base}/v1beta"
            model_clean = model[7:] if low_model.startswith("models/") else model
            url = f"{clean_base}/models/{model_clean}:generateContent"

        parts: List[Dict[str, Any]] = [{"text": prompt}]
        for b64 in b64_images:
            parts.append({"inlineData": {"mimeType": "image/jpeg", "data": b64}})

        def _build_gemini_payload(think_level: str, out_tokens: int, use_json_mime: bool) -> Dict[str, Any]:
            gcfg: Dict[str, Any] = {
                "temperature": 0.2,
                "maxOutputTokens": out_tokens,
            }
            if use_json_mime:
                gcfg["responseMimeType"] = "application/json"
            if any(k in low_model for k in ("2.5", "gemini-3", "thinking")):
                if think_level == "disabled":
                    gcfg["thinkingConfig"] = {"thinkingBudget": 0}
                elif think_level == "low":
                    gcfg["thinkingConfig"] = {"thinkingBudget": 2048}
                elif think_level == "high":
                    gcfg["thinkingConfig"] = {"thinkingBudget": 8192}
            return {"contents": [{"role": "user", "parts": parts}], "generationConfig": gcfg}

        init_tokens = max(int(max_tokens), 16384 if effective_thinking == "high" else 8192)
        g_payload = _build_gemini_payload(effective_thinking, init_tokens, expect_json)
        headers = {"Content-Type": "application/json", "User-Agent": _HTTP_UA}
        if api_key:
            headers["x-goog-api-key"] = api_key

        def _send_gemini_with_400_fallback(pl: Dict[str, Any]) -> requests.Response:
            r = _post_with_retry(url, pl, headers)
            if r.status_code == 400 and "thinkingConfig" in pl.get("generationConfig", {}):
                pl["generationConfig"].pop("thinkingConfig", None)
                r = _post_with_retry(url, pl, headers)
            if r.status_code == 400 and "responseMimeType" in pl.get("generationConfig", {}):
                pl["generationConfig"].pop("responseMimeType", None)
                r = _post_with_retry(url, pl, headers)
            return r

        resp = _send_gemini_with_400_fallback(g_payload)
        if resp.status_code >= 400:
            _raise_http_error(resp, "Gemini")
        data = resp.json()
        _record_usage_from_gemini(data)
        text_out, finish_reason = _extract_text_from_gemini_response(data)

        # Auto-recover if Gemini spent its whole output budget on thinking tokens
        if (not text_out or (expect_json and finish_reason == "MAX_TOKENS")) and effective_thinking != "disabled":
            retry_think = "low" if effective_thinking == "high" else "disabled"
            retry_pl = _build_gemini_payload(retry_think, max(init_tokens, 16384), expect_json)
            resp2 = _send_gemini_with_400_fallback(retry_pl)
            if resp2.status_code < 400:
                data2 = resp2.json()
                _record_usage_from_gemini(data2)
                text_out2, _ = _extract_text_from_gemini_response(data2)
                if text_out2:
                    text_out = text_out2
        return text_out

    # --- 3) Default: OpenAI-compatible `/chat/completions` ---
    url = api_base if api_base.endswith("/chat/completions") else f"{api_base}/chat/completions"
    if b64_images:
        content_parts: List[Dict[str, Any]] = [{"type": "text", "text": prompt}]
        for b64 in b64_images:
            content_parts.append({
                "type": "image_url",
                "image_url": {
                    "url": f"data:image/jpeg;base64,{b64}",
                },
            })
        msg_content: Any = content_parts
    else:
        msg_content = prompt

    is_deepseek_thinking = ("deepseek" in low_model) or ("deepseek.com" in low_base)
    is_gemini_thinking = ("gemini" in low_model) or ("generativelanguage.googleapis.com" in low_base)
    is_openai_reasoning = bool(re.search(r"(?:^|/)(?:o1|o3|o4|gpt-5)", low_model))

    def _build_openai_payload(think_level: str, out_tokens: int, use_json_fmt: bool) -> Dict[str, Any]:
        pl: Dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": msg_content}],
            "max_tokens": out_tokens,
        }
        if is_deepseek_thinking:
            if think_level == "disabled":
                pl["thinking"] = {"type": "disabled"}
                pl["temperature"] = 0.2
            else:
                pl["thinking"] = {"type": "enabled"}
                pl["reasoning_effort"] = think_level
                pl["max_tokens"] = max(out_tokens, 8192 if think_level == "high" else 4096)
        elif is_gemini_thinking:
            pl["temperature"] = 0.2
            if think_level == "disabled":
                pl["reasoning_effort"] = "none"
                pl["max_tokens"] = max(out_tokens, 8192)
            else:
                pl["reasoning_effort"] = think_level
                # Gemini thinking tokens share max_tokens — allocate ample headroom to prevent empty/truncated JSON
                pl["max_tokens"] = max(out_tokens, 16384 if think_level == "high" else 8192)
        elif is_openai_reasoning:
            pl["max_completion_tokens"] = max(out_tokens, 8192)
            pl.pop("max_tokens", None)
        else:
            pl["temperature"] = 0.2

        if use_json_fmt:
            pl["response_format"] = {"type": "json_object"}
        return pl

    headers = {"Content-Type": "application/json", "User-Agent": _HTTP_UA}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    def _send_openai_with_400_fallback(pl: Dict[str, Any]) -> requests.Response:
        r = _post_with_retry(url, pl, headers)
        # Stepwise 400 recovery: handles Gemini 2.5 Pro ("Budget 0 is invalid"), Gemini 2.0/1.5,
        # third-party relays (OneAPI/NewAPI/OpenRouter), and OpenAI o-series (`max_completion_tokens` / `temperature`).
        for _ in range(5):
            if r.status_code != 400:
                break
            low_400 = (r.text or "").lower()
            changed = False
            if "thinking" in pl or "reasoning_effort" in pl:
                pl.pop("thinking", None)
                pl.pop("reasoning_effort", None)
                if "max_tokens" in pl:
                    pl["max_tokens"] = max(int(pl["max_tokens"]), 8192)
                changed = True
            elif "max_completion_tokens" in low_400 and "max_tokens" in pl:
                pl["max_completion_tokens"] = pl.pop("max_tokens")
                changed = True
            elif "max_tokens" in low_400 and isinstance(pl.get("max_tokens"), int) and pl["max_tokens"] > 2048:
                pl["max_tokens"] = 4096 if pl["max_tokens"] > 4096 else 2048
                changed = True
            elif "temperature" in low_400 and "temperature" in pl:
                pl.pop("temperature", None)
                changed = True
            elif "response_format" in pl:
                pl.pop("response_format", None)
                changed = True
            if not changed:
                break
            r = _post_with_retry(url, pl, headers)
        return r

    def _parse_openai_body(data: Dict[str, Any]) -> Tuple[str, str]:
        if not isinstance(data, dict):
            raise RuntimeError("VLM 返回了非对象格式的 JSON 响应")
        err = data.get("error")
        if err:
            msg = err.get("message") if isinstance(err, dict) else str(err)
            raise RuntimeError(f"VLM 接口返回错误：{_sanitize_error_msg(str(msg))}")
        # Some relays proxy native Gemini format even on an OpenAI-style URL
        if "candidates" in data and not data.get("choices"):
            _record_usage_from_gemini(data)
            return _extract_text_from_gemini_response(data)
        _record_usage_from_openai(data)
        choices = data.get("choices") or []
        if not choices:
            snippet = _sanitize_error_msg(json.dumps(data, ensure_ascii=False)[:220])
            raise RuntimeError(f"VLM 响应中缺少 choices 字段（返回：{snippet}）")
        c0 = choices[0] if isinstance(choices[0], dict) else {}
        finish = str(c0.get("finish_reason") or "").lower()
        msg = c0.get("message") or {}
        content = msg.get("content")
        if isinstance(content, list):
            parts_txt = []
            for p in content:
                if isinstance(p, dict):
                    if p.get("type") in ("thought", "thinking", "reasoning"):
                        continue
                    if p.get("text"):
                        parts_txt.append(str(p.get("text")))
                elif isinstance(p, str):
                    parts_txt.append(p)
            content = "".join(parts_txt)
        text_out = str(content or "").strip()
        if not text_out and msg.get("reasoning_content"):
            text_out = str(msg.get("reasoning_content") or "").strip()
        return text_out, finish

    payload = _build_openai_payload(effective_thinking, int(max_tokens), expect_json)
    resp = _send_openai_with_400_fallback(payload)
    if resp.status_code >= 400:
        _raise_http_error(resp, "VLM")

    try:
        data = resp.json()
    except Exception as e:
        raise RuntimeError(f"VLM 返回了无法解析的响应内容：{_sanitize_error_msg(resp.text[:220])}") from e
    text_out, finish_reason = _parse_openai_body(data)

    # Auto-recover once if thinking tokens starved the output (common on Gemini 2.5/3 & DeepSeek with heavy multi-image prompts)
    if (not text_out or (expect_json and finish_reason in ("length", "max_tokens"))) and (
        effective_thinking != "disabled" or is_gemini_thinking or is_deepseek_thinking
    ):
        retry_think = "low" if effective_thinking == "high" else "disabled"
        retry_pl = _build_openai_payload(retry_think, max(int(max_tokens), 16384), expect_json)
        if not is_deepseek_thinking and not is_gemini_thinking:
            retry_pl.pop("thinking", None)
            retry_pl.pop("reasoning_effort", None)
        resp2 = _send_openai_with_400_fallback(retry_pl)
        if resp2.status_code < 400:
            try:
                data2 = resp2.json()
                text_out2, _ = _parse_openai_body(data2)
                if text_out2:
                    text_out = text_out2
            except Exception:
                pass
    return text_out


def test_vlm_connection(
    provider_override: Optional[str] = None,
    override_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Send a tiny 64x64 test image to verify connectivity + vision capability (never leaks keys)."""
    pid, pcfg, _ = config.get_active_provider_config(provider_override)
    model_used = str((override_config or {}).get("model") or pcfg.get("model") or "").strip()
    proto_used = str((override_config or {}).get("protocol") or pcfg.get("protocol") or "openai").strip()
    # 64x64 gradient image satisfies >=28px ViT patch constraints (Qwen2.5-VL / Qwen3-VL / GLM-4V / DeepSeek)
    arr = np.zeros((64, 64, 3), dtype=np.uint8)
    arr[:, :, 0] = np.linspace(40, 210, 64, dtype=np.uint8)[None, :]
    arr[:, :, 1] = np.linspace(80, 180, 64, dtype=np.uint8)[:, None]
    arr[:, :, 2] = 200
    tiny = Image.fromarray(arr, mode="RGB")
    t0 = time.perf_counter()
    try:
        reply = call_vlm_with_images(
            "This is a connectivity test image. Reply with only the word OK.",
            [tiny],
            provider_override=pid,
            max_tokens=64,
            timeout=45,
            override_config=override_config,
            thinking_mode="disabled",
        )
        ms = int((time.perf_counter() - t0) * 1000)
        unsaved_hint = (
            "（当前测试了输入框中的临时配置，别忘了点「💾 安全保存」持久化）"
            if (override_config and str(override_config.get("api_key") or "").strip())
            else ""
        )
        return {
            "ok": True,
            "provider": pid,
            "model": model_used,
            "protocol": proto_used,
            "latency_ms": ms,
            "message": f"✅ 连接成功且支持视觉识图（{ms}ms，模型：{model_used}，返回：{reply[:24]}）{unsaved_hint}",
        }
    except Exception as e:
        ms = int((time.perf_counter() - t0) * 1000)
        return {
            "ok": False,
            "provider": pid,
            "model": model_used,
            "protocol": proto_used,
            "latency_ms": ms,
            "message": f"❌ 测试失败：{_sanitize_error_msg(str(e))}",
        }
