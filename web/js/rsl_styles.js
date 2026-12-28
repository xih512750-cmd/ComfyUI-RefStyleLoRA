/**
 * ComfyUI-RefStyleLoRA — Shared Sidebar CSS Styles Module (v2.1.0)
 * Pure native ES Module (zero build step).
 */

export const _RSL_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE";
export const _RSL_PROVENANCE_ID = "e8478709cbd04b662557c67d";

const STYLE_ID = "refstyle-lora-sidebar-styles-v210";

export function injectStyles() {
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
    .rsl-pill-err { background: rgba(239, 68, 68, 0.18); color: #fca5a5; border: 1px solid rgba(248, 113, 113, 0.42); }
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
    .rsl-details > summary {
      cursor: pointer;
      color: #cbd5e1;
      font-size: 11.5px;
      font-weight: 600;
      user-select: none;
      list-style: none;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      padding: 5px 8px;
      border-radius: 7px;
      background: rgba(24, 33, 51, 0.72);
      border: 1px solid #26344d;
      transition: background 0.15s, border-color 0.15s, color 0.15s;
    }
    .rsl-details > summary::-webkit-details-marker { display: none; }
    .rsl-details > summary:hover {
      background: rgba(36, 48, 74, 0.92);
      border-color: #4b628a;
      color: #f8fafc;
    }
    .rsl-details > summary::after {
      content: "展开 ▾";
      font-size: 10.5px;
      font-weight: 600;
      color: #93c5fd;
      background: rgba(56, 189, 248, 0.12);
      border: 1px solid rgba(56, 189, 248, 0.30);
      border-radius: 999px;
      padding: 1px 7px;
      white-space: nowrap;
      flex-shrink: 0;
    }
    .rsl-details[open] > summary::after {
      content: "收起 ▴";
      color: #cbd5e1;
      background: rgba(100, 116, 139, 0.18);
      border-color: rgba(148, 163, 184, 0.34);
    }
    details.rsl-card.rsl-details > summary {
      margin: -2px -2px 0;
      padding: 6px 8px;
      background: rgba(18, 26, 42, 0.78);
      border-color: #2c3c58;
    }
    details.rsl-card.rsl-details[open] > summary {
      margin-bottom: 4px;
    }
    .rsl-quick-dock {
      background: linear-gradient(135deg, rgba(16, 24, 42, 0.92), rgba(17, 29, 38, 0.92));
      border: 1px dashed #33486b;
      border-radius: 9px;
      padding: 8px 9px;
      display: flex;
      flex-direction: column;
      gap: 6px;
      flex-shrink: 0;
    }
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
    .rsl-sweetspot-tag {
      display: inline-block;
      font-size: 9.8px;
      padding: 0px 5px;
      border-radius: 4px;
      background: rgba(16, 185, 129, 0.14);
      border: 1px solid rgba(52, 211, 153, 0.35);
      color: #6ee7b7;
      margin-left: 4px;
      font-family: Consolas, monospace;
    }
    .rsl-pitfall-btn {
      background: transparent;
      border: 1px solid rgba(248, 113, 113, 0.3);
      color: #fca5a5;
      border-radius: 4px;
      padding: 1px 5px;
      font-size: 10px;
      cursor: pointer;
    }
    .rsl-pitfall-btn:hover { background: rgba(127, 29, 29, 0.45); border-color: #ef4444; }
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
    .rsl-act-replace { background: rgba(245,158,11,0.12); border: 1px solid rgba(251,191,36,0.38); color: #fde68a; }
    .rsl-act-add { background: rgba(14,165,233,0.11); border: 1px solid rgba(56,189,248,0.35); color: #bae6fd; }
    .rsl-act-keep { background: rgba(51,65,85,0.32); border: 1px solid rgba(100,116,139,0.35); color: #94a3b8; }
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
    .rsl-vibe-chip {
      background: #131a2a;
      border: 1px solid #2b3854;
      color: #cbd5e1;
      border-radius: 999px;
      padding: 2px 7px;
      font-size: 10.5px;
      cursor: pointer;
      transition: all 0.12s;
    }
    .rsl-vibe-chip:hover { border-color: #f472b6; color: #fce7f3; }
    .rsl-vibe-chip.on {
      background: rgba(236, 72, 153, 0.22);
      border-color: #f472b6;
      color: #fbcfe8;
      font-weight: 600;
    }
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
    .rsl-ar-tile:hover { background: #172136; border-color: #6366f1; transform: translateY(-1px); }
    .rsl-ar-tile.active {
      background: linear-gradient(160deg, rgba(79, 70, 229, 0.28), rgba(14, 165, 233, 0.18));
      border-color: #818cf8;
      box-shadow: 0 0 0 1px rgba(129, 140, 248, 0.35), 0 3px 10px rgba(79, 70, 229, 0.18);
      color: #ffffff;
    }
    .rsl-ar-frame-wrap { width: 30px; height: 24px; display: flex; align-items: center; justify-content: center; }
    .rsl-ar-frame {
      border: 1.5px solid #64748b;
      border-radius: 2.5px;
      background: rgba(148, 163, 184, 0.12);
      transition: border-color 0.15s, background 0.15s;
    }
    .rsl-ar-tile.active .rsl-ar-frame { border-color: #a5b4fc; background: rgba(129, 140, 248, 0.34); }
    .rsl-ar-label { font-size: 11px; font-weight: 700; line-height: 1.15; }
    .rsl-ar-sub { font-size: 9.5px; color: #94a3b8; font-family: Consolas, monospace; line-height: 1.1; }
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
    .rsl-tier-btn.active { background: #3730a3; color: #e0e7ff; font-weight: 600; }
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
    .rsl-mini-drop:hover, .rsl-mini-drop.dragover { border-color: #818cf8; background: #141c2f; }
    .rsl-mini-drop img { max-width: 100%; max-height: 92px; border-radius: 5px; object-fit: contain; }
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
    /* Before / After Comparison Slider (Auto-Refine Loop) */
    .rsl-compare-wrap {
      position: relative;
      width: 100%;
      aspect-ratio: 4 / 3;
      background: #090d16;
      border: 1px solid #2b3c58;
      border-radius: 8px;
      overflow: hidden;
      user-select: none;
    }
    .rsl-compare-wrap img {
      position: absolute;
      inset: 0;
      width: 100%;
      height: 100%;
      object-fit: contain;
      pointer-events: none;
    }
    .rsl-compare-after {
      clip-path: inset(0 0 0 50%);
    }
    .rsl-compare-divider {
      position: absolute;
      top: 0;
      bottom: 0;
      left: 50%;
      width: 2px;
      background: #38bdf8;
      box-shadow: 0 0 8px rgba(56, 189, 248, 0.85);
      pointer-events: none;
    }
    .rsl-compare-lbl {
      position: absolute;
      top: 6px;
      font-size: 10px;
      font-weight: 700;
      padding: 2px 6px;
      border-radius: 4px;
      background: rgba(10, 14, 24, 0.82);
      border: 1px solid rgba(148, 163, 184, 0.35);
      pointer-events: none;
    }
    /* 15-Step Recipe History Snapshot Stack */
    .rsl-history-drawer {
      background: #0c1220;
      border: 1px solid #24334d;
      border-radius: 8px;
      padding: 7px;
      display: flex;
      flex-direction: column;
      gap: 5px;
      max-height: 220px;
      overflow-y: auto;
    }
    .rsl-history-item {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      background: #121a2b;
      border: 1px solid #202d44;
      border-radius: 6px;
      padding: 5px 7px;
      font-size: 11px;
    }
    /* v1.9.0 Zero-Token Live LoRA Conflict Audit Bar & Director Brief */
    .rsl-audit-bar {
      background: rgba(120, 53, 15, 0.22);
      border: 1px solid rgba(251, 191, 36, 0.45);
      border-radius: 8px;
      padding: 7px 8px;
      display: flex;
      flex-direction: column;
      gap: 5px;
      font-size: 11px;
      color: #fde68a;
    }
    .rsl-audit-bar.rsl-audit-err {
      background: rgba(127, 29, 29, 0.28);
      border-color: rgba(248, 113, 113, 0.55);
      color: #fecaca;
    }
    .rsl-audit-item {
      line-height: 1.4;
      padding: 3px 6px;
      border-radius: 5px;
      background: rgba(10, 14, 24, 0.45);
    }
    .rsl-dir-brief {
      background: #101627;
      border: 1px solid rgba(192, 132, 252, 0.42);
      border-radius: 8px;
      padding: 7px 8px;
      display: flex;
      flex-direction: column;
      gap: 4px;
      font-size: 11px;
      line-height: 1.45;
      color: #e2e8f0;
    }
    /* v2.1.0 Tela-Style 4-Step Guided Online Workbench */
    .rsl-workbench {
      background: linear-gradient(180deg, #121929 0%, #0f1522 100%);
      border: 1px solid rgba(99, 102, 241, 0.42);
      border-radius: 12px;
      padding: 10px;
      display: flex;
      flex-direction: column;
      gap: 9px;
      flex-shrink: 0;
    }
    .rsl-stepper {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 4px;
      background: #0a101d;
      border: 1px solid #1f2b42;
      border-radius: 8px;
      padding: 4px;
    }
    .rsl-step-pill {
      border: 1px solid transparent;
      background: transparent;
      color: #64748b;
      border-radius: 6px;
      padding: 4px 3px;
      font-size: 10.5px;
      font-weight: 600;
      cursor: pointer;
      text-align: center;
      transition: all 0.15s;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .rsl-step-pill:hover { color: #cbd5e1; background: rgba(51, 65, 85, 0.35); }
    .rsl-step-pill.active {
      background: linear-gradient(135deg, rgba(79, 70, 229, 0.44), rgba(14, 165, 233, 0.32));
      border-color: rgba(129, 140, 248, 0.78);
      color: #f8fafc;
    }
    .rsl-step-pill.done {
      color: #6ee7b7;
      background: rgba(16, 185, 129, 0.10);
      border-color: rgba(52, 211, 153, 0.28);
    }
    .rsl-step-block {
      background: #0e1523;
      border: 1px solid #22304a;
      border-radius: 9px;
      padding: 9px;
      display: flex;
      flex-direction: column;
      gap: 7px;
      transition: border-color 0.15s;
    }
    .rsl-step-block.active {
      border-color: rgba(129, 140, 248, 0.65);
      box-shadow: 0 0 0 1px rgba(99, 102, 241, 0.16);
    }
    .rsl-step-summary {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      cursor: pointer;
      font-size: 11.5px;
    }
    .rsl-step-summary-txt {
      color: #cbd5e1;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      flex: 1;
    }
    /* v2.1.0 Colored Character-Span Highlight & 1-Click Swap Studio */
    .rsl-char-hl-panel {
      background: #0b1120;
      border: 1px solid rgba(244, 114, 182, 0.42);
      border-radius: 8px;
      padding: 7px 8px;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    .rsl-char-hl-preview {
      background: #090d17;
      border: 1px solid #1e2c44;
      border-radius: 6px;
      padding: 7px 8px;
      font-size: 11.5px;
      line-height: 1.65;
      color: #cbd5e1;
      word-break: break-word;
      max-height: 168px;
      overflow-y: auto;
    }
    .rsl-char-hl-span {
      background: rgba(244, 114, 182, 0.24);
      border-bottom: 1.5px solid #f472b6;
      color: #fbcfe8;
      border-radius: 4px;
      padding: 1px 4px;
      cursor: pointer;
      font-weight: 600;
      transition: background 0.12s, color 0.12s;
    }
    .rsl-char-hl-span:hover {
      background: rgba(244, 114, 182, 0.42);
      color: #ffffff;
    }
    .rsl-char-hl-span.replaced {
      background: rgba(16, 185, 129, 0.22);
      border-bottom-color: #34d399;
      color: #a7f3d0;
    }
    .rsl-char-hl-legend {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      font-size: 10px;
      color: #f9a8d4;
    }
    .rsl-char-hl-dot {
      width: 8px;
      height: 8px;
      border-radius: 2px;
      background: rgba(244, 114, 182, 0.55);
      border: 1px solid #f472b6;
      display: inline-block;
    }
    .rsl-hidden { display: none !important; }
  `;
  document.head.appendChild(st);
}
