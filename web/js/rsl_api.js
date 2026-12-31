/**
 * ComfyUI-RefStyleLoRA — Shared HTTP API & Safe DOM Utilities Module (v1.8.1)
 * Pure native ES Module (zero build step).
 */

import { api } from "../../../scripts/api.js";

export const _RSL_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE";
export const _RSL_PROVENANCE_ID = "e8478709cbd04b662557c67d";

export function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function safeHttpUrl(url) {
  const s = String(url ?? "").trim();
  if (s.startsWith("https://") || s.startsWith("http://")) {
    return escapeHtml(s);
  }
  return "#";
}

export function buildApiUrl(path) {
  return typeof api.apiURL === "function" ? api.apiURL(path) : path;
}

export async function parseJsonSafe(r) {
  const text = await r.text();
  try {
    return JSON.parse(text);
  } catch {
    if (r.status === 413) {
      return { ok: false, error: "上传图片体积过大（HTTP 413），请稍后重试或改用较小分辨率图片。" };
    }
    return { ok: false, error: `HTTP ${r.status}: ${text.slice(0, 220) || r.statusText}` };
  }
}

export async function apiGet(path) {
  try {
    const r = await api.fetchApi(path, { method: "GET" });
    return await parseJsonSafe(r);
  } catch (err) {
    return { ok: false, error: `请求后台失败（请确认 ComfyUI 正常运行）：${err?.message || err}` };
  }
}

export async function apiPost(path, payload) {
  try {
    const r = await api.fetchApi(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    });
    return await parseJsonSafe(r);
  } catch (err) {
    return { ok: false, error: `请求后台失败（网络中断或请求体过大）：${err?.message || err}` };
  }
}

export async function apiDelete(path) {
  try {
    const r = await api.fetchApi(path, { method: "DELETE" });
    return await parseJsonSafe(r);
  } catch (err) {
    return { ok: false, error: `删除请求失败：${err?.message || err}` };
  }
}

/**
 * Downscale oversized 2K/4K PNG data URLs to crisp JPEG before POSTing to backend QA/match endpoints.
 * Prevents ComfyUI aiohttp HTTP 413 payload errors & multi-second upload stalls while keeping full 1536px detail.
 */
export async function compressImageDataUrl(dataUrl, maxSide = 1536, quality = 0.90) {
  const src = String(dataUrl || "");
  if (!src.startsWith("data:image/")) return src;
  // Already small JPEG/WebP under ~900 KB: keep as-is
  if ((src.startsWith("data:image/jpeg") || src.startsWith("data:image/webp")) && src.length < 1_200_000) {
    return src;
  }
  try {
    return await new Promise((resolve) => {
      const img = new Image();
      img.onload = () => {
        try {
          const w = img.naturalWidth || img.width || 0;
          const h = img.naturalHeight || img.height || 0;
          if (!w || !h) { resolve(src); return; }
          const scale = Math.max(w, h) > maxSide ? maxSide / Math.max(w, h) : 1;
          const tw = Math.max(1, Math.round(w * scale));
          const th = Math.max(1, Math.round(h * scale));
          const canvas = document.createElement("canvas");
          canvas.width = tw;
          canvas.height = th;
          const ctx = canvas.getContext("2d");
          if (!ctx) { resolve(src); return; }
          ctx.fillStyle = "#ffffff";
          ctx.fillRect(0, 0, tw, th);
          ctx.drawImage(img, 0, 0, tw, th);
          const out = canvas.toDataURL("image/jpeg", quality);
          resolve(out && out.length < src.length ? out : src);
        } catch {
          resolve(src);
        }
      };
      img.onerror = () => resolve(src);
      img.src = src;
    });
  } catch {
    return src;
  }
}

export async function blobUrlToDataUrl(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  const blob = await r.blob();
  return await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error("图像读取失败"));
    reader.readAsDataURL(blob);
  });
}
