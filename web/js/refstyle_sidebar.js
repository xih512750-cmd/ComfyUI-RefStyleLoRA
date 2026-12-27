/**
 * ComfyUI-RefStyleLoRA — Minimalist Online-Only Native ComfyUI Sidebar Extension (v1.3)
 *
 * - Pure online architecture, zero extra model weights, zero GPU VRAM overhead
 * - Multi-base-model selector (Krea 2 / MOSS-Image / NAI / Illustrious / NoobAI / Pony / Flux / SDXL / Z-Image / Custom)
 * - Online 6-dimension visual style review (DeepSeek / Gemini / DSH / SiliconFlow / Zhipu / Custom OpenAI-compat)
 * - Automatic 4-tier preview & metadata linkage (local -> sibling Krea2 Catalog -> sidecar -> bare file)
 * - 3-tier character matching: local LoRA -> curated 136-char dual-tier built-in anchors -> strict Civitai download links
 * - Unified Prompt Workbench + one-click full write to canvas (LoRAs + Prompt)
 * - 6-layer API secret isolation (keys stored outside repo in ComfyUI/user/.../secrets.json)
 */

import { app } from "../../../scripts/app.js";
import { api } from "../../../scripts/api.js";
import {
  openStyleGalleryModal,
  snapshotCanvasState,
  restoreCanvasSnapshot,
  hasCanvasUndo,
} from "./refstyle_gallery_modal.js";

const STYLE_ID = "refstyle-lora-sidebar-styles-v2";
const _RSL_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE";
const _RSL_PROVENANCE_ID = "e8478709cbd04b662557c67d";

function injectStyles() {
  if (document.getElementById(STYLE_ID)) return;
  const st = document.createElement("style");
  st.id = STYLE_ID;
  st.textContent = `
    .rsl-root {
      display: flex;
      flex-direction: column;
      height: 100%;
      box-sizing: border-box;
      padding: 12px;
      gap: 10px;
      overflow-y: auto;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
      color: #e2e8f0;
      background: #0f131c;
      font-size: 12.5px;
    }
    .rsl-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }
    .rsl-title {
      font-size: 14px;
      font-weight: 700;
      color: #f8fafc;
      letter-spacing: 0.2px;
    }
    .rsl-status-strip {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      padding-bottom: 8px;
      border-bottom: 1px solid #1f293b;
      flex-wrap: wrap;
    }
    .rsl-pill {
      font-size: 11px;
      padding: 2px 8px;
      border-radius: 999px;
      font-weight: 600;
      display: inline-flex;
      align-items: center;
      gap: 4px;
    }
    .rsl-pill-ok { background: rgba(16, 185, 129, 0.14); color: #6ee7b7; border: 1px solid rgba(52, 211, 153, 0.32); }
    .rsl-pill-warn { background: rgba(245, 158, 11, 0.15); color: #fcd34d; border: 1px solid rgba(251, 191, 36, 0.35); cursor: pointer; }
    .rsl-pill-slot { background: rgba(99, 102, 241, 0.18); color: #c7d2fe; border: 1px solid rgba(129, 140, 248, 0.3); }
    .rsl-pill-link { background: rgba(56, 189, 248, 0.14); color: #7dd3fc; border: 1px solid rgba(56, 189, 248, 0.3); }
    .rsl-btn-row { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
    .rsl-btn {
      background: #1a2232;
      color: #e2e8f0;
      border: 1px solid #2c384e;
      border-radius: 6px;
      padding: 5px 9px;
      font-size: 12px;
      cursor: pointer;
      transition: background 0.15s, border-color 0.15s;
    }
    .rsl-btn:hover { background: #243047; border-color: #425474; }
    .rsl-btn:disabled { opacity: 0.48; cursor: not-allowed; }
    .rsl-btn-sm { padding: 3px 7px; font-size: 11.5px; }
    .rsl-btn-primary {
      background: linear-gradient(135deg, #4f46e5, #6366f1);
      border-color: #818cf8;
      color: #ffffff;
      font-weight: 600;
      width: 100%;
      padding: 9px 12px;
      font-size: 13px;
      border-radius: 7px;
    }
    .rsl-btn-primary:hover { background: linear-gradient(135deg, #4338ca, #4f46e5); }
    .rsl-btn-accent {
      background: linear-gradient(135deg, #059669, #10b981);
      border-color: #34d399;
      color: #ffffff;
      font-weight: 600;
      padding: 8px 12px;
      border-radius: 7px;
    }
    .rsl-btn-accent:hover { background: linear-gradient(135deg, #047857, #059669); }
    .rsl-btn-danger {
      background: #3b1822;
      border-color: #881337;
      color: #fda4af;
    }
    .rsl-card {
      background: #151c29;
      border: 1px solid #232e42;
      border-radius: 10px;
      padding: 10px;
      display: flex;
      flex-direction: column;
      gap: 8px;
      flex-shrink: 0;
    }
    .rsl-card-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 6px;
    }
    .rsl-card-title { font-size: 12.5px; font-weight: 700; color: #f8fafc; }
    .rsl-dropzone {
      border: 1.5px dashed #3b4b66;
      border-radius: 8px;
      background: #0d111a;
      min-height: 118px;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      text-align: center;
      padding: 10px;
      cursor: pointer;
      position: relative;
      overflow: hidden;
      transition: border-color 0.15s, background 0.15s;
    }
    .rsl-dropzone:hover, .rsl-dropzone.dragover { border-color: #818cf8; background: #161d33; }
    .rsl-dropzone img {
      max-width: 100%;
      max-height: 196px;
      border-radius: 6px;
      object-fit: contain;
    }
    .rsl-drop-hint { color: #94a3b8; font-size: 12px; line-height: 1.55; }
    .rsl-toggles {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      flex-wrap: wrap;
    }
    .rsl-grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 7px; }
    .rsl-field { display: flex; flex-direction: column; gap: 3px; }
    .rsl-field label { font-size: 11px; color: #94a3b8; }
    .rsl-input, .rsl-select, .rsl-textarea {
      width: 100%;
      box-sizing: border-box;
      background: #0c1018;
      color: #f1f5f9;
      border: 1px solid #2b384e;
      border-radius: 6px;
      padding: 5px 8px;
      font-size: 12px;
      font-family: inherit;
    }
    .rsl-input:focus, .rsl-select:focus, .rsl-textarea:focus {
      outline: none;
      border-color: #6366f1;
    }
    .rsl-textarea {
      resize: vertical;
      min-height: 92px;
      line-height: 1.5;
    }
    .rsl-check-row {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      font-size: 12px;
      color: #cbd5e1;
      cursor: pointer;
      user-select: none;
    }
    .rsl-details summary {
      cursor: pointer;
      color: #94a3b8;
      font-size: 11.5px;
      user-select: none;
      list-style: none;
    }
    .rsl-details summary:hover { color: #cbd5e1; }
    .rsl-lora-item {
      display: grid;
      grid-template-columns: 56px 1fr;
      gap: 9px;
      background: #101622;
      border: 1px solid #253146;
      border-radius: 8px;
      padding: 7px;
      align-items: start;
    }
    .rsl-lora-thumb {
      width: 56px;
      height: 74px;
      object-fit: cover;
      border-radius: 5px;
      background: #0a0e16;
      border: 1px solid #2c3a52;
      display: flex;
      align-items: center;
      justify-content: center;
      color: #64748b;
      font-size: 20px;
    }
    .rsl-lora-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 4px;
    }
    .rsl-lora-name {
      font-weight: 600;
      color: #f8fafc;
      font-size: 12px;
      line-height: 1.3;
      word-break: break-word;
    }
    .rsl-lora-meta { font-size: 11px; color: #94a3b8; margin-top: 2px; line-height: 1.4; }
    .rsl-civ-verdict {
      font-size: 11.5px;
      line-height: 1.45;
      padding: 6px 8px;
      border-radius: 7px;
      font-weight: 600;
    }
    .rsl-civ-verdict.tone-replace {
      background: rgba(245, 158, 11, 0.14);
      border: 1px solid rgba(251, 191, 36, 0.45);
      color: #fde68a;
    }
    .rsl-civ-verdict.tone-add {
      background: rgba(14, 165, 233, 0.14);
      border: 1px solid rgba(56, 189, 248, 0.42);
      color: #bae6fd;
    }
    .rsl-civ-verdict.tone-keep {
      background: rgba(16, 185, 129, 0.13);
      border: 1px solid rgba(52, 211, 153, 0.40);
      color: #a7f3d0;
    }
    .rsl-rank-row {
      display: flex;
      align-items: center;
      flex-wrap: wrap;
      gap: 4px;
      margin-bottom: 3px;
    }
    .rsl-rank-badge {
      display: inline-flex;
      align-items: center;
      padding: 1px 6px;
      border-radius: 5px;
      font-size: 10.5px;
      font-weight: 700;
      font-variant-numeric: tabular-nums;
      white-space: nowrap;
    }
    .rsl-rank-1 { background: rgba(245,158,11,0.22); border: 1px solid rgba(251,191,36,0.55); color: #fde68a; }
    .rsl-rank-2 { background: rgba(148,163,184,0.22); border: 1px solid rgba(203,213,225,0.45); color: #e2e8f0; }
    .rsl-rank-3 { background: rgba(217,119,6,0.20); border: 1px solid rgba(251,146,60,0.45); color: #fed7aa; }
    .rsl-rank-n { background: rgba(51,65,85,0.45); border: 1px solid #475569; color: #cbd5e1; }
    .rsl-act-box {
      margin-top: 4px;
      padding: 4px 6px;
      border-radius: 6px;
      font-size: 10.8px;
      line-height: 1.4;
    }
    .rsl-act-replace {
      background: rgba(245,158,11,0.12);
      border: 1px solid rgba(251,191,36,0.38);
      color: #fde68a;
    }
    .rsl-act-add {
      background: rgba(14,165,233,0.11);
      border: 1px solid rgba(56,189,248,0.35);
      color: #bae6fd;
    }
    .rsl-act-keep {
      background: rgba(51,65,85,0.32);
      border: 1px solid rgba(100,116,139,0.35);
      color: #94a3b8;
    }
    .rsl-slider-row {
      display: flex;
      align-items: center;
      gap: 6px;
      margin-top: 4px;
    }
    .rsl-slider-row input[type="range"] { flex: 1; accent-color: #6366f1; }
    .rsl-slider-val {
      width: 34px;
      text-align: right;
      font-family: Consolas, monospace;
      color: #a5b4fc;
      font-size: 12px;
      font-weight: 700;
    }
    .rsl-toast {
      padding: 7px 9px;
      border-radius: 7px;
      font-size: 11.5px;
      line-height: 1.45;
      white-space: pre-wrap;
      word-break: break-word;
    }
    .rsl-toast-info { background: #172033; border: 1px solid #2c3d59; color: #cbd5e1; }
    .rsl-toast-ok { background: rgba(6, 78, 59, 0.45); border: 1px solid #10b981; color: #d1fae5; }
    .rsl-toast-err { background: rgba(127, 29, 29, 0.48); border: 1px solid #ef4444; color: #fecaca; }
    .rsl-sec-note {
      font-size: 11px;
      color: #86efac;
      background: rgba(6, 78, 59, 0.3);
      border: 1px solid rgba(52, 211, 153, 0.28);
      border-radius: 6px;
      padding: 6px 8px;
      line-height: 1.45;
    }
    .rsl-token-bar {
      font-size: 11px;
      color: #93c5fd;
      background: #101827;
      border: 1px solid #1e3354;
      border-radius: 6px;
      padding: 4px 8px;
    }
    .rsl-link { color: #60a5fa; text-decoration: none; font-size: 11px; }
    .rsl-link:hover { text-decoration: underline; }
    .rsl-chip-bar {
      display: flex;
      flex-wrap: wrap;
      gap: 4px;
      margin: 5px 0;
    }
    .rsl-chip {
      background: #1a2233;
      border: 1px solid #2a3750;
      color: #cbd5e1;
      border-radius: 999px;
      padding: 2px 8px;
      font-size: 10.5px;
      cursor: pointer;
    }
    .rsl-chip:hover { background: #24314a; color: #f8fafc; }
    .rsl-chip.on { background: #2563eb; border-color: #60a5fa; color: #ffffff; }
    .rsl-char-grid {
      display: flex;
      flex-wrap: wrap;
      gap: 4px;
      max-height: 150px;
      overflow-y: auto;
      padding: 2px 0;
    }
    .rsl-char-chip {
      background: #101827;
      border: 1px solid #263654;
      color: #e2e8f0;
      border-radius: 6px;
      padding: 3px 7px;
      font-size: 11px;
      cursor: pointer;
      transition: background 0.12s, border-color 0.12s;
    }
    .rsl-char-chip:hover { background: #1e2d4a; border-color: #38bdf8; color: #ffffff; }
    .rsl-char-chip.tier-high { border-color: rgba(52, 211, 153, 0.45); }
    .rsl-char-chip.tier-medium { border-color: rgba(251, 191, 36, 0.45); color: #fde68a; }
    .rsl-char-chip.tier-medium:hover { border-color: #fbbf24; background: #2b2314; color: #fef3c7; }
    .rsl-ref-meta-bar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      background: rgba(15, 23, 42, 0.88);
      border: 1px solid #26354d;
      border-radius: 6px;
      padding: 4px 8px;
      font-size: 11px;
      color: #cbd5e1;
    }
    .rsl-ar-grid {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 5px;
    }
    .rsl-ar-tile {
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 3px;
      padding: 6px 4px 5px;
      background: #0e1420;
      border: 1px solid #253249;
      border-radius: 8px;
      cursor: pointer;
      color: #cbd5e1;
      transition: transform 0.12s, border-color 0.15s, background 0.15s, box-shadow 0.15s;
    }
    .rsl-ar-tile:hover {
      background: #172136;
      border-color: #6366f1;
      transform: translateY(-1px);
    }
    .rsl-ar-tile.active {
      background: linear-gradient(160deg, rgba(79, 70, 229, 0.28), rgba(14, 165, 233, 0.18));
      border-color: #818cf8;
      box-shadow: 0 0 0 1px rgba(129, 140, 248, 0.35), 0 3px 10px rgba(79, 70, 229, 0.18);
      color: #ffffff;
    }
    .rsl-ar-frame-wrap {
      width: 30px;
      height: 24px;
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .rsl-ar-frame {
      border: 1.5px solid #64748b;
      border-radius: 2.5px;
      background: rgba(148, 163, 184, 0.12);
      transition: border-color 0.15s, background 0.15s;
    }
    .rsl-ar-tile.active .rsl-ar-frame {
      border-color: #a5b4fc;
      background: rgba(129, 140, 248, 0.34);
    }
    .rsl-ar-label {
      font-size: 11px;
      font-weight: 700;
      line-height: 1.15;
    }
    .rsl-ar-sub {
      font-size: 9.5px;
      color: #94a3b8;
      font-family: Consolas, monospace;
      line-height: 1.1;
    }
    .rsl-ar-tile.active .rsl-ar-sub { color: #c7d2fe; }
    .rsl-ar-dimbar {
      display: flex;
      align-items: center;
      gap: 5px;
      background: #0c111b;
      border: 1px solid #223047;
      border-radius: 7px;
      padding: 5px 7px;
    }
    .rsl-ar-dimbar input[type="number"] {
      width: 64px;
      text-align: center;
      font-family: Consolas, monospace;
      font-weight: 600;
      padding: 3px 5px;
      font-size: 11.5px;
    }
    .rsl-ar-canvas-bar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      font-size: 11px;
      color: #94a3b8;
      padding: 2px 2px 0;
    }
    .rsl-tier-group {
      display: inline-flex;
      background: #0c111b;
      border: 1px solid #253249;
      border-radius: 6px;
      padding: 1px;
      gap: 2px;
    }
    .rsl-tier-btn {
      background: transparent;
      border: none;
      color: #94a3b8;
      font-size: 10.5px;
      padding: 2px 6px;
      border-radius: 5px;
      cursor: pointer;
    }
    .rsl-tier-btn:hover { color: #e2e8f0; }
    .rsl-tier-btn.active {
      background: #3730a3;
      color: #e0e7ff;
      font-weight: 600;
    }
    .rsl-shot-chip {
      background: #101726;
      border: 1px solid #26344d;
      color: #94a3b8;
      border-radius: 999px;
      padding: 2px 8px;
      font-size: 10.5px;
      cursor: pointer;
      transition: all 0.12s;
    }
    .rsl-shot-chip:hover { border-color: #38bdf8; color: #e2e8f0; }
    .rsl-shot-chip.on {
      background: rgba(56, 189, 248, 0.2);
      border-color: #38bdf8;
      color: #e0f2fe;
      font-weight: 600;
    }
    .rsl-mini-drop-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 6px;
    }
    .rsl-mini-drop {
      position: relative;
      border: 1.5px dashed #334155;
      border-radius: 7px;
      background: #0d121d;
      min-height: 82px;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      text-align: center;
      padding: 6px;
      cursor: pointer;
      transition: border-color 0.15s, background 0.15s;
      overflow: hidden;
    }
    .rsl-mini-drop:hover, .rsl-mini-drop.dragover {
      border-color: #818cf8;
      background: #141c2f;
    }
    .rsl-mini-drop img {
      max-width: 100%;
      max-height: 92px;
      border-radius: 5px;
      object-fit: contain;
    }
    .rsl-mini-clear {
      position: absolute;
      top: 3px;
      right: 3px;
      background: rgba(15, 23, 42, 0.85);
      border: 1px solid #475569;
      color: #f8fafc;
      border-radius: 4px;
      font-size: 10px;
      line-height: 1;
      padding: 2px 5px;
      cursor: pointer;
    }
    .rsl-mini-clear:hover { background: #7f1d1d; border-color: #ef4444; }
    .rsl-diff-row {
      display: flex;
      align-items: flex-start;
      gap: 6px;
      font-size: 11px;
      line-height: 1.4;
      color: #cbd5e1;
      background: #0e1422;
      border: 1px solid #223047;
      border-radius: 6px;
      padding: 4px 7px;
    }
    .rsl-diff-tag {
      font-size: 10px;
      font-weight: 700;
      padding: 1px 6px;
      border-radius: 999px;
      white-space: nowrap;
      flex-shrink: 0;
    }
    .rsl-diff-ok { background: rgba(16, 185, 129, 0.18); color: #6ee7b7; border: 1px solid rgba(52, 211, 153, 0.4); }
    .rsl-diff-warn { background: rgba(245, 158, 11, 0.18); color: #fde68a; border: 1px solid rgba(251, 191, 36, 0.4); }
    .rsl-diff-err { background: rgba(239, 68, 68, 0.18); color: #fca5a5; border: 1px solid rgba(248, 113, 113, 0.4); }
    .rsl-adj-item {
      font-size: 11px;
      line-height: 1.4;
      background: #0e1524;
      border: 1px solid #263654;
      border-radius: 6px;
      padding: 5px 7px;
      color: #cbd5e1;
    }
    .rsl-btn-install {
      background: rgba(6, 95, 70, 0.42);
      border-color: rgba(52, 211, 153, 0.55);
      color: #6ee7b7;
      font-weight: 600;
    }
    .rsl-btn-install:hover { background: rgba(6, 95, 70, 0.72); color: #ecfdf5; }
    .rsl-hidden { display: none !important; }
  `;
  document.head.appendChild(st);
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function safeHttpUrl(url) {
  const s = String(url ?? "").trim();
  if (s.startsWith("https://") || s.startsWith("http://")) {
    return escapeHtml(s);
  }
  return "#";
}

function buildApiUrl(path) {
  return typeof api.apiURL === "function" ? api.apiURL(path) : path;
}

async function parseJsonSafe(r) {
  const text = await r.text();
  try {
    return JSON.parse(text);
  } catch {
    return { ok: false, error: `HTTP ${r.status}: ${text.slice(0, 200) || r.statusText}` };
  }
}

async function apiGet(path) {
  const r = await api.fetchApi(path, { method: "GET" });
  return await parseJsonSafe(r);
}

async function apiPost(path, payload) {
  const r = await api.fetchApi(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload || {}),
  });
  return await parseJsonSafe(r);
}

async function apiDelete(path) {
  const r = await api.fetchApi(path, { method: "DELETE" });
  return await parseJsonSafe(r);
}

function isCharacterLora(loraName) {
  const low = String(loraName || "").toLowerCase();
  const hints = [
    "01_角色", "\\角色\\", "/角色/", "character", "/char/", "\\char\\",
    "鸣潮", "wuwa", "绝区零", "zzz", "原神", "genshin", "星铁", "崩铁", "hsr",
    "碧蓝档案", "blue_archive", "明日方舟", "arknights", "碧蓝航线", "azur_lane",
    "nikke", "妮姬", "fgo", "fate", "赛马娘", "东方", "touhou", "pokemon",
    "hololive", "vtuber", "动漫角色", "国漫",
  ];
  return hints.some((h) => low.includes(h));
}

function isToolOrControlLora(loraName) {
  const low = String(loraName || "").toLowerCase();
  if (low.includes("fisheye") || low.includes("鱼眼")) return false;
  return (
    low.includes("08_功能与工具") ||
    low.includes("krea2_control") ||
    low.includes("slider") ||
    low.includes("refusal") ||
    low.includes("expression")
  );
}

function readActiveLorasFromCanvas() {
  const graph = app?.graph;
  if (!graph || !Array.isArray(graph._nodes)) return [];
  const out = [];
  const addEntry = (loraPath, strengthModel, strengthClip = null) => {
    const lp = String(loraPath || "").trim();
    if (!lp || lp === "None") return;
    if (isToolOrControlLora(lp)) return;
    const fn = lp.replace(/\\/g, "/").split("/").pop() || lp;
    const isChar = isCharacterLora(lp);
    const sm = Number.isFinite(Number(strengthModel)) ? Number(strengthModel) : 0.6;
    const sc = Number.isFinite(Number(strengthClip)) ? Number(strengthClip) : Number((sm * 0.6).toFixed(2));
    out.push({
      rel_path: lp,
      rel_posix: lp.replace(/\\/g, "/"),
      filename: fn,
      display_name: fn.replace(/\.safetensors$/i, ""),
      slot: isChar ? "character" : "general",
      slot_label: isChar ? "角色" : "画布已挂载",
      strength_model: sm,
      strength_clip: sc,
      checked: true,
    });
  };

  // 1. Krea2MultiLoraLoader
  const km = graph._nodes.find((n) => n && (n.comfyClass === "Krea2MultiLoraLoader" || n.type === "Krea2MultiLoraLoader") && n.mode !== 2 && n.mode !== 4);
  if (km) {
    const ws = km.widgets || [];
    for (let i = 1; i <= 10; i++) {
      const onW = ws.find((w) => w && w.name === `lora_${i}_on`);
      const loraW = ws.find((w) => w && w.name === `lora_${i}`);
      const strW = ws.find((w) => w && w.name === `strength_${i}`);
      if (onW?.value && loraW?.value && loraW.value !== "None") {
        addEntry(loraW.value, strW?.value ?? 0.6);
      }
    }
    if (out.length) return out;
  }

  // 2. Power Lora Loader (rgthree)
  const pl = graph._nodes.find((n) => n && typeof n.type === "string" && n.type.includes("Power Lora Loader") && n.mode !== 2 && n.mode !== 4);
  if (pl) {
    for (const w of pl.widgets || []) {
      if (w && typeof w.name === "string" && w.name.startsWith("lora_") && w.value && typeof w.value === "object" && w.value.on && w.value.lora) {
        addEntry(w.value.lora, w.value.strength ?? 0.6, w.value.strengthTwo ?? w.value.strength ?? 0.6);
      }
    }
    if (out.length) return out;
  }

  // 3. Native LoraLoader / LoraLoaderModelOnly
  for (const n of graph._nodes) {
    if (!n || n.mode === 2 || n.mode === 4) continue;
    if (n.type === "LoraLoaderModelOnly" || n.type === "LoraLoader") {
      const wName = (n.widgets || []).find((w) => w && w.name === "lora_name");
      const wModel = (n.widgets || []).find((w) => w && w.name === "strength_model");
      const wClip = (n.widgets || []).find((w) => w && w.name === "strength_clip");
      if (wName?.value && wName.value !== "None") {
        addEntry(wName.value, wModel?.value ?? 0.6, wClip?.value ?? wModel?.value ?? 0.6);
      }
    }
  }
  return out;
}

function setNodeWidgetVal(node, widget, val) {
  if (!widget) return;
  widget.value = val;
  if (typeof widget.callback === "function") {
    try {
      widget.callback(val, app?.canvas, node, [0, 0], null);
    } catch {
      // ignore callback differences across frontend versions
    }
  }
  widget.triggerDraw?.();
}

function resolveComboLoraPath(loraWidget, relPath) {
  const target = String(relPath || "").trim();
  if (!target) return target;
  const normTarget = target.replace(/\//g, "\\").toLowerCase();
  const vals = loraWidget?.options?.values;
  if (Array.isArray(vals)) {
    const matched = vals.find(
      (v) => typeof v === "string" && v.replace(/\//g, "\\").toLowerCase() === normTarget
    );
    if (matched) return matched;
    vals.push(target);
  }
  return target;
}

function applyLorasToCanvas(
  selectedItems,
  replaceOldStyleLoras = true,
  hasNewCharacterLora = false,
  allowEmptyClear = false
) {
  const graph = app?.graph;
  if (!graph || !Array.isArray(graph._nodes)) {
    return { ok: false, message: "未检测到当前画布，请先打开一个工作流。" };
  }
  if (!selectedItems.length && !allowEmptyClear) {
    return { ok: false, message: "请至少勾选 1 个 LoRA。" };
  }

  // 1. First-class support for Krea2MultiLoraLoader (native 5-slot anti-freeze loader)
  const kreaMultiLoaders = graph._nodes
    .filter((n) => n && (n.comfyClass === "Krea2MultiLoraLoader" || n.type === "Krea2MultiLoraLoader"))
    .sort((a, b) => (a.mode === 0 ? 0 : 1) - (b.mode === 0 ? 0 : 1));
  if (kreaMultiLoaders.length > 0) {
    const node = kreaMultiLoaders[0];
    if (node.mode === 4) node.mode = 0;
    const ws = node.widgets || [];
    let slotCount = 0;
    while (ws.some((w) => w && w.name === `lora_${slotCount + 1}`)) {
      slotCount++;
    }
    if (slotCount < 1) slotCount = 5;

    const getSlotWidgets = (idx) => ({
      onW: ws.find((w) => w && w.name === `lora_${idx}_on`),
      loraW: ws.find((w) => w && w.name === `lora_${idx}`),
      strW: ws.find((w) => w && w.name === `strength_${idx}`),
    });

    const normKey = (p) => String(p || "").replace(/\//g, "\\").toLowerCase();
    const kept = [];
    for (let i = 1; i <= slotCount; i++) {
      const { onW, loraW, strW } = getSlotWidgets(i);
      const curLora = String(loraW?.value || "");
      if (!curLora || curLora === "None") continue;
      const isOn = Boolean(onW?.value);
      if (replaceOldStyleLoras) {
        const keepTool = isToolOrControlLora(curLora);
        const keepChar = isCharacterLora(curLora) && !hasNewCharacterLora;
        if (!keepTool && !keepChar) continue;
      } else if (!isOn) {
        continue;
      }
      kept.push({
        on: isOn,
        lora: curLora,
        strength: Number(strW?.value ?? 0.6),
      });
    }

    const merged = [...kept];
    for (const item of selectedItems) {
      const rawPath = String(item?.rel_path || item?.rel_posix || item?.filename || "").trim();
      if (!rawPath) continue;
      const key = normKey(rawPath);
      const baseKey = rawPath.replace(/\\/g, "/").split("/").pop().toLowerCase();
      const existing = merged.find(
        (x) => normKey(x.lora) === key || String(x.lora || "").replace(/\\/g, "/").split("/").pop().toLowerCase() === baseKey
      );
      if (existing) {
        existing.on = true;
        existing.lora = existing.lora || rawPath;
        existing.strength = Number(item.strength_model ?? 0.6);
      } else {
        merged.push({
          on: true,
          lora: rawPath,
          strength: Number(item.strength_model ?? 0.6),
        });
      }
    }

    const finalSlots = merged.slice(0, slotCount);
    const skippedCount = Math.max(0, merged.length - slotCount);
    for (let i = 1; i <= slotCount; i++) {
      const { onW, loraW, strW } = getSlotWidgets(i);
      const slot = finalSlots[i - 1];
      if (slot) {
        const resolved = resolveComboLoraPath(loraW, slot.lora);
        setNodeWidgetVal(node, onW, Boolean(slot.on));
        setNodeWidgetVal(node, loraW, resolved);
        setNodeWidgetVal(node, strW, Number(slot.strength));
      } else {
        setNodeWidgetVal(node, onW, false);
        setNodeWidgetVal(node, loraW, "None");
        setNodeWidgetVal(node, strW, 0.6);
      }
    }

    node.setDirtyCanvas?.(true, true);
    graph.setDirtyCanvas?.(true, true);
    app?.canvas?.setDirty?.(true, true);
    try {
      window.dispatchEvent(new CustomEvent("krea2-catalog-stack-changed"));
    } catch {}
    const writtenNew = Math.min(selectedItems.length, finalSlots.length);
    const overflowHint =
      skippedCount > 0
        ? `（当前原生加载器共 ${slotCount} 槽，已按优先级写入前 ${slotCount} 槽，余 ${skippedCount} 款未写入）`
        : "";
    if (selectedItems.length === 0 && allowEmptyClear) {
      return {
        ok: true,
        message: hasNewCharacterLora
          ? `🧹 已清空「${node.title || node.type}」的旧风格与旧角色 LoRA（保留工具/滑块）。`
          : `🧹 已清空「${node.title || node.type}」的旧风格 LoRA（保留角色/工具）。`,
      };
    }
    return {
      ok: true,
      message:
        (hasNewCharacterLora
          ? `⚡ 已将 ${writtenNew} 款 LoRA（含角色 + 风格）写入原生权重器「${node.title || node.type}」！（已保留工具/滑块）`
          : `⚡ 已将 ${writtenNew} 款风格 LoRA 写入原生权重器「${node.title || node.type}」！（已自动保留角色/工具 LoRA）`) +
        overflowHint,
    };
  }

  // 2. Power Lora Loader (rgthree)
  const powerLoaders = graph._nodes
    .filter((n) => n && typeof n.type === "string" && n.type.includes("Power Lora Loader"))
    .sort((a, b) => (a.mode === 0 ? 0 : 1) - (b.mode === 0 ? 0 : 1));
  if (powerLoaders.length > 0) {
    const node = powerLoaders[0];
    const existingWidgets = (node.widgets || []).filter(
      (w) => w && typeof w.name === "string" && w.name.startsWith("lora_")
    );

    if (replaceOldStyleLoras) {
      for (const w of existingWidgets) {
        if (w.value && typeof w.value === "object" && w.value.lora) {
          if (isToolOrControlLora(w.value.lora)) continue;
          if (isCharacterLora(w.value.lora) && !hasNewCharacterLora) continue;
          w.value = { ...w.value, on: false };
          w.triggerDraw?.();
        }
      }
    }

    const preferBackslash = existingWidgets.some(
      (w) => w?.value && typeof w.value.lora === "string" && w.value.lora.includes("\\")
    );
    const fmtLoraPath = (p) => (preferBackslash ? p.replace(/\//g, "\\") : p);
    const normBase = (p) => String(p || "").replace(/\\/g, "/").split("/").pop().toLowerCase();

    let updatedCount = 0;
    for (const item of selectedItems) {
      const rawPath = String(item?.rel_path || item?.rel_posix || item?.filename || "").trim();
      if (!rawPath) continue;
      const normTarget = rawPath.replace(/\//g, "\\").toLowerCase();
      const targetBase = normBase(rawPath);
      const sm = Number.isFinite(Number(item.strength_model)) ? Number(item.strength_model) : 0.6;
      const sc = Number.isFinite(Number(item.strength_clip)) ? Number(item.strength_clip) : sm;

      let found = (node.widgets || []).find(
        (w) =>
          w &&
          w.value &&
          typeof w.value.lora === "string" &&
          (w.value.lora.replace(/\//g, "\\").toLowerCase() === normTarget || normBase(w.value.lora) === targetBase)
      );
      if (found) {
        const finalLora = found.value.lora && normBase(found.value.lora) === targetBase ? found.value.lora : fmtLoraPath(rawPath);
        const nextVal = {
          ...found.value,
          on: true,
          lora: finalLora,
          strength: sm,
          strengthTwo: found.showModelAndClip ? sc : (found.value.strengthTwo ?? null),
        };
        found.value = nextVal;
        found.triggerDraw?.();
        try { found.callback?.(nextVal, app?.canvas, node, [0, 0], null); } catch {}
        try { node.onWidgetChanged?.(found.name, nextVal, null, found); } catch {}
      } else if (typeof node.addNewLoraWidget === "function") {
        const finalLora = fmtLoraPath(rawPath);
        const w = node.addNewLoraWidget(finalLora);
        if (w) {
          const nextVal = {
            ...(w.value || {}),
            on: true,
            lora: finalLora,
            strength: sm,
            strengthTwo: w.showModelAndClip ? sc : null,
          };
          w.value = nextVal;
          w.triggerDraw?.();
          try { w.callback?.(nextVal, app?.canvas, node, [0, 0], null); } catch {}
          try { node.onWidgetChanged?.(w.name, nextVal, null, w); } catch {}
        }
      }
      updatedCount++;
    }

    if (typeof node.computeSize === "function" && Array.isArray(node.size)) {
      const comp = node.computeSize();
      node.size[1] = Math.max(node.size[1] || 120, comp[1]);
    }
    node.setDirtyCanvas?.(true, true);
    graph.setDirtyCanvas?.(true, true);
    app?.canvas?.setDirty?.(true, true);
    try { graph.change?.(); } catch {}
    try {
      window.dispatchEvent(new CustomEvent("krea2-catalog-stack-changed"));
    } catch {}
    if (selectedItems.length === 0 && allowEmptyClear) {
      return {
        ok: true,
        message: hasNewCharacterLora
          ? `🧹 已关闭「${node.title || node.type}」的旧风格与旧角色 LoRA（保留工具/滑块）。`
          : `🧹 已关闭「${node.title || node.type}」的旧风格 LoRA（保留角色/工具）。`,
      };
    }
    return {
      ok: true,
      message: hasNewCharacterLora
        ? `⚡ 已将 ${updatedCount} 款 LoRA（含角色 + 风格）写入「${node.title || node.type}」！（已保留工具/滑块）`
        : `⚡ 已将 ${updatedCount} 款风格 LoRA 写入「${node.title || node.type}」！（已自动保留角色/工具 LoRA）`,
    };
  }

  // 3. Native ComfyUI single-slot LoraLoaderModelOnly / LoraLoader
  const nativeLoaders = graph._nodes
    .filter((n) => n && (n.type === "LoraLoaderModelOnly" || n.type === "LoraLoader"))
    .sort((a, b) => (a.mode === 0 ? 0 : 1) - (b.mode === 0 ? 0 : 1));
  if (nativeLoaders.length > 0) {
    const node = nativeLoaders[0];
    const wName = (node.widgets || []).find((w) => w.name === "lora_name");
    const wModel = (node.widgets || []).find((w) => w.name === "strength_model");
    const wClip = (node.widgets || []).find((w) => w.name === "strength_clip");
    if (!selectedItems.length && allowEmptyClear) {
      if (wModel) setNodeWidgetVal(node, wModel, 0);
      if (wClip) setNodeWidgetVal(node, wClip, 0);
      node.setDirtyCanvas?.(true, true);
      graph.setDirtyCanvas?.(true, true);
      app?.canvas?.setDirty?.(true, true);
      return { ok: true, message: `🧹 已将单槽「${node.title || node.type}」权重归零。` };
    }
    const first = selectedItems[0];
    const firstPath = String(first?.rel_path || first?.rel_posix || first?.filename || "").trim();
    if (wName && firstPath) setNodeWidgetVal(node, wName, resolveComboLoraPath(wName, firstPath));
    if (wModel) setNodeWidgetVal(node, wModel, Number(first.strength_model ?? 0.6));
    if (wClip) setNodeWidgetVal(node, wClip, Number(first.strength_clip ?? first.strength_model ?? 0.6));
    if (node.mode === 4) node.mode = 0;
    node.setDirtyCanvas?.(true, true);
    graph.setDirtyCanvas?.(true, true);
    app?.canvas?.setDirty?.(true, true);
    try {
      window.dispatchEvent(new CustomEvent("krea2-catalog-stack-changed"));
    } catch {}
    const extraHint =
      selectedItems.length > 1
        ? `（原生单槽已写入主风格；多款叠加推荐使用 Krea2MultiLoraLoader 或 Power Lora Loader）`
        : "";
    return {
      ok: true,
      message: `⚡ 已写入「${node.title || node.type}」：${first.display_name} (${first.strength_model})${extraHint}`,
    };
  }

  return {
    ok: false,
    message: "未在画布中找到 LoRA 加载器（Krea2MultiLoraLoader、Power Lora Loader 或 LoraLoaderModelOnly）。",
  };
}

function findPrimaryPositivePromptWidget() {
  const graph = app?.graph;
  if (!graph || !Array.isArray(graph._nodes)) {
    return { ok: false, message: "未检测到当前画布，请先打开一个工作流。" };
  }
  const candidates = graph._nodes.filter((n) => {
    if (!n || n.mode === 4 || n.mode === 2) return false;
    const t = String(n.title || "").toLowerCase();
    if (t.includes("负") || t.includes("neg")) return false;
    const nt = String(n.type || "");
    return (
      nt === "PrimitiveStringMultiline" ||
      nt === "CLIPTextEncode" ||
      nt.includes("TextEncode") ||
      nt.includes("StringMultiline")
    );
  });
  candidates.sort((a, b) => {
    const score = (n) => {
      const t = String(n.title || "").toLowerCase();
      if (t.includes("统一正面") || t.includes("正面")) return 4;
      if (t.includes("positive") || t.includes("prompt")) return 3;
      if (n.type === "PrimitiveStringMultiline" || String(n.type || "").includes("StringMultiline")) return 2;
      return 1;
    };
    return score(b) - score(a);
  });
  for (const node of candidates) {
    const w = (node.widgets || []).find(
      (x) => x && (x.name === "text" || x.name === "value" || x.name === "prompt" || typeof x.value === "string")
    );
    if (w && typeof w.value === "string") {
      return { ok: true, graph, node, widget: w };
    }
  }
  return { ok: false, message: "未在画布中找到正面提示词节点，请改用「复制」。" };
}

function readPromptFromCanvas() {
  const found = findPrimaryPositivePromptWidget();
  if (!found.ok) return found;
  return { ok: true, text: found.widget.value || "", nodeName: found.node.title || found.node.type };
}

function writePromptToCanvas(newPrompt) {
  const clean = (newPrompt || "").trim();
  if (!clean) return { ok: false, message: "提示词框为空，无法写入画布。" };
  const found = findPrimaryPositivePromptWidget();
  if (!found.ok) return found;
  setNodeWidgetVal(found.node, found.widget, clean);
  found.node.setDirtyCanvas?.(true, true);
  found.graph.setDirtyCanvas?.(true, true);
  app?.canvas?.setDirty?.(true, true);
  return { ok: true, message: `✍️ 已写入提示词到「${found.node.title || found.node.type}」！` };
}

// ---------------------------------------------------------------------------
// Aspect Ratio Presets & Real ComfyUI Canvas Resolution Node Wiring (v1.4.0)
// ---------------------------------------------------------------------------

const ASPECT_RATIO_PRESETS = [
  { id: "2:3",  label: "2:3",  tag: "竖图", rw: 2,  rh: 3,  sizes: { "1k": [832, 1248],  "1.5k": [1024, 1536], "sd15": [512, 768] } },
  { id: "3:4",  label: "3:4",  tag: "人像", rw: 3,  rh: 4,  sizes: { "1k": [896, 1152],  "1.5k": [1088, 1472], "sd15": [576, 768] } },
  { id: "9:16", label: "9:16", tag: "竖屏", rw: 9,  rh: 16, sizes: { "1k": [768, 1344],  "1.5k": [896, 1600],  "sd15": [512, 896] } },
  { id: "1:1",  label: "1:1",  tag: "方图", rw: 1,  rh: 1,  sizes: { "1k": [1024, 1024], "1.5k": [1280, 1280], "sd15": [512, 512] } },
  { id: "4:3",  label: "4:3",  tag: "经典", rw: 4,  rh: 3,  sizes: { "1k": [1152, 896],  "1.5k": [1472, 1088], "sd15": [768, 576] } },
  { id: "3:2",  label: "3:2",  tag: "摄影", rw: 3,  rh: 2,  sizes: { "1k": [1248, 832],  "1.5k": [1536, 1024], "sd15": [768, 512] } },
  { id: "16:9", label: "16:9", tag: "宽屏", rw: 16, rh: 9,  sizes: { "1k": [1344, 768],  "1.5k": [1600, 896],  "sd15": [896, 512] } },
  { id: "21:9", label: "21:9", tag: "电影", rw: 21, rh: 9,  sizes: { "1k": [1536, 640],  "1.5k": [1792, 768],  "sd15": [1024, 448] } },
];

const QUICK_FRAMING_CHIPS = [
  { id: "closeup",   label: "特写",       promptHint: "close-up portrait framing" },
  { id: "halfbody",  label: "半身",       promptHint: "upper body / waist-up medium shot" },
  { id: "fullbody",  label: "全身",       promptHint: "full-body shot showing full silhouette" },
  { id: "highangle", label: "俯拍",       promptHint: "high-angle bird's-eye camera perspective" },
  { id: "lowangle",  label: "仰拍",       promptHint: "dramatic low-angle camera looking up" },
  { id: "cinematic", label: "电影广角",   promptHint: "cinematic wide-angle composition with strong depth of field" },
  { id: "notext",    label: "🚫 无画面文字", promptHint: "clean illustration with strictly no text, no watermark, no typography, no logos" },
];

function computeAlignedResolution(srcW, srcH, tier = "1k") {
  const sw = Math.max(1, Number(srcW) || 1);
  const sh = Math.max(1, Number(srcH) || 1);
  const ratio = sw / sh;
  const targetArea = tier === "1.5k" ? 1280 * 1280 : tier === "sd15" ? 576 * 576 : 1024 * 1024;
  const step = 32;
  let w = Math.round(Math.sqrt(targetArea * ratio) / step) * step;
  let h = Math.round(Math.sqrt(targetArea / ratio) / step) * step;
  const minDim = tier === "sd15" ? 384 : 512;
  const maxDim = tier === "1.5k" ? 2048 : tier === "sd15" ? 1024 : 1664;
  w = Math.min(maxDim, Math.max(minDim, w));
  h = Math.min(maxDim, Math.max(minDim, h));
  return [w, h];
}

function findClosestRatioPreset(w, h) {
  const r = (Number(w) || 1) / Math.max(1, Number(h) || 1);
  let best = ASPECT_RATIO_PRESETS[0];
  let bestDiff = Infinity;
  for (const p of ASPECT_RATIO_PRESETS) {
    const diff = Math.abs(Math.log(r / (p.rw / p.rh)));
    if (diff < bestDiff) {
      bestDiff = diff;
      best = p;
    }
  }
  return { preset: best, exactish: bestDiff < 0.08 };
}

function getGraphLinkById(graph, linkId) {
  if (linkId == null || !graph?.links) return null;
  if (typeof graph.links.get === "function") return graph.links.get(linkId) || null;
  return graph.links[linkId] || null;
}

function getGraphNodeById(graph, nodeId) {
  if (nodeId == null || !graph) return null;
  if (typeof graph.getNodeById === "function") return graph.getNodeById(nodeId) || null;
  return (graph._nodes || []).find((n) => n && n.id === nodeId) || null;
}

function resolveNumericInputTarget(graph, node, inputNames, widgetNames) {
  // 1) Check if the port is linked to an upstream PrimitiveInt / Int node
  for (const inp of node.inputs || []) {
    if (!inp || inp.link == null) continue;
    const inLow = String(inp.name || "").toLowerCase();
    if (!inputNames.includes(inLow)) continue;
    const link = getGraphLinkById(graph, inp.link);
    const upNode = link ? getGraphNodeById(graph, link.origin_id) : null;
    if (!upNode) continue;
    const numW = (upNode.widgets || []).find(
      (w) => w && typeof w.value === "number" && !String(w.name || "").toLowerCase().includes("control")
    );
    if (numW) return { node: upNode, widget: numW, viaLink: true };
  }
  // 2) Direct numeric widget on the node itself
  const w = (node.widgets || []).find(
    (x) => x && typeof x.value === "number" && widgetNames.includes(String(x.name || "").toLowerCase())
  );
  if (w) return { node, widget: w, viaLink: false };
  return null;
}

function findPrimaryResolutionTarget() {
  const graph = app?.graph;
  if (!graph || !Array.isArray(graph._nodes)) {
    return { ok: false, message: "未检测到当前画布，请先打开一个工作流。" };
  }

  const blockedTypeHints = [
    "upscale", "getimagesize", "simplemath", "saveimage", "previewimage",
    "imagescale", "imageresize", "crop", "pad", "tiled", "detailer",
  ];

  const scored = [];
  for (const n of graph._nodes) {
    if (!n || n.mode === 2 || n.mode === 4) continue;
    const nt = String(n.type || "");
    const ntLow = nt.toLowerCase();
    const title = String(n.title || "");
    const titleLow = title.toLowerCase();

    if (blockedTypeHints.some((b) => ntLow.includes(b))) continue;

    // EasySize custom Chinese nodes (`EasySizeSimpleLatent`, `EasySizeSimpleSetting`)
    if (nt === "EasySizeSimpleLatent" || nt === "EasySizeSimpleSetting") {
      const wW = (n.widgets || []).find((x) => x && x.name === "宽度");
      const hW = (n.widgets || []).find((x) => x && x.name === "高度");
      const toggleW = (n.widgets || []).find((x) => x && x.name === "启用自定义尺寸");
      if (wW && hW) {
        scored.push({
          score: 95 + (nt === "EasySizeSimpleLatent" ? 4 : 0),
          kind: "easysize",
          graph,
          node: n,
          wTarget: { node: n, widget: wW, viaLink: false },
          hTarget: { node: n, widget: hW, viaLink: false },
          customToggle: toggleW || null,
        });
      }
      continue;
    }

    const wTarget = resolveNumericInputTarget(graph, n, ["width", "宽度", "w"], ["width", "宽度"]);
    const hTarget = resolveNumericInputTarget(graph, n, ["height", "高度", "h"], ["height", "高度"]);
    if (!wTarget || !hTarget) continue;

    let score = 0;
    if (
      nt === "EmptyLatentImage" ||
      nt === "EmptySD3LatentImage" ||
      nt === "EmptyFlux2LatentImage" ||
      nt === "EmptyQwenImageLayeredLatentImage" ||
      (ntLow.includes("empty") && ntLow.includes("latent"))
    ) {
      score = 100;
    } else if (ntLow.includes("latent") || ntLow.includes("aspectratio") || ntLow.includes("resolution") || ntLow.includes("easysize")) {
      score = 80;
    } else if (
      titleLow.includes("分辨率") ||
      titleLow.includes("初采") ||
      titleLow.includes("画幅") ||
      titleLow.includes("尺寸") ||
      titleLow.includes("宽高") ||
      titleLow.includes("latent")
    ) {
      score = 70;
    } else {
      continue;
    }

    if (titleLow.includes("初采") || titleLow.includes("分辨率") || titleLow.includes("画幅")) score += 8;
    if (titleLow.includes("底层") || titleLow.includes("勿动")) score -= 40;

    scored.push({ score, kind: "standard", graph, node: n, wTarget, hTarget, customToggle: null });
  }

  if (!scored.length) {
    return {
      ok: false,
      message: "当前画布未检测到分辨率节点（支持 EmptyLatentImage / EmptySD3LatentImage / EasySize 等）。",
    };
  }
  scored.sort((a, b) => b.score - a.score);
  return { ok: true, ...scored[0] };
}

function readResolutionFromCanvas() {
  const found = findPrimaryResolutionTarget();
  if (!found.ok) return found;
  const w = Math.round(Number(found.wTarget.widget.value) || 0);
  const h = Math.round(Number(found.hTarget.widget.value) || 0);
  if (w < 64 || h < 64) {
    return { ok: false, message: "画布节点宽高数值无效。" };
  }
  return {
    ok: true,
    width: w,
    height: h,
    nodeName: found.node.title || found.node.type,
    nodeType: found.node.type,
  };
}

function applyResolutionToCanvas(width, height) {
  const w = Math.max(64, Math.min(4096, Math.round((Number(width) || 1024) / 8) * 8));
  const h = Math.max(64, Math.min(4096, Math.round((Number(height) || 1024) / 8) * 8));
  const found = findPrimaryResolutionTarget();
  if (!found.ok) return found;

  const setWidgetVal = (targetNode, widget, val) => {
    widget.value = val;
    if (typeof widget.callback === "function") {
      try {
        widget.callback(val, app?.canvas, targetNode, [0, 0], null);
      } catch {}
    }
    targetNode.setDirtyCanvas?.(true, true);
  };

  if (found.kind === "easysize" && found.customToggle) {
    setWidgetVal(found.node, found.customToggle, true);
  }
  setWidgetVal(found.wTarget.node, found.wTarget.widget, w);
  setWidgetVal(found.hTarget.node, found.hTarget.widget, h);
  found.node.setDirtyCanvas?.(true, true);
  found.graph.setDirtyCanvas?.(true, true);
  app?.canvas?.setDirty?.(true, true);

  const label = found.node.title || found.node.type;
  return {
    ok: true,
    width: w,
    height: h,
    nodeName: label,
    message: `📐 已将画幅 ${w}×${h} 写入画布节点「${label}」！`,
  };
}

function lockCanvasSeed(preferredSeed = null) {
  const graph = app?.graph;
  if (!graph || !Array.isArray(graph._nodes)) {
    return { ok: false, lockedCount: 0, message: "未检测到当前画布。" };
  }
  const hasPref = preferredSeed !== null && preferredSeed !== undefined && Number.isFinite(Number(preferredSeed)) && Number(preferredSeed) >= 0;
  const prefInt = hasPref ? Math.floor(Number(preferredSeed)) : null;
  let lockedCount = 0;
  let usedSeed = prefInt;

  for (const n of graph._nodes) {
    if (!n || n.mode === 2 || n.mode === 4 || !Array.isArray(n.widgets)) continue;
    const nt = String(n.type || "");
    const ntLow = nt.toLowerCase();
    const isSeedNode =
      nt === "Seed (rgthree)" ||
      ntLow.includes("sampler") ||
      ntLow.includes("randomnoise") ||
      ntLow.includes("seed");
    if (!isSeedNode) continue;

    const seedW = n.widgets.find((w) => w && (w.name === "seed" || w.name === "noise_seed"));
    const ctrlW = n.widgets.find((w) => w && w.name === "control_after_generate");
    if (!seedW && !ctrlW) continue;

    let touched = false;
    if (seedW) {
      const curVal = Number(seedW.value);
      if (prefInt !== null) {
        setNodeWidgetVal(n, seedW, prefInt);
        usedSeed = prefInt;
        touched = true;
      } else if (!Number.isFinite(curVal) || curVal < 0) {
        const fixedSeed = Math.floor(Math.random() * 900000000000) + 100000;
        setNodeWidgetVal(n, seedW, fixedSeed);
        usedSeed = fixedSeed;
        touched = true;
      } else if (usedSeed === null) {
        usedSeed = Math.floor(curVal);
      }
    }
    if (ctrlW) {
      setNodeWidgetVal(n, ctrlW, "fixed");
      touched = true;
    }
    if (touched) {
      n.setDirtyCanvas?.(true, true);
      lockedCount++;
    }
  }

  if (lockedCount > 0) {
    graph.setDirtyCanvas?.(true, true);
    app?.canvas?.setDirty?.(true, true);
    return {
      ok: true,
      lockedCount,
      seedUsed: usedSeed,
      message: `🔒 已锁定画布随机种子${usedSeed !== null ? ` (${usedSeed})` : ""}（共 ${lockedCount} 个节点）`,
    };
  }
  return { ok: false, lockedCount: 0, message: "当前画布未检测到可锁定的 Seed / KSampler 节点。" };
}

function _extractSeedFromHistoryPrompt(promptGraph) {
  if (!promptGraph || typeof promptGraph !== "object") return null;
  for (const node of Object.values(promptGraph)) {
    if (!node || typeof node !== "object") continue;
    const ct = String(node.class_type || "").toLowerCase();
    const inp = node.inputs || {};
    if (ct.includes("seed") || ct.includes("sampler") || ct.includes("randomnoise")) {
      const cand = inp.seed ?? inp.noise_seed;
      if (typeof cand === "number" && Number.isFinite(cand) && cand >= 0) {
        return Math.floor(cand);
      }
    }
  }
  return null;
}

async function _blobUrlToDataUrl(url) {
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

async function grabLatestComfyOutput() {
  try {
    const hist = await apiGet("/history?max_items=8");
    const entries = Object.values(hist || {}).filter((e) => e && typeof e === "object" && e.outputs);
    entries.sort((a, b) => Number(b.prompt?.[0] || 0) - Number(a.prompt?.[0] || 0));
    for (const entry of entries) {
      const outs = entry.outputs || {};
      const imgs = [];
      for (const nodeOut of Object.values(outs)) {
        if (!nodeOut || !Array.isArray(nodeOut.images)) continue;
        for (const im of nodeOut.images) {
          if (im && im.filename) imgs.push(im);
        }
      }
      if (!imgs.length) continue;
      // Prefer saved output image over temp preview within the latest execution
      const picked = imgs.find((x) => x.type === "output") || imgs[imgs.length - 1];
      const viewUrl = buildApiUrl(
        `/view?filename=${encodeURIComponent(picked.filename)}&subfolder=${encodeURIComponent(picked.subfolder || "")}&type=${encodeURIComponent(picked.type || "output")}`
      );
      const dataUrl = await _blobUrlToDataUrl(viewUrl);
      const seed = _extractSeedFromHistoryPrompt(entry.prompt?.[2]);
      return {
        ok: true,
        imageB64: dataUrl,
        filename: picked.filename,
        seed,
        message: `📸 已自动抓取最新成图：${picked.filename}${seed !== null ? ` (Seed: ${seed})` : ""}`,
      };
    }
  } catch {}

  // Fallback: inspect live graph PreviewImage / SaveImage / Image Comparer nodes
  try {
    const nodes = app?.graph?._nodes || [];
    for (let i = nodes.length - 1; i >= 0; i--) {
      const n = nodes[i];
      if (!n || !Array.isArray(n.imgs) || !n.imgs.length) continue;
      const imgEl = n.imgs[n.imgs.length - 1];
      if (imgEl && imgEl.src) {
        const dataUrl = await _blobUrlToDataUrl(imgEl.src);
        return {
          ok: true,
          imageB64: dataUrl,
          filename: n.title || n.type || "画布预览图",
          seed: null,
          message: `📸 已从画布节点「${n.title || n.type}」抓取最新预览图！`,
        };
      }
    }
  } catch {}

  return {
    ok: false,
    message: "暂未在 ComfyUI 历史记录中找到刚生成的成图（请先点运行出图，或直接把成图拖入下方框中）。",
  };
}

// Persist live sidebar root & state across ComfyUI Vue ExtensionSlot inline-ref re-renders
// (e.g. clicking "套用原图画幅" / writing canvas widgets) and tab switches (资产/工作流/节点库)
let _persistedSidebarInstance = null;

function renderRefStylePanel(container) {
  if (!container) return;
  injectStyles();
  if (_persistedSidebarInstance) {
    if (_persistedSidebarInstance.root.parentNode === container) {
      return;
    }
    container.innerHTML = "";
    container.appendChild(_persistedSidebarInstance.root);
    _persistedSidebarInstance.onReattach();
    return;
  }
  container.innerHTML = "";

  const root = document.createElement("div");
  root.className = "rsl-root";
  root.dataset.rslSig = _RSL_PROVENANCE_ID;
  root.tabIndex = 0;

  const FRONTEND_VERSION = "1.7.4";
  const state = {
    imageB64: "",
    refNaturalW: 0,
    refNaturalH: 0,
    dirCompB64: "",
    dirCompW: 0,
    dirCompH: 0,
    dirCharB64: "",
    lastDirectorAspect: null,
    refineGenB64: "",
    refineGenSeed: null,
    lastRefineResult: null,
    civitaiInstallItems: {},
    activePasteTarget: "ref_a",
    arTier: "1k",
    arId: "2:3",
    arWidth: 832,
    arHeight: 1248,
    arAutoSync: true,
    covMode: "auto",
    covThreshold: 65,
    activeFramingIds: [],
    lastResult: null,
    editedMatches: [],
    editedCharMatches: [],
    editedBuiltinChars: [],
    naiCharTags: [],
    lastNaiRecipe: null,
    builtinCatalog: null,
    builtinFranchiseFilter: "全部",
    builtinFidelityFilter: "all",
    statusData: null,
    cachedConfig: null,
    sessionTokens: 0,
    baseModelInitialized: false,
    backendOutdated: false,
  };
  try {
    const savedTier = localStorage.getItem("rsl_ar_tier");
    if (savedTier === "1k" || savedTier === "1.5k" || savedTier === "sd15") state.arTier = savedTier;
    const savedW = Number(localStorage.getItem("rsl_ar_w"));
    const savedH = Number(localStorage.getItem("rsl_ar_h"));
    if (savedW >= 256 && savedH >= 256) {
      state.arWidth = savedW;
      state.arHeight = savedH;
      const closest = findClosestRatioPreset(savedW, savedH);
      state.arId = closest.exactish ? closest.preset.id : "custom";
    }
    const savedSync = localStorage.getItem("rsl_ar_auto_sync");
    if (savedSync === "0") state.arAutoSync = false;
    const savedCovMode = localStorage.getItem("rsl_cov_mode");
    if (savedCovMode === "auto" || savedCovMode === "manual") state.covMode = savedCovMode;
    const savedCovThr = localStorage.getItem("rsl_cov_threshold");
    if (savedCovThr !== null && savedCovThr !== "" && Number.isFinite(Number(savedCovThr))) {
      state.covThreshold = Math.max(0, Math.min(100, Math.round(Number(savedCovThr))));
    }
  } catch {}

  const DEFAULT_BASE_PRESETS = {
    krea2: { id: "krea2", label: "Krea 2", mode: "lora", default_prompt_mode: "natural_en", enable_krea2_catalog: true },
    moss: { id: "moss", label: "MOSS-Image", mode: "lora", default_prompt_mode: "moss_tags", enable_krea2_catalog: false },
    nai: { id: "nai", label: "NAI (NovelAI V4/V4.5)", mode: "nai_prompt", default_prompt_mode: "nai_artist", enable_krea2_catalog: false },
    illustrious: { id: "illustrious", label: "Illustrious (IL)", mode: "lora", default_prompt_mode: "danbooru_tags", enable_krea2_catalog: false },
    noobai: { id: "noobai", label: "NoobAI", mode: "lora", default_prompt_mode: "danbooru_tags", enable_krea2_catalog: false },
    pony: { id: "pony", label: "Pony", mode: "lora", default_prompt_mode: "danbooru_tags", enable_krea2_catalog: false },
    flux: { id: "flux", label: "Flux.1 D", mode: "lora", default_prompt_mode: "natural_en", enable_krea2_catalog: false },
    sdxl: { id: "sdxl", label: "SDXL 1.0", mode: "lora", default_prompt_mode: "danbooru_tags", enable_krea2_catalog: false },
    zimage: { id: "zimage", label: "Z-Image / Qwen", mode: "lora", default_prompt_mode: "natural_en", enable_krea2_catalog: false },
    sd15: { id: "sd15", label: "SD 1.5", mode: "lora", default_prompt_mode: "danbooru_tags", enable_krea2_catalog: false },
    all: { id: "all", label: "All (全部底模)", mode: "lora", default_prompt_mode: "natural_en", enable_krea2_catalog: false },
    custom: { id: "custom", label: "自定义底模", mode: "lora", default_prompt_mode: "natural_en", enable_krea2_catalog: false },
  };

  root.innerHTML = `
    <!-- Clean 1-Line Header -->
    <div class="rsl-header">
      <div class="rsl-title">🎨 RefStyle 画风识别 <span data-role="version-tag" data-act="check-update" title="点击手动检查 GitHub 最新版本" style="font-size:11px; font-weight:500; color:#64748b; cursor:pointer;">v1.7.4</span></div>
      <div class="rsl-btn-row" style="gap:4px;">
        <button class="rsl-btn rsl-btn-sm" data-act="open-gallery" data-role="gallery-btn" title="打开大屏可视化风格走廊（72 套精选实战大片 · 0 API 纯离线一键出图 + 收藏本地图）" style="border-color:rgba(56,189,248,0.48); background:rgba(14,116,144,0.22); color:#bae6fd;">🏛️ 走廊</button>
        <button class="rsl-btn rsl-btn-sm" data-act="index" title="按当前所选底模秒速增量扫库（自动挖掘训练风格词）">🔄 扫库</button>
        <button class="rsl-btn rsl-btn-sm" data-act="enrich-notes" data-role="enrich-btn" title="一键用极速视觉模型为缺少中文说明的本地 LoRA 批量生成六维风格档案（永久缓存，大幅提升新库/跨底模识别准度）">✨ 补档</button>
        <button class="rsl-btn rsl-btn-sm" data-act="settings" title="配置视觉 API 与目录">⚙️ 设置</button>
      </div>
    </div>

    <!-- Backend Stale / Restart Required Guard Banner -->
    <div data-role="restart-banner" class="rsl-toast rsl-toast-err rsl-hidden" style="line-height:1.5;">
      ⚠️ <b>请重启 ComfyUI！</b><br/>
      前端界面已更新至 v1.7.4，但当前 ComfyUI 后台进程仍加载着旧版插件代码，<b>C 站并发视觉排名榜单与自动替换原有 LoRA 功能可能无法生效</b>。请彻底关闭 ComfyUI 窗口并重新启动，再刷新浏览器。
    </div>

    <!-- Auto Update Notice Banner (Only visible when a newer GitHub Release exists) -->
    <div data-role="update-banner" class="rsl-toast rsl-toast-info rsl-hidden" style="display:flex; align-items:center; justify-content:space-between; gap:6px; border-color:rgba(99,102,241,0.55); background:rgba(79,70,229,0.16); color:#e0e7ff;">
      <span data-role="update-text">🆕 发现新版本</span>
      <div class="rsl-btn-row" style="gap:4px; flex-wrap:nowrap;">
        <a data-role="update-link" class="rsl-btn rsl-btn-sm rsl-link" style="color:#a5b4fc; white-space:nowrap;" href="#" target="_blank" rel="noopener noreferrer">查看更新 ↗</a>
        <button class="rsl-btn rsl-btn-sm" data-act="dismiss-update" title="本次隐藏" style="padding:2px 6px;">✕</button>
      </div>
    </div>

    <!-- Subtle Status Strip -->
    <div class="rsl-status-strip">
      <span class="rsl-pill rsl-pill-warn" data-role="provider-pill" data-act="open-settings-pill">检测模型配置...</span>
      <div class="rsl-btn-row" style="gap:5px;">
        <span class="rsl-pill rsl-pill-slot" data-role="ar-top-pill" data-act="scroll-ar" style="cursor:pointer;" title="点击跳转到画面比例选择器">📐 832×1248</span>
        <span class="rsl-pill rsl-pill-link rsl-hidden" data-role="catalog-pill" title="已自动联动 Krea2 图鉴插件（仅 Krea 2 底模生效）">🔗 图鉴联动</span>
        <span class="rsl-pill rsl-pill-slot rsl-hidden" data-role="nai-pill" title="NAI 画师串模式：无需本地 LoRA，直接输出画师串与标签配方">✨ NAI 画师串</span>
        <span style="font-size:11px; color:#94a3b8;" data-role="profile-summary"></span>
      </div>
    </div>

    <!-- First-Time API Guide Banner (Auto-hides once API is configured) -->
    <div data-role="api-guide-banner" class="rsl-toast rsl-toast-info rsl-hidden" style="display:flex; align-items:center; justify-content:space-between; gap:6px; flex-wrap:wrap; border-color:rgba(251,191,36,0.45); background:rgba(245,158,11,0.12); color:#fde68a;">
      <span>💡 暂未接 API 也能先玩离线走廊，或接入 API 识任意参考图</span>
      <div class="rsl-btn-row" style="gap:4px;">
        <button class="rsl-btn rsl-btn-sm" data-act="open-gallery" style="white-space:nowrap; border-color:rgba(56,189,248,0.55); color:#bae6fd;">🏛️ 逛风格走廊</button>
        <button class="rsl-btn rsl-btn-sm" data-act="open-settings-pill" style="white-space:nowrap; border-color:rgba(251,191,36,0.5); color:#fef08a;">🔑 接入 API</button>
      </div>
    </div>

    <!-- Settings Drawer (Hidden by default) -->
    <div class="rsl-card rsl-hidden" data-role="settings-drawer">
      <div class="rsl-card-head">
        <span class="rsl-card-title">⚙️ 在线视觉 API 与目录设置</span>
        <button class="rsl-btn rsl-btn-sm" data-act="close-settings">收起</button>
      </div>
      <div class="rsl-sec-note">
        🔒 密钥仅存放在插件仓外的 <code>ComfyUI/user/.../secrets.json</code>，绝不进工作流与 PNG；回显永久脱敏，仅本机可读写。
      </div>
      <div class="rsl-grid2">
        <div class="rsl-field">
          <label>视觉服务商（推荐 DeepSeek / Gemini）</label>
          <select class="rsl-select" data-cfg="active_provider"></select>
        </div>
        <div class="rsl-field">
          <label>思考强度</label>
          <select class="rsl-select" data-cfg="thinking_mode">
            <option value="high">高度思考 · 最准（推荐）</option>
            <option value="low">轻度思考 · 均衡</option>
            <option value="disabled">关闭思考 · 极速</option>
          </select>
        </div>
      </div>
      <div class="rsl-grid2">
        <div class="rsl-field">
          <label>视觉模型名</label>
          <input class="rsl-input" data-cfg="model" placeholder="deepseek-flash" />
        </div>
        <div class="rsl-field">
          <label>协议</label>
          <select class="rsl-select" data-cfg="protocol">
            <option value="openai">OpenAI 兼容</option>
            <option value="ollama">Ollama 原生</option>
          </select>
        </div>
      </div>
      <div class="rsl-field">
        <label>API Base URL</label>
        <input class="rsl-input" data-cfg="api_base" placeholder="https://api.deepseek.com/v1" />
      </div>
      <div class="rsl-field">
        <label>API Key <span data-role="vlm-key-state" style="color:#6ee7b7;"></span></label>
        <div style="display:flex; gap:6px;">
          <input type="password" class="rsl-input" data-cfg="api_key" placeholder="留空保持原密钥；输入新密钥以保存" autocomplete="new-password" />
          <button class="rsl-btn rsl-btn-danger rsl-btn-sm" data-act="clear-vlm-key">清除</button>
        </div>
      </div>
      <details class="rsl-details">
        <summary>▸ 目录、代理与 C 站 Key（可选）</summary>
        <div style="display:flex; flex-direction:column; gap:7px; margin-top:7px;">
          <div class="rsl-grid2">
            <div class="rsl-field">
              <label>LoRA 扫描子目录（留空扫全库）</label>
              <input class="rsl-input" data-cfg="default_lora_subfolder" placeholder="留空扫全库，或填 3d渲染2d" />
            </div>
            <div class="rsl-field">
              <label>排除子目录（逗号分隔）</label>
              <input class="rsl-input" data-cfg="default_exclude_subfolders" placeholder="01_角色, 08_功能与工具" />
            </div>
          </div>
          <div class="rsl-grid2">
            <div class="rsl-field">
              <label>HTTP 代理（可选）</label>
              <input class="rsl-input" data-cfg="http_proxy" placeholder="留空走系统代理" />
            </div>
            <div class="rsl-field">
              <label>Civitai Key <span data-role="civ-key-state" style="color:#6ee7b7;"></span></label>
              <div style="display:flex; gap:4px;">
                <input type="password" class="rsl-input" data-cfg="civitai_api_key" placeholder="可选" autocomplete="new-password" />
                <button class="rsl-btn rsl-btn-danger rsl-btn-sm" data-act="clear-civ-key">清</button>
              </div>
            </div>
          </div>
        </div>
      </details>
      <div class="rsl-btn-row">
        <button class="rsl-btn rsl-btn-accent" style="flex:1;" data-act="save-settings">💾 安全保存</button>
        <button class="rsl-btn" data-act="test-api">🔌 测试识图</button>
      </div>
      <div data-role="settings-msg" class="rsl-toast rsl-toast-info rsl-hidden"></div>
    </div>

    <!-- Main Recognition Card (Clean & Minimal) -->
    <div class="rsl-card">
      <div class="rsl-dropzone" data-role="dropzone">
        <input type="file" accept="image/*" data-role="file-input" class="rsl-hidden" />
        <div class="rsl-drop-hint" data-role="drop-hint">
          <b>点击 / 拖入参考图</b>，或按 <b>Ctrl+V</b> 粘贴截图<br/>
          <span style="font-size:11px; color:#64748b;">多底模自选 · 六维画风审查 · 可视化画幅联动 · 0 显存</span>
        </div>
        <img data-role="preview-img" class="rsl-hidden" />
      </div>
      <div class="rsl-ref-meta-bar rsl-hidden" data-role="ref-meta-bar">
        <span data-role="ref-meta-text">原图尺寸</span>
        <button type="button" class="rsl-btn rsl-btn-sm" data-act="ar-match-ref" style="padding:2px 7px; font-size:11px; border-color:rgba(129,140,248,0.5); color:#c7d2fe;">📐 套用原图画幅</button>
      </div>

      <!-- Single-Row Target Base Model Selector -->
      <div style="display:flex; align-items:center; gap:6px;">
        <label style="font-size:11.5px; color:#94a3b8; white-space:nowrap;">🎯 目标底模</label>
        <select class="rsl-select" data-in="base_model" style="flex:1;">
          <option value="krea2">Krea 2</option>
          <option value="moss">MOSS-Image</option>
          <option value="nai">NAI (NovelAI V4/V4.5 · 画师串)</option>
          <option value="illustrious">Illustrious (IL)</option>
          <option value="noobai">NoobAI</option>
          <option value="pony">Pony</option>
          <option value="flux">Flux.1 D</option>
          <option value="sdxl">SDXL 1.0</option>
          <option value="zimage">Z-Image / Qwen</option>
          <option value="sd15">SD 1.5</option>
          <option value="all">All (全部底模)</option>
          <option value="custom">自定义底模...</option>
        </select>
      </div>
      <input class="rsl-input rsl-hidden" data-in="custom_base_model" placeholder="输入自定义底模名称（如：HiDream / Chroma / Lumina 2）" />

      <div class="rsl-toggles">
        <label class="rsl-check-row">
          <input type="checkbox" data-in="enable_character_match" checked />
          <span data-role="char-toggle-label">识别角色 LoRA</span>
        </label>
        <label class="rsl-check-row" data-role="slot-toggle-wrap">
          <input type="checkbox" data-in="slot_exclusive" checked />
          <span>4槽防打架</span>
        </label>
      </div>

      <!-- Adaptive / Manual Local Coverage Recognition Threshold (Replaces Fixed 60%) -->
      <div data-role="cov-policy-wrap" style="background:#0d1320; border:1px solid #223047; border-radius:7px; padding:6px 8px; display:flex; flex-direction:column; gap:5px;">
        <div style="display:flex; align-items:center; justify-content:space-between; gap:6px;">
          <span style="font-size:11px; color:#cbd5e1; font-weight:600;" title="控制本地风格 LoRA 覆盖度低于多少时自动去 C 站补充更适配的模型（不再固定死卡 60%）">🎯 本地识别度门槛</span>
          <div class="rsl-tier-group" data-role="cov-mode-group">
            <button type="button" class="rsl-tier-btn active" data-act="cov-mode" data-cmode="auto" title="按本地库容、多层命中强度、画风缺口与底模生态智能动态计算 50%–85% 门槛">🤖 自动调节</button>
            <button type="button" class="rsl-tier-btn" data-act="cov-mode" data-cmode="manual" title="手动滑动 0%–100% 精准控制触发 C 站补搜的覆盖度门槛">🎛️ 手动滑块</button>
          </div>
        </div>
        <div data-role="cov-auto-hint" style="font-size:10.5px; color:#94a3b8; line-height:1.35;">
          🤖 智能动态评估：按库容、多层命中与画风缺口自动升降（50%–85%），不因死卡 60% 错过更优模型
        </div>
        <div data-role="cov-manual-box" class="rsl-hidden" style="display:flex; flex-direction:column; gap:4px;">
          <div style="display:flex; align-items:center; gap:6px;">
            <input type="range" data-in="cov_threshold" min="0" max="100" step="5" value="65" style="flex:1; accent-color:#6366f1;" />
            <span data-role="cov-threshold-val" style="min-width:36px; text-align:right; font-family:Consolas,monospace; font-size:11.5px; font-weight:700; color:#a5b4fc;">65%</span>
          </div>
          <div style="display:flex; gap:4px; flex-wrap:wrap;">
            <button type="button" class="rsl-chip" data-act="cov-preset" data-cval="0" title="仅用本地，绝不触发 C 站补搜">仅本地 0%</button>
            <button type="button" class="rsl-chip" data-act="cov-preset" data-cval="55" title="偏宽松，优先用本地现成 LoRA">宽松 55%</button>
            <button type="button" class="rsl-chip" data-act="cov-preset" data-cval="65" title="标准均衡">均衡 65%</button>
            <button type="button" class="rsl-chip" data-act="cov-preset" data-cval="80" title="偏严格，稍有差距就去 C 站找更适配的">严格 80%</button>
            <button type="button" class="rsl-chip" data-act="cov-preset" data-cval="100" title="每次都同步去 C 站检索对比推荐">必搜对比 100%</button>
          </div>
        </div>
      </div>

      <details class="rsl-details">
        <summary>▸ 高级选项（档案 / 权重上限 / PNG直读 / 屏蔽词）</summary>
        <div style="display:flex; flex-direction:column; gap:7px; margin-top:7px;">
          <div class="rsl-field">
            <label>本地档案名（留空按当前底模自动隔离防串库）</label>
            <input class="rsl-input" data-in="profile_name" value="" placeholder="留空自动隔离（Krea 2 用默认档案）" />
          </div>
          <div class="rsl-grid2">
            <div class="rsl-field">
              <label>最多推荐数（上限）</label>
              <input type="number" class="rsl-input" data-in="max_loras" value="8" min="1" max="8" />
            </div>
            <div class="rsl-field">
              <label>总权重上限 / 单款上限</label>
              <div style="display:flex; gap:4px;">
                <input type="number" class="rsl-input" data-in="max_total_weight" value="3.50" min="0.3" max="5.0" step="0.1" title="总权重安全上限" />
                <input type="number" class="rsl-input" data-in="max_single_weight" value="1.00" min="0.2" max="1.5" step="0.05" title="单款安全上限" />
              </div>
            </div>
          </div>
          <label class="rsl-check-row">
            <input type="checkbox" data-in="read_png_metadata" />
            <span>优先读取 ComfyUI PNG 原图元数据</span>
          </label>
          <div class="rsl-grid2">
            <div class="rsl-field">
              <label>屏蔽关键词</label>
              <input class="rsl-input" data-in="exclude_loras" placeholder="如：Dino, wet" />
            </div>
            <div class="rsl-field">
              <label>免VLM搜C站词（可选）</label>
              <input class="rsl-input" data-in="manual_query" placeholder="如：watercolor" />
            </div>
          </div>
        </div>
      </details>

      <button class="rsl-btn rsl-btn-primary" data-act="match" data-role="match-btn">✨ 开始识别画风与角色</button>

      <!-- Collapsible Multi-Image Decoupled Director Studio (Zero Clutter When Closed) -->
      <details class="rsl-details" data-role="director-details" style="margin-top:2px;">
        <summary style="color:#c4b5fd; font-weight:600;">🎭 多图解耦导演台（图 A 画风 + 图 B 构图动作 + 图 C 角色）</summary>
        <div style="display:flex; flex-direction:column; gap:7px; margin-top:7px;">
          <div style="font-size:11px; color:#94a3b8; line-height:1.4;">
            上方主图固定作 <b>🎨 图 A（只抽画风/光影）</b>；下方可按需放入 <b>图 B（只抽构图姿态）</b> 与 <b>图 C（只抽角色外观）</b>，跨图混搭原创不串戏：
          </div>
          <div class="rsl-mini-drop-grid">
            <div class="rsl-mini-drop" data-role="dir-b-drop" tabindex="0" title="点击、拖入或选中后 Ctrl+V 粘贴构图/姿态参考图">
              <input type="file" accept="image/*" data-role="dir-b-input" class="rsl-hidden" />
              <div data-role="dir-b-hint" style="font-size:11px; color:#94a3b8;">
                <b style="color:#93c5fd;">🎬 图 B · 构图/姿态</b><br/><span style="font-size:10px; color:#64748b;">点击/拖入/粘贴</span>
              </div>
              <img data-role="dir-b-img" class="rsl-hidden" />
              <button type="button" class="rsl-mini-clear rsl-hidden" data-act="dir-clear-b" title="清除图 B">✕</button>
            </div>
            <div class="rsl-mini-drop" data-role="dir-c-drop" tabindex="0" title="点击、拖入或选中后 Ctrl+V 粘贴角色参考图（可选；留空则沿用下方已选角色）">
              <input type="file" accept="image/*" data-role="dir-c-input" class="rsl-hidden" />
              <div data-role="dir-c-hint" style="font-size:11px; color:#94a3b8;">
                <b style="color:#f9a8d4;">👤 图 C · 角色（可选）</b><br/><span style="font-size:10px; color:#64748b;">留空沿用下方角色</span>
              </div>
              <img data-role="dir-c-img" class="rsl-hidden" />
              <button type="button" class="rsl-mini-clear rsl-hidden" data-act="dir-clear-c" title="清除图 C">✕</button>
            </div>
          </div>
          <label class="rsl-check-row" style="font-size:11px; color:#cbd5e1;">
            <input type="checkbox" data-in="dir_keep_outfit" checked />
            <span>保留图 C 原作服装（取消勾选则仅锁定图 C 脸/发/瞳特征，自由换装）</span>
          </label>
          <input class="rsl-input" data-in="dir_note" placeholder="导演补充指令（可选）：如「背景换霓虹雨夜、表情改微笑」" />
          <div class="rsl-btn-row" style="gap:5px;">
            <button class="rsl-btn rsl-btn-primary rsl-btn-sm" style="flex:1; padding:6px 8px;" data-act="director-run-all">🎭 导演台一键合片（LoRA+提示词）</button>
            <button class="rsl-btn rsl-btn-sm" data-act="director-prompt-only" title="不重算 LoRA，仅极速合成多图解耦提示词">✍️ 仅合提示词</button>
          </div>
          <div data-role="director-plan-box" class="rsl-toast rsl-toast-info rsl-hidden" style="border-color:rgba(167,139,250,0.45); background:rgba(76,29,149,0.22); color:#ede9fe;"></div>
        </div>
      </details>
    </div>

    <!-- Visual Aspect Ratio & Canvas Resolution Card (Real ComfyUI Latent Node Sync) -->
    <div class="rsl-card" data-role="aspect-card">
      <div class="rsl-card-head">
        <span class="rsl-card-title" style="color:#a5b4fc;">📐 画面比例 · 画布联动</span>
        <div class="rsl-tier-group" data-role="ar-tier-group">
          <button type="button" class="rsl-tier-btn active" data-act="ar-tier" data-tier="1k" title="约 100 万像素（Krea 2 / SDXL / IL 推荐初采尺寸）">1K标准</button>
          <button type="button" class="rsl-tier-btn" data-act="ar-tier" data-tier="1.5k" title="约 160 万像素（Flux / MOSS / Qwen 高清直出）">1.5K精绘</button>
          <button type="button" class="rsl-tier-btn" data-act="ar-tier" data-tier="sd15" title="512 基准尺寸（SD 1.5）">SD1.5</button>
        </div>
      </div>

      <div class="rsl-ar-grid" data-role="ar-grid"></div>

      <div class="rsl-ar-dimbar">
        <span style="font-size:11px; color:#94a3b8;">宽</span>
        <input type="number" class="rsl-input" data-in="ar_width" value="832" min="256" max="4096" step="16" />
        <button type="button" class="rsl-btn rsl-btn-sm" data-act="ar-swap" title="横竖一键互换" style="padding:2px 6px;">⇄</button>
        <span style="font-size:11px; color:#94a3b8;">高</span>
        <input type="number" class="rsl-input" data-in="ar_height" value="1248" min="256" max="4096" step="16" />
        <button type="button" class="rsl-btn rsl-btn-sm" data-act="ar-read-canvas" title="读取当前画布分辨率节点" style="margin-left:auto;">📥 读</button>
        <button type="button" class="rsl-btn rsl-btn-sm" data-act="ar-apply-canvas" title="立即写入画布 Latent 分辨率节点" style="border-color:rgba(52,211,153,0.45); color:#6ee7b7;">⚡ 写入</button>
      </div>

      <div class="rsl-ar-canvas-bar">
        <label class="rsl-check-row" style="font-size:11px; color:#94a3b8;">
          <input type="checkbox" data-in="ar_auto_sync" checked />
          <span>点选即同步画布宽高</span>
        </label>
        <span data-role="ar-canvas-node" style="font-size:10.5px; color:#64748b; text-align:right; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; max-width:56%;">检测画布节点...</span>
      </div>
      <div data-role="ar-msg" class="rsl-toast rsl-toast-info rsl-hidden" style="padding:5px 8px; font-size:11px;"></div>
    </div>

    <div data-role="main-msg" class="rsl-toast rsl-toast-info rsl-hidden"></div>
    <div data-role="token-bar" class="rsl-token-bar rsl-hidden"></div>

    <!-- 6-Dimension Visual Breakdown (Shown after recognition) -->
    <details class="rsl-card rsl-details rsl-hidden" data-role="analysis-card" open>
      <summary style="color:#a5b4fc; font-weight:700; font-size:12.5px;">🔎 六维视觉画风拆解</summary>
      <div data-role="analysis-body" style="display:flex; flex-direction:column; gap:4px; font-size:11.5px; line-height:1.45; color:#cbd5e1; margin-top:4px;"></div>
    </details>

    <!-- NAI (NovelAI V4/V4.5) Direct Artist String & Tag Recipe Card -->
    <div class="rsl-card rsl-hidden" data-role="nai-card" style="border-color:rgba(168,85,247,0.55);">
      <div class="rsl-card-head">
        <span class="rsl-card-title" style="color:#d8b4fe;">✨ NAI 专属画师串与风格配方</span>
        <span class="rsl-pill rsl-pill-ok">免本地 LoRA</span>
      </div>
      <div class="rsl-field">
        <label>画师串（Artist Blend）</label>
        <div data-role="nai-artist-box" style="background:#0d121d; border:1px solid #312e81; border-radius:6px; padding:7px 8px; font-size:11.5px; color:#e9d5ff; word-break:break-word; user-select:all;"></div>
      </div>
      <div data-role="nai-breakdown" style="display:flex; flex-direction:column; gap:3px; font-size:11px; color:#cbd5e1;"></div>
      <div class="rsl-field">
        <label>画风 / 光影 / 构图 Danbooru 标签</label>
        <div data-role="nai-style-box" style="background:#0d121d; border:1px solid #25324a; border-radius:6px; padding:7px 8px; font-size:11.5px; color:#93c5fd; word-break:break-word; user-select:all;"></div>
      </div>
      <div class="rsl-field">
        <label>负面词建议（Undesired Content）</label>
        <div data-role="nai-neg-box" style="background:#0d121d; border:1px solid #3f2233; border-radius:6px; padding:6px 8px; font-size:11px; color:#fda4af; word-break:break-word; user-select:all;"></div>
      </div>
      <div class="rsl-btn-row" style="gap:5px;">
        <button class="rsl-btn rsl-btn-accent rsl-btn-sm" style="flex:1;" data-act="nai-copy-full">📋 复制完整 NAI 正面串</button>
        <button class="rsl-btn rsl-btn-sm" data-act="nai-to-pw" title="填入下方提示词工坊继续微调">✍️ 送入工坊</button>
      </div>
      <div class="rsl-btn-row" style="gap:5px;">
        <button class="rsl-btn rsl-btn-sm" style="flex:1;" data-act="nai-copy-artists">复制画师串</button>
        <button class="rsl-btn rsl-btn-sm" style="flex:1;" data-act="nai-copy-neg">复制负面词</button>
      </div>
    </div>

    <!-- Character Card: Local LoRA -> Built-in Krea2 Native-Strong -> Civitai Direct Download -->
    <div class="rsl-card" data-role="character-card">
      <div class="rsl-card-head">
        <span class="rsl-card-title" style="color:#f472b6;">👤 角色（本地 / 内置强识别 / C 站直链）</span>
        <span class="rsl-pill rsl-pill-slot" data-role="char-badge">内置速选</span>
      </div>
      <div data-role="character-list" style="display:flex; flex-direction:column; gap:6px;"></div>
      <div style="display:flex; gap:6px;">
        <input class="rsl-input" data-in="char_manual_query" placeholder="搜角色：本地优先 → 内置免LoRA → 无则直出C站下载" />
        <button class="rsl-btn rsl-btn-sm" data-act="char-lookup" style="white-space:nowrap;">🔍 查找</button>
      </div>
      <details class="rsl-details" data-role="builtin-picker-details">
        <summary data-role="builtin-picker-summary">▸ 浏览内置角色库（高度还原 / 中度还原 · 其余直出 C 站）</summary>
        <div style="display:flex; flex-direction:column; gap:5px; margin-top:6px;">
          <div style="display:flex; align-items:center; justify-content:space-between; gap:6px;">
            <div class="rsl-chip-bar" data-role="builtin-fidelity-bar" style="flex:1;"></div>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="open-gallery-chars" style="border-color:rgba(52,211,153,0.48); color:#a7f3d0; white-space:nowrap;" title="打开大屏分界面浏览全部 136 位内置角色并搭配走廊画风">🖥️ 大屏选角色</button>
          </div>
          <input class="rsl-input" data-in="builtin_char_filter" placeholder="筛选内置角色名 / 作品（如：芙宁娜 / 阿蕾奇诺 / 2B / 原神）" />
          <div class="rsl-chip-bar" data-role="builtin-franchise-bar"></div>
          <div class="rsl-char-grid" data-role="builtin-char-grid"></div>
        </div>
      </details>
    </div>

    <!-- Local Matched Style LoRAs Card -->
    <div class="rsl-card rsl-hidden" data-role="results-card">
      <div class="rsl-card-head">
        <span class="rsl-card-title">🎨 推荐画风 LoRA</span>
        <span class="rsl-pill rsl-pill-ok" data-role="fit-badge"></span>
      </div>
      <div data-role="matches-list" style="display:flex; flex-direction:column; gap:6px;"></div>
      <label class="rsl-check-row" style="font-size:11.5px; color:#94a3b8;">
        <input type="checkbox" data-in="replace_style_slots" checked />
        <span>写入时关闭旧风格（自动保留角色与工具 LoRA）</span>
      </label>
      <div class="rsl-btn-row">
        <button class="rsl-btn" style="flex:1;" data-act="apply-canvas">⚡ 仅写入 LoRA</button>
        <button class="rsl-btn" data-act="copy-triggers">📋 复制触发词</button>
      </div>
    </div>

    <!-- Civitai / Multi-Platform Online Recommendations Leaderboard (Only shown when needed) -->
    <div class="rsl-card rsl-hidden" data-role="civitai-card">
      <span class="rsl-card-title" style="color:#fcd34d;" data-role="civitai-title">🏆 在线画风推荐榜单</span>
      <div data-role="civitai-verdict" class="rsl-civ-verdict rsl-hidden"></div>
      <div data-role="civitai-note" style="font-size:11px; color:#94a3b8; white-space:pre-wrap;"></div>
      <div data-role="civitai-list" style="display:flex; flex-direction:column; gap:6px;"></div>
      <div data-role="civitai-links" class="rsl-btn-row" style="gap:5px;"></div>
    </div>

    <!-- Minimalist Unified Prompt Workbench -->
    <div class="rsl-card" data-role="prompt-workbench">
      <div class="rsl-card-head">
        <span class="rsl-card-title" style="color:#38bdf8;">✍️ 提示词工坊</span>
        <div class="rsl-btn-row" style="gap:4px;">
          <select class="rsl-select" data-pw="style_mode" style="width:auto; padding:2px 6px; font-size:11px;">
            <option value="natural_en">自然英文</option>
            <option value="natural_zh">中文自然语言</option>
            <option value="moss_tags">MOSS 结构标签</option>
            <option value="nai_artist">NAI 画师串+标签</option>
            <option value="danbooru_tags">Danbooru标签</option>
          </select>
          <button class="rsl-btn rsl-btn-sm" data-act="pw-read-canvas" title="读取画布正面提示词">📥 读画布</button>
          <button class="rsl-btn rsl-btn-sm" data-act="pw-add-triggers" title="插入已选 LoRA 触发词或 NAI 画师串">+触发词</button>
        </div>
      </div>

      <div class="rsl-btn-row">
        <button class="rsl-btn" style="flex:1;" data-act="pw-reverse-full">🖼️ 反推全图</button>
        <button class="rsl-btn" style="flex:1;" data-act="pw-reverse-style">🎨 仅反推画风</button>
      </div>

      <textarea class="rsl-textarea" data-pw="editor" placeholder="输入画面想法，或点上方「反推全图 / 仅反推画风」..."></textarea>

      <!-- Visual Shot / Framing / Clean-Text Quick Chips -->
      <div class="rsl-chip-bar" data-role="framing-chips-bar" style="margin:0;"></div>

      <input class="rsl-input" data-pw="instruction" placeholder="微调指令（可选）：如「改成雨夜霓虹」「保留构图换人」" />

      <div class="rsl-btn-row" style="gap:4px;">
        <button class="rsl-btn rsl-btn-sm" style="flex:1;" data-act="pw-enhance">✨ 扩写</button>
        <button class="rsl-btn rsl-btn-sm" style="flex:1;" data-act="pw-fuse-ref">🎭 融合画风</button>
        <button class="rsl-btn rsl-btn-sm" data-act="pw-translate">🌐 英译</button>
        <button class="rsl-btn rsl-btn-sm" data-act="pw-concise">✂️ 精简</button>
      </div>

      <div data-role="pw-msg" class="rsl-toast rsl-toast-info rsl-hidden"></div>

      <div class="rsl-btn-row">
        <button class="rsl-btn rsl-btn-accent" style="flex:1;" data-act="pw-apply-all">🚀 全套一键写入（LoRA + 提示词 + 画幅）</button>
        <button class="rsl-btn rsl-btn-sm" data-act="undo-canvas-write" data-role="sidebar-undo-btn" title="撤销上一次画布一键写入（还原 LoRA、提示词与画幅）" disabled>↩ 撤销</button>
        <button class="rsl-btn rsl-btn-sm" data-act="pw-write-canvas" title="仅写入画布提示词">写词</button>
        <button class="rsl-btn rsl-btn-sm" data-act="pw-copy" title="复制提示词">复制</button>
      </div>
    </div>

    <!-- Collapsible Visual Diff QA & Auto-Refinement Loop (90% -> 98%+) -->
    <details class="rsl-card rsl-details" data-role="refine-card">
      <summary style="color:#6ee7b7; font-weight:700; font-size:12.5px;">🔬 成图质检 · 自动精修闭环（90% → 98%+）</summary>
      <div style="display:flex; flex-direction:column; gap:7px; margin-top:7px;">
        <div style="font-size:11px; color:#94a3b8; line-height:1.4;">
          点 ComfyUI 运行出图后，一键抓取刚生成的成图与上方参考图并排做 48% 特写级视觉找茬，自动给出 <b>LoRA 权重微调 + 提示词补丁</b>。
        </div>
        <div class="rsl-btn-row" style="gap:5px;">
          <button class="rsl-btn rsl-btn-sm" style="flex:1; border-color:rgba(52,211,153,0.5); color:#6ee7b7;" data-act="refine-grab-latest">📸 一键抓取刚生成的最新成图</button>
          <button class="rsl-btn rsl-btn-sm" data-act="refine-clear-gen" title="清空已抓取的成图">清空</button>
        </div>
        <div class="rsl-mini-drop-grid">
          <div class="rsl-mini-drop" style="cursor:default; border-style:solid; border-color:#243249;">
            <div data-role="refine-ref-hint" style="font-size:10.5px; color:#64748b;">目标参考图<br/>（自动同步上方）</div>
            <img data-role="refine-ref-img" class="rsl-hidden" />
          </div>
          <div class="rsl-mini-drop" data-role="refine-gen-drop" tabindex="0" title="点击、拖入或粘贴刚生成的成图">
            <input type="file" accept="image/*" data-role="refine-gen-input" class="rsl-hidden" />
            <div data-role="refine-gen-hint" style="font-size:10.5px; color:#94a3b8;">
              <b style="color:#fde68a;">🖼️ 刚生成成图</b><br/><span style="font-size:10px; color:#64748b;">点上方抓取或拖入</span>
            </div>
            <img data-role="refine-gen-img" class="rsl-hidden" />
          </div>
        </div>
        <input class="rsl-input" data-in="refine_feedback" placeholder="可选吐槽（优先修复）：如「逆光不够炸、脸色偏灰、线稿偏粗」" />
        <button class="rsl-btn rsl-btn-primary" data-act="refine-run">🔬 开始视觉质检 & 生成精修方案</button>
        <div data-role="refine-msg" class="rsl-toast rsl-toast-info rsl-hidden"></div>

        <div data-role="refine-result" class="rsl-hidden" style="display:flex; flex-direction:column; gap:6px; border-top:1px solid #243044; padding-top:7px;">
          <div class="rsl-card-head">
            <span class="rsl-card-title" style="font-size:12px; color:#fde68a;">📊 视觉差距诊断与精修补丁</span>
            <span class="rsl-pill rsl-pill-warn" data-role="refine-score-pill">相似度 --</span>
          </div>
          <div data-role="refine-verdict" style="font-size:11.5px; color:#e2e8f0; line-height:1.45;"></div>
          <div data-role="refine-diffs" style="display:flex; flex-direction:column; gap:4px;"></div>
          <div data-role="refine-adjs" style="display:flex; flex-direction:column; gap:4px;"></div>
          <div data-role="refine-patches" style="font-size:11px; color:#93c5fd; line-height:1.45; background:#0d1423; border:1px solid #1e3354; border-radius:6px; padding:6px 8px;"></div>
          <label class="rsl-check-row" style="font-size:11px; color:#cbd5e1;">
            <input type="checkbox" data-in="refine_lock_seed" checked />
            <span>🔒 应用精修时同步锁定画布随机种子（保持构图不变，专注对比画风提升）</span>
          </label>
          <button class="rsl-btn rsl-btn-accent" data-act="refine-apply">⚡ 一键应用精修方案（调权重 + 改提示词 + 写画布）</button>
        </div>
      </div>
    </details>
  `;

  container.appendChild(root);

  const $ = (sel) => root.querySelector(sel);

  function showToast(role, text, kind = "info") {
    const el = $(`[data-role="${role}"]`);
    if (!el) return;
    el.className = `rsl-toast rsl-toast-${kind}`;
    el.textContent = text;
    el.classList.remove("rsl-hidden");
  }

  function recordAndFormatTokens(usage) {
    if (!usage || !Number(usage.total_tokens || 0)) return "";
    const tot = Number(usage.total_tokens || 0);
    const pt = Number(usage.prompt_tokens || 0);
    const ct = Number(usage.completion_tokens || 0);
    const rt = Number(usage.reasoning_tokens || 0);
    state.sessionTokens += tot;
    const tb = $('[data-role="token-bar"]');
    if (tb) {
      tb.textContent = `📊 本次 ${tot.toLocaleString()} Tokens（入 ${pt.toLocaleString()} / 出 ${ct.toLocaleString()}${rt ? ` · 思考 ${rt.toLocaleString()}` : ""}）｜累计 ${state.sessionTokens.toLocaleString()}`;
      tb.classList.remove("rsl-hidden");
    }
    return `（${tot.toLocaleString()} Tokens）`;
  }

  function saveAspectPrefs() {
    try {
      localStorage.setItem("rsl_ar_tier", state.arTier);
      localStorage.setItem("rsl_ar_w", String(state.arWidth));
      localStorage.setItem("rsl_ar_h", String(state.arHeight));
      localStorage.setItem("rsl_ar_auto_sync", state.arAutoSync ? "1" : "0");
    } catch {}
  }

  function updateCanvasResolutionBadge() {
    const el = $('[data-role="ar-canvas-node"]');
    if (!el) return;
    const found = findPrimaryResolutionTarget();
    if (found.ok) {
      const cw = Math.round(Number(found.wTarget.widget.value) || 0);
      const ch = Math.round(Number(found.hTarget.widget.value) || 0);
      const name = found.node.title || found.node.type;
      el.style.color = "#6ee7b7";
      el.textContent = `🟢 ${name} (${cw}×${ch})`;
      el.title = `已检测到画布分辨率节点：${name} (${found.node.type})，当前 ${cw}×${ch}`;
    } else {
      el.style.color = "#94a3b8";
      el.textContent = "⚪ 未检测到分辨率节点";
      el.title = found.message || "打开含 EmptyLatentImage 的工作流后自动联动";
    }
  }

  function renderAspectRatioGrid() {
    const grid = $('[data-role="ar-grid"]');
    if (!grid) return;
    grid.innerHTML = ASPECT_RATIO_PRESETS.map((p) => {
      const [w, h] = p.sizes[state.arTier] || p.sizes["1k"];
      const active = state.arId === p.id;
      const scale = Math.min(24 / p.rw, 20 / p.rh);
      const fw = Math.max(8, Math.round(p.rw * scale));
      const fh = Math.max(7, Math.round(p.rh * scale));
      return `
        <button type="button" class="rsl-ar-tile ${active ? "active" : ""}" data-act="ar-pick" data-arid="${p.id}" title="${p.label} ${p.tag}（${w}×${h}）">
          <div class="rsl-ar-frame-wrap">
            <div class="rsl-ar-frame" style="width:${fw}px; height:${fh}px;"></div>
          </div>
          <div class="rsl-ar-label">${p.label} <span style="font-weight:400; font-size:10px; opacity:0.85;">${p.tag}</span></div>
          <div class="rsl-ar-sub">${w}×${h}</div>
        </button>
      `;
    }).join("");

    root.querySelectorAll('[data-act="ar-tier"]').forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-tier") === state.arTier);
    });

    const wIn = $('[data-in="ar_width"]');
    const hIn = $('[data-in="ar_height"]');
    if (wIn) wIn.value = String(state.arWidth);
    if (hIn) hIn.value = String(state.arHeight);
    const syncCb = $('[data-in="ar_auto_sync"]');
    if (syncCb) syncCb.checked = state.arAutoSync;

    const topPill = $('[data-role="ar-top-pill"]');
    if (topPill) {
      const ratioTxt = state.arId && state.arId !== "custom" ? `${state.arId} · ` : "";
      topPill.textContent = `📐 ${ratioTxt}${state.arWidth}×${state.arHeight}`;
    }
    updateCanvasResolutionBadge();
  }

  function setAspectDimensions(w, h, arId = "", syncNow = false, silentNoCanvas = false) {
    const cw = Math.max(256, Math.min(4096, Math.round((Number(w) || 1024) / 8) * 8));
    const ch = Math.max(256, Math.min(4096, Math.round((Number(h) || 1024) / 8) * 8));
    state.arWidth = cw;
    state.arHeight = ch;
    if (arId) {
      state.arId = arId;
    } else {
      const cl = findClosestRatioPreset(cw, ch);
      state.arId = cl.exactish ? cl.preset.id : "custom";
    }
    saveAspectPrefs();
    let savedScrollTop = 0;
  root.addEventListener("scroll", () => { savedScrollTop = root.scrollTop; }, { passive: true });
  _persistedSidebarInstance = {
    root,
    onReattach() {
      requestAnimationFrame(() => {
        root.scrollTop = savedScrollTop;
        updateCanvasResolutionBadge();
        const ub = $('[data-role="sidebar-undo-btn"]');
        if (ub) ub.disabled = !hasCanvasUndo();
      });
    },
  };

  renderAspectRatioGrid();

    if (syncNow) {
      const r = applyResolutionToCanvas(cw, ch);
      updateCanvasResolutionBadge();
      if (r.ok) {
        showToast("ar-msg", r.message, "ok");
      } else if (!silentNoCanvas) {
        showToast("ar-msg", r.message, "info");
      }
    }
  }

  function renderCoveragePolicyUI(livePolicy = null) {
    const isAuto = state.covMode !== "manual";
    root.querySelectorAll('[data-act="cov-mode"]').forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-cmode") === (isAuto ? "auto" : "manual"));
    });
    const autoHint = $('[data-role="cov-auto-hint"]');
    const manualBox = $('[data-role="cov-manual-box"]');
    if (autoHint) {
      autoHint.classList.toggle("rsl-hidden", !isAuto);
      if (isAuto && livePolicy && livePolicy.reason) {
        autoHint.style.color = livePolicy.passed ? "#6ee7b7" : "#fcd34d";
        autoHint.textContent = `🤖 ${livePolicy.reason}`;
      } else if (isAuto && !livePolicy) {
        autoHint.style.color = "#94a3b8";
        autoHint.textContent = "🤖 智能动态评估：按库容、多层命中与画风缺口自动升降（50%–85%），不因死卡 60% 错过更优模型";
      }
    }
    if (manualBox) {
      manualBox.classList.toggle("rsl-hidden", isAuto);
      const sl = $('[data-in="cov_threshold"]');
      const vl = $('[data-role="cov-threshold-val"]');
      if (sl) sl.value = String(state.covThreshold);
      if (vl) vl.textContent = `${state.covThreshold}%`;
      manualBox.querySelectorAll('[data-act="cov-preset"]').forEach((p) => {
        p.classList.toggle("on", Number(p.getAttribute("data-cval")) === state.covThreshold);
      });
    }
  }

  function saveCoveragePolicyPrefs() {
    try {
      localStorage.setItem("rsl_cov_mode", state.covMode);
      localStorage.setItem("rsl_cov_threshold", String(state.covThreshold));
    } catch {}
  }

  function renderFramingChips() {
    const bar = $('[data-role="framing-chips-bar"]');
    if (!bar) return;
    bar.innerHTML = QUICK_FRAMING_CHIPS.map((c) => {
      const on = state.activeFramingIds.includes(c.id);
      return `<button type="button" class="rsl-shot-chip ${on ? "on" : ""}" data-act="toggle-framing" data-fid="${c.id}" title="${escapeHtml(c.promptHint)}">${c.label}</button>`;
    }).join("");
  }

  function buildCombinedPromptInstruction() {
    const manual = ($('[data-pw="instruction"]')?.value || "").trim();
    const chipHints = QUICK_FRAMING_CHIPS
      .filter((c) => state.activeFramingIds.includes(c.id))
      .map((c) => c.promptHint);
    return [manual, ...chipHints].filter(Boolean).join("; ");
  }

  function updateRefImageMetaBar() {
    const bar = $('[data-role="ref-meta-bar"]');
    const txt = $('[data-role="ref-meta-text"]');
    if (!bar || !txt) return;
    if (!state.refNaturalW || !state.refNaturalH) {
      bar.classList.add("rsl-hidden");
      return;
    }
    const [tw, th] = computeAlignedResolution(state.refNaturalW, state.refNaturalH, state.arTier);
    const cl = findClosestRatioPreset(state.refNaturalW, state.refNaturalH);
    const orient = state.refNaturalW > state.refNaturalH ? "横图" : state.refNaturalW < state.refNaturalH ? "竖图" : "方图";
    txt.textContent = `原图 ${state.refNaturalW}×${state.refNaturalH} · 约 ${cl.preset.label} ${orient} → 建议 ${tw}×${th}`;
    bar.classList.remove("rsl-hidden");
  }

  function setReferenceImageFile(file) {
    if (!file || !file.type.startsWith("image/")) return;
    const reader = new FileReader();
    reader.onload = () => {
      state.imageB64 = String(reader.result || "");
      const img = $('[data-role="preview-img"]');
      img.onload = () => {
        state.refNaturalW = img.naturalWidth || 0;
        state.refNaturalH = img.naturalHeight || 0;
        updateRefImageMetaBar();
      };
      img.src = state.imageB64;
      img.classList.remove("rsl-hidden");
      $('[data-role="drop-hint"]').classList.add("rsl-hidden");
      const refThumb = $('[data-role="refine-ref-img"]');
      if (refThumb) {
        refThumb.src = state.imageB64;
        refThumb.classList.remove("rsl-hidden");
        $('[data-role="refine-ref-hint"]')?.classList.add("rsl-hidden");
      }
    };
    reader.readAsDataURL(file);
  }

  function setMiniSlotImage(slot, fileOrDataUrl) {
    const applyDataUrl = (dataUrl) => {
      if (slot === "dir_b") {
        state.dirCompB64 = dataUrl;
        const img = $('[data-role="dir-b-img"]');
        img.onload = () => {
          state.dirCompW = img.naturalWidth || 0;
          state.dirCompH = img.naturalHeight || 0;
        };
        img.src = dataUrl;
        img.classList.remove("rsl-hidden");
        $('[data-role="dir-b-hint"]')?.classList.add("rsl-hidden");
        $('[data-act="dir-clear-b"]')?.classList.remove("rsl-hidden");
      } else if (slot === "dir_c") {
        state.dirCharB64 = dataUrl;
        const img = $('[data-role="dir-c-img"]');
        img.src = dataUrl;
        img.classList.remove("rsl-hidden");
        $('[data-role="dir-c-hint"]')?.classList.add("rsl-hidden");
        $('[data-act="dir-clear-c"]')?.classList.remove("rsl-hidden");
      } else if (slot === "refine_gen") {
        state.refineGenB64 = dataUrl;
        const img = $('[data-role="refine-gen-img"]');
        img.src = dataUrl;
        img.classList.remove("rsl-hidden");
        $('[data-role="refine-gen-hint"]')?.classList.add("rsl-hidden");
      }
    };
    if (typeof fileOrDataUrl === "string") {
      applyDataUrl(fileOrDataUrl);
      return;
    }
    if (!fileOrDataUrl || !fileOrDataUrl.type?.startsWith("image/")) return;
    const reader = new FileReader();
    reader.onload = () => applyDataUrl(String(reader.result || ""));
    reader.readAsDataURL(fileOrDataUrl);
  }

  function clearMiniSlotImage(slot) {
    if (slot === "dir_b") {
      state.dirCompB64 = "";
      state.dirCompW = 0;
      state.dirCompH = 0;
      $('[data-role="dir-b-img"]')?.classList.add("rsl-hidden");
      $('[data-role="dir-b-hint"]')?.classList.remove("rsl-hidden");
      $('[data-act="dir-clear-b"]')?.classList.add("rsl-hidden");
    } else if (slot === "dir_c") {
      state.dirCharB64 = "";
      $('[data-role="dir-c-img"]')?.classList.add("rsl-hidden");
      $('[data-role="dir-c-hint"]')?.classList.remove("rsl-hidden");
      $('[data-act="dir-clear-c"]')?.classList.add("rsl-hidden");
    } else if (slot === "refine_gen") {
      state.refineGenB64 = "";
      state.refineGenSeed = null;
      $('[data-role="refine-gen-img"]')?.classList.add("rsl-hidden");
      $('[data-role="refine-gen-hint"]')?.classList.remove("rsl-hidden");
      $('[data-role="refine-result"]')?.classList.add("rsl-hidden");
    }
  }

  function getSelectedBaseModelInfo() {
    const bid = ($('[data-in="base_model"]')?.value || "krea2").trim();
    const customName = ($('[data-in="custom_base_model"]')?.value || "").trim();
    const presetsList = state.statusData?.base_model_presets || [];
    const found = presetsList.find((p) => p.id === bid) || DEFAULT_BASE_PRESETS[bid] || DEFAULT_BASE_PRESETS.krea2;
    const displayName = bid === "custom" ? (customName || "自定义底模") : (found.display_name || found.label || bid);
    return { ...found, id: bid, customName, displayName };
  }

  function expectedProfileForBase(bmInfo) {
    const defProf = state.statusData?.defaults?.profile_name || "default_style";
    if (bmInfo.id === "krea2" || bmInfo.id === "all") return defProf;
    if (bmInfo.id === "custom") {
      const slug = (bmInfo.customName || "custom").toLowerCase().replace(/[^a-z0-9\u4e00-\u9fff_-]+/g, "_").replace(/^_+|_+$/g, "") || "custom";
      return `style_custom_${slug.slice(0, 28)}`;
    }
    return `style_${bmInfo.id}`;
  }

  function syncBaseModelUI(autoSwitchPromptMode = false) {
    const bm = getSelectedBaseModelInfo();
    const isNai = bm.mode === "nai_prompt";
    const isCustom = bm.id === "custom";

    const customIn = $('[data-in="custom_base_model"]');
    if (customIn) customIn.classList.toggle("rsl-hidden", !isCustom);

    const slotWrap = $('[data-role="slot-toggle-wrap"]');
    if (slotWrap) slotWrap.classList.toggle("rsl-hidden", isNai);
    const covWrap = $('[data-role="cov-policy-wrap"]');
    if (covWrap) covWrap.classList.toggle("rsl-hidden", isNai);

    const charLbl = $('[data-role="char-toggle-label"]');
    if (charLbl) charLbl.textContent = isNai ? "识别角色标签" : "识别角色 LoRA";

    const matchBtn = $('[data-role="match-btn"]');
    if (matchBtn) {
      matchBtn.textContent = isNai
        ? "✨ 生成 NAI 画师串与角色配方"
        : `✨ 开始识别画风与角色（${bm.displayName}）`;
    }

    const naiPill = $('[data-role="nai-pill"]');
    if (naiPill) naiPill.classList.toggle("rsl-hidden", !isNai);

    const catPill = $('[data-role="catalog-pill"]');
    if (catPill) {
      const linked = Boolean(state.statusData?.catalog_linkage?.linked);
      if (linked && bm.enable_krea2_catalog) {
        catPill.classList.remove("rsl-hidden");
        catPill.textContent = `🔗 图鉴联动 (${state.statusData.catalog_linkage.entries})`;
      } else {
        catPill.classList.add("rsl-hidden");
      }
    }

    if (autoSwitchPromptMode) {
      const pwSel = $('[data-pw="style_mode"]');
      if (pwSel && bm.default_prompt_mode) {
        pwSel.value = bm.default_prompt_mode;
      }
    }

    const summaryEl = $('[data-role="profile-summary"]');
    const enrichBtn = $('[data-role="enrich-btn"]');
    if (summaryEl) {
      if (isNai) {
        summaryEl.textContent = "免本地 LoRA";
        if (enrichBtn) enrichBtn.classList.add("rsl-hidden");
      } else {
        if (enrichBtn) enrichBtn.classList.remove("rsl-hidden");
        const profiles = state.statusData?.profiles || [];
        const manualProf = ($('[data-in="profile_name"]')?.value || "").trim();
        const targetProf = manualProf || expectedProfileForBase(bm);
        const curProf = profiles.find((p) => p.profile_name === targetProf && (!p.base_model || p.base_model === bm.id));
        summaryEl.textContent = curProf ? `${curProf.count} 款 LoRA` : "首次自动扫库";
        if (enrichBtn) {
          const unnoted = Number(curProf?.unnoted_count || 0);
          enrichBtn.textContent = unnoted > 0 ? `✨ 补档(${unnoted})` : "✨ 补档";
          enrichBtn.style.borderColor = unnoted > 0 ? "rgba(251,191,36,0.5)" : "";
        }
      }
    }
  }

  async function refreshStatus() {
    try {
      const data = await apiGet("/refstyle/status");
      if (!data.ok) return;
      state.statusData = data;
      const vTag = $('[data-role="version-tag"]');
      const backendVer = String(data.version || "").trim();
      const hasMultiBaseBackend = Array.isArray(data.base_model_presets) && data.base_model_presets.length > 0;
      const isStale = !hasMultiBaseBackend || !backendVer || backendVer !== FRONTEND_VERSION;
      state.backendOutdated = isStale;
      const restartBanner = $('[data-role="restart-banner"]');
      if (restartBanner) {
        restartBanner.classList.toggle("rsl-hidden", !isStale);
        if (isStale) {
          restartBanner.innerHTML = `⚠️ <b>检测到 ComfyUI 后台尚未重启！</b><br/>前端已更新至 <code>v${FRONTEND_VERSION}</code>，但后台仍在运行旧版（<code>${escapeHtml(backendVer ? "v" + backendVer : "旧版无底模隔离")}</code>），此时切换 MOSS / NAI 等底模会被旧后台忽略。请<b>彻底关闭并重启 ComfyUI</b> 后再强刷页面。`;
        }
      }
      if (vTag) {
        vTag.textContent = isStale ? `v${FRONTEND_VERSION} (待重启)` : `v${backendVer}`;
        vTag.style.color = isStale ? "#fca5a5" : "#64748b";
      }
      const gCounts = data.gallery_counts || {};
      const gBtn = $('[data-role="gallery-btn"]');
      if (gBtn && Number(gCounts.total_count || 0) > 0) {
        gBtn.textContent = `🏛️ 走廊(${gCounts.total_count})`;
      }
      const bCounts = data.builtin_character_counts || {};
      const bTot = Number(bCounts.total || data.builtin_character_count || 0);
      const bHigh = Number(bCounts.high || 0);
      const bMed = Number(bCounts.medium || 0);
      const bSum = $('[data-role="builtin-picker-summary"]');
      if (bSum && bTot > 0) {
        bSum.textContent = bMed > 0
          ? `▸ 浏览内置角色库（🟢 高度 ${bHigh} / 🟡 中度 ${bMed} · 其余直出 C 站）`
          : `▸ 浏览内置角色库（${bTot} 位 · 免 LoRA 速选）`;
      }

      const pPill = $('[data-role="provider-pill"]');
      const guideBanner = $('[data-role="api-guide-banner"]');
      const ps = data.provider_status || {};
      const tmLabel = ps.thinking_mode === "high" ? "高度思考" : ps.thinking_mode === "low" ? "轻度思考" : "极速";
      if (ps.ready) {
        pPill.className = "rsl-pill rsl-pill-ok";
        pPill.textContent = `● ${ps.model || ps.active_provider} · ${tmLabel}`;
        guideBanner?.classList.add("rsl-hidden");
      } else {
        pPill.className = "rsl-pill rsl-pill-warn";
        pPill.textContent = "⚠️ 未配置 API · 点此设置";
        guideBanner?.classList.remove("rsl-hidden");
      }

      if (!state.baseModelInitialized) {
        state.baseModelInitialized = true;
        let savedBm = "";
        let savedCustom = "";
        try {
          savedBm = localStorage.getItem("rsl_base_model") || "";
          savedCustom = localStorage.getItem("rsl_custom_base_model") || "";
        } catch {}
        const initBm = savedBm || data.defaults?.base_model || "krea2";
        const bmSel = $('[data-in="base_model"]');
        if (bmSel && [...bmSel.options].some((o) => o.value === initBm)) {
          bmSel.value = initBm;
        }
        const customIn = $('[data-in="custom_base_model"]');
        if (customIn && (savedCustom || data.defaults?.custom_base_model)) {
          customIn.value = savedCustom || data.defaults.custom_base_model;
        }
        syncBaseModelUI(true);
      } else {
        syncBaseModelUI(false);
      }
    } catch (e) {
      showToast("main-msg", `状态读取失败：${e}`, "err");
    }
  }

  async function checkForUpdates(force = false) {
    try {
      const res = await apiGet(force ? "/refstyle/check_update?force=1" : "/refstyle/check_update");
      if (!res?.ok) return;
      if (!res.has_update) {
        if (force) {
          showToast(
            "main-msg",
            res.checked
              ? `✅ 当前已是最新版本 v${res.current_version}（GitHub 最新：v${res.latest_version}）。`
              : "⚠️ 暂时无法连接 GitHub 检查更新，请稍后重试。",
            res.checked ? "ok" : "info"
          );
        }
        return;
      }
      const banner = $('[data-role="update-banner"]');
      const txt = $('[data-role="update-text"]');
      const lnk = $('[data-role="update-link"]');
      if (txt) {
        txt.textContent = `🆕 发现新版本 v${res.latest_version}（当前 v${res.current_version}）`;
        if (res.release_summary) txt.title = res.release_summary;
      }
      if (lnk) {
        const safeUrl = safeHttpUrl(res.release_url);
        lnk.setAttribute("href", safeUrl === "#" ? "https://github.com/xih512750-cmd/ComfyUI-RefStyleLoRA/releases" : res.release_url);
      }
      banner?.classList.remove("rsl-hidden");
    } catch {
      // Silently ignore offline/network errors
    }
  }

  function populateProviderForm(pid) {
    const cfg = state.cachedConfig;
    if (!cfg || !cfg.providers) return;
    const p = cfg.providers[pid] || {};
    $('[data-cfg="protocol"]').value = p.protocol || "openai";
    $('[data-cfg="api_base"]').value = p.api_base || "";
    $('[data-cfg="model"]').value = p.model || "";
    $('[data-cfg="api_key"]').value = "";
    const kState = $('[data-role="vlm-key-state"]');
    kState.textContent = p.has_key ? `（已保存：${p.key_masked}）` : "（未配置）";
  }

  async function openSettings(forceOpen = false) {
    const drawer = $('[data-role="settings-drawer"]');
    if (!forceOpen && !drawer.classList.contains("rsl-hidden")) {
      drawer.classList.add("rsl-hidden");
      return;
    }
    try {
      const res = await apiGet("/refstyle/config");
      if (!res.ok) {
        showToast("main-msg", res.error || "无法读取配置", "err");
        return;
      }
      state.cachedConfig = res.config;
      const cfg = res.config;
      const sel = $('[data-cfg="active_provider"]');
      sel.innerHTML = "";
      for (const [pid, p] of Object.entries(cfg.providers || {})) {
        const opt = document.createElement("option");
        opt.value = pid;
        opt.textContent = p.label || pid;
        sel.appendChild(opt);
      }
      sel.value = cfg.active_provider || "deepseek";
      populateProviderForm(sel.value);
      $('[data-cfg="thinking_mode"]').value = cfg.thinking_mode || "high";
      $('[data-cfg="http_proxy"]').value = cfg.http_proxy || "";
      $('[data-cfg="civitai_api_key"]').value = "";
      $('[data-role="civ-key-state"]').textContent = cfg.civitai_has_key
        ? `（${cfg.civitai_key_masked}）`
        : "（可选）";
      $('[data-cfg="default_lora_subfolder"]').value = cfg.default_lora_subfolder || "";
      $('[data-cfg="default_exclude_subfolders"]').value = cfg.default_exclude_subfolders || "";
      $('[data-role="settings-msg"]').classList.add("rsl-hidden");
      drawer.classList.remove("rsl-hidden");
      if (forceOpen) {
        root.scrollTo({ top: 0, behavior: "smooth" });
        setTimeout(() => $('[data-cfg="api_key"]')?.focus(), 120);
      }
    } catch (e) {
      showToast("main-msg", `读取设置失败：${e}`, "err");
    }
  }

  async function ensureApiReadyOrPrompt(toastRole = "main-msg") {
    const ps = state.statusData?.provider_status || {};
    if (ps.ready) return true;
    showToast(
      toastRole,
      "🔑 请先接入视觉模型 API（已自动为你打开设置，推荐填入 DeepSeek / Gemini 等在线视觉 API）！",
      "err"
    );
    await openSettings(true);
    showToast("settings-msg", "👇 请选择服务商并粘贴你的 API Key，点「🔌 测试识图」后「💾 安全保存」即可开始使用。", "info");
    return false;
  }

  function renderBuiltinPickerGrid() {
    const cat = state.builtinCatalog;
    const fidBar = $('[data-role="builtin-fidelity-bar"]');
    const bar = $('[data-role="builtin-franchise-bar"]');
    const grid = $('[data-role="builtin-char-grid"]');
    if (!cat || !bar || !grid) return;

    if (fidBar) {
      const tiers = [
        ["all", `全部 (${cat.total || 0})`],
        ["high", `🟢 高度还原 (${cat.high_count || 0})`],
        ["medium", `🟡 中度还原 (${cat.medium_count || 0})`],
      ];
      fidBar.innerHTML = tiers
        .map(
          ([k, lbl]) =>
            `<button type="button" class="rsl-chip ${state.builtinFidelityFilter === k ? "on" : ""}" data-act="builtin-fidelity" data-fidelity="${k}">${lbl}</button>`
        )
        .join("");
    }

    const franchises = ["全部", ...(cat.franchises || [])];
    bar.innerHTML = franchises
      .map(
        (fr) =>
          `<button type="button" class="rsl-chip ${state.builtinFranchiseFilter === fr ? "on" : ""}" data-act="builtin-franchise" data-franchise="${escapeHtml(fr)}">${escapeHtml(fr)}</button>`
      )
      .join("");

    const kw = ($('[data-in="builtin_char_filter"]')?.value || "").trim().toLowerCase();
    const filtered = (cat.items || []).filter((it) => {
      if (state.builtinFidelityFilter !== "all" && (it.fidelity || "high") !== state.builtinFidelityFilter) {
        return false;
      }
      const grp = it.group || it.franchise_zh;
      if (state.builtinFranchiseFilter !== "全部" && grp !== state.builtinFranchiseFilter) {
        return false;
      }
      if (!kw) return true;
      const hay = [it.name_zh, it.name_en, it.franchise_zh, it.franchise_en, ...(it.aliases || [])]
        .join(" ")
        .toLowerCase();
      return hay.includes(kw);
    });

    if (!filtered.length) {
      grid.innerHTML = `<span style="font-size:11px; color:#94a3b8; padding:4px;">内置角色库（高度/中度）未找到该角色——请在上方输入框点「🔍 查找」直出 C 站下载链！</span>`;
      return;
    }
    grid.innerHTML = filtered
      .map((it) => {
        const isMed = it.fidelity === "medium";
        const dot = isMed ? "🟡" : "🟢";
        const cls = isMed ? "rsl-char-chip tier-medium" : "rsl-char-chip tier-high";
        return `<button type="button" class="${cls}" data-act="pick-builtin-char" data-cid="${escapeHtml(it.id)}" title="[${escapeHtml(it.fidelity_label || "高度还原")}] ${escapeHtml(it.franchise_zh)} · ${escapeHtml(it.hair_eye_lock)}">${dot} ${escapeHtml(it.name_zh)}</button>`;
      })
      .join("");
  }

  async function ensureBuiltinCatalogLoaded() {
    if (state.builtinCatalog) {
      renderBuiltinPickerGrid();
      return;
    }
    const grid = $('[data-role="builtin-char-grid"]');
    if (grid) grid.innerHTML = `<span style="font-size:11px; color:#94a3b8;">加载内置角色库...</span>`;
    try {
      const res = await apiGet("/refstyle/builtin_characters");
      if (res?.ok) {
        state.builtinCatalog = res;
        renderBuiltinPickerGrid();
      }
    } catch {
      if (grid) grid.innerHTML = `<span style="font-size:11px; color:#fda4af;">加载失败，请确认 ComfyUI 已重启。</span>`;
    }
  }

  function renderCharacterMatchCard(cm) {
    const charCard = $('[data-role="character-card"]');
    const charList = $('[data-role="character-list"]');
    const charBadge = $('[data-role="char-badge"]');
    charList.innerHTML = "";
    state.editedCharMatches = [];
    state.editedBuiltinChars = [];
    state.naiCharTags = [];
    charCard.classList.remove("rsl-hidden");
    if (!cm) {
      charBadge.className = "rsl-pill rsl-pill-slot";
      charBadge.textContent = "内置速选";
      return;
    }
    if (cm.ok === false) {
      charBadge.className = "rsl-pill rsl-pill-warn";
      charBadge.textContent = "未执行";
      charList.innerHTML = `<div style="color:#94a3b8; font-size:11.5px;">${escapeHtml(cm.report || "请先配置视觉 API")}</div>`;
    } else if (!cm.has_known_character || !(cm.characters || []).length) {
      charBadge.className = "rsl-pill rsl-pill-slot";
      charBadge.textContent = "原创 / 无IP角色";
      charList.innerHTML = `<div style="color:#94a3b8; font-size:11.5px;">未识别到已知游戏/动漫角色（如需指定可在下方搜索或从内置库点选）。</div>`;
    } else {
      const foundCnt = cm.characters.filter((c) => c.status === "found_local" && c.local_lora).length;
      const builtinCnt = cm.characters.filter((c) => c.status === "builtin_native" && c.builtin_char).length;
      const naiTagCnt = cm.characters.filter((c) => c.status === "nai_tag").length;
      if (naiTagCnt > 0) {
        charBadge.className = "rsl-pill rsl-pill-ok";
        charBadge.textContent = `NAI 标签 ${naiTagCnt} 个`;
      } else if (foundCnt > 0 && builtinCnt > 0) {
        charBadge.className = "rsl-pill rsl-pill-ok";
        charBadge.textContent = `本地 ${foundCnt} · 内置 ${builtinCnt}`;
      } else if (foundCnt > 0) {
        charBadge.className = "rsl-pill rsl-pill-ok";
        charBadge.textContent = `本地 LoRA ${foundCnt} 个`;
      } else if (builtinCnt > 0) {
        charBadge.className = "rsl-pill rsl-pill-ok";
        charBadge.textContent = `✨ 内置强识别 ${builtinCnt} 个`;
      } else {
        charBadge.className = "rsl-pill rsl-pill-warn";
        charBadge.textContent = "未安装 · 已查 C 站";
      }

      for (const ch of cm.characters) {
        const titleStr = [ch.name_zh, ch.name_en].filter(Boolean).join(" / ") || "未知角色";
        const franStr = [ch.franchise_zh, ch.franchise_en].filter(Boolean).join(" · ");
        if (ch.status === "nai_tag") {
          const ntag = String(ch.nai_tag || ch.name_en || "").trim();
          if (ntag && !state.naiCharTags.includes(ntag)) state.naiCharTags.push(ntag);
          const box = document.createElement("div");
          box.style.cssText = "background:#171324; border:1px solid rgba(168,85,247,0.55); border-radius:8px; padding:8px; display:flex; flex-direction:column; gap:5px;";
          box.innerHTML = `
            <div class="rsl-lora-head">
              <span class="rsl-lora-name" style="color:#f9a8d4;">${escapeHtml(titleStr)}</span>
              <span class="rsl-pill rsl-pill-ok">NAI 标签 · ${Number(ch.confidence || 0)}%</span>
            </div>
            <div class="rsl-lora-meta">
              <b>${escapeHtml(franStr || "已知角色")}</b>${ch.reason ? ` · ${escapeHtml(ch.reason)}` : ""}
            </div>
            ${ntag ? `<div style="background:#0d121d; border:1px solid #312e81; border-radius:5px; padding:5px 7px; font-size:11.5px; color:#e9d5ff; user-select:all;">${escapeHtml(ntag)}</div>` : ""}
            ${ntag ? `
              <div class="rsl-btn-row" style="gap:5px;">
                <button class="rsl-btn rsl-btn-sm" data-act="copy-text" data-copy="${escapeHtml(ntag)}">📋 复制角色标签</button>
                <button class="rsl-btn rsl-btn-sm" data-act="append-pw" data-copy="${escapeHtml(ntag)}">+ 插入工坊</button>
              </div>
            ` : ""}
          `;
          charList.appendChild(box);
        } else if (ch.status === "builtin_native" && ch.builtin_char) {
          const bc = ch.builtin_char;
          const bIdx = state.editedBuiltinChars.length;
          const isMed = bc.fidelity === "medium";
          state.editedBuiltinChars.push({
            id: bc.id,
            nameZh: bc.name_zh || ch.name_zh,
            nameEn: bc.name_en || ch.name_en,
            fidelity: bc.fidelity || "high",
            checked: true,
            includeOutfit: true,
            promptWithOutfit: bc.prompt_with_outfit || bc.identity_anchor || "",
            promptIdentityOnly: bc.prompt_identity_only || bc.identity_anchor || "",
          });
          const box = document.createElement("div");
          box.style.cssText = isMed
            ? "background:#1e1910; border:1px solid rgba(251,191,36,0.55); border-radius:8px; padding:8px; display:flex; flex-direction:column; gap:6px;"
            : "background:#0e1a28; border:1px solid rgba(56,189,248,0.55); border-radius:8px; padding:8px; display:flex; flex-direction:column; gap:6px;";
          const forceQuery = bc.name_en || bc.name_zh || ch.name_zh;
          const pillCls = isMed ? "rsl-pill rsl-pill-warn" : "rsl-pill rsl-pill-ok";
          const pillTxt = isMed ? "🟡 中度还原 · 可选 LoRA" : "🟢 高度还原 · 免 LoRA";
          const nameColor = isMed ? "#fde68a" : "#7dd3fc";
          const boxBorder = isMed ? "#4d3a15" : "#1e3a5f";
          const boxTextColor = isMed ? "#fef3c7" : "#bae6fd";
          box.innerHTML = `
            <div class="rsl-lora-head">
              <label class="rsl-check-row" style="gap:5px;">
                <input type="checkbox" data-bcheck="${bIdx}" checked />
                <span class="rsl-lora-name" style="color:${nameColor};">${escapeHtml(titleStr)}</span>
              </label>
              <span class="${pillCls}">${pillTxt}</span>
            </div>
            <div class="rsl-lora-meta">
              <b style="color:${boxTextColor};">${escapeHtml(franStr || "内置角色")}</b> · ${escapeHtml(bc.hair_eye_lock || "")}
            </div>
            <label class="rsl-check-row" style="font-size:11px; color:#cbd5e1;">
              <input type="checkbox" data-boutfit="${bIdx}" checked />
              <span>附带原作服装（取消勾选则仅保留脸/发/瞳特征，方便自由换装）</span>
            </label>
            <div data-bprompt="${bIdx}" style="background:#09101a; border:1px solid ${boxBorder}; border-radius:6px; padding:6px 7px; font-size:11px; color:${boxTextColor}; line-height:1.4; word-break:break-word; user-select:all;">${escapeHtml(bc.prompt_with_outfit || bc.identity_anchor || "")}</div>
            <div class="rsl-btn-row" style="gap:5px;">
              <button class="rsl-btn rsl-btn-sm" data-act="builtin-copy" data-bidx="${bIdx}">📋 复制角色词</button>
              <button class="rsl-btn rsl-btn-sm" data-act="builtin-to-pw" data-bidx="${bIdx}">+ 插入工坊</button>
              <button class="rsl-btn rsl-btn-sm" style="${isMed ? "border-color:rgba(251,191,36,0.55); color:#fde68a;" : ""}" data-act="char-force-civitai" data-query="${escapeHtml(forceQuery)}" title="去 C 站严格搜索适配当前底模的专用角色 LoRA 直链">🌐 ${isMed ? "搜 C 站 LoRA 增强" : "搜 C 站 LoRA"}</button>
            </div>
          `;
          box.querySelector(`[data-bcheck="${bIdx}"]`).addEventListener("change", (ev) => {
            state.editedBuiltinChars[bIdx].checked = ev.target.checked;
          });
          box.querySelector(`[data-boutfit="${bIdx}"]`).addEventListener("change", (ev) => {
            const on = ev.target.checked;
            state.editedBuiltinChars[bIdx].includeOutfit = on;
            const pEl = box.querySelector(`[data-bprompt="${bIdx}"]`);
            if (pEl) {
              pEl.textContent = on
                ? state.editedBuiltinChars[bIdx].promptWithOutfit
                : state.editedBuiltinChars[bIdx].promptIdentityOnly;
            }
          });
          charList.appendChild(box);
        } else if (ch.status === "found_local" && ch.local_lora) {
          const loc = ch.local_lora;
          const cIdx = state.editedCharMatches.length;
          state.editedCharMatches.push({
            ...loc,
            display_name: `${titleStr} (${loc.filename})`,
            slot: "character",
            slot_label: `角色·${ch.franchise_zh || loc.folder_tag || "本地"}`,
            checked: true,
          });
          const row = document.createElement("div");
          row.className = "rsl-lora-item";
          row.style.borderColor = "rgba(236, 72, 153, 0.55)";
          const thumbUrl = loc.preview_path
            ? buildApiUrl(`/refstyle/preview?path=${encodeURIComponent(loc.preview_path)}`)
            : "";
          const trigText = (loc.triggers || []).join(", ");
          row.innerHTML = `
            ${thumbUrl
              ? `<img class="rsl-lora-thumb" src="${escapeHtml(thumbUrl)}" alt="" />`
              : `<div class="rsl-lora-thumb" style="color:#f472b6;">👤</div>`}
            <div>
              <div class="rsl-lora-head">
                <label class="rsl-check-row" style="gap:5px;">
                  <input type="checkbox" data-ccheck="${cIdx}" checked />
                  <span class="rsl-lora-name">${escapeHtml(titleStr)}</span>
                </label>
                <span class="rsl-pill rsl-pill-ok">本地 · ${Number(ch.confidence || 0)}%</span>
              </div>
              <div class="rsl-lora-meta">
                <b style="color:#f9a8d4;">${escapeHtml(franStr || "本地角色")}</b> · <code>${escapeHtml(loc.filename)}</code>
                ${trigText ? `<br/>触发词: <span style="color:#93c5fd;">${escapeHtml(trigText)}</span>` : ""}
              </div>
              <div class="rsl-slider-row">
                <span style="font-size:11px; color:#94a3b8;">权重</span>
                <input type="range" min="0.20" max="1.20" step="0.05" value="${Number(loc.strength_model || 0.85).toFixed(2)}" data-cslider="${cIdx}" />
                <span class="rsl-slider-val" data-cval="${cIdx}">${Number(loc.strength_model || 0.85).toFixed(2)}</span>
              </div>
            </div>
          `;
          row.querySelector(`[data-ccheck="${cIdx}"]`).addEventListener("change", (ev) => {
            state.editedCharMatches[cIdx].checked = ev.target.checked;
          });
          row.querySelector(`[data-cslider="${cIdx}"]`).addEventListener("input", (ev) => {
            const v = Number(ev.target.value);
            state.editedCharMatches[cIdx].strength_model = v;
            state.editedCharMatches[cIdx].strength_clip = v;
            row.querySelector(`[data-cval="${cIdx}"]`).textContent = v.toFixed(2);
          });
          charList.appendChild(row);
        } else {
          const box = document.createElement("div");
          box.style.cssText = "background:#171324; border:1px solid rgba(168,85,247,0.55); border-radius:8px; padding:8px; display:flex; flex-direction:column; gap:6px;";
          const links = ch.search_links || {};
          let dlHtml = "";
          for (const d of ch.civitai_downloads || []) {
            const tw = (d.trained_words || []).join(", ");
            const prevSrc = String(d.preview_b64 || "").startsWith("data:image/") ? escapeHtml(d.preview_b64) : "";
            const vidKey = `char:${d.version_id || d.model_id || d.name}`;
            state.civitaiInstallItems[vidKey] = { ...d, category: "character" };
            dlHtml += `
              <div class="rsl-lora-item" style="background:#0f131f;">
                ${prevSrc
                  ? `<img class="rsl-lora-thumb" src="${prevSrc}" alt="" />`
                  : `<div class="rsl-lora-thumb" style="color:#c084fc;">⬇</div>`}
                <div>
                  <div class="rsl-lora-name">${escapeHtml(d.name)}</div>
                  <div class="rsl-lora-meta">
                    <b style="color:#fcd34d;">${escapeHtml(d.base_model)}</b> · ${escapeHtml(d.size_mb)}MB · 下载 ${escapeHtml(d.downloads)}
                    ${tw ? `<br/>触发词: <span style="color:#93c5fd;">${escapeHtml(tw)}</span>` : ""}
                  </div>
                  <div class="rsl-btn-row" style="margin-top:4px; gap:6px;">
                    <button type="button" class="rsl-btn rsl-btn-sm rsl-btn-install" data-act="civitai-install" data-vidkey="${escapeHtml(vidKey)}" title="直接下载 .safetensors + 封面 + .civitai.info 到本地角色目录并立即可挂载">⬇️ 一键安装入库</button>
                    <a class="rsl-link" href="${safeHttpUrl(d.civitai_url)}" target="_blank" rel="noopener noreferrer">原页 ↗</a>
                    <a class="rsl-link" style="color:#94a3b8;" href="${safeHttpUrl(d.download_url)}" target="_blank" rel="noopener noreferrer">浏览器下载 ↓</a>
                  </div>
                </div>
              </div>
            `;
          }
          box.innerHTML = `
            <div class="rsl-lora-head">
              <span class="rsl-lora-name" style="color:#f9a8d4;">${escapeHtml(titleStr)}</span>
              <span class="rsl-pill rsl-pill-warn">未安装 · ${Number(ch.confidence || 0)}%</span>
            </div>
            <div class="rsl-lora-meta">
              <b>${escapeHtml(franStr || "未知作品")}</b>${ch.civitai_note ? ` · ${escapeHtml(ch.civitai_note)}` : ""}
            </div>
            ${dlHtml}
            <div class="rsl-btn-row">
              ${links.civitai_search ? `<a class="rsl-btn rsl-btn-sm rsl-link" href="${safeHttpUrl(links.civitai_search)}" target="_blank" rel="noopener noreferrer">🔍 Civitai ↗</a>` : ""}
              ${links.huggingface_search ? `<a class="rsl-btn rsl-btn-sm rsl-link" href="${safeHttpUrl(links.huggingface_search)}" target="_blank" rel="noopener noreferrer">🤗 HuggingFace ↗</a>` : ""}
              ${links.liblib_search ? `<a class="rsl-btn rsl-btn-sm rsl-link" href="${safeHttpUrl(links.liblib_search)}" target="_blank" rel="noopener noreferrer">🔍 Liblib ↗</a>` : ""}
            </div>
          `;
          charList.appendChild(box);
        }
      }
    }
    charCard.classList.remove("rsl-hidden");
  }

  function renderEditableStyleMatchesList(baseLabel = "") {
    const card = $('[data-role="results-card"]');
    const list = $('[data-role="matches-list"]');
    if (!list) return;
    list.innerHTML = "";
    if (!state.editedMatches.length) {
      list.innerHTML = `<div style="color:#94a3b8; font-size:11.5px;">本地暂未检测到匹配的 ${escapeHtml(baseLabel || "")} 画风 LoRA（已自动隔离其他底模防串库；可点下方 C 站卡片「⬇️ 一键安装入库」自动下载并 AI 补档）。</div>`;
    } else {
      state.editedMatches.forEach((m, idx) => {
        const row = document.createElement("div");
        row.className = "rsl-lora-item";
        const thumbUrl = m.preview_path
          ? buildApiUrl(`/refstyle/preview?path=${encodeURIComponent(m.preview_path)}`)
          : "";
        const origModel = Number(m.strength_model || 0);
        const origClip = Number(m.strength_clip || 0);
        const clipRatio = origModel > 1e-4 ? origClip / origModel : 0.6;
        const trigText = (m.triggers || []).join(", ");
        row.innerHTML = `
          ${thumbUrl
            ? `<img class="rsl-lora-thumb" src="${escapeHtml(thumbUrl)}" alt="" />`
            : `<div class="rsl-lora-thumb" title="无封面图（裸文件直连）">🎨</div>`}
          <div>
            <div class="rsl-lora-head">
              <label class="rsl-check-row" style="gap:5px;">
                <input type="checkbox" data-mcheck="${idx}" ${m.checked !== false ? "checked" : ""} />
                <span class="rsl-lora-name">${escapeHtml(m.display_name || m.filename)}</span>
                ${m.recalled_from_civitai ? `<span class="rsl-pill rsl-pill-ok" style="font-size:9.5px; padding:1px 5px;">♻️ 本地自动召回</span>` : ""}
              </label>
              <span class="rsl-pill rsl-pill-slot">${escapeHtml(m.slot_label || m.slot || "画风")}</span>
            </div>
            <div class="rsl-lora-meta">
              ${m.vlm_reason ? `${escapeHtml(m.vlm_reason)}` : ""}
              ${trigText ? `${m.vlm_reason ? "<br/>" : ""}触发词: <span style="color:#93c5fd;">${escapeHtml(trigText)}</span>` : ""}
            </div>
            <div class="rsl-slider-row">
              <span style="font-size:11px; color:#94a3b8;">权重</span>
              <input type="range" min="0.05" max="1.50" step="0.05" value="${Number(m.strength_model || 0.5).toFixed(2)}" data-mslider="${idx}" />
              <span class="rsl-slider-val" data-mval="${idx}">${Number(m.strength_model || 0.5).toFixed(2)}</span>
            </div>
          </div>
        `;
        row.querySelector(`[data-mcheck="${idx}"]`).addEventListener("change", (ev) => {
          state.editedMatches[idx].checked = ev.target.checked;
        });
        row.querySelector(`[data-mslider="${idx}"]`).addEventListener("input", (ev) => {
          const v = Number(ev.target.value);
          state.editedMatches[idx].strength_model = v;
          state.editedMatches[idx].strength_clip = Number((v * clipRatio).toFixed(2));
          row.querySelector(`[data-mval="${idx}"]`).textContent = v.toFixed(2);
        });
        list.appendChild(row);
      });
    }
    if (card) card.classList.remove("rsl-hidden");
  }

  function renderMatchResults(data) {
    const card = $('[data-role="results-card"]');
    const naiCard = $('[data-role="nai-card"]');
    state.lastResult = data;
    state.lastNaiRecipe = data.nai_recipe || null;
    state.editedMatches = (data.matches || []).map((m) => ({ ...m, checked: true }));
    if (data.character_match !== undefined) {
      renderCharacterMatchCard(data.character_match);
    }

    // 6-Dimension Visual Style Breakdown
    const anaCard = $('[data-role="analysis-card"]');
    const anaBody = $('[data-role="analysis-body"]');
    const ana = data.style_analysis || {};
    const anaDims = [
      ["lighting", "光影"],
      ["color", "色彩"],
      ["brushwork", "笔触"],
      ["style", "画风"],
      ["shadows", "阴影"],
      ["texture", "材质"],
    ].filter(([k]) => ana[k]);
    if (anaDims.length > 0) {
      anaBody.innerHTML = anaDims
        .map(([k, lbl]) => `<div><b style="color:#93c5fd;">${lbl}：</b>${escapeHtml(ana[k])}</div>`)
        .join("");
      anaCard.classList.remove("rsl-hidden");
    } else {
      anaCard.classList.add("rsl-hidden");
    }

    // NAI (NovelAI V4/V4.5) Direct Artist-String Card
    const isNaiMode = data.base_model_mode === "nai_prompt" || Boolean(data.nai_recipe);
    if (isNaiMode && data.nai_recipe) {
      const nr = data.nai_recipe;
      $('[data-role="nai-artist-box"]').textContent = nr.artist_string || "(无)";
      $('[data-role="nai-style-box"]').textContent = nr.style_tags || "(无)";
      $('[data-role="nai-neg-box"]').textContent = nr.negative_tags || "";
      const bdEl = $('[data-role="nai-breakdown"]');
      bdEl.innerHTML = (nr.artist_breakdown || [])
        .map((b) => `<div><code style="color:#e9d5ff;">${escapeHtml(b.syntax || b.artist)}</code>${b.role ? ` — ${escapeHtml(b.role)}` : ""}</div>`)
        .join("");
      naiCard.classList.remove("rsl-hidden");
      card.classList.add("rsl-hidden");
    } else {
      naiCard.classList.add("rsl-hidden");
      const cov = Number(data.local_coverage || Math.round(Number(data.fit_score || 0) * 100));
      const pol = data.coverage_policy || null;
      const effThr = Number(pol?.threshold ?? (state.covMode === "manual" ? state.covThreshold : 65));
      const covPassed = pol ? Boolean(pol.passed) : cov >= effThr;
      if (pol) renderCoveragePolicyUI(pol);
      const badge = $('[data-role="fit-badge"]');
      const baseTag = data.base_model_label ? `${data.base_model_label} · ` : "";
      if (data.metadata_hit) {
        badge.className = "rsl-pill rsl-pill-ok";
        badge.textContent = "⚡ PNG 元数据 100% 还原";
        badge.title = "从原图 ComfyUI PNG 元数据直接还原";
      } else if (state.editedMatches.length) {
        badge.className = `rsl-pill ${covPassed ? "rsl-pill-ok" : "rsl-pill-warn"}`;
        const modeIcon = pol?.mode === "manual" ? "🎛️" : "🤖";
        badge.textContent = `${baseTag}匹配 ${cov}% (${modeIcon}${effThr}%) · ${state.editedMatches.length} 款`;
        badge.title = pol?.reason || `本地覆盖度 ${cov}% vs 门槛 ${effThr}%`;
      } else {
        badge.className = "rsl-pill rsl-pill-warn";
        badge.textContent = `${baseTag}本地暂无匹配`;
        badge.title = pol?.reason || "";
      }
      renderEditableStyleMatchesList(data.base_model_label || "");
    }

    // Civitai / Multi-Platform Online Recommendations Leaderboard Card
    const civCard = $('[data-role="civitai-card"]');
    const civList = $('[data-role="civitai-list"]');
    const civNote = $('[data-role="civitai-note"]');
    const civVerdict = $('[data-role="civitai-verdict"]');
    const civLinks = $('[data-role="civitai-links"]');
    const civTitle = $('[data-role="civitai-title"]');
    const civ = data.civitai || {};
    civList.innerHTML = "";
    civLinks.innerHTML = "";
    const slinks = civ.search_links || {};
    const hasSearchLinks = Boolean(slinks.civitai_search || slinks.huggingface_search || slinks.liblib_search);
    if ((civ.results && civ.results.length > 0) || (civ.triggered && hasSearchLinks)) {
      if (civTitle) {
        const rankSuffix = civ.vlm_ranked ? " · 视觉去噪精选" : "";
        civTitle.textContent = civ.base_model
          ? `🏆 在线画风推荐榜单（${civ.base_model}${rankSuffix}）`
          : `🏆 在线画风推荐榜单${rankSuffix}`;
      }
      if (civVerdict) {
        const sumText = String(civ.replacement_summary || "").trim();
        if (sumText) {
          const tone = ["replace", "add", "keep"].includes(civ.verdict_tone) ? civ.verdict_tone : "keep";
          civVerdict.className = `rsl-civ-verdict tone-${tone}`;
          civVerdict.textContent = sumText;
        } else {
          civVerdict.className = "rsl-civ-verdict rsl-hidden";
          civVerdict.textContent = "";
        }
      }
      const noteParts = [];
      if (civ.recall_note) noteParts.push(civ.recall_note);
      if (civ.platform_note) noteParts.push(civ.platform_note);
      if (civ.style_prompt) noteParts.push(`提取画风词：${civ.style_prompt}`);
      else if (civ.keywords?.length) noteParts.push(`检索关键词：${civ.keywords.join(", ")}`);
      if (civ.elapsed_sec) noteParts.push(`检索耗时 ${civ.elapsed_sec}s`);
      civNote.textContent = noteParts.join("\n");

      const rankMedals = { 1: "🥇 #1", 2: "🥈 #2", 3: "🥉 #3" };
      (civ.results || []).forEach((item, idx) => {
        const crow = document.createElement("div");
        crow.className = "rsl-lora-item";
        const rankNum = Number(item.rank || idx + 1);
        const rankCls = rankNum <= 3 ? `rsl-rank-${rankNum}` : "rsl-rank-n";
        const rankLabel = rankMedals[rankNum] || `#${rankNum}`;
        const scoreVal = Number(item.vlm_fit_score ?? Math.round(Number(item.visual_similarity || 0) * 100));
        const scoreLabel = civ.vlm_ranked ? `视觉 ${scoreVal}分` : `色调 ${scoreVal}%`;
        const recWeight = Number(item.recommended_weight || 0.6);
        const tw = (item.trained_words || []).join(", ");
        const prevSrc = String(item.preview_b64 || "").startsWith("data:image/") ? escapeHtml(item.preview_b64) : "";
        const vidKey = `style:${item.version_id || item.model_id || item.name}`;
        state.civitaiInstallItems[vidKey] = { ...item, category: "style" };
        const isInstalled = Boolean(item.already_installed);
        const act = isInstalled ? "installed_local" : String(item.replacement_action || "keep");

        let decisionBoxHtml = "";
        if (isInstalled) {
          decisionBoxHtml = `<div class="rsl-act-box" style="background:rgba(16,185,129,0.12); border:1px solid rgba(52,211,153,0.35); color:#6ee7b7;"><b>✅ 本地已有</b>${item.auto_recalled ? " · 已自动召回挂载进上方配方" : " · 无需重复下载"}${item.fit_reason ? `<br/>${escapeHtml(item.fit_reason)}` : ""}</div>`;
        } else if (act === "replace" && item.replace_target_name) {
          decisionBoxHtml = `<div class="rsl-act-box rsl-act-replace"><b>🔄 建议替换原有《${escapeHtml(item.replace_target_name)}》</b>${item.replace_reason ? `<br/>${escapeHtml(item.replace_reason)}` : ""}</div>`;
        } else if (act === "add") {
          decisionBoxHtml = `<div class="rsl-act-box rsl-act-add"><b>➕ 建议补缺新增（不替换原有）</b>${item.fit_reason ? `<br/>${escapeHtml(item.fit_reason)}` : ""}</div>`;
        } else {
          decisionBoxHtml = `<div class="rsl-act-box rsl-act-keep"><b>⏸️ 暂不建议更换（原有已够用 / 仅备选）</b>${item.fit_reason ? `<br/>${escapeHtml(item.fit_reason)}` : ""}</div>`;
        }

        let actionBtnHtml = "";
        if (isInstalled) {
          actionBtnHtml = `<span class="rsl-pill rsl-pill-ok" title="本地已安装：${escapeHtml(item.local_rel_path || item.local_display_name || "")}">${item.auto_recalled ? "✅ 已自动召回挂载" : "✅ 本地库已安装"}</span>`;
        } else if (act === "replace" && item.replace_target_name) {
          actionBtnHtml = `<button type="button" class="rsl-btn rsl-btn-sm rsl-btn-install" style="border-color:rgba(251,191,36,0.65); color:#fde68a;" data-act="civitai-install" data-vidkey="${escapeHtml(vidKey)}" title="下载入库后自动取消勾选原本地《${escapeHtml(item.replace_target_name)}》并换上此款">🔄 一键安装并替换原 LoRA</button>`;
        } else if (act === "add") {
          actionBtnHtml = `<button type="button" class="rsl-btn rsl-btn-sm rsl-btn-install" data-act="civitai-install" data-vidkey="${escapeHtml(vidKey)}" title="下载 .safetensors + 封面 + .civitai.info，并自动增量扫库 + AI 补档加入配方">⬇️ 一键安装入库</button>`;
        } else {
          actionBtnHtml = `<button type="button" class="rsl-btn rsl-btn-sm" data-act="civitai-install" data-vidkey="${escapeHtml(vidKey)}" title="原有配方已足够，若仍想尝鲜可点击下载作为备选">⬇️ 仍安装作备选</button>`;
        }

        crow.innerHTML = `
          ${prevSrc ? `<img class="rsl-lora-thumb" src="${prevSrc}" alt="" />` : `<div class="rsl-lora-thumb">🌐</div>`}
          <div>
            <div class="rsl-rank-row">
              <span class="rsl-rank-badge ${rankCls}">${rankLabel}</span>
              <span class="rsl-pill ${scoreVal >= 80 ? "rsl-pill-ok" : scoreVal >= 65 ? "rsl-pill-warn" : ""}" style="padding:1px 6px; font-size:10px;">${scoreLabel}</span>
              <span style="font-size:10.5px; color:#94a3b8;">建议权重 ${recWeight.toFixed(2)}</span>
            </div>
            <div class="rsl-lora-name">${escapeHtml(item.name)}</div>
            <div class="rsl-lora-meta">
              <b style="color:#6ee7b7;">${escapeHtml(item.base_model)}</b> · ${escapeHtml(item.size_mb)}MB · 下载 ${escapeHtml(item.downloads)}
              ${isInstalled && item.local_rel_path ? `<br/><span style="color:#6ee7b7;">本地文件: ${escapeHtml(item.local_rel_path)}</span>` : ""}
              ${tw ? `<br/>触发词: <span style="color:#93c5fd;">${escapeHtml(tw)}</span>` : ""}
            </div>
            ${decisionBoxHtml}
            <div class="rsl-btn-row" style="margin-top:5px; gap:6px;">
              ${actionBtnHtml}
              <a class="rsl-link" href="${safeHttpUrl(item.civitai_url)}" target="_blank" rel="noopener noreferrer">原页 ↗</a>
              ${isInstalled ? "" : `<a class="rsl-link" style="color:#94a3b8;" href="${safeHttpUrl(item.download_url)}" target="_blank" rel="noopener noreferrer">浏览器下载 ↓</a>`}
            </div>
          </div>
        `;
        civList.appendChild(crow);
      });
      if (hasSearchLinks) {
        civLinks.innerHTML = [
          slinks.huggingface_search ? `<a class="rsl-btn rsl-btn-sm rsl-link" href="${safeHttpUrl(slinks.huggingface_search)}" target="_blank" rel="noopener noreferrer">🤗 HuggingFace 搜 LoRA ↗</a>` : "",
          slinks.liblib_search ? `<a class="rsl-btn rsl-btn-sm rsl-link" href="${safeHttpUrl(slinks.liblib_search)}" target="_blank" rel="noopener noreferrer">🔍 LiblibAI 搜中文版 ↗</a>` : "",
          slinks.civitai_search ? `<a class="rsl-btn rsl-btn-sm rsl-link" href="${safeHttpUrl(slinks.civitai_search)}" target="_blank" rel="noopener noreferrer">🔍 Civitai 搜画风 ↗</a>` : "",
        ].filter(Boolean).join("");
      }
      civCard.classList.remove("rsl-hidden");
    } else {
      civCard.classList.add("rsl-hidden");
    }
  }

  function renderRefineResultPanel(res) {
    state.lastRefineResult = res;
    const panel = $('[data-role="refine-result"]');
    const scorePill = $('[data-role="refine-score-pill"]');
    const verdictEl = $('[data-role="refine-verdict"]');
    const diffsEl = $('[data-role="refine-diffs"]');
    const adjsEl = $('[data-role="refine-adjs"]');
    const patchesEl = $('[data-role="refine-patches"]');
    if (!panel) return;

    const sc = Number(res.similarity_score || 0);
    scorePill.textContent = `当前契合度 ${sc}/100`;
    scorePill.className = `rsl-pill ${sc >= 88 ? "rsl-pill-ok" : sc >= 70 ? "rsl-pill-warn" : "rsl-pill-err"}`;
    verdictEl.textContent = res.verdict_summary || "";

    diffsEl.innerHTML = (res.diffs || [])
      .map((d) => {
        const st = String(d.status || "");
        const cls = st.includes("到位") || st.includes("良好")
          ? "rsl-diff-ok"
          : st.includes("偏移") || st.includes("过强")
            ? "rsl-diff-err"
            : "rsl-diff-warn";
        return `<div class="rsl-diff-row"><span class="rsl-diff-tag ${cls}">${escapeHtml(d.dim)}·${escapeHtml(st)}</span><span>${escapeHtml(d.finding)}</span></div>`;
      })
      .join("");

    const adjRows = (res.lora_adjustments || []).map((a) => {
      let badge = "";
      if (a.action === "add") {
        badge = `<span style="color:#6ee7b7; font-weight:700;">+ 新增 ${Number(a.new_weight).toFixed(2)}</span>`;
      } else if (a.action === "remove") {
        badge = `<span style="color:#fca5a5; font-weight:700;">✕ 移除 (原 ${Number(a.old_weight).toFixed(2)})</span>`;
      } else if (a.action === "adjust") {
        const arrow = a.delta > 0 ? "▲" : "▼";
        const col = a.delta > 0 ? "#fde68a" : "#93c5fd";
        badge = `<span style="color:${col}; font-weight:700;">${Number(a.old_weight).toFixed(2)} → ${Number(a.new_weight).toFixed(2)} ${arrow}</span>`;
      } else {
        badge = `<span style="color:#94a3b8;">保持 ${Number(a.new_weight).toFixed(2)}</span>`;
      }
      return `<div class="rsl-adj-item"><b>${escapeHtml(a.display_name || a.filename)}</b> · ${badge}<div style="color:#94a3b8; margin-top:2px;">${escapeHtml(a.reason || "")}</div></div>`;
    });
    adjsEl.innerHTML = adjRows.length
      ? `<div style="font-size:11px; font-weight:600; color:#a5b4fc;">🎛️ LoRA 权重精修建议：</div>${adjRows.join("")}`
      : "";

    const pNotes = res.prompt_patch_notes || [];
    patchesEl.innerHTML = pNotes.length
      ? `<div style="font-weight:600; color:#7dd3fc; margin-bottom:3px;">✍️ 提示词补丁说明：</div>${pNotes.map((x) => `<div>• ${escapeHtml(x)}</div>`).join("")}${res.recommended_next_step ? `<div style="color:#a5b4fc; margin-top:4px;">💡 ${escapeHtml(res.recommended_next_step)}</div>` : ""}`
      : (res.recommended_next_step ? `💡 ${escapeHtml(res.recommended_next_step)}` : "已生成优化后的精修提示词。");

    panel.classList.remove("rsl-hidden");
  }

  async function runCivitaiInstall(btn, vidKey) {
    if (state.backendOutdated) {
      showToast("main-msg", "⚠️ 当前 ComfyUI 后台仍是旧版代码，请先彻底重启 ComfyUI 后再使用一键安装入库！", "err");
      return;
    }
    const item = state.civitaiInstallItems[vidKey];
    if (!item) return;
    const bm = getSelectedBaseModelInfo();
    const vid = Number(item.version_id || 0);
    btn.disabled = true;
    btn.textContent = "⬇️ 连接 C 站...";
    showToast("main-msg", `⬇️ 正在安全下载「${item.name}」到本地 models/loras/ 并自动入库补档...`, "info");

    let pollTimer = null;
    if (vid > 0) {
      pollTimer = setInterval(async () => {
        try {
          const st = await apiGet(`/refstyle/download_status?version_id=${encodeURIComponent(String(vid))}`);
          if (st?.ok && st.found) {
            if (st.status === "downloading") {
              btn.textContent = st.total_mb > 0 ? `⬇️ ${st.percent}% (${st.downloaded_mb}M)` : `⬇️ ${st.downloaded_mb}M...`;
            } else if (st.status === "verifying") {
              btn.textContent = "🔍 校验文件...";
            } else if (st.status === "indexing") {
              btn.textContent = "🔄 增量扫库...";
            } else if (st.status === "enriching") {
              btn.textContent = "✨ AI 补档中...";
            }
          }
        } catch {}
      }, 650);
    }

    try {
      const res = await apiPost("/refstyle/download_lora", {
        download_url: item.download_url || "",
        version_id: vid,
        model_id: Number(item.model_id || 0),
        name: item.name || "",
        filename: item.filename || "",
        civitai_base_model: item.base_model || "",
        trained_words: item.trained_words || [],
        preview_b64: item.preview_b64 || "",
        preview_url: item.best_preview_url || (item.preview_urls || [])[0] || "",
        civitai_url: item.civitai_url || "",
        category: item.category || "style",
        profile_name: $('[data-in="profile_name"]')?.value?.trim() || "",
        base_model: bm.id,
        custom_base_model: bm.customName,
        auto_enrich_note: true,
      });
      if (res.ok && res.installed_lora) {
        const recW = Number(item.recommended_weight);
        const inst = {
          ...res.installed_lora,
          checked: true,
          ...(Number.isFinite(recW) && recW >= 0.15 && recW <= 1.0
            ? { strength_model: Number(recW.toFixed(2)), strength_clip: Number((recW * 0.6).toFixed(2)) }
            : {}),
        };
        let replacedOldName = "";
        if (inst.category === "character") {
          const existsIdx = state.editedCharMatches.findIndex((x) => x.filename === inst.filename);
          if (existsIdx >= 0) state.editedCharMatches[existsIdx] = inst;
          else state.editedCharMatches.push(inst);
        } else {
          // If this leaderboard recommendation explicitly replaces a specific existing local LoRA, uncheck that target cleanly!
          if (item.replacement_action === "replace" && (item.replace_target_filename || item.replace_target_rel_path)) {
            const normP = (s) => String(s || "").replace(/\\/g, "/").toLowerCase();
            const tRel = normP(item.replace_target_rel_path);
            const tFn = String(item.replace_target_filename || "").toLowerCase();
            const oldItem = state.editedMatches.find(
              (m) =>
                (tRel && normP(m.rel_path) === tRel) ||
                (tFn && String(m.filename || "").toLowerCase() === tFn)
            );
            if (oldItem) {
              oldItem.checked = false;
              replacedOldName = oldItem.display_name || oldItem.filename || item.replace_target_name || "";
              oldItem.vlm_reason = `🔄 已由新装《${inst.display_name || inst.filename}》替换（已自动取消勾选）`;
            }
          }
          const existsIdx = state.editedMatches.findIndex((x) => x.filename === inst.filename);
          if (existsIdx >= 0) state.editedMatches[existsIdx] = inst;
          else state.editedMatches.unshift(inst);
          renderEditableStyleMatchesList(bm.displayName);
          const badge = $('[data-role="fit-badge"]');
          if (badge) {
            const activeCnt = state.editedMatches.filter((m) => m.checked).length;
            badge.className = "rsl-pill rsl-pill-ok";
            badge.textContent = replacedOldName
              ? `${bm.displayName} · 已替换并启用 ${activeCnt} 款`
              : `${bm.displayName} · 已含新装 ${activeCnt} 款`;
          }
        }
        btn.textContent = replacedOldName ? "✅ 已安装并替换原 LoRA" : "✅ 已入库并加入配方";
        const tokStr = recordAndFormatTokens(res.token_usage);
        const swapMsg = replacedOldName
          ? `\n🔄 已自动取消勾选原本地《${replacedOldName}》并换上新装《${inst.display_name || inst.filename}》（权重 ${inst.strength_model}），点「⚡ 写入画布」立即生效！`
          : `\n已自动勾选加入当前配方，可直接点「⚡ 写入画布」（若画布原生下拉尚未刷出新文件，可按 R 刷新节点定义）。`;
        showToast("main-msg", `${res.report}${tokStr}${swapMsg}`, "ok");
        await refreshStatus();
      } else {
        btn.disabled = false;
        btn.textContent = "⬇️ 重试安装";
        showToast("main-msg", `❌ 安装失败：${res.error || "未知错误"}`, "err");
      }
    } catch (e) {
      btn.disabled = false;
      btn.textContent = "⬇️ 重试安装";
      showToast("main-msg", `❌ 安装异常：${e}`, "err");
    } finally {
      if (pollTimer) clearInterval(pollTimer);
    }
  }

  async function runDirectorCompose(runStyleMatch, triggerBtn) {
    if (state.backendOutdated) {
      showToast("main-msg", "⚠️ ComfyUI 后台尚未重启（仍是旧版），请先彻底重启 ComfyUI 后再使用多图导演台！", "err");
      return;
    }
    if (!state.imageB64) {
      showToast("main-msg", "请先在上方放入「图 A · 画风参考图」！", "err");
      return;
    }
    if (!(await ensureApiReadyOrPrompt("main-msg"))) return;
    const bm = getSelectedBaseModelInfo();
    if (triggerBtn) triggerBtn.disabled = true;
    showToast(
      "main-msg",
      runStyleMatch
        ? `🎭 导演台正在并发执行：图 A 提取「${bm.displayName}」画风 LoRA + 图 B 解耦构图姿态 + 图 C 锁定角色...`
        : "🎭 导演台正在极速合成多图解耦提示词...",
      "info"
    );
    try {
      const activeBuiltins = getActiveBuiltinCharPrompts().join(", ");
      const res = await apiPost("/refstyle/director_compose", {
        style_image_b64: state.imageB64,
        comp_image_b64: state.dirCompB64,
        char_image_b64: state.dirCharB64,
        keep_char_outfit: Boolean($('[data-in="dir_keep_outfit"]')?.checked ?? true),
        active_character_prompt: activeBuiltins,
        triggers: runStyleMatch ? "" : getCheckedTriggersString(),
        director_note: ($('[data-in="dir_note"]')?.value || "").trim(),
        framing_instruction: buildCombinedPromptInstruction(),
        style_mode: $('[data-pw="style_mode"]')?.value || "natural_en",
        run_style_match: Boolean(runStyleMatch),
        enable_character_match: Boolean($('[data-in="enable_character_match"]')?.checked ?? true),
        profile_name: $('[data-in="profile_name"]')?.value?.trim() || "",
        base_model: bm.id,
        custom_base_model: bm.customName,
        max_loras: Number($('[data-in="max_loras"]')?.value || 8),
        max_single_weight: Number($('[data-in="max_single_weight"]')?.value || 1.0),
        max_total_weight: Number($('[data-in="max_total_weight"]')?.value || 3.5),
        slot_exclusive: Boolean($('[data-in="slot_exclusive"]')?.checked ?? true),
        exclude_loras: $('[data-in="exclude_loras"]')?.value?.trim() || "",
        ar_tier: state.arTier,
      });
      if (res.ok) {
        if (res.match_payload) {
          renderMatchResults(res.match_payload);
        } else if (res.character_match) {
          renderCharacterMatchCard(res.character_match);
        }
        if (res.composed_prompt) {
          pwEditor.value = res.composed_prompt;
        }
        state.lastDirectorAspect = res.recommended_aspect || null;
        const plan = res.decoupled_plan || {};
        const planBox = $('[data-role="director-plan-box"]');
        if (planBox) {
          const asp = res.recommended_aspect;
          const aspBtn = asp && asp.source === "comp_b"
            ? `<div style="margin-top:5px;"><button type="button" class="rsl-btn rsl-btn-sm" data-act="director-apply-ar" style="border-color:rgba(167,139,250,0.6); color:#ddd6fe;">📐 套用图 B 画幅 (${asp.width}×${asp.height})</button></div>`
            : "";
          planBox.innerHTML = `
            <div><b>🎨 图 A 画风：</b>${escapeHtml(plan.style_from_a || "")}</div>
            <div><b>🎬 图 B 构图：</b>${escapeHtml(plan.composition_from_b || "")}</div>
            <div><b>👤 图 C 角色：</b>${escapeHtml(plan.character_from_c || "")}</div>
            ${aspBtn}
          `;
          planBox.classList.remove("rsl-hidden");
        }
        const tokStr = recordAndFormatTokens(res.token_usage);
        showToast("main-msg", `✅ 导演台多图解耦合成完成（${res.elapsed_sec}s${tokStr}）！已自动填入下方提示词工坊，可直接点「🚀 全套一键写入」。`, "ok");
        await refreshStatus();
      } else {
        showToast("main-msg", `❌ 导演台合成失败：${res.error || "未知错误"}`, "err");
      }
    } catch (e) {
      showToast("main-msg", `❌ 导演台异常：${e}`, "err");
    } finally {
      if (triggerBtn) triggerBtn.disabled = false;
    }
  }

  // Dropzone events (Main Ref A + Director B/C + Refine Gen)
  const dz = $('[data-role="dropzone"]');
  const fileIn = $('[data-role="file-input"]');
  dz.addEventListener("mouseenter", () => { state.activePasteTarget = "ref_a"; });
  dz.addEventListener("click", (e) => {
    if (e.target.closest("[data-act]")) return;
    state.activePasteTarget = "ref_a";
    fileIn.click();
  });
  fileIn.addEventListener("change", () => {
    if (fileIn.files?.[0]) setReferenceImageFile(fileIn.files[0]);
    fileIn.value = "";
  });
  dz.addEventListener("dragover", (e) => {
    e.preventDefault();
    e.stopPropagation();
    dz.classList.add("dragover");
  });
  dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
  dz.addEventListener("drop", (e) => {
    e.preventDefault();
    e.stopPropagation();
    dz.classList.remove("dragover");
    if (e.dataTransfer?.files?.[0]) setReferenceImageFile(e.dataTransfer.files[0]);
  });

  function bindMiniDropzone(dropRole, inputRole, slotName) {
    const box = $(`[data-role="${dropRole}"]`);
    const inp = $(`[data-role="${inputRole}"]`);
    if (!box || !inp) return;
    box.addEventListener("mouseenter", () => { state.activePasteTarget = slotName; });
    box.addEventListener("focus", () => { state.activePasteTarget = slotName; });
    box.addEventListener("click", (e) => {
      if (e.target.closest("[data-act]")) return;
      state.activePasteTarget = slotName;
      inp.click();
    });
    inp.addEventListener("change", () => {
      if (inp.files?.[0]) setMiniSlotImage(slotName, inp.files[0]);
      inp.value = "";
    });
    box.addEventListener("dragover", (e) => {
      e.preventDefault();
      e.stopPropagation();
      box.classList.add("dragover");
    });
    box.addEventListener("dragleave", () => box.classList.remove("dragover"));
    box.addEventListener("drop", (e) => {
      e.preventDefault();
      e.stopPropagation();
      box.classList.remove("dragover");
      if (e.dataTransfer?.files?.[0]) setMiniSlotImage(slotName, e.dataTransfer.files[0]);
    });
  }
  bindMiniDropzone("dir-b-drop", "dir-b-input", "dir_b");
  bindMiniDropzone("dir-c-drop", "dir-c-input", "dir_c");
  bindMiniDropzone("refine-gen-drop", "refine-gen-input", "refine_gen");

  root.addEventListener("paste", (e) => {
    const items = e.clipboardData?.items || [];
    for (const it of items) {
      if (it.type && it.type.startsWith("image/")) {
        const f = it.getAsFile();
        if (f) {
          if (state.activePasteTarget === "dir_b") {
            setMiniSlotImage("dir_b", f);
            showToast("main-msg", "🎬 已粘贴到「图 B · 构图/姿态」。", "info");
          } else if (state.activePasteTarget === "dir_c") {
            setMiniSlotImage("dir_c", f);
            showToast("main-msg", "👤 已粘贴到「图 C · 角色参考图」。", "info");
          } else if (state.activePasteTarget === "refine_gen") {
            setMiniSlotImage("refine_gen", f);
            showToast("refine-msg", "🖼️ 已粘贴到「刚生成成图」。", "info");
          } else {
            setReferenceImageFile(f);
            showToast("main-msg", "已从剪贴板粘贴参考图。", "info");
          }
          break;
        }
      }
    }
  });

  const pwEditor = $('[data-pw="editor"]');

  function getActiveBuiltinCharPrompts() {
    return (state.editedBuiltinChars || [])
      .filter((b) => b.checked)
      .map((b) => (b.includeOutfit ? b.promptWithOutfit : b.promptIdentityOnly))
      .filter(Boolean);
  }

  function getCheckedTriggersString() {
    const checked = [
      ...state.editedCharMatches.filter((m) => m.checked),
      ...state.editedMatches.filter((m) => m.checked),
    ];
    const trigs = [];
    for (const bp of getActiveBuiltinCharPrompts()) {
      if (bp && !trigs.includes(bp)) trigs.push(bp);
    }
    for (const nt of state.naiCharTags || []) {
      if (nt && !trigs.includes(nt)) trigs.push(nt);
    }
    if (state.lastNaiRecipe?.artist_string) {
      trigs.push(state.lastNaiRecipe.artist_string);
    }
    for (const m of checked) {
      for (const t of m.triggers || []) {
        if (t && !trigs.includes(t)) trigs.push(t);
      }
    }
    return trigs.join(", ");
  }

  async function runCharacterLookup(queryStr, forceCivitai = false, triggerBtn = null) {
    const q = String(queryStr || "").trim();
    if (!q) {
      showToast("main-msg", "请输入角色或组合名（如：芙宁娜 / 知更鸟 / 妄想天使）。", "err");
      return;
    }
    const bm = getSelectedBaseModelInfo();
    if (triggerBtn) triggerBtn.disabled = true;
    showToast(
      "main-msg",
      forceCivitai
        ? `🌐 正在去 C 站严格搜索「${q}」的 ${bm.displayName} LoRA 直链...`
        : `🔍 正在按「${bm.displayName}」查找「${q}」（本地优先 → 内置强识别 → C 站直链）...`,
      "info"
    );
    try {
      const res = await apiPost("/refstyle/character_lookup", {
        query: q,
        base_model: bm.id,
        custom_base_model: bm.customName,
        force_civitai: Boolean(forceCivitai),
      });
      if (res.ok) {
        renderCharacterMatchCard(res);
        const tokStr = recordAndFormatTokens(res.token_usage);
        showToast("main-msg", `${res.report || "✅ 查找完成。"}${tokStr}`, "ok");
      } else {
        showToast("main-msg", res.error || res.report || "查找失败", "err");
      }
    } catch (e) {
      showToast("main-msg", `查找异常：${e}`, "err");
    } finally {
      if (triggerBtn) triggerBtn.disabled = false;
    }
  }

  $('[data-role="builtin-picker-details"]')?.addEventListener("toggle", (ev) => {
    if (ev.target.open) {
      ensureBuiltinCatalogLoaded();
    }
  });
  $('[data-in="builtin_char_filter"]')?.addEventListener("input", () => {
    renderBuiltinPickerGrid();
  });
  $('[data-in="char_manual_query"]')?.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") {
      ev.preventDefault();
      runCharacterLookup($('[data-in="char_manual_query"]').value, false);
    }
  });

  $('[data-cfg="active_provider"]').addEventListener("change", (ev) => {
    populateProviderForm(ev.target.value);
  });

  $('[data-in="base_model"]').addEventListener("change", () => {
    const bm = getSelectedBaseModelInfo();
    try {
      localStorage.setItem("rsl_base_model", bm.id);
    } catch {}
    // Smartly suggest matching resolution tier for SD1.5 vs 1K/1.5K models
    if (bm.id === "sd15" && state.arTier !== "sd15") {
      state.arTier = "sd15";
      const p = ASPECT_RATIO_PRESETS.find((x) => x.id === state.arId);
      if (p) {
        const [nw, nh] = p.sizes.sd15;
        setAspectDimensions(nw, nh, p.id, state.arAutoSync, true);
      } else {
        let savedScrollTop = 0;
  root.addEventListener("scroll", () => { savedScrollTop = root.scrollTop; }, { passive: true });
  _persistedSidebarInstance = {
    root,
    onReattach() {
      requestAnimationFrame(() => {
        root.scrollTop = savedScrollTop;
        updateCanvasResolutionBadge();
        const ub = $('[data-role="sidebar-undo-btn"]');
        if (ub) ub.disabled = !hasCanvasUndo();
      });
    },
  };

  renderAspectRatioGrid();
      }
      updateRefImageMetaBar();
    } else if (bm.id !== "sd15" && state.arTier === "sd15") {
      state.arTier = "1k";
      const p = ASPECT_RATIO_PRESETS.find((x) => x.id === state.arId);
      if (p) {
        const [nw, nh] = p.sizes["1k"];
        setAspectDimensions(nw, nh, p.id, state.arAutoSync, true);
      } else {
        let savedScrollTop = 0;
  root.addEventListener("scroll", () => { savedScrollTop = root.scrollTop; }, { passive: true });
  _persistedSidebarInstance = {
    root,
    onReattach() {
      requestAnimationFrame(() => {
        root.scrollTop = savedScrollTop;
        updateCanvasResolutionBadge();
        const ub = $('[data-role="sidebar-undo-btn"]');
        if (ub) ub.disabled = !hasCanvasUndo();
      });
    },
  };

  renderAspectRatioGrid();
      }
      updateRefImageMetaBar();
    }
    syncBaseModelUI(true);
  });

  $('[data-in="ar_width"]')?.addEventListener("change", () => {
    const w = Number($('[data-in="ar_width"]').value || state.arWidth);
    const h = Number($('[data-in="ar_height"]').value || state.arHeight);
    setAspectDimensions(w, h, "", state.arAutoSync, false);
  });
  $('[data-in="ar_height"]')?.addEventListener("change", () => {
    const w = Number($('[data-in="ar_width"]').value || state.arWidth);
    const h = Number($('[data-in="ar_height"]').value || state.arHeight);
    setAspectDimensions(w, h, "", state.arAutoSync, false);
  });
  $('[data-in="ar_auto_sync"]')?.addEventListener("change", (ev) => {
    state.arAutoSync = Boolean(ev.target.checked);
    saveAspectPrefs();
  });
  $('[data-in="cov_threshold"]')?.addEventListener("input", (ev) => {
    state.covThreshold = Math.max(0, Math.min(100, Math.round(Number(ev.target.value || 65))));
    saveCoveragePolicyPrefs();
    renderCoveragePolicyUI();
  });

  $('[data-in="custom_base_model"]').addEventListener("input", () => {
    const val = ($('[data-in="custom_base_model"]').value || "").trim();
    try {
      localStorage.setItem("rsl_custom_base_model", val);
    } catch {}
    syncBaseModelUI(false);
  });

  root.addEventListener("click", async (ev) => {
    const btn = ev.target.closest("[data-act]");
    if (!btn) return;
    const act = btn.getAttribute("data-act");

    if (act === "settings") {
      await openSettings(false);
    } else if (act === "open-settings-pill") {
      await openSettings(true);
    } else if (act === "close-settings") {
      $('[data-role="settings-drawer"]').classList.add("rsl-hidden");
    } else if (act === "dismiss-update") {
      $('[data-role="update-banner"]').classList.add("rsl-hidden");
    } else if (act === "check-update") {
      showToast("main-msg", "🔄 正在检查 GitHub 最新版本...", "info");
      await checkForUpdates(true);
    } else if (act === "scroll-ar") {
      $('[data-role="aspect-card"]')?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      updateCanvasResolutionBadge();
    } else if (act === "cov-mode") {
      const m = btn.getAttribute("data-cmode") === "manual" ? "manual" : "auto";
      state.covMode = m;
      saveCoveragePolicyPrefs();
      renderCoveragePolicyUI();
    } else if (act === "cov-preset") {
      const v = Math.max(0, Math.min(100, Math.round(Number(btn.getAttribute("data-cval") || 65))));
      state.covMode = "manual";
      state.covThreshold = v;
      saveCoveragePolicyPrefs();
      renderCoveragePolicyUI();
    } else if (act === "ar-tier") {
      const tier = btn.getAttribute("data-tier") || "1k";
      state.arTier = tier;
      const preset = ASPECT_RATIO_PRESETS.find((p) => p.id === state.arId);
      if (preset && preset.sizes[tier]) {
        const [nw, nh] = preset.sizes[tier];
        setAspectDimensions(nw, nh, preset.id, state.arAutoSync, true);
      } else {
        const [nw, nh] = computeAlignedResolution(state.arWidth, state.arHeight, tier);
        setAspectDimensions(nw, nh, "", state.arAutoSync, true);
      }
      updateRefImageMetaBar();
    } else if (act === "ar-pick") {
      const arid = btn.getAttribute("data-arid") || "2:3";
      const preset = ASPECT_RATIO_PRESETS.find((p) => p.id === arid);
      if (preset) {
        const [nw, nh] = preset.sizes[state.arTier] || preset.sizes["1k"];
        setAspectDimensions(nw, nh, preset.id, state.arAutoSync, false);
      }
    } else if (act === "ar-swap") {
      setAspectDimensions(state.arHeight, state.arWidth, "", state.arAutoSync, false);
    } else if (act === "ar-match-ref") {
      ev.stopPropagation();
      if (!state.refNaturalW || !state.refNaturalH) {
        const pImg = $('[data-role="preview-img"]');
        if (pImg && pImg.naturalWidth > 0 && pImg.naturalHeight > 0) {
          state.refNaturalW = pImg.naturalWidth;
          state.refNaturalH = pImg.naturalHeight;
        }
      }
      if (!state.refNaturalW || !state.refNaturalH) {
        showToast("ar-msg", "请先放入参考图。", "info");
        return;
      }
      const [nw, nh] = computeAlignedResolution(state.refNaturalW, state.refNaturalH, state.arTier);
      setAspectDimensions(nw, nh, "", true, false);
      const origLabel = "📐 套用原图画幅";
      btn.textContent = `✅ 已套用 ${nw}×${nh}`;
      clearTimeout(btn._rslResetTimer);
      btn._rslResetTimer = setTimeout(() => { btn.textContent = origLabel; }, 1600);
    } else if (act === "ar-read-canvas") {
      const r = readResolutionFromCanvas();
      if (r.ok) {
        setAspectDimensions(r.width, r.height, "", false, true);
        showToast("ar-msg", `📥 已读取画布「${r.nodeName}」当前尺寸：${r.width}×${r.height}`, "ok");
      } else {
        showToast("ar-msg", r.message, "err");
      }
    } else if (act === "ar-apply-canvas") {
      const w = Number($('[data-in="ar_width"]')?.value || state.arWidth);
      const h = Number($('[data-in="ar_height"]')?.value || state.arHeight);
      setAspectDimensions(w, h, "", true, false);
    } else if (act === "toggle-framing") {
      const fid = btn.getAttribute("data-fid") || "";
      if (!fid) return;
      const shotGroup = ["closeup", "halfbody", "fullbody"];
      const angleGroup = ["highangle", "lowangle"];
      if (state.activeFramingIds.includes(fid)) {
        state.activeFramingIds = state.activeFramingIds.filter((x) => x !== fid);
      } else {
        if (shotGroup.includes(fid)) {
          state.activeFramingIds = state.activeFramingIds.filter((x) => !shotGroup.includes(x));
        } else if (angleGroup.includes(fid)) {
          state.activeFramingIds = state.activeFramingIds.filter((x) => !angleGroup.includes(x));
        }
        state.activeFramingIds.push(fid);
      }
      renderFramingChips();
    } else if (act === "clear-vlm-key") {
      const pid = $('[data-cfg="active_provider"]').value;
      const res = await apiPost("/refstyle/config", { providers: { [pid]: { api_key: "__CLEAR__" } } });
      if (res.ok) {
        state.cachedConfig = res.config;
        populateProviderForm(pid);
        showToast("settings-msg", `已清除 '${pid}' 的本地 API Key。`, "ok");
        await refreshStatus();
      } else {
        showToast("settings-msg", res.error || "清除失败", "err");
      }
    } else if (act === "clear-civ-key") {
      const res = await apiPost("/refstyle/config", { civitai_api_key: "__CLEAR__" });
      if (res.ok) {
        state.cachedConfig = res.config;
        $('[data-cfg="civitai_api_key"]').value = "";
        $('[data-role="civ-key-state"]').textContent = "（可选）";
        showToast("settings-msg", "已清除本地 Civitai Key。", "ok");
      } else {
        showToast("settings-msg", res.error || "清除失败", "err");
      }
    } else if (act === "save-settings") {
      btn.disabled = true;
      try {
        const pid = $('[data-cfg="active_provider"]').value;
        const patch = {
          active_provider: pid,
          thinking_mode: $('[data-cfg="thinking_mode"]').value || "high",
          http_proxy: $('[data-cfg="http_proxy"]').value.trim(),
          civitai_api_key: $('[data-cfg="civitai_api_key"]').value.trim(),
          default_lora_subfolder: $('[data-cfg="default_lora_subfolder"]').value.trim(),
          default_exclude_subfolders: $('[data-cfg="default_exclude_subfolders"]').value.trim(),
          providers: {
            [pid]: {
              protocol: $('[data-cfg="protocol"]').value,
              api_base: $('[data-cfg="api_base"]').value.trim(),
              model: $('[data-cfg="model"]').value.trim(),
              api_key: $('[data-cfg="api_key"]').value.trim(),
            },
          },
        };
        const res = await apiPost("/refstyle/config", patch);
        if (res.ok) {
          state.cachedConfig = res.config;
          populateProviderForm(pid);
          $('[data-cfg="civitai_api_key"]').value = "";
          showToast("settings-msg", "✅ 已安全保存！", "ok");
          await refreshStatus();
        } else {
          showToast("settings-msg", res.error || "保存失败", "err");
        }
      } catch (e) {
        showToast("settings-msg", `保存异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "test-api") {
      btn.disabled = true;
      showToast("settings-msg", "正在测试连通性与识图支持...", "info");
      try {
        const pid = $('[data-cfg="active_provider"]').value;
        const override_config = {
          protocol: $('[data-cfg="protocol"]').value,
          api_base: $('[data-cfg="api_base"]').value.trim(),
          model: $('[data-cfg="model"]').value.trim(),
          api_key: $('[data-cfg="api_key"]').value.trim(),
          http_proxy: $('[data-cfg="http_proxy"]').value.trim(),
        };
        const res = await apiPost("/refstyle/test_api", { provider: pid, override_config });
        showToast("settings-msg", res.message || JSON.stringify(res), res.ok ? "ok" : "err");
      } catch (e) {
        showToast("settings-msg", `测试异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "enrich-notes") {
      if (state.backendOutdated) {
        showToast("main-msg", "⚠️ 当前 ComfyUI 后台仍是旧版代码，请先彻底重启 ComfyUI 后再使用 AI 补档！", "err");
        return;
      }
      const bm = getSelectedBaseModelInfo();
      if (bm.mode === "nai_prompt") {
        showToast("main-msg", "✨ 当前为 NAI 画师串模式，无需为本地 LoRA 生成风格档案。", "info");
        return;
      }
      if (!(await ensureApiReadyOrPrompt("main-msg"))) return;
      btn.disabled = true;
      showToast(
        "main-msg",
        `✨ 正在用极速模式为「${bm.displayName}」缺少中文说明的本地风格 LoRA 批量生成六维风格档案（永久缓存）...`,
        "info"
      );
      try {
        const res = await apiPost("/refstyle/enrich_notes", {
          profile_name: $('[data-in="profile_name"]').value.trim(),
          base_model: bm.id,
          custom_base_model: bm.customName,
          overwrite_existing: false,
        });
        const tokStr = recordAndFormatTokens(res.token_usage);
        if (res.ok) {
          showToast("main-msg", `${res.report}${tokStr}`, "ok");
          await refreshStatus();
        } else {
          showToast("main-msg", res.error || res.report || "AI 补档失败", "err");
        }
      } catch (e) {
        showToast("main-msg", `AI 补档异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "index") {
      if (state.backendOutdated) {
        showToast("main-msg", `⚠️ 当前 ComfyUI 后台仍是旧版代码，请先彻底关闭并重启 ComfyUI 后再按底模扫库！`, "err");
        return;
      }
      const bm = getSelectedBaseModelInfo();
      if (bm.mode === "nai_prompt") {
        showToast("main-msg", "✨ 当前为 NAI (NovelAI) 画师串模式，无需扫描本地 LoRA，直接拖入参考图识别即可。", "info");
        return;
      }
      btn.disabled = true;
      showToast("main-msg", `🔄 正在按「${bm.displayName}」底模增量扫描本地风格 LoRA...`, "info");
      try {
        const res = await apiPost("/refstyle/index", {
          profile_name: $('[data-in="profile_name"]').value.trim(),
          base_model: bm.id,
          custom_base_model: bm.customName,
          force_rebuild: false,
        });
        if (res.ok) {
          showToast("main-msg", res.report, "ok");
          await refreshStatus();
        } else {
          showToast("main-msg", res.error || "扫库失败", "err");
        }
      } catch (e) {
        showToast("main-msg", `扫库异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "match") {
      if (state.backendOutdated) {
        showToast(
          "main-msg",
          `⚠️ ComfyUI 后台尚未重启（仍是旧版 Python 代码），多底模隔离无法生效！请先彻底关闭 ComfyUI 进程并重新启动，再强刷页面（Ctrl+Shift+R）。`,
          "err"
        );
        return;
      }
      if (!state.imageB64) {
        showToast("main-msg", "请先点击、拖入或 Ctrl+V 粘贴一张参考图！", "err");
        return;
      }
      const bm = getSelectedBaseModelInfo();
      if (bm.id === "custom" && !bm.customName) {
        showToast("main-msg", "请先在下方输入自定义底模名称（如 HiDream / Chroma / Lumina 2）。", "err");
        $('[data-in="custom_base_model"]')?.focus();
        return;
      }
      btn.disabled = true;
      const manualQ = $('[data-in="manual_query"]').value.trim();
      if (!manualQ && !$('[data-in="read_png_metadata"]').checked) {
        if (!(await ensureApiReadyOrPrompt("main-msg"))) {
          btn.disabled = false;
          return;
        }
      }
      showToast(
        "main-msg",
        manualQ
          ? `🌐 正在按「${manualQ}」直搜 ${bm.displayName} 风格 LoRA...`
          : bm.mode === "nai_prompt"
            ? "🧠 正在生成 NAI (NovelAI V4/V4.5) 专属画师串、风格标签与角色标签..."
            : `🧠 正在执行「${bm.displayName}」高清细节特写 + 两阶段语义漏斗终审与角色识别（约 12–30 秒）...`,
        "info"
      );
      try {
        const res = await apiPost("/refstyle/match", {
          image_b64: state.imageB64,
          profile_name: $('[data-in="profile_name"]').value.trim(),
          base_model: bm.id,
          custom_base_model: bm.customName,
          max_loras: Number($('[data-in="max_loras"]').value || 8),
          max_single_weight: Number($('[data-in="max_single_weight"]').value || 1.0),
          max_total_weight: Number($('[data-in="max_total_weight"]').value || 3.5),
          slot_exclusive: $('[data-in="slot_exclusive"]').checked,
          read_png_metadata: $('[data-in="read_png_metadata"]').checked,
          enable_character_match: $('[data-in="enable_character_match"]').checked,
          exclude_loras: $('[data-in="exclude_loras"]').value.trim(),
          manual_query: manualQ,
          coverage_threshold_mode: state.covMode,
          coverage_threshold: state.covThreshold,
        });
        if (res.ok) {
          renderMatchResults(res);
          const tokStr = recordAndFormatTokens(res.token_usage);
          if (res.vlm_error) {
            showToast("main-msg", `⚠️ ${res.vlm_error}`, "err");
          } else if (res.nai_recipe) {
            showToast("main-msg", `✅ NAI 画师串与标签配方已生成${tokStr}！可直接一键复制或送入提示词工坊。`, "ok");
          } else {
            const rp = res.review_pipeline || {};
            const modeTag = rp.mode === "two_stage_hd"
              ? ` · 两阶段语义漏斗 + ${rp.hd_tiles || 0}张高清大图终审`
              : rp.used_detail_crop
                ? ` · 高清细节特写 + ${rp.hd_tiles || 0}张大图终审`
                : "";
            showToast("main-msg", `✅ 识别完成${tokStr}${modeTag}！可在下方微调权重或一键写入画布。`, "ok");
          }
          await refreshStatus();
        } else {
          showToast("main-msg", res.error || "识别失败", "err");
        }
      } catch (e) {
        showToast("main-msg", `识别异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "char-lookup") {
      await runCharacterLookup($('[data-in="char_manual_query"]').value, false, btn);
    } else if (act === "pick-builtin-char") {
      const cid = btn.getAttribute("data-cid") || "";
      if (cid) {
        const det = $('[data-role="builtin-picker-details"]');
        if (det) det.open = false;
        await runCharacterLookup(cid, false, btn);
      }
    } else if (act === "builtin-franchise") {
      state.builtinFranchiseFilter = btn.getAttribute("data-franchise") || "全部";
      renderBuiltinPickerGrid();
    } else if (act === "builtin-fidelity") {
      state.builtinFidelityFilter = btn.getAttribute("data-fidelity") || "all";
      renderBuiltinPickerGrid();
    } else if (act === "char-force-civitai") {
      const q = btn.getAttribute("data-query") || "";
      await runCharacterLookup(q, true, btn);
    } else if (act === "builtin-copy" || act === "builtin-to-pw") {
      const bIdx = Number(btn.getAttribute("data-bidx"));
      const item = state.editedBuiltinChars[bIdx];
      if (!item) return;
      const txt = item.includeOutfit ? item.promptWithOutfit : item.promptIdentityOnly;
      if (!txt) return;
      if (act === "builtin-copy") {
        try {
          await navigator.clipboard.writeText(txt);
          showToast("main-msg", `📋 已复制「${item.nameZh}」高还原角色词！`, "ok");
        } catch {
          showToast("main-msg", `请手动复制：${txt}`, "info");
        }
      } else {
        const cur = pwEditor.value.trim();
        pwEditor.value = cur ? `${txt}, ${cur}` : txt;
        showToast("pw-msg", `✅ 已将「${item.nameZh}」原生角色锚点写入工坊！`, "ok");
      }
    } else if (act === "nai-copy-full" || act === "nai-copy-artists" || act === "nai-copy-neg") {
      const nr = state.lastNaiRecipe || {};
      let txt = "";
      if (act === "nai-copy-full") {
        const charPrefix = (state.naiCharTags || []).join(", ");
        txt = [charPrefix, nr.full_positive_recipe || ""].filter(Boolean).join(", ");
      } else if (act === "nai-copy-artists") {
        txt = nr.artist_string || "";
      } else {
        txt = nr.negative_tags || "";
      }
      if (!txt) {
        showToast("main-msg", "当前没有可复制的 NAI 内容。", "info");
        return;
      }
      try {
        await navigator.clipboard.writeText(txt);
        showToast("main-msg", "📋 已复制到剪贴板！", "ok");
      } catch {
        showToast("main-msg", `请手动复制：${txt}`, "info");
      }
    } else if (act === "nai-to-pw") {
      const nr = state.lastNaiRecipe || {};
      const charPrefix = (state.naiCharTags || []).join(", ");
      const fullTxt = [charPrefix, nr.full_positive_recipe || ""].filter(Boolean).join(", ");
      if (fullTxt) {
        pwEditor.value = fullTxt;
        const pwSel = $('[data-pw="style_mode"]');
        if (pwSel) pwSel.value = "nai_artist";
        showToast("pw-msg", "✍️ 已将 NAI 完整画师串与标签配方填入工坊！", "ok");
      }
    } else if (act === "copy-text") {
      const txt = btn.getAttribute("data-copy") || "";
      if (txt) {
        try {
          await navigator.clipboard.writeText(txt);
          showToast("main-msg", `📋 已复制：${txt}`, "ok");
        } catch {
          showToast("main-msg", `请手动复制：${txt}`, "info");
        }
      }
    } else if (act === "append-pw") {
      const txt = (btn.getAttribute("data-copy") || "").trim();
      if (txt) {
        const cur = pwEditor.value.trim();
        pwEditor.value = cur ? `${txt}, ${cur}` : txt;
        showToast("pw-msg", `✅ 已插入角色标签：${txt}`, "ok");
      }
    } else if (act === "apply-canvas") {
      const checkedChars = state.editedCharMatches.filter((m) => m.checked);
      const checkedStyles = state.editedMatches.filter((m) => m.checked);
      const combined = [...checkedChars, ...checkedStyles];
      const replaceOld = $('[data-in="replace_style_slots"]').checked;
      const r = applyLorasToCanvas(combined, replaceOld, checkedChars.length > 0);
      showToast("main-msg", r.message, r.ok ? "ok" : "err");
    } else if (act === "copy-triggers") {
      const txt = getCheckedTriggersString();
      if (!txt) {
        showToast("main-msg", "当前勾选的 LoRA 无需额外触发词。", "info");
        return;
      }
      try {
        await navigator.clipboard.writeText(txt);
        showToast("main-msg", `📋 已复制触发词：${txt}`, "ok");
      } catch {
        showToast("main-msg", `请手动复制：${txt}`, "info");
      }
    } else if (act === "pw-read-canvas") {
      const r = readPromptFromCanvas();
      if (r.ok) {
        pwEditor.value = r.text;
        showToast("pw-msg", `📥 已读取「${r.nodeName}」当前提示词。`, "ok");
      } else {
        showToast("pw-msg", r.message, "err");
      }
    } else if (act === "pw-add-triggers") {
      const trigs = getCheckedTriggersString();
      if (!trigs) {
        showToast("pw-msg", "当前勾选的 LoRA 无强制触发词。", "info");
        return;
      }
      const cur = pwEditor.value.trim();
      const toAdd = trigs
        .split(",")
        .map((s) => s.trim())
        .filter((s) => s && !cur.toLowerCase().includes(s.toLowerCase()));
      if (!toAdd.length) {
        showToast("pw-msg", "触发词已存在。", "info");
        return;
      }
      pwEditor.value = cur ? `${toAdd.join(", ")}, ${cur}` : toAdd.join(", ");
      showToast("pw-msg", `✅ 已插入：${toAdd.join(", ")}`, "ok");
    } else if (act === "pw-reverse-full" || act === "pw-reverse-style") {
      if (!(await ensureApiReadyOrPrompt("pw-msg"))) return;
      if (!state.imageB64) {
        showToast("pw-msg", "请先在上方放入一张参考图！", "err");
        return;
      }
      btn.disabled = true;
      const scope = act === "pw-reverse-style" ? "style_only" : "full";
      showToast("pw-msg", scope === "style_only" ? "🎨 正在反推纯画风/光影提示词..." : "🖼️ 正在反推参考图提示词...", "info");
      try {
        const bm = getSelectedBaseModelInfo();
        const res = await apiPost("/refstyle/prompt_reverse", {
          image_b64: state.imageB64,
          style_mode: $('[data-pw="style_mode"]').value,
          reverse_scope: scope,
          triggers: scope === "full" ? getCheckedTriggersString() : "",
          extra_instruction: buildCombinedPromptInstruction(),
          base_model: bm.id,
          custom_base_model: bm.customName,
        });
        if (res.ok && res.prompt) {
          pwEditor.value = res.prompt;
          const tokStr = recordAndFormatTokens(res.token_usage);
          showToast("pw-msg", `✅ 反推完成（${res.elapsed_sec}s${tokStr}）！`, "ok");
        } else {
          showToast("pw-msg", res.error || "反推失败，请检查设置中的视觉 API。", "err");
        }
      } catch (e) {
        showToast("pw-msg", `反推异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "pw-enhance" || act === "pw-fuse-ref" || act === "pw-translate" || act === "pw-concise") {
      if (!(await ensureApiReadyOrPrompt("pw-msg"))) return;
      const draft = pwEditor.value.trim();
      if (!draft) {
        showToast("pw-msg", "请先输入想法或点上方反推/读画布。", "err");
        return;
      }
      const actionMap = {
        "pw-enhance": ["enhance", "✨ 正在扩写润色..."],
        "pw-fuse-ref": ["fuse_ref", "🎭 正在融合参考图画风..."],
        "pw-translate": ["translate_en", "🌐 正在精准英译..."],
        "pw-concise": ["concise", "✂️ 正在精简提纯..."],
      };
      const [apiAct, msgTxt] = actionMap[act];
      if (apiAct === "fuse_ref" && !state.imageB64) {
        showToast("pw-msg", "「融合画风」需要先在上方放入参考图！", "err");
        return;
      }
      btn.disabled = true;
      showToast("pw-msg", msgTxt, "info");
      try {
        const bm = getSelectedBaseModelInfo();
        const res = await apiPost("/refstyle/prompt_optimize", {
          draft_prompt: draft,
          action: apiAct,
          style_mode: apiAct === "translate_en" ? "natural_en" : $('[data-pw="style_mode"]').value,
          image_b64: apiAct === "fuse_ref" ? state.imageB64 : "",
          triggers: getCheckedTriggersString(),
          user_instruction: buildCombinedPromptInstruction(),
          base_model: bm.id,
          custom_base_model: bm.customName,
        });
        if (res.ok && res.prompt) {
          pwEditor.value = res.prompt;
          const tokStr = recordAndFormatTokens(res.token_usage);
          showToast("pw-msg", `✅ 优化完成（${res.elapsed_sec}s${tokStr}）！`, "ok");
        } else {
          showToast("pw-msg", res.error || "优化失败，请检查设置中的 API。", "err");
        }
      } catch (e) {
        showToast("pw-msg", `优化异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "open-gallery" || act === "open-gallery-chars") {
      if (state.backendOutdated) {
        showToast("main-msg", "⚠️ ComfyUI 后台尚未重启（仍是旧版），请先重启 ComfyUI 后再打开大屏风格走廊！", "err");
        return;
      }
      await openStyleGalleryModal({
        app,
        apiGet,
        apiPost,
        apiDelete,
        buildApiUrl,
        applyLorasToCanvas,
        writePromptToCanvas,
        applyResolutionToCanvas,
        findPrimaryPositivePromptWidget,
        findPrimaryResolutionTarget,
        setNodeWidgetVal,
        initialTab: act === "open-gallery-chars" ? "characters" : "gallery",
        onAppliedToSidebar: ({ card, prompt, width, height, arId }) => {
          if (prompt && pwEditor) pwEditor.value = prompt;
          if (width && height) {
            setAspectDimensions(width, height, arId || "", false, false);
            updateCanvasResolutionBadge();
          }
          const ub = $('[data-role="sidebar-undo-btn"]');
          if (ub) ub.disabled = !hasCanvasUndo();
          showToast("main-msg", `🏛️ 已从风格走廊写入「${card?.title || ""}」到画布！`, "ok");
        },
        onUndoApplied: ({ prompt, width, height }) => {
          if (typeof prompt === "string" && pwEditor) pwEditor.value = prompt;
          if (width && height) {
            setAspectDimensions(width, height, "", false, false);
            updateCanvasResolutionBadge();
          }
          const ub = $('[data-role="sidebar-undo-btn"]');
          if (ub) ub.disabled = !hasCanvasUndo();
        },
        onGalleryCountChanged: (gc) => {
          const gBtn = $('[data-role="gallery-btn"]');
          if (gBtn && gc?.total_count > 0) gBtn.textContent = `🏛️ 走廊(${gc.total_count})`;
        },
      });
    } else if (act === "undo-canvas-write") {
      const ur = restoreCanvasSnapshot({
        app,
        setNodeWidgetVal,
        onPromptRestored: (txt) => {
          if (pwEditor) pwEditor.value = txt;
        },
        onResolutionRestored: (w, h) => {
          setAspectDimensions(w, h, "", false, false);
          updateCanvasResolutionBadge();
        },
      });
      const ub = $('[data-role="sidebar-undo-btn"]');
      if (ub) ub.disabled = !hasCanvasUndo();
      showToast("pw-msg", ur.message, ur.ok ? "ok" : "err");
    } else if (act === "pw-write-canvas") {
      const r = writePromptToCanvas(pwEditor.value);
      showToast("pw-msg", r.message, r.ok ? "ok" : "err");
    } else if (act === "pw-apply-all") {
      snapshotCanvasState({ app, findPrimaryPositivePromptWidget, findPrimaryResolutionTarget });
      const ubAll = $('[data-role="sidebar-undo-btn"]');
      if (ubAll) ubAll.disabled = !hasCanvasUndo();
      const msgs = [];
      let allOk = true;
      const checkedChars = state.editedCharMatches.filter((m) => m.checked);
      const checkedStyles = state.editedMatches.filter((m) => m.checked);
      const combined = [...checkedChars, ...checkedStyles];
      if (combined.length > 0) {
        const replaceOld = $('[data-in="replace_style_slots"]').checked;
        const lr = applyLorasToCanvas(combined, replaceOld, checkedChars.length > 0);
        msgs.push(lr.message);
        if (!lr.ok) allOk = false;
      }
      let finalPrompt = pwEditor.value.trim();
      const builtinPrompts = getActiveBuiltinCharPrompts();
      if (builtinPrompts.length > 0) {
        const missingBuiltins = builtinPrompts.filter(
          (bp) => !finalPrompt.toLowerCase().includes(bp.slice(0, 32).toLowerCase())
        );
        if (missingBuiltins.length > 0) {
          finalPrompt = finalPrompt ? `${missingBuiltins.join(", ")}, ${finalPrompt}` : missingBuiltins.join(", ");
          pwEditor.value = finalPrompt;
        }
      }
      if (finalPrompt) {
        const pr = writePromptToCanvas(finalPrompt);
        msgs.push(pr.message);
        if (!pr.ok) allOk = false;
      }
      // Also sync the chosen Aspect Ratio / Resolution directly onto the canvas Latent node!
      const arRes = applyResolutionToCanvas(state.arWidth, state.arHeight);
      if (arRes.ok) {
        msgs.push(arRes.message);
        updateCanvasResolutionBadge();
      }
      if (!msgs.length) {
        showToast("pw-msg", "请先识别勾选 LoRA、输入提示词或选择画幅。", "err");
      } else {
        showToast("pw-msg", msgs.join("\n"), allOk ? "ok" : "err");
      }
    } else if (act === "pw-copy") {
      const txt = pwEditor.value.trim();
      if (!txt) {
        showToast("pw-msg", "提示词框为空。", "info");
        return;
      }
      try {
        await navigator.clipboard.writeText(txt);
        showToast("pw-msg", "📋 已复制提示词！", "ok");
      } catch {
        showToast("pw-msg", "请手动选中复制。", "info");
      }
    } else if (act === "civitai-install") {
      const vidKey = btn.getAttribute("data-vidkey") || "";
      if (vidKey) await runCivitaiInstall(btn, vidKey);
    } else if (act === "dir-clear-b") {
      clearMiniSlotImage("dir_b");
    } else if (act === "dir-clear-c") {
      clearMiniSlotImage("dir_c");
    } else if (act === "director-run-all") {
      await runDirectorCompose(true, btn);
    } else if (act === "director-prompt-only") {
      await runDirectorCompose(false, btn);
    } else if (act === "director-apply-ar") {
      const asp = state.lastDirectorAspect;
      if (asp && asp.width && asp.height) {
        setAspectDimensions(asp.width, asp.height, "", true, false);
        showToast("main-msg", `📐 已套用图 B 构图画幅 ${asp.width}×${asp.height} 并同步画布！`, "ok");
      }
    } else if (act === "refine-grab-latest") {
      btn.disabled = true;
      showToast("refine-msg", "📸 正在从 ComfyUI 历史记录抓取最新生成的成图...", "info");
      try {
        const g = await grabLatestComfyOutput();
        if (g.ok && g.imageB64) {
          state.refineGenSeed = g.seed ?? null;
          setMiniSlotImage("refine_gen", g.imageB64);
          showToast("refine-msg", g.message, "ok");
        } else {
          showToast("refine-msg", g.message, "err");
        }
      } catch (e) {
        showToast("refine-msg", `抓取异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "refine-clear-gen") {
      clearMiniSlotImage("refine_gen");
    } else if (act === "refine-run") {
      if (state.backendOutdated) {
        showToast("refine-msg", "⚠️ ComfyUI 后台尚未重启（仍是旧版），请先重启 ComfyUI 后再使用自动精修！", "err");
        return;
      }
      if (!state.imageB64) {
        showToast("refine-msg", "请先在上方放入目标参考图！", "err");
        return;
      }
      if (!state.refineGenB64) {
        showToast("refine-msg", "请先点「📸 一键抓取刚生成的最新成图」或拖入成图！", "err");
        return;
      }
      if (!(await ensureApiReadyOrPrompt("refine-msg"))) return;
      btn.disabled = true;
      showToast("refine-msg", "🔬 正在截取 48% 局部高清特写并对参考图与成图进行深度视觉找茬（约 12–25 秒）...", "info");
      try {
        const bm = getSelectedBaseModelInfo();
        let curPrompt = pwEditor.value.trim();
        if (!curPrompt) {
          const cr = readPromptFromCanvas();
          if (cr.ok && cr.text) {
            curPrompt = cr.text;
            pwEditor.value = curPrompt;
          }
        }
        let activeLoras = [
          ...state.editedCharMatches.filter((m) => m.checked),
          ...state.editedMatches.filter((m) => m.checked),
        ];
        if (!activeLoras.length) {
          activeLoras = readActiveLorasFromCanvas();
        }
        const res = await apiPost("/refstyle/refine_diff", {
          ref_image_b64: state.imageB64,
          gen_image_b64: state.refineGenB64,
          current_loras: activeLoras,
          current_prompt: curPrompt,
          profile_name: $('[data-in="profile_name"]')?.value?.trim() || "",
          base_model: bm.id,
          custom_base_model: bm.customName,
          style_mode: $('[data-pw="style_mode"]')?.value || "natural_en",
          user_feedback: ($('[data-in="refine_feedback"]')?.value || "").trim(),
          max_single_weight: Number($('[data-in="max_single_weight"]')?.value || 1.0),
          max_total_weight: Number($('[data-in="max_total_weight"]')?.value || 3.5),
        });
        if (res.ok) {
          renderRefineResultPanel(res);
          const tokStr = recordAndFormatTokens(res.token_usage);
          showToast("refine-msg", `✅ 视觉质检完成（${res.elapsed_sec}s${tokStr}）！查看下方差距与精修方案，点「⚡ 一键应用精修」即可复跑。`, "ok");
        } else {
          showToast("refine-msg", `❌ 质检失败：${res.error || "未知错误"}`, "err");
        }
      } catch (e) {
        showToast("refine-msg", `❌ 质检异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "refine-apply") {
      const rf = state.lastRefineResult;
      if (!rf) {
        showToast("refine-msg", "请先运行视觉质检生成精修方案。", "info");
        return;
      }
      try {
        snapshotCanvasState({ app, findPrimaryPositivePromptWidget, findPrimaryResolutionTarget });
        const ubRef = $('[data-role="sidebar-undo-btn"]');
        if (ubRef) ubRef.disabled = !hasCanvasUndo();
      } catch {}

      const msgs = [];
      let allOk = true;
      const bm = getSelectedBaseModelInfo();
      const normRefineItem = (x) => {
        const rp = String(x?.rel_path || x?.rel_posix || x?.filename || "").trim();
        const fn = String(x?.filename || (rp ? rp.replace(/\\/g, "/").split("/").pop() : "")).trim();
        return {
          ...x,
          rel_path: rp || fn,
          filename: fn || rp,
          strength_model: Number.isFinite(Number(x?.strength_model)) ? Number(x.strength_model) : 0.5,
          strength_clip: Number.isFinite(Number(x?.strength_clip)) ? Number(x.strength_clip) : Number((Number(x?.strength_model ?? 0.5) * 0.6).toFixed(2)),
          checked: true,
        };
      };

      try {
        if (Array.isArray(rf.updated_style_loras)) {
          state.editedMatches = rf.updated_style_loras.map(normRefineItem).filter((x) => x.rel_path);
          renderEditableStyleMatchesList(bm.displayName);
        }
        if (Array.isArray(rf.updated_char_loras) && rf.updated_char_loras.length) {
          state.editedCharMatches = rf.updated_char_loras.map(normRefineItem).filter((x) => x.rel_path);
        }
        const combined = [
          ...state.editedCharMatches.filter((m) => m.checked && (m.rel_path || m.filename)),
          ...state.editedMatches.filter((m) => m.checked && (m.rel_path || m.filename)),
        ];
        if (combined.length > 0) {
          const replaceOld = Boolean($('[data-in="replace_style_slots"]')?.checked ?? true);
          const lr = applyLorasToCanvas(combined, replaceOld, state.editedCharMatches.some((m) => m.checked));
          msgs.push(lr.message);
          if (!lr.ok) allOk = false;
        }
      } catch (e) {
        allOk = false;
        msgs.push(`❌ LoRA 写入异常：${e?.message || e}`);
      }

      try {
        const cleanRefinedPrompt = String(rf.refined_prompt || "").trim();
        if (cleanRefinedPrompt) {
          if (pwEditor) {
            pwEditor.value = cleanRefinedPrompt;
            pwEditor.dispatchEvent(new Event("input", { bubbles: true }));
          }
          const pr = writePromptToCanvas(cleanRefinedPrompt);
          msgs.push(pr.message);
          if (!pr.ok) allOk = false;
        }
      } catch (e) {
        allOk = false;
        msgs.push(`❌ 提示词写入异常：${e?.message || e}`);
      }

      try {
        if ($('[data-in="refine_lock_seed"]')?.checked) {
          const sr = lockCanvasSeed(state.refineGenSeed);
          msgs.push(sr.message);
        }
      } catch (e) {
        msgs.push(`⚠️ 锁种提示：${e?.message || e}`);
      }

      showToast("refine-msg", msgs.join("\n") || "✅ 精修方案已应用！", allOk ? "ok" : "err");
    }
  });

  let savedScrollTop = 0;
  root.addEventListener("scroll", () => { savedScrollTop = root.scrollTop; }, { passive: true });
  _persistedSidebarInstance = {
    root,
    onReattach() {
      requestAnimationFrame(() => {
        root.scrollTop = savedScrollTop;
        updateCanvasResolutionBadge();
        const ub = $('[data-role="sidebar-undo-btn"]');
        if (ub) ub.disabled = !hasCanvasUndo();
      });
    },
  };

  renderAspectRatioGrid();
  renderCoveragePolicyUI();
  renderFramingChips();
  refreshStatus();
  checkForUpdates();
  // Sync initial canvas resolution badge cleanly once ComfyUI finishes restoring the workflow graph
  setTimeout(() => {
    const cr = readResolutionFromCanvas();
    if (cr.ok) {
      updateCanvasResolutionBadge();
    }
  }, 900);
}

app.registerExtension({
  name: "RefStyleLoRA.Sidebar",
  setup() {
    if (app.extensionManager?.registerSidebarTab) {
      app.extensionManager.registerSidebarTab({
        id: "refstyle-lora-sidebar",
        icon: "pi pi-palette",
        title: "画风识别",
        tooltip: "RefStyleLoRA · 在线六维画风识别与提示词工坊",
        type: "custom",
        render: (el) => {
          renderRefStylePanel(el);
        },
      });
    }
  },
});
