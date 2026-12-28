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
    return { ok: false, error: `HTTP ${r.status}: ${text.slice(0, 200) || r.statusText}` };
  }
}

export async function apiGet(path) {
  const r = await api.fetchApi(path, { method: "GET" });
  return await parseJsonSafe(r);
}

export async function apiPost(path, payload) {
  const r = await api.fetchApi(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload || {}),
  });
  return await parseJsonSafe(r);
}

export async function apiDelete(path) {
  const r = await api.fetchApi(path, { method: "DELETE" });
  return await parseJsonSafe(r);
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
