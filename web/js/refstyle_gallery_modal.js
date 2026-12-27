/**
 * ComfyUI-RefStyleLoRA — Fullscreen Visual Style Gallery + Dedicated Built-in Character Studio
 *                        + 3-Block 1:1 Character-Replacement Prompt Planner + Canvas Undo (v1.7.0)
 *
 * Pure ES module imported by refstyle_sidebar.js (does NOT call app.registerExtension).
 * - 2-Tab Spacious Fullscreen Workbench:
 *     Tab 1: "🏛️ 风格走廊" (72 curated Krea 2 masterpieces + user-collected local PNGs)
 *     Tab 2: "🎭 内置角色库 (136)" (dedicated spacious card browser: high/medium fidelity + 9 franchises + search + outfit toggle)
 * - 3-Block 1:1 Prompt Architecture (crystal-clear for beginners):
 *     Block ①: Style LoRA Triggers (auto-placed first)
 *     Block ②: Character Subject Slot (emerald highlight — put/pick character here for 1:1 character swap!)
 *     Block ③: 1:1 Pose · Camera · Lighting · Scene Master Template (original character cleanly stripped)
 * - Live color-coded Encoder Preview + 1-click "🚀 一键写入画布" + "↩ 撤销" + "📋 复制完整词 / 分区模板"
 */

const _RSL_GALLERY_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE";
const _RSL_GALLERY_PROVENANCE_ID = "e8478709cbd04b662557c67d";

const MODAL_STYLE_ID = "refstyle-gallery-modal-styles-v161";

const AR_PRESETS_1K = {
  "2:3":  [832, 1248],
  "3:4":  [896, 1152],
  "9:16": [768, 1344],
  "1:1":  [1024, 1024],
  "4:3":  [1152, 896],
  "3:2":  [1248, 832],
  "16:9": [1344, 768],
  "21:9": [1536, 640],
};

const AR_PRESETS_15K = {
  "2:3":  [1024, 1536],
  "3:4":  [1088, 1472],
  "9:16": [896, 1600],
  "1:1":  [1280, 1280],
  "4:3":  [1472, 1088],
  "3:2":  [1536, 1024],
  "16:9": [1600, 896],
  "21:9": [1792, 768],
};

const QUICK_AR_CYCLE = ["2:3", "16:9", "1:1"];

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function getArOrientationInfo(arId) {
  if (arId === "2:3" || arId === "3:4" || arId === "9:16") {
    return { label: `竖 ${arId}`, cls: "rslg-ar-v" };
  }
  if (arId === "1:1") {
    return { label: "方 1:1", cls: "rslg-ar-s" };
  }
  return { label: `横 ${arId || "16:9"}`, cls: "rslg-ar-h" };
}

function getCssAspectRatio(arId) {
  const map = {
    "2:3": "2 / 3",
    "3:4": "3 / 4",
    "9:16": "9 / 16",
    "1:1": "1 / 1",
    "4:3": "4 / 3",
    "3:2": "3 / 2",
    "16:9": "16 / 9",
    "21:9": "21 / 9",
  };
  return map[arId] || "16 / 9";
}

function dimsForAspect(arId, tier = "1k") {
  const tbl = tier === "1.5k" ? AR_PRESETS_15K : AR_PRESETS_1K;
  return tbl[arId] || tbl["16:9"];
}

function buildBuiltinCharacterPrompt(ch, keepOutfit = true) {
  if (!ch) return "";
  const idPart = String(ch.identity_anchor || ch.name_en || ch.name_zh || "").trim();
  const outfitPart = String(ch.canonical_outfit || "").trim();
  if (keepOutfit && outfitPart) {
    return `1girl, solo, ${idPart}; wearing ${outfitPart}`;
  }
  return `1girl, solo, ${idPart}`;
}

// ---------------------------------------------------------------------------
// Canvas Snapshot & 1-Click Undo
// ---------------------------------------------------------------------------

let _lastCanvasSnapshot = null;

export function hasCanvasUndo() {
  return Boolean(_lastCanvasSnapshot);
}

export function snapshotCanvasState({ app, findPrimaryPositivePromptWidget, findPrimaryResolutionTarget }) {
  const graph = app?.graph;
  if (!graph || !Array.isArray(graph._nodes)) return null;

  const snap = {
    ts: Date.now(),
    loraKind: null,
    loraNodeId: null,
    loraData: null,
    promptNodeId: null,
    promptWidgetName: null,
    promptText: null,
    resData: null,
  };

  // 1. Capture active LoRA loader state
  const kreaLoaders = graph._nodes
    .filter((n) => n && (n.comfyClass === "Krea2MultiLoraLoader" || n.type === "Krea2MultiLoraLoader"))
    .sort((a, b) => (a.mode === 0 ? 0 : 1) - (b.mode === 0 ? 0 : 1));
  if (kreaLoaders.length > 0) {
    const node = kreaLoaders[0];
    const slots = [];
    for (let i = 1; i <= 10; i++) {
      const onW = (node.widgets || []).find((w) => w && w.name === `lora_${i}_on`);
      const loraW = (node.widgets || []).find((w) => w && w.name === `lora_${i}`);
      const strW = (node.widgets || []).find((w) => w && w.name === `strength_${i}`);
      if (!loraW) break;
      slots.push({
        idx: i,
        on: Boolean(onW?.value),
        lora: String(loraW.value ?? "None"),
        strength: Number(strW?.value ?? 0.6),
      });
    }
    snap.loraKind = "krea2";
    snap.loraNodeId = node.id;
    snap.loraData = { mode: node.mode, slots };
  } else {
    const powerLoaders = graph._nodes
      .filter((n) => n && typeof n.type === "string" && n.type.includes("Power Lora Loader"))
      .sort((a, b) => (a.mode === 0 ? 0 : 1) - (b.mode === 0 ? 0 : 1));
    if (powerLoaders.length > 0) {
      const node = powerLoaders[0];
      const rows = (node.widgets || [])
        .filter((w) => w && typeof w.name === "string" && w.name.startsWith("lora_") && w.value && typeof w.value === "object")
        .map((w) => ({ name: w.name, value: { ...w.value } }));
      snap.loraKind = "rgthree";
      snap.loraNodeId = node.id;
      snap.loraData = { mode: node.mode, rows };
    } else {
      const nativeLoaders = graph._nodes
        .filter((n) => n && (n.type === "LoraLoaderModelOnly" || n.type === "LoraLoader"))
        .sort((a, b) => (a.mode === 0 ? 0 : 1) - (b.mode === 0 ? 0 : 1));
      if (nativeLoaders.length > 0) {
        const node = nativeLoaders[0];
        const wName = (node.widgets || []).find((w) => w.name === "lora_name");
        const wModel = (node.widgets || []).find((w) => w.name === "strength_model");
        const wClip = (node.widgets || []).find((w) => w.name === "strength_clip");
        snap.loraKind = "native";
        snap.loraNodeId = node.id;
        snap.loraData = {
          mode: node.mode,
          lora_name: wName?.value,
          strength_model: wModel?.value,
          strength_clip: wClip?.value,
        };
      }
    }
  }

  // 2. Capture positive prompt
  try {
    const pf = findPrimaryPositivePromptWidget();
    if (pf && pf.ok && pf.node && pf.widget) {
      snap.promptNodeId = pf.node.id;
      snap.promptWidgetName = pf.widget.name;
      snap.promptText = String(pf.widget.value ?? "");
    }
  } catch {}

  // 3. Capture resolution
  try {
    const rf = findPrimaryResolutionTarget();
    if (rf && rf.ok && rf.wTarget && rf.hTarget) {
      snap.resData = {
        wNodeId: rf.wTarget.node.id,
        wWidgetName: rf.wTarget.widget.name,
        wVal: Number(rf.wTarget.widget.value),
        hNodeId: rf.hTarget.node.id,
        hWidgetName: rf.hTarget.widget.name,
        hVal: Number(rf.hTarget.widget.value),
      };
    }
  } catch {}

  _lastCanvasSnapshot = snap;
  return snap;
}

export function restoreCanvasSnapshot({ app, setNodeWidgetVal, onPromptRestored, onResolutionRestored }) {
  const snap = _lastCanvasSnapshot;
  if (!snap) {
    return { ok: false, message: "暂无可撤销的画布写入记录。" };
  }
  const graph = app?.graph;
  if (!graph || !Array.isArray(graph._nodes)) {
    return { ok: false, message: "未检测到当前画布。" };
  }
  const getNode = (id) =>
    typeof graph.getNodeById === "function"
      ? graph.getNodeById(id)
      : graph._nodes.find((n) => n && n.id === id) || null;

  const restoredParts = [];

  if (snap.loraKind && snap.loraNodeId != null && snap.loraData) {
    const node = getNode(snap.loraNodeId);
    if (node) {
      node.mode = snap.loraData.mode;
      if (snap.loraKind === "krea2") {
        for (const s of snap.loraData.slots) {
          const onW = (node.widgets || []).find((w) => w && w.name === `lora_${s.idx}_on`);
          const loraW = (node.widgets || []).find((w) => w && w.name === `lora_${s.idx}`);
          const strW = (node.widgets || []).find((w) => w && w.name === `strength_${s.idx}`);
          setNodeWidgetVal(node, onW, s.on);
          setNodeWidgetVal(node, loraW, s.lora);
          setNodeWidgetVal(node, strW, s.strength);
        }
        restoredParts.push("LoRA 槽位");
      } else if (snap.loraKind === "rgthree") {
        const snapMap = new Map(snap.loraData.rows.map((r) => [r.name, r.value]));
        for (const w of node.widgets || []) {
          if (w && typeof w.name === "string" && w.name.startsWith("lora_") && w.value && typeof w.value === "object") {
            if (snapMap.has(w.name)) {
              w.value = { ...snapMap.get(w.name) };
            } else {
              w.value = { ...w.value, on: false };
            }
          }
        }
        restoredParts.push("LoRA 列表");
      } else if (snap.loraKind === "native") {
        const wName = (node.widgets || []).find((w) => w.name === "lora_name");
        const wModel = (node.widgets || []).find((w) => w.name === "strength_model");
        const wClip = (node.widgets || []).find((w) => w.name === "strength_clip");
        if (wName && snap.loraData.lora_name !== undefined) setNodeWidgetVal(node, wName, snap.loraData.lora_name);
        if (wModel && snap.loraData.strength_model !== undefined) setNodeWidgetVal(node, wModel, snap.loraData.strength_model);
        if (wClip && snap.loraData.strength_clip !== undefined) setNodeWidgetVal(node, wClip, snap.loraData.strength_clip);
        restoredParts.push("LoRA 节点");
      }
      node.setDirtyCanvas?.(true, true);
    }
  }

  if (snap.promptNodeId != null && snap.promptWidgetName) {
    const pNode = getNode(snap.promptNodeId);
    const pW = (pNode?.widgets || []).find((w) => w && w.name === snap.promptWidgetName);
    if (pNode && pW) {
      setNodeWidgetVal(pNode, pW, snap.promptText ?? "");
      pNode.setDirtyCanvas?.(true, true);
      onPromptRestored?.(snap.promptText ?? "");
      restoredParts.push("正面提示词");
    }
  }

  if (snap.resData) {
    const wNode = getNode(snap.resData.wNodeId);
    const hNode = getNode(snap.resData.hNodeId);
    const wW = (wNode?.widgets || []).find((w) => w && w.name === snap.resData.wWidgetName);
    const hW = (hNode?.widgets || []).find((w) => w && w.name === snap.resData.hWidgetName);
    if (wNode && wW && hNode && hW) {
      setNodeWidgetVal(wNode, wW, snap.resData.wVal);
      setNodeWidgetVal(hNode, hW, snap.resData.hVal);
      wNode.setDirtyCanvas?.(true, true);
      hNode.setDirtyCanvas?.(true, true);
      onResolutionRestored?.(snap.resData.wVal, snap.resData.hVal);
      restoredParts.push(`画幅 ${snap.resData.wVal}×${snap.resData.hVal}`);
    }
  }

  graph.setDirtyCanvas?.(true, true);
  app?.canvas?.setDirty?.(true, true);
  try {
    window.dispatchEvent(new CustomEvent("krea2-catalog-stack-changed"));
  } catch {}
  _lastCanvasSnapshot = null;

  return {
    ok: true,
    message: `↩ 已撤销上次写入并还原：${restoredParts.join(" · ") || "画布状态"}！`,
  };
}

// ---------------------------------------------------------------------------
// Modal Styles (Minimalist Desktop Charcoal Studio)
// ---------------------------------------------------------------------------

function injectModalStyles() {
  if (document.getElementById(MODAL_STYLE_ID)) return;
  const st = document.createElement("style");
  st.id = MODAL_STYLE_ID;
  st.textContent = `
    .rslg-backdrop {
      position: fixed;
      inset: 0;
      z-index: 99990;
      background: rgba(6, 8, 14, 0.80);
      backdrop-filter: blur(8px);
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 14px;
      box-sizing: border-box;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
      color: #e2e8f0;
    }
    .rslg-modal {
      width: min(1600px, 96vw);
      height: min(940px, 92vh);
      background: #10131b;
      border: 1px solid #263042;
      border-radius: 14px;
      box-shadow: 0 28px 80px rgba(0, 0, 0, 0.75);
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }
    .rslg-topbar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 10px 18px;
      background: #151924;
      border-bottom: 1px solid #222b3d;
      flex-shrink: 0;
      flex-wrap: wrap;
    }
    .rslg-brand {
      display: flex;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
    }
    .rslg-main-tabs {
      display: inline-flex;
      background: #0c0f16;
      border: 1px solid #263145;
      border-radius: 9px;
      padding: 3px;
      gap: 4px;
    }
    .rslg-main-tab {
      background: transparent;
      border: none;
      color: #94a3b8;
      font-size: 13px;
      font-weight: 700;
      padding: 6px 14px;
      border-radius: 7px;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      transition: all 0.15s;
    }
    .rslg-main-tab:hover { color: #e2e8f0; }
    .rslg-main-tab.active {
      background: #1e293b;
      color: #f8fafc;
      box-shadow: 0 2px 8px rgba(0, 0, 0, 0.35);
    }
    .rslg-main-tab .tab-pill {
      font-size: 10.5px;
      padding: 1px 6px;
      border-radius: 999px;
      background: rgba(56, 189, 248, 0.16);
      color: #7dd3fc;
      font-variant-numeric: tabular-nums;
    }
    .rslg-formula-strip {
      display: flex;
      align-items: center;
      gap: 6px;
      font-size: 11.5px;
      color: #cbd5e1;
      background: #0d111a;
      border: 1px solid #222c3f;
      border-radius: 8px;
      padding: 4px 10px;
      max-width: 440px;
      overflow: hidden;
      white-space: nowrap;
      text-overflow: ellipsis;
    }
    .rslg-top-tools {
      display: flex;
      align-items: center;
      gap: 7px;
      flex-wrap: wrap;
    }
    .rslg-search {
      width: 230px;
      background: #0d1017;
      border: 1px solid #283347;
      color: #f1f5f9;
      border-radius: 8px;
      padding: 6px 10px;
      font-size: 12.5px;
      outline: none;
    }
    .rslg-search:focus { border-color: #38bdf8; }
    .rslg-btn {
      background: #1b2231;
      color: #e2e8f0;
      border: 1px solid #2e3a50;
      border-radius: 7px;
      padding: 6px 11px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      transition: background 0.14s, border-color 0.14s;
      display: inline-flex;
      align-items: center;
      gap: 5px;
      white-space: nowrap;
    }
    .rslg-btn:hover { background: #263147; border-color: #4b5e80; }
    .rslg-btn:disabled { opacity: 0.45; cursor: not-allowed; }
    .rslg-btn-sm { padding: 3px 8px; font-size: 11px; }
    .rslg-btn-gold {
      background: rgba(245, 158, 11, 0.15);
      border-color: rgba(251, 191, 36, 0.45);
      color: #fde68a;
    }
    .rslg-btn-gold:hover { background: rgba(245, 158, 11, 0.25); }
    .rslg-btn-emerald {
      background: rgba(16, 185, 129, 0.16);
      border-color: rgba(52, 211, 153, 0.48);
      color: #a7f3d0;
    }
    .rslg-btn-emerald:hover { background: rgba(16, 185, 129, 0.26); }
    .rslg-btn-primary {
      background: linear-gradient(135deg, #059669, #10b981);
      border-color: #34d399;
      color: #ffffff;
      padding: 9px 14px;
      font-size: 13px;
    }
    .rslg-btn-primary:hover { background: linear-gradient(135deg, #047857, #059669); }
    .rslg-catbar {
      display: flex;
      align-items: center;
      gap: 6px;
      padding: 8px 18px;
      background: #121620;
      border-bottom: 1px solid #1e2738;
      overflow-x: auto;
      flex-shrink: 0;
    }
    .rslg-cat {
      background: #181e2c;
      border: 1px solid #263145;
      color: #94a3b8;
      border-radius: 999px;
      padding: 4px 12px;
      font-size: 12px;
      cursor: pointer;
      white-space: nowrap;
      transition: all 0.14s;
      font-variant-numeric: tabular-nums;
    }
    .rslg-cat:hover { color: #e2e8f0; border-color: #425372; }
    .rslg-cat.active {
      background: rgba(56, 189, 248, 0.16);
      border-color: rgba(56, 189, 248, 0.55);
      color: #e0f2fe;
      font-weight: 600;
    }
    .rslg-cat.active-green {
      background: rgba(16, 185, 129, 0.18);
      border-color: rgba(52, 211, 153, 0.58);
      color: #a7f3d0;
      font-weight: 600;
    }
    .rslg-body {
      flex: 1;
      display: flex;
      min-height: 0;
      overflow: hidden;
    }
    .rslg-left {
      flex: 1;
      display: flex;
      flex-direction: column;
      min-width: 0;
      overflow: hidden;
    }
    .rslg-collector {
      background: #151b28;
      border-bottom: 1px solid #29364d;
      padding: 12px 18px;
      display: flex;
      flex-direction: column;
      gap: 10px;
      flex-shrink: 0;
    }
    .rslg-collector-grid {
      display: grid;
      grid-template-columns: 185px 1fr;
      gap: 14px;
      align-items: start;
    }
    .rslg-drop {
      border: 1.5px dashed #3b4c6b;
      border-radius: 10px;
      background: #0d1119;
      min-height: 150px;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      text-align: center;
      padding: 10px;
      cursor: pointer;
      color: #94a3b8;
      font-size: 12px;
      overflow: hidden;
    }
    .rslg-drop:hover, .rslg-drop.dragover { border-color: #60a5fa; color: #e0f2fe; }
    .rslg-drop img { width: 100%; height: 148px; object-fit: cover; border-radius: 6px; }
    .rslg-grid-scroll {
      flex: 1;
      overflow-y: auto;
      padding: 14px 18px 22px;
    }
    .rslg-grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(212px, 1fr));
      gap: 12px;
    }
    .rslg-card {
      position: relative;
      border-radius: 10px;
      overflow: hidden;
      background: #161b26;
      border: 1.5px solid #232d40;
      cursor: pointer;
      transition: transform 0.16s, border-color 0.16s, box-shadow 0.16s;
      display: flex;
      flex-direction: column;
    }
    .rslg-card:hover {
      transform: translateY(-2px);
      border-color: #4b5e80;
      box-shadow: 0 10px 24px rgba(0, 0, 0, 0.45);
    }
    .rslg-card.selected {
      border-color: #38bdf8;
      box-shadow: 0 0 0 2px rgba(56, 189, 248, 0.28), 0 12px 26px rgba(0, 0, 0, 0.52);
    }
    .rslg-card-imgwrap {
      position: relative;
      width: 100%;
      aspect-ratio: 4 / 3;
      background: #0b0e14;
      overflow: hidden;
    }
    .rslg-card-imgwrap img {
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
      transition: transform 0.28s ease;
    }
    .rslg-card:hover .rslg-card-imgwrap img { transform: scale(1.045); }
    .rslg-ar-chip {
      position: absolute;
      top: 7px;
      left: 7px;
      z-index: 3;
      padding: 2px 7px;
      border-radius: 6px;
      font-size: 10.5px;
      font-weight: 700;
      backdrop-filter: blur(6px);
      border: 1px solid rgba(255, 255, 255, 0.22);
      cursor: pointer;
      user-select: none;
      font-variant-numeric: tabular-nums;
      transition: transform 0.12s;
    }
    .rslg-ar-chip:hover { transform: scale(1.08); }
    .rslg-ar-v { background: rgba(37, 99, 235, 0.78); color: #eff6ff; }
    .rslg-ar-h { background: rgba(217, 119, 6, 0.78); color: #fffbeb; }
    .rslg-ar-s { background: rgba(124, 58, 237, 0.78); color: #f5f3ff; }
    .rslg-card-top-right {
      position: absolute;
      top: 7px;
      right: 7px;
      z-index: 3;
      display: flex;
      gap: 4px;
    }
    .rslg-mini-badge {
      padding: 2px 6px;
      border-radius: 6px;
      font-size: 10px;
      font-weight: 600;
      background: rgba(12, 16, 24, 0.78);
      color: #cbd5e1;
      border: 1px solid rgba(148, 163, 184, 0.25);
      backdrop-filter: blur(4px);
      font-variant-numeric: tabular-nums;
    }
    .rslg-mini-badge.ok { color: #6ee7b7; border-color: rgba(52, 211, 153, 0.42); }
    .rslg-mini-badge.user { color: #fde68a; border-color: rgba(251, 191, 36, 0.5); }
    .rslg-card-meta {
      padding: 8px 10px 9px;
      display: flex;
      flex-direction: column;
      gap: 3px;
    }
    .rslg-card-title {
      font-size: 12.5px;
      font-weight: 700;
      color: #f1f5f9;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .rslg-card-sub {
      font-size: 11px;
      color: #94a3b8;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    /* Dedicated Character Picker Grid (Tab 2) */
    .rslg-char-toolbar {
      padding: 12px 18px;
      background: #121620;
      border-bottom: 1px solid #1e2738;
      display: flex;
      flex-direction: column;
      gap: 9px;
      flex-shrink: 0;
    }
    .rslg-char-grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(230px, 1fr));
      gap: 10px;
    }
    .rslg-char-card {
      background: #161b26;
      border: 1.5px solid #232d40;
      border-radius: 10px;
      padding: 11px 12px;
      cursor: pointer;
      display: flex;
      flex-direction: column;
      gap: 5px;
      transition: border-color 0.14s, background 0.14s, transform 0.12s;
    }
    .rslg-char-card:hover {
      border-color: #4b5e80;
      background: #1b2230;
      transform: translateY(-1px);
    }
    .rslg-char-card.selected {
      border-color: #10b981;
      background: rgba(16, 185, 129, 0.11);
      box-shadow: 0 0 0 2px rgba(16, 185, 129, 0.24);
    }
    .rslg-char-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
    }
    .rslg-char-name {
      font-size: 13.5px;
      font-weight: 700;
      color: #f8fafc;
    }
    .rslg-char-en {
      font-size: 11px;
      color: #94a3b8;
    }
    .rslg-char-lock {
      font-size: 11px;
      color: #7dd3fc;
      line-height: 1.35;
      display: -webkit-box;
      -webkit-line-clamp: 2;
      -webkit-box-orient: vertical;
      overflow: hidden;
    }
    /* Right Sticky Inspector */
    .rslg-right {
      width: 440px;
      flex-shrink: 0;
      background: #131722;
      border-left: 1px solid #222b3d;
      display: flex;
      flex-direction: column;
      min-height: 0;
    }
    .rslg-right-scroll {
      flex: 1;
      overflow-y: auto;
      padding: 13px 16px;
      display: flex;
      flex-direction: column;
      gap: 11px;
    }
    .rslg-preview-row {
      display: grid;
      grid-template-columns: 155px 1fr;
      gap: 12px;
      align-items: center;
      background: #0d111a;
      border: 1px solid #222c3e;
      border-radius: 10px;
      padding: 9px;
    }
    .rslg-preview-stage {
      display: flex;
      align-items: center;
      justify-content: center;
      height: 132px;
      overflow: hidden;
      background: #080a10;
      border-radius: 7px;
    }
    .rslg-preview-frame {
      max-width: 146px;
      max-height: 126px;
      height: 122px;
      width: auto;
      border-radius: 6px;
      overflow: hidden;
      border: 1px solid rgba(56, 189, 248, 0.38);
      transition: aspect-ratio 0.2s ease;
    }
    .rslg-preview-frame img {
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
    }
    .rslg-sec-title {
      font-size: 11.5px;
      font-weight: 700;
      color: #94a3b8;
      letter-spacing: 0.25px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
    }
    .rslg-lora-row {
      display: flex;
      align-items: center;
      gap: 6px;
      padding: 5px 8px;
      border-radius: 7px;
      background: #181e2c;
      border: 1px solid #243045;
      font-size: 11.5px;
    }
    .rslg-lora-row.missing { opacity: 0.65; border-style: dashed; }
    .rslg-lora-name {
      flex: 1;
      min-width: 0;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      color: #e2e8f0;
    }
    .rslg-num {
      font-variant-numeric: tabular-nums;
      font-size: 11px;
      color: #7dd3fc;
      width: 34px;
      text-align: right;
    }
    /* 3-Block 1:1 Prompt Planner */
    .rslg-planner {
      background: #0f1420;
      border: 1px solid #253249;
      border-radius: 10px;
      padding: 10px 11px;
      display: flex;
      flex-direction: column;
      gap: 9px;
    }
    .rslg-roadmap {
      display: flex;
      align-items: center;
      gap: 4px;
      flex-wrap: wrap;
      font-size: 10.5px;
      padding-bottom: 6px;
      border-bottom: 1px solid #1e293b;
    }
    .rslg-step-chip {
      padding: 2px 7px;
      border-radius: 5px;
      font-weight: 700;
    }
    .rslg-s1 { background: rgba(139, 92, 246, 0.18); color: #ddd6fe; border: 1px solid rgba(167, 139, 250, 0.35); }
    .rslg-s2 { background: rgba(16, 185, 129, 0.22); color: #a7f3d0; border: 1px solid rgba(52, 211, 153, 0.52); }
    .rslg-s3 { background: rgba(56, 189, 248, 0.16); color: #bae6fd; border: 1px solid rgba(56, 189, 248, 0.35); }
    .rslg-block {
      border-radius: 8px;
      padding: 8px 9px;
      display: flex;
      flex-direction: column;
      gap: 5px;
    }
    .rslg-block-1 {
      background: rgba(139, 92, 246, 0.08);
      border: 1px solid rgba(167, 139, 250, 0.28);
    }
    .rslg-block-2 {
      background: rgba(16, 185, 129, 0.10);
      border: 1.5px solid rgba(52, 211, 153, 0.55);
      box-shadow: 0 0 0 1px rgba(16, 185, 129, 0.12);
    }
    .rslg-block-3 {
      background: rgba(56, 189, 248, 0.07);
      border: 1px solid rgba(56, 189, 248, 0.28);
    }
    .rslg-encoder-preview {
      background: #0a0d14;
      border: 1px solid #1f2a3d;
      border-radius: 7px;
      padding: 7px 9px;
      font-size: 11px;
      line-height: 1.5;
      max-height: 105px;
      overflow-y: auto;
      word-break: break-word;
    }
    .rslg-enc-t1 { color: #c4b5fd; font-weight: 600; }
    .rslg-enc-t2 { color: #6ee7b7; background: rgba(16, 185, 129, 0.16); padding: 1px 3px; border-radius: 3px; font-weight: 600; }
    .rslg-enc-t3 { color: #94a3b8; }
    .rslg-input, .rslg-select, .rslg-textarea {
      width: 100%;
      box-sizing: border-box;
      background: #0b0e15;
      border: 1px solid #283347;
      color: #f1f5f9;
      border-radius: 7px;
      padding: 6px 9px;
      font-size: 12px;
      outline: none;
      font-family: inherit;
    }
    .rslg-input:focus, .rslg-select:focus, .rslg-textarea:focus { border-color: #38bdf8; }
    .rslg-textarea { min-height: 64px; resize: vertical; line-height: 1.45; }
    .rslg-footer {
      padding: 11px 16px;
      background: #151924;
      border-top: 1px solid #222b3d;
      display: flex;
      flex-direction: column;
      gap: 7px;
      flex-shrink: 0;
    }
    .rslg-toast {
      font-size: 11.5px;
      padding: 6px 9px;
      border-radius: 7px;
      background: rgba(16, 185, 129, 0.14);
      border: 1px solid rgba(52, 211, 153, 0.35);
      color: #a7f3d0;
      line-height: 1.45;
      white-space: pre-line;
    }
    .rslg-toast.err {
      background: rgba(239, 68, 68, 0.14);
      border-color: rgba(248, 113, 113, 0.4);
      color: #fecaca;
    }
    .rslg-hidden { display: none !important; }
    @media (max-width: 1020px) {
      .rslg-body { flex-direction: column; }
      .rslg-right { width: 100%; max-height: 52%; border-left: none; border-top: 1px solid #222b3d; }
    }
  `;
  document.head.appendChild(st);
}

// ---------------------------------------------------------------------------
// Main Fullscreen Style Gallery & Character Studio Modal
// ---------------------------------------------------------------------------

export async function openStyleGalleryModal(ctx) {
  injectModalStyles();

  const existing = document.getElementById("rsl-style-gallery-backdrop");
  if (existing) existing.remove();

  const {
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
    onAppliedToSidebar,
    onUndoApplied,
    onGalleryCountChanged,
    initialTab = "gallery",
  } = ctx;

  const gState = {
    activeTab: initialTab === "characters" ? "characters" : "gallery",
    cards: [],
    categories: [],
    builtinCount: 0,
    userCount: 0,
    activeCategory: "全部",
    search: "",
    selectedId: "",
    cardArOverride: {},
    cardLoraState: {},
    arTier: "1k",

    // Dedicated Built-in Character Studio state (Tab 2)
    builtinItems: [],
    builtinFranchises: [],
    builtinHighCount: 0,
    builtinMediumCount: 0,
    charFidelityFilter: "all", // "all" | "high" | "medium"
    charFranchiseFilter: "全部作品",
    charSearch: "",

    // Active Block ② Character selection shared across both tabs
    charMode: "original", // "original" | "builtin" | "custom"
    selectedBuiltinId: "",
    builtinKeepOutfit: true,
    customCharText: "",
    // Editable Block ① / Block ③ overrides per card
    cardTriggersOverride: {},
    cardSceneOverride: {},

    // Collector drawer state
    collectorOpen: false,
    colImgB64: "",
    colParsed: null,
  };

  const backdrop = document.createElement("div");
  backdrop.id = "rsl-style-gallery-backdrop";
  backdrop.className = "rslg-backdrop";
  backdrop.dataset.rslSig = _RSL_GALLERY_PROVENANCE_ID;
  backdrop.innerHTML = `
    <div class="rslg-modal" role="dialog" aria-modal="true" aria-label="RefStyle 大屏风格走廊与角色工作台">
      <div class="rslg-topbar">
        <div class="rslg-brand">
          <div class="rslg-main-tabs">
            <button class="rslg-main-tab active" data-gtab="gallery">🏛️ 风格走廊 <span class="tab-pill" data-g="tab-gal-cnt">72</span></button>
            <button class="rslg-main-tab" data-gtab="characters">🎭 内置角色库 <span class="tab-pill" data-g="tab-char-cnt">136</span></button>
          </div>
          <div class="rslg-formula-strip" data-g="formula-strip" title="当前组合：选定风格 × 选定角色">正在加载...</div>
        </div>
        <div class="rslg-top-tools">
          <input class="rslg-search" data-g="search" placeholder="🔎 搜画风、光影、LoRA、标签..." />
          <button class="rslg-btn rslg-btn-gold" data-ga="toggle-collector" data-g="col-toggle-btn">⭐ 收藏本地图</button>
          <button class="rslg-btn" data-ga="refresh" title="刷新走廊与本地 LoRA 状态">🔄</button>
          <button class="rslg-btn" data-ga="close">✕ 关闭</button>
        </div>
      </div>

      <div class="rslg-body">
        <!-- Left Main Pane: switches cleanly between Tab 1 (Gallery) and Tab 2 (136 Built-in Characters) -->
        <div class="rslg-left">
          <!-- TAB 1: Style Gallery View -->
          <div data-g="pane-gallery" style="display:flex; flex-direction:column; height:100%; min-height:0;">
            <div class="rslg-catbar" data-g="catbar"></div>

            <!-- Local PNG Collector Drawer -->
            <div class="rslg-collector rslg-hidden" data-g="collector">
              <div style="display:flex; align-items:center; justify-content:space-between;">
                <span style="font-size:12.5px; font-weight:700; color:#fde68a;">⭐ 收藏我的本地 ComfyUI 成图到个人走廊（自动读 PNG 元数据 · 存在插件仓外升级不丢）</span>
                <button class="rslg-btn rslg-btn-sm" data-ga="toggle-collector">收起</button>
              </div>
              <div class="rslg-collector-grid">
                <div class="rslg-drop" data-g="col-drop">
                  <span>🖼️ 拖入 / 点击选择<br/>ComfyUI PNG 成图<br/><span style="font-size:10.5px; color:#64748b;">自动提取 LoRA、权重与提示词</span></span>
                  <input type="file" accept="image/png,image/jpeg,image/webp" class="rslg-hidden" data-g="col-file" />
                </div>
                <div style="display:flex; flex-direction:column; gap:7px;">
                  <div style="display:grid; grid-template-columns:1.2fr 1fr; gap:7px;">
                    <input class="rslg-input" data-g="col-title" placeholder="给这套风格起个标题（如：雨夜霓虹胶片）" />
                    <select class="rslg-select" data-g="col-cat"></select>
                  </div>
                  <input class="rslg-input" data-g="col-summary" placeholder="一句话画风备注（留空自动按 LoRA 生成）" />
                  <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap;">
                    <label style="font-size:11.5px; color:#cbd5e1; display:inline-flex; align-items:center; gap:5px; cursor:pointer;">
                      <input type="checkbox" data-g="col-strip-char" checked />
                      自动剥离角色 LoRA（只保留纯画风配方，方便换角）
                    </label>
                    <span data-g="col-meta-status" style="font-size:11px; color:#7dd3fc;">等待选择图片...</span>
                  </div>
                  <textarea class="rslg-textarea" style="min-height:48px;" data-g="col-prompt" placeholder="正向提示词（选图后自动解析填入，也可手动编辑）"></textarea>
                  <div style="display:flex; align-items:center; justify-content:space-between; gap:8px;">
                    <div data-g="col-loras-preview" style="font-size:11px; color:#94a3b8; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; flex:1;"></div>
                    <button class="rslg-btn rslg-btn-primary" style="padding:6px 14px; font-size:12px;" data-ga="col-save">💾 确认收藏进走廊</button>
                  </div>
                </div>
              </div>
            </div>

            <div class="rslg-grid-scroll">
              <div class="rslg-grid" data-g="grid"></div>
            </div>
          </div>

          <!-- TAB 2: Dedicated Spacious Built-in Character Studio (136 Characters) -->
          <div data-g="pane-characters" class="rslg-hidden" style="display:flex; flex-direction:column; height:100%; min-height:0;">
            <div class="rslg-char-toolbar">
              <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                <input class="rslg-input" style="flex:1; min-width:220px;" data-g="char-search-input" placeholder="🔎 搜中文名 / 英文名 / 别名 / 作品（如：知更鸟、守岸人、芙宁娜、miku、星铁、鸣潮）..." />
                <button class="rslg-cat active-green" data-gfid="all" data-g="fid-all">全部 (136)</button>
                <button class="rslg-cat" data-gfid="high" data-g="fid-high">🟢 高度还原 (77)</button>
                <button class="rslg-cat" data-gfid="medium" data-g="fid-medium">🟡 中度还原 (59)</button>
              </div>
              <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap;">
                <div style="display:flex; align-items:center; gap:5px; overflow-x:auto; flex:1;" data-g="char-franchise-bar"></div>
                <div style="display:flex; align-items:center; gap:8px; flex-shrink:0;">
                  <label style="font-size:11.5px; color:#a7f3d0; display:inline-flex; align-items:center; gap:5px; cursor:pointer; background:rgba(16,185,129,0.12); padding:3px 9px; border-radius:999px; border:1px solid rgba(52,211,153,0.35);">
                    <input type="checkbox" data-g="char-outfit-global" checked />
                    附带原作服装
                  </label>
                  <button class="rslg-btn rslg-btn-sm" data-ga="use-original-char" title="切回当前风格卡片原本自带的角色">↩ 用原图角色</button>
                  <button class="rslg-btn rslg-btn-sm" data-ga="back-to-gallery">← 回风格走廊</button>
                </div>
              </div>
            </div>
            <div class="rslg-grid-scroll">
              <div class="rslg-char-grid" data-g="char-grid"></div>
            </div>
          </div>
        </div>

        <!-- Right Sticky Inspector & 3-Block 1:1 Encoder Prompt Planner -->
        <div class="rslg-right">
          <div class="rslg-right-scroll" data-g="inspector">
            <div style="color:#64748b; text-align:center; padding:48px 12px;">正在加载风格走廊...</div>
          </div>
          <div class="rslg-footer">
            <div data-g="footer-msg" class="rslg-toast rslg-hidden"></div>
            <div style="display:flex; gap:6px;">
              <button class="rslg-btn rslg-btn-primary" style="flex:1; justify-content:center;" data-ga="apply-canvas">🚀 一键写入画布（LoRA + 词 + 画幅）</button>
              <button class="rslg-btn" data-ga="undo-canvas" data-g="undo-btn" title="还原写入前的画布 LoRA、提示词与分辨率" ${hasCanvasUndo() ? "" : "disabled"}>↩ 撤销</button>
            </div>
            <div style="display:flex; gap:6px;">
              <button class="rslg-btn rslg-btn-sm" style="flex:1; justify-content:center;" data-ga="copy-prompt">📋 复制完整提示词（直接丢进编码器）</button>
              <button class="rslg-btn rslg-btn-sm" style="flex:1; justify-content:center; border-color:rgba(52,211,153,0.42); color:#a7f3d0;" data-ga="copy-template" title="复制带明确【替换角色区】标记的模板，粘贴到任意编码器一眼知道改哪里">🧩 复制分区替换模板</button>
            </div>
          </div>
        </div>
      </div>
    </div>
  `;
  document.body.appendChild(backdrop);

  const $g = (sel) => backdrop.querySelector(sel);

  function showFooterToast(msg, isErr = false) {
    const el = $g('[data-g="footer-msg"]');
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle("err", Boolean(isErr));
    el.classList.remove("rslg-hidden");
  }

  function updateUndoBtn() {
    const btn = $g('[data-g="undo-btn"]');
    if (btn) btn.disabled = !hasCanvasUndo();
  }

  function getSelectedCard() {
    return gState.cards.find((c) => c.id === gState.selectedId) || gState.cards[0] || null;
  }

  function getSelectedBuiltinChar() {
    return gState.builtinItems.find((x) => x.id === gState.selectedBuiltinId) || null;
  }

  function getCardAspect(card) {
    return gState.cardArOverride[card.id] || card.aspect_id || "16:9";
  }

  function ensureCardLoraState(card) {
    if (!gState.cardLoraState[card.id]) {
      gState.cardLoraState[card.id] = (card.loras || []).map((l) => ({
        ...l,
        checked: Boolean(l.installed),
      }));
    }
    return gState.cardLoraState[card.id];
  }

  // --- 3-Block 1:1 Structured Prompt Accessors ---
  function isMultiSubjectCharText(charText) {
    const s = String(charText || "").trim();
    if (!s) return false;
    return /\b(2girls|2boys|2people|3girls|3boys|multiple\s+girls|multiple\s+boys|duo|couple|pair\s+of)\b|双人|两人|两个|三人|二人/i.test(
      s
    );
  }

  function sanitizeSceneForCharSwap(sceneText, isSingleChar) {
    let s = String(sceneText || "").trim();
    if (!s || !isSingleChar) return s;
    // Strip stray subject-count tags (protects user-collected PNGs & custom scene edits from spawning a 2nd person)
    s = s.replace(/\b(?:1girl|1boy|2girls|2boys|2people|solo|multiple\s+girls)\b/gi, "");
    s = s.replace(/\s*,\s*(?:,\s*)+/g, ", ").replace(/^[\s,，;；]+/, "").replace(/[\s,，;；]+$/, "").trim();
    return s;
  }

  function buildCharSwapSoloLock(card) {
    if (!card || gState.charMode === "original") return "";
    const b2 = getBlock2Character(card).trim();
    if (!b2 || isMultiSubjectCharText(b2)) return "";
    if (gState.charMode === "builtin" && gState.builtinKeepOutfit) {
      return "strictly ONE single character only in the entire frame (solo, no second person), keeping this character's exact hair, eyes, and outfit throughout the scene";
    }
    return "strictly ONE single character only in the entire frame (solo, no second person), keeping this character's exact face, hair, and eyes";
  }

  function getBlock1Triggers(card) {
    if (!card) return "";
    if (gState.cardTriggersOverride[card.id] !== undefined) {
      return gState.cardTriggersOverride[card.id];
    }
    return String(card.triggers_prefix ?? (card.triggers || []).join(", ")).trim();
  }

  function getBlock2Character(card) {
    if (gState.charMode === "builtin") {
      const ch = getSelectedBuiltinChar();
      if (ch) return buildBuiltinCharacterPrompt(ch, gState.builtinKeepOutfit);
    }
    if (gState.charMode === "custom") {
      return gState.customCharText.trim();
    }
    return String(card?.original_character || "1girl, solo").trim();
  }

  function getBlock3ScenePose(card) {
    if (!card) return "";
    if (gState.cardSceneOverride[card.id] !== undefined) {
      return gState.cardSceneOverride[card.id];
    }
    return String(card.scene_pose_block || card.original_prompt || "").trim();
  }

  function assembleEncoderPrompt(card) {
    if (!card) return "";
    const b1 = getBlock1Triggers(card).trim();
    const b2 = getBlock2Character(card).trim();
    const soloLock = buildCharSwapSoloLock(card);
    const rawB3 = getBlock3ScenePose(card).trim();
    const b3 = soloLock ? sanitizeSceneForCharSwap(rawB3, true) : rawB3;
    const parts = [];
    if (b1) parts.push(b1.replace(/,\s*$/, ""));
    if (b2) parts.push(b2.replace(/,\s*$/, ""));
    if (soloLock) parts.push(soloLock);
    if (b3) parts.push(b3);
    return parts.join(", ");
  }

  function assembleAnnotatedTemplate(card) {
    if (!card) return "";
    const b1 = getBlock1Triggers(card).trim();
    const b2 = getBlock2Character(card).trim() || "1girl, solo, <在此替换为你的角色名称/外貌/角色LoRA触发词>";
    const soloLock = buildCharSwapSoloLock(card);
    const rawB3 = getBlock3ScenePose(card).trim();
    const b3 = soloLock ? sanitizeSceneForCharSwap(rawB3, true) : rawB3;
    const lines = [];
    if (b1) lines.push(`[① 画风触发词（保持在最前）]\n${b1},`);
    lines.push(`[② 👤 角色替换区（只需替换这一段，即可 1:1 复刻原图！）]\n${b2},`);
    if (soloLock) lines.push(`[🔒 单主体防双人锁定（换角自动注入）]\n${soloLock},`);
    lines.push(`[③ 🎬 1:1 原图动作 · 构图 · 光影 · 场景母版（已去原角色，勿动即可锁定原图神韵）]\n${b3}`);
    return lines.join("\n\n");
  }

  function getActiveCharacterLabel(card) {
    if (gState.charMode === "builtin") {
      const ch = getSelectedBuiltinChar();
      if (ch) {
        const icon = ch.fidelity === "medium" ? "🟡" : "🟢";
        return `${icon} ${ch.name_zh}${gState.builtinKeepOutfit ? " · 含原设服装" : " · 仅特征换装"}`;
      }
    }
    if (gState.charMode === "custom") {
      return "✏️ 自定义角色词";
    }
    return "🖼️ 原图自带角色";
  }

  function updateTopFormulaStrip() {
    const strip = $g('[data-g="formula-strip"]');
    const card = getSelectedCard();
    if (!strip) return;
    const styleName = card ? card.title : "未选风格";
    const charLabel = getActiveCharacterLabel(card);
    strip.innerHTML = `<span style="color:#7dd3fc; font-weight:700;">① ${esc(styleName)}</span> <span style="color:#475569;">×</span> <span style="color:#6ee7b7; font-weight:700;">② ${esc(charLabel)}</span>`;
  }

  function syncActiveTabUI() {
    const isGal = gState.activeTab === "gallery";
    $g('[data-g="pane-gallery"]')?.classList.toggle("rslg-hidden", !isGal);
    $g('[data-g="pane-characters"]')?.classList.toggle("rslg-hidden", isGal);
    $g('[data-g="search"]')?.classList.toggle("rslg-hidden", !isGal);
    $g('[data-g="col-toggle-btn"]')?.classList.toggle("rslg-hidden", !isGal);
    backdrop.querySelectorAll("[data-gtab]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.gtab === gState.activeTab);
    });
    if (!isGal) {
      renderCharacterTab();
    }
  }

  // --- Tab 1 Rendering: Style Gallery ---
  function getFilteredCards() {
    const q = gState.search.trim().toLowerCase();
    return gState.cards.filter((c) => {
      if (gState.activeCategory === "⭐ 我的收藏" && c.scope !== "user") return false;
      if (gState.activeCategory !== "全部" && gState.activeCategory !== "⭐ 我的收藏" && c.category !== gState.activeCategory) {
        return false;
      }
      if (!q) return true;
      const hay = [
        c.title,
        c.category,
        c.summary,
        ...(c.tags || []),
        ...(c.loras || []).map((l) => `${l.display_name} ${l.filename}`),
      ]
        .join(" ")
        .toLowerCase();
      return hay.includes(q);
    });
  }

  function renderCategories() {
    const bar = $g('[data-g="catbar"]');
    if (!bar) return;
    const catCounts = new Map();
    for (const c of gState.cards) {
      catCounts.set(c.category, (catCounts.get(c.category) || 0) + 1);
    }
    const pills = [
      { id: "全部", label: `全部 (${gState.cards.length})` },
      { id: "⭐ 我的收藏", label: `⭐ 我的收藏 (${gState.userCount})` },
      ...gState.categories.map((cat) => ({ id: cat, label: `${cat} (${catCounts.get(cat) || 0})` })),
    ];
    bar.innerHTML = pills
      .map(
        (p) =>
          `<button class="rslg-cat ${gState.activeCategory === p.id ? "active" : ""}" data-gcat="${esc(p.id)}">${esc(p.label)}</button>`
      )
      .join("");

    const colCat = $g('[data-g="col-cat"]');
    if (colCat && !colCat.options.length) {
      colCat.innerHTML = gState.categories.map((cat) => `<option value="${esc(cat)}">${esc(cat)}</option>`).join("");
    }
  }

  function renderGrid() {
    const grid = $g('[data-g="grid"]');
    if (!grid) return;
    const list = getFilteredCards();
    if (!list.length) {
      grid.innerHTML = `<div style="grid-column:1/-1; text-align:center; padding:54px 16px; color:#64748b;">
        ${gState.activeCategory === "⭐ 我的收藏" ? "还没有个人收藏卡片～点上方「⭐ 收藏本地图」拖入一张 ComfyUI 成图即可收录！" : "没有匹配的风格卡片，试试清空搜索词。"}
      </div>`;
      return;
    }
    grid.innerHTML = list
      .map((c) => {
        const ar = getCardAspect(c);
        const arInfo = getArOrientationInfo(ar);
        const isSel = c.id === gState.selectedId;
        const instCls = c.total_lora_count > 0 && c.installed_lora_count === c.total_lora_count ? "ok" : "";
        const loraBadge =
          c.total_lora_count > 0
            ? `<span class="rslg-mini-badge ${instCls}" title="本机已安装风格 LoRA 数">LoRA ${c.installed_lora_count}/${c.total_lora_count}</span>`
            : `<span class="rslg-mini-badge">纯词</span>`;
        const userBadge = c.scope === "user" ? `<span class="rslg-mini-badge user">⭐</span>` : "";
        const thumbUrl = buildApiUrl(c.thumb_url);
        return `
          <div class="rslg-card ${isSel ? "selected" : ""}" data-gid="${esc(c.id)}">
            <div class="rslg-card-imgwrap">
              <span class="rslg-ar-chip ${arInfo.cls}" data-ga="cycle-ar" data-gid="${esc(c.id)}" title="点击循环切换 竖 → 横 → 方 画幅">${esc(arInfo.label)}</span>
              <div class="rslg-card-top-right">${userBadge}${loraBadge}</div>
              <img src="${esc(thumbUrl)}" alt="${esc(c.title)}" loading="lazy" />
            </div>
            <div class="rslg-card-meta">
              <div class="rslg-card-title">${esc(c.title)}</div>
              <div class="rslg-card-sub">${esc(c.summary)}</div>
            </div>
          </div>
        `;
      })
      .join("");
  }

  // --- Tab 2 Rendering: Dedicated Spacious 136 Built-in Character Studio ---
  function renderCharacterTab() {
    // Update fidelity pill counts & active states
    const fAll = $g('[data-g="fid-all"]');
    const fHigh = $g('[data-g="fid-high"]');
    const fMed = $g('[data-g="fid-medium"]');
    if (fAll) {
      fAll.textContent = `全部 (${gState.builtinItems.length})`;
      fAll.classList.toggle("active-green", gState.charFidelityFilter === "all");
    }
    if (fHigh) {
      fHigh.textContent = `🟢 高度还原 (${gState.builtinHighCount})`;
      fHigh.classList.toggle("active-green", gState.charFidelityFilter === "high");
    }
    if (fMed) {
      fMed.textContent = `🟡 中度还原 (${gState.builtinMediumCount})`;
      fMed.classList.toggle("active-green", gState.charFidelityFilter === "medium");
    }

    const outfitChk = $g('[data-g="char-outfit-global"]');
    if (outfitChk) outfitChk.checked = gState.builtinKeepOutfit;

    // Franchise pills
    const fBar = $g('[data-g="char-franchise-bar"]');
    if (fBar) {
      const frList = ["全部作品", ...gState.builtinFranchises];
      fBar.innerHTML = frList
        .map(
          (fr) =>
            `<button class="rslg-cat ${gState.charFranchiseFilter === fr ? "active" : ""}" style="padding:3px 10px; font-size:11.5px;" data-gfr="${esc(fr)}">${esc(fr)}</button>`
        )
        .join("");
    }

    // Filtered character cards
    const grid = $g('[data-g="char-grid"]');
    if (!grid) return;
    const q = gState.charSearch.trim().toLowerCase();
    const list = gState.builtinItems.filter((ch) => {
      if (gState.charFidelityFilter !== "all" && (ch.fidelity || "high") !== gState.charFidelityFilter) {
        return false;
      }
      const grp = ch.group || ch.franchise_zh || "";
      if (gState.charFranchiseFilter !== "全部作品" && grp !== gState.charFranchiseFilter) {
        return false;
      }
      if (!q) return true;
      const hay = [
        ch.name_zh,
        ch.name_en,
        ch.franchise_zh,
        ch.franchise_en,
        ch.group,
        ch.danbooru_tag,
        ...(ch.aliases || []),
      ]
        .join(" ")
        .toLowerCase();
      return hay.includes(q);
    });

    if (!list.length) {
      grid.innerHTML = `<div style="grid-column:1/-1; text-align:center; padding:54px 16px; color:#64748b;">
        没有搜到「${esc(gState.charSearch)}」——你可以在右侧绿色「② 角色主体槽位」里直接手填角色英文名或本地角色 LoRA 触发词，照样 1:1 复刻原图！
      </div>`;
      return;
    }

    grid.innerHTML = list
      .map((ch) => {
        const isSel = gState.charMode === "builtin" && gState.selectedBuiltinId === ch.id;
        const isMed = ch.fidelity === "medium";
        const badge = isMed
          ? `<span class="rslg-mini-badge user">🟡 中度还原</span>`
          : `<span class="rslg-mini-badge ok">🟢 高度还原</span>`;
        return `
          <div class="rslg-char-card ${isSel ? "selected" : ""}" data-gcharid="${esc(ch.id)}">
            <div class="rslg-char-head">
              <span class="rslg-char-name">${esc(ch.name_zh)}</span>
              ${badge}
            </div>
            <div class="rslg-char-en">${esc(ch.name_en)} · ${esc(ch.franchise_zh || ch.group || "")}</div>
            <div class="rslg-char-lock">${esc(ch.hair_eye_lock || ch.identity_anchor || "")}</div>
          </div>
        `;
      })
      .join("");
  }

  // --- Right Panel: Compact Preview + LoRAs + 3-Block 1:1 Encoder Prompt Planner ---
  function updateLiveEncoderPreviewOnly() {
    const card = getSelectedCard();
    if (!card) return;
    const prevEl = $g('[data-g="encoder-preview"]');
    if (!prevEl) return;
    const b1 = getBlock1Triggers(card).trim();
    const b2 = getBlock2Character(card).trim();
    const soloLock = buildCharSwapSoloLock(card);
    const rawB3 = getBlock3ScenePose(card).trim();
    const b3 = soloLock ? sanitizeSceneForCharSwap(rawB3, true) : rawB3;
    const chunks = [];
    if (b1) chunks.push(`<span class="rslg-enc-t1" title="① 画风触发词（最前）">${esc(b1)}</span>`);
    if (b2) chunks.push(`<span class="rslg-enc-t2" title="② 👤 你的角色替换槽位">${esc(b2)}</span>`);
    if (soloLock)
      chunks.push(
        `<span style="color:#5eead4; background:rgba(20,184,166,0.12); padding:1px 4px; border-radius:4px;" title="🔒 单主体防双人锁定（换角自动注入）">${esc(soloLock)}</span>`
      );
    if (b3) chunks.push(`<span class="rslg-enc-t3" title="③ 🎬 1:1 原图动作·构图·光影·场景（已去原角色）">${esc(b3)}</span>`);
    prevEl.innerHTML = chunks.join('<span style="color:#475569;">, </span>');
  }

  function renderInspector() {
    const box = $g('[data-g="inspector"]');
    if (!box) return;
    const card = getSelectedCard();
    updateTopFormulaStrip();
    if (!card) {
      box.innerHTML = `<div style="color:#64748b; text-align:center; padding:48px 12px;">请先在左侧选择一张风格卡片</div>`;
      return;
    }

    const ar = getCardAspect(card);
    const [w, h] = dimsForAspect(ar, gState.arTier);
    const loras = ensureCardLoraState(card);
    const thumbUrl = buildApiUrl(card.thumb_url);

    const b1 = getBlock1Triggers(card);
    const b2 = getBlock2Character(card);
    const b3 = getBlock3ScenePose(card);
    const charLabel = getActiveCharacterLabel(card);

    const loraRowsHtml = loras.length
      ? loras
          .map((l, idx) => {
            const cUrl = `https://civitai.com/search/models?query=${encodeURIComponent(l.display_name || l.filename)}`;
            return `
              <div class="rslg-lora-row ${l.installed ? "" : "missing"}">
                <input type="checkbox" data-glora-chk="${idx}" ${l.checked ? "checked" : ""} ${l.installed ? "" : "disabled"} />
                <span style="font-size:10px;">${l.installed ? "🟢" : "⚪"}</span>
                <span class="rslg-lora-name" title="${esc(l.filename)}">${esc(l.display_name)}</span>
                ${
                  l.installed
                    ? `<input type="range" min="0.05" max="1.25" step="0.05" value="${l.strength}" data-glora-str="${idx}" style="width:66px; accent-color:#38bdf8;" />
                       <span class="rslg-num" data-glora-num="${idx}">${Number(l.strength).toFixed(2)}</span>`
                    : `<a href="${esc(cUrl)}" target="_blank" rel="noopener noreferrer" style="font-size:10.5px; color:#93c5fd; text-decoration:none; white-space:nowrap;">未装 · 搜C站 ↗</a>`
                }
              </div>
            `;
          })
          .join("")
      : `<div style="font-size:11.5px; color:#94a3b8;">该卡无绑定 LoRA，仅写入三段式提示词与画幅。</div>`;

    const arChoices = ["2:3", "3:4", "9:16", "1:1", "4:3", "3:2", "16:9"];
    const arBtnsHtml = arChoices
      .map(
        (id) =>
          `<button class="rslg-cat ${ar === id ? "active" : ""}" style="padding:2px 7px; font-size:10.5px;" data-ga="set-ar" data-ar="${id}">${id}</button>`
      )
      .join("");

    const delBtnHtml =
      card.scope === "user"
        ? `<button class="rslg-btn rslg-btn-sm" style="color:#fda4af; border-color:#7f1d1d;" data-ga="delete-user" data-gid="${esc(card.id)}">🗑️ 删收藏</button>`
        : "";

    box.innerHTML = `
      <!-- Compact Studio Preview Header -->
      <div class="rslg-preview-row">
        <div class="rslg-preview-stage">
          <div class="rslg-preview-frame" style="aspect-ratio:${getCssAspectRatio(ar)};">
            <img src="${esc(thumbUrl)}" alt="${esc(card.title)}" />
          </div>
        </div>
        <div style="display:flex; flex-direction:column; gap:5px; min-width:0;">
          <div style="display:flex; align-items:center; justify-content:space-between; gap:6px;">
            <div style="font-size:14px; font-weight:700; color:#f8fafc; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${esc(card.title)}</div>
            ${delBtnHtml}
          </div>
          <div style="font-size:11px; color:#94a3b8; line-height:1.4;">${esc(card.summary)}</div>
          <div style="display:flex; gap:4px; flex-wrap:wrap;">
            <span class="rslg-mini-badge">${esc(card.category)}</span>
            <span class="rslg-mini-badge ok" style="font-variant-numeric:tabular-nums;">📐 ${ar} · ${w}×${h}</span>
          </div>
          <div style="display:flex; gap:4px; flex-wrap:wrap; margin-top:2px;">
            ${arBtnsHtml}
            <button class="rslg-cat ${gState.arTier === "1.5k" ? "active" : ""}" style="padding:2px 7px; font-size:10.5px;" data-ga="toggle-tier">${gState.arTier === "1.5k" ? "1.5K" : "1K"}</button>
          </div>
        </div>
      </div>

      <!-- 3-Block 1:1 Character-Replacement Prompt Planner (Centerpiece for Beginners!) -->
      <div class="rslg-planner">
        <div class="rslg-sec-title">
          <span style="color:#f8fafc;">🧭 编码器三段式规划（只改绿色区 = 1:1 复刻换角）</span>
        </div>
        <div class="rslg-roadmap">
          <span class="rslg-step-chip rslg-s1">① 画风触发词</span>
          <span style="color:#475569;">→</span>
          <span class="rslg-step-chip rslg-s2">② 👤 角色放这里</span>
          <span style="color:#475569;">→</span>
          <span class="rslg-step-chip rslg-s3">③ 🎬 1:1 动作光影场景</span>
        </div>

        <!-- Block 1: Style Triggers -->
        <div class="rslg-block rslg-block-1">
          <div class="rslg-sec-title">
            <span style="color:#ddd6fe;">① 🎨 画风触发词（自动置于编码器最前）</span>
          </div>
          <input class="rslg-input" style="padding:4px 8px; font-size:11.5px;" data-g="block1-triggers" value="${esc(b1)}" placeholder="（该配方无需触发词，可留空）" />
        </div>

        <!-- Block 2: Character Subject Slot (Prominent Green Focal Box) -->
        <div class="rslg-block rslg-block-2">
          <div class="rslg-sec-title" style="flex-wrap:wrap;">
            <span style="color:#6ee7b7;">② 👤 角色主体槽位 · <b style="color:#ecfdf5;">${esc(charLabel)}</b></span>
            <div style="display:flex; gap:4px;">
              <button class="rslg-btn rslg-btn-sm rslg-btn-emerald" data-ga="open-char-tab">🎭 去角色库挑人 (${gState.builtinItems.length || 136})</button>
              <button class="rslg-btn rslg-btn-sm" data-ga="use-original-char" title="恢复为原图自带角色">↩ 原图角</button>
            </div>
          </div>
          <textarea class="rslg-textarea" style="min-height:66px; border-color:rgba(52,211,153,0.45);" data-g="block2-char" placeholder="点右上角「🎭 去角色库挑人」，或直接把你的角色 LoRA 触发词 / 外貌描述粘贴到这里！">${esc(b2)}</textarea>
          ${
            gState.charMode === "builtin"
              ? `<label style="font-size:11px; color:#a7f3d0; display:inline-flex; align-items:center; gap:5px; cursor:pointer;">
                   <input type="checkbox" data-g="char-outfit-right" ${gState.builtinKeepOutfit ? "checked" : ""} />
                   附带原作服装（取消勾选仅锁定发色/瞳色/特征，套用其他服装）
                 </label>`
              : `<div style="font-size:10.5px; color:#86efac;">💡 新手秘籍：写入编码器后，角色词会自动插在【触发词】和【动作光影场景】正中间，绝不串戏！</div>`
          }
        </div>

        <!-- Block 3: 1:1 Pose/Camera/Lighting/Scene Master Template (Collapsible to keep UI clean!) -->
        <details class="rslg-block rslg-block-3">
          <summary style="cursor:pointer; font-size:11.5px; font-weight:700; color:#bae6fd; list-style:none; display:flex; align-items:center; justify-content:space-between;">
            <span>③ 🎬 1:1 动作 · 构图 · 光影 · 场景母版（已去原角色 · ${b3.length} 字）</span>
            <span style="font-size:10.5px; color:#7dd3fc;">展开微调 ▾</span>
          </summary>
          <textarea class="rslg-textarea" style="min-height:110px; margin-top:6px; font-size:11.5px;" data-g="block3-scene">${esc(b3)}</textarea>
        </details>

        <!-- Color-coded Live Encoder Preview -->
        <div style="display:flex; flex-direction:column; gap:4px;">
          <div class="rslg-sec-title">
            <span>🔍 载入正面提示词编码器后的完整结构预览</span>
            <span style="font-size:10px; color:#6ee7b7;">绿色高亮 = 你的角色所在位置</span>
          </div>
          <div class="rslg-encoder-preview" data-g="encoder-preview"></div>
        </div>
      </div>

      <!-- Compact Style LoRA Stack -->
      <details open style="display:flex; flex-direction:column; gap:5px;">
        <summary class="rslg-sec-title" style="cursor:pointer; list-style:none; margin-bottom:5px;">
          <span>🎛️ 实战风格 LoRA 配方（本机已装 ${card.installed_lora_count}/${card.total_lora_count}）</span>
          <span style="font-size:10.5px; color:#64748b;">未装自动跳过防红框 ▾</span>
        </summary>
        <div style="display:flex; flex-direction:column; gap:5px;">
          ${loraRowsHtml}
        </div>
      </details>
    `;

    updateLiveEncoderPreviewOnly();
  }

  async function loadData(preferId = "") {
    const [galRes, charRes] = await Promise.all([
      apiGet("/refstyle/gallery/list"),
      gState.builtinItems.length ? Promise.resolve(null) : apiGet("/refstyle/builtin_characters"),
    ]);
    if (galRes && galRes.ok) {
      gState.cards = galRes.cards || [];
      gState.categories = galRes.categories || [];
      gState.builtinCount = galRes.builtin_count || 0;
      gState.userCount = galRes.user_count || 0;
      if (preferId && gState.cards.some((c) => c.id === preferId)) {
        gState.selectedId = preferId;
      } else if (!gState.selectedId || !gState.cards.some((c) => c.id === gState.selectedId)) {
        gState.selectedId = gState.cards[0]?.id || "";
      }
      const gCnt = $g('[data-g="tab-gal-cnt"]');
      if (gCnt) gCnt.textContent = String(gState.cards.length);
      onGalleryCountChanged?.({
        builtin_count: gState.builtinCount,
        user_count: gState.userCount,
        total_count: gState.cards.length,
      });
    }
    if (charRes && charRes.ok) {
      // Correctly read `items` (plus backwards-compat fallback to `characters`)
      gState.builtinItems = Array.isArray(charRes.items)
        ? charRes.items
        : Array.isArray(charRes.characters)
        ? charRes.characters
        : [];
      gState.builtinFranchises = Array.isArray(charRes.franchises) ? charRes.franchises : [];
      gState.builtinHighCount = Number(
        charRes.high_count ?? gState.builtinItems.filter((x) => (x.fidelity || "high") === "high").length
      );
      gState.builtinMediumCount = Number(
        charRes.medium_count ?? gState.builtinItems.filter((x) => x.fidelity === "medium").length
      );
      const cCnt = $g('[data-g="tab-char-cnt"]');
      if (cCnt) cCnt.textContent = String(gState.builtinItems.length);
    }
    renderCategories();
    renderGrid();
    syncActiveTabUI();
    renderInspector();
  }

  // --- Collector Helpers ---
  async function handleCollectorFile(file) {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = async () => {
      gState.colImgB64 = String(reader.result || "");
      const drop = $g('[data-g="col-drop"]');
      if (drop) {
        drop.innerHTML = `<img src="${esc(gState.colImgB64)}" alt="preview" /><input type="file" accept="image/png,image/jpeg,image/webp" class="rslg-hidden" data-g="col-file" />`;
      }
      await runCollectorPreviewParse();
    };
    reader.readAsDataURL(file);
  }

  async function runCollectorPreviewParse() {
    if (!gState.colImgB64) return;
    const statusEl = $g('[data-g="col-meta-status"]');
    if (statusEl) statusEl.textContent = "⏳ 正在解析 PNG 元数据...";
    const stripChar = Boolean($g('[data-g="col-strip-char"]')?.checked ?? true);
    const res = await apiPost("/refstyle/gallery/parse_preview", {
      image_b64: gState.colImgB64,
      strip_character_loras: stripChar,
    });
    if (!res || !res.ok) {
      if (statusEl) statusEl.textContent = `⚠️ ${res?.error || "解析失败"}`;
      return;
    }
    gState.colParsed = res;
    if (statusEl) {
      const srcLabel =
        res.meta_source === "comfyui_png"
          ? `✅ ComfyUI 元数据 (${res.natural_width}×${res.natural_height} · ${res.loras.length} 款风格 LoRA)`
          : res.meta_source === "a1111_parameters"
          ? `✅ A1111 参数 (${res.loras.length} 款 LoRA)`
          : `ℹ️ 无内嵌元数据 (${res.natural_width}×${res.natural_height} · 可手填提示词收藏)`;
      statusEl.textContent = srcLabel;
    }
    const pBox = $g('[data-g="col-prompt"]');
    if (pBox && res.prompt) pBox.value = res.prompt;
    const lp = $g('[data-g="col-loras-preview"]');
    if (lp) {
      lp.textContent = res.loras.length
        ? "已提取 LoRA：" + res.loras.map((x) => `${x.display_name}(${x.strength})`).join(" + ")
        : "未检测到风格 LoRA（将保存为纯视觉/提示词参考卡）";
    }
  }

  function closeModal() {
    document.removeEventListener("keydown", onKeyDown);
    backdrop.remove();
  }

  function onKeyDown(e) {
    if (e.key === "Escape") closeModal();
  }
  document.addEventListener("keydown", onKeyDown);

  // --- Click Delegation ---
  backdrop.addEventListener("click", async (e) => {
    if (e.target === backdrop) {
      closeModal();
      return;
    }

    // Main Top Tabs (Gallery <-> Built-in Characters)
    const tabBtn = e.target.closest("[data-gtab]");
    if (tabBtn) {
      gState.activeTab = tabBtn.dataset.gtab;
      syncActiveTabUI();
      return;
    }

    // Gallery category pills
    const catBtn = e.target.closest("[data-gcat]");
    if (catBtn) {
      gState.activeCategory = catBtn.dataset.gcat;
      renderCategories();
      renderGrid();
      return;
    }

    // Character fidelity filter pills
    const fidBtn = e.target.closest("[data-gfid]");
    if (fidBtn) {
      gState.charFidelityFilter = fidBtn.dataset.gfid;
      renderCharacterTab();
      return;
    }

    // Character franchise filter pills
    const frBtn = e.target.closest("[data-gfr]");
    if (frBtn) {
      gState.charFranchiseFilter = frBtn.dataset.gfr;
      renderCharacterTab();
      return;
    }

    // Character card selection (Tab 2)
    const charCard = e.target.closest(".rslg-char-card[data-gcharid]");
    if (charCard) {
      gState.charMode = "builtin";
      gState.selectedBuiltinId = charCard.dataset.gcharid;
      renderCharacterTab();
      renderInspector();
      const ch = getSelectedBuiltinChar();
      if (ch) {
        showFooterToast(`🎭 已将「${ch.name_zh}」填入右侧【② 角色主体槽位】，点「🚀 一键写入画布」即可 1:1 复刻换角！`);
      }
      return;
    }

    // Action buttons
    const actEl = e.target.closest("[data-ga]");
    if (actEl) {
      const act = actEl.dataset.ga;
      if (act === "close") {
        closeModal();
        return;
      }
      if (act === "refresh") {
        await loadData(gState.selectedId);
        return;
      }
      if (act === "open-char-tab") {
        gState.activeTab = "characters";
        syncActiveTabUI();
        setTimeout(() => $g('[data-g="char-search-input"]')?.focus(), 40);
        return;
      }
      if (act === "back-to-gallery") {
        gState.activeTab = "gallery";
        syncActiveTabUI();
        return;
      }
      if (act === "use-original-char") {
        gState.charMode = "original";
        gState.selectedBuiltinId = "";
        renderCharacterTab();
        renderInspector();
        showFooterToast("↩ 已切回当前风格卡的原图自带角色。");
        return;
      }
      if (act === "toggle-collector") {
        gState.collectorOpen = !gState.collectorOpen;
        $g('[data-g="collector"]')?.classList.toggle("rslg-hidden", !gState.collectorOpen);
        return;
      }
      if (act === "cycle-ar") {
        e.stopPropagation();
        const cid = actEl.dataset.gid;
        const card = gState.cards.find((c) => c.id === cid);
        if (!card) return;
        const cur = getCardAspect(card);
        const curIdx = QUICK_AR_CYCLE.indexOf(cur);
        const nextAr = QUICK_AR_CYCLE[(curIdx + 1) % QUICK_AR_CYCLE.length];
        gState.cardArOverride[cid] = nextAr;
        renderGrid();
        if (gState.selectedId === cid) renderInspector();
        return;
      }
      if (act === "set-ar") {
        const card = getSelectedCard();
        if (!card) return;
        gState.cardArOverride[card.id] = actEl.dataset.ar;
        renderGrid();
        renderInspector();
        return;
      }
      if (act === "toggle-tier") {
        gState.arTier = gState.arTier === "1.5k" ? "1k" : "1.5k";
        renderInspector();
        return;
      }
      if (act === "col-save") {
        if (!gState.colImgB64) {
          showFooterToast("请先拖入或选择一张本地图片！", true);
          return;
        }
        actEl.disabled = true;
        try {
          const res = await apiPost("/refstyle/gallery/add", {
            image_b64: gState.colImgB64,
            title: ($g('[data-g="col-title"]')?.value || "").trim(),
            category: $g('[data-g="col-cat"]')?.value || gState.categories[0] || "电影光影与胶片",
            summary: ($g('[data-g="col-summary"]')?.value || "").trim(),
            strip_character_loras: Boolean($g('[data-g="col-strip-char"]')?.checked ?? true),
            custom_prompt: ($g('[data-g="col-prompt"]')?.value || "").trim(),
          });
          if (res && res.ok && res.card) {
            gState.collectorOpen = false;
            gState.colImgB64 = "";
            gState.colParsed = null;
            $g('[data-g="collector"]')?.classList.add("rslg-hidden");
            const tIn = $g('[data-g="col-title"]');
            if (tIn) tIn.value = "";
            const sIn = $g('[data-g="col-summary"]');
            if (sIn) sIn.value = "";
            const pIn = $g('[data-g="col-prompt"]');
            if (pIn) pIn.value = "";
            const drop = $g('[data-g="col-drop"]');
            if (drop) {
              drop.innerHTML = `<span>🖼️ 拖入 / 点击选择<br/>ComfyUI PNG 成图<br/><span style="font-size:10.5px; color:#64748b;">自动提取 LoRA、权重与提示词</span></span><input type="file" accept="image/png,image/jpeg,image/webp" class="rslg-hidden" data-g="col-file" />`;
            }
            gState.activeCategory = "⭐ 我的收藏";
            await loadData(res.card.id);
            showFooterToast(`⭐ 已收藏「${res.card.title}」进个人风格走廊！`);
          } else {
            showFooterToast(`❌ 收藏失败：${res?.error || "未知错误"}`, true);
          }
        } catch (err) {
          showFooterToast(`❌ 收藏异常：${err}`, true);
        } finally {
          actEl.disabled = false;
        }
        return;
      }
      if (act === "delete-user") {
        const cid = actEl.dataset.gid;
        if (!cid) return;
        const res = await apiDelete(`/refstyle/gallery/user/${encodeURIComponent(cid)}`);
        if (res && res.ok) {
          await loadData("");
          showFooterToast("🗑️ 已从个人走廊移除该收藏卡片。");
        } else {
          showFooterToast(`❌ 删除失败：${res?.error || "未知错误"}`, true);
        }
        return;
      }
      if (act === "apply-canvas") {
        const card = getSelectedCard();
        if (!card) return;
        snapshotCanvasState({ app, findPrimaryPositivePromptWidget, findPrimaryResolutionTarget });
        updateUndoBtn();

        const msgs = [];
        let allOk = true;
        const loras = ensureCardLoraState(card).filter((l) => l.installed && l.checked);
        const missingCnt = ensureCardLoraState(card).filter((l) => !l.installed).length;
        // Built-in characters rely on native base-model knowledge: auto-disable stale canvas character LoRAs to prevent dual-character / identity clash
        const clearOldCharLoras = gState.charMode === "builtin";
        const items = loras.map((l) => ({
          rel_path: l.local_rel_path || l.filename,
          display_name: l.display_name,
          strength_model: Number(l.strength),
          strength_clip: Number(l.strength),
        }));
        const lr = applyLorasToCanvas(items, true, clearOldCharLoras, true);
        if (loras.length > 0) {
          msgs.push(
            lr.message +
              (clearOldCharLoras ? "（已自动关闭旧角色 LoRA 防双人/串戏）" : "") +
              (missingCnt > 0 ? `（已安全跳过 ${missingCnt} 款未安装 LoRA）` : "")
          );
          if (!lr.ok) allOk = false;
        } else {
          const cleanHint = lr.ok
            ? clearOldCharLoras
              ? "（已自动关闭旧风格与旧角色 LoRA 防串戏）"
              : "（已自动关闭旧风格 LoRA 防串味）"
            : "";
          msgs.push(
            (missingCnt > 0
              ? `ℹ️ 本机暂未安装该卡的 ${missingCnt} 款风格 LoRA，已改用三段式纯画风提示词写入`
              : `🎨 该卡为纯提示词画风配方，已跳过 LoRA 堆叠`) + cleanHint
          );
        }

        const finalPrompt = assembleEncoderPrompt(card).trim();
        if (finalPrompt) {
          const pr = writePromptToCanvas(finalPrompt);
          msgs.push(pr.message);
          if (!pr.ok) allOk = false;
        }

        const ar = getCardAspect(card);
        const [w, h] = dimsForAspect(ar, gState.arTier);
        const rr = applyResolutionToCanvas(w, h);
        if (rr.ok) {
          msgs.push(rr.message);
        }

        onAppliedToSidebar?.({ card, prompt: finalPrompt, width: w, height: h, arId: ar });
        showFooterToast(msgs.join("\n"), !allOk);
        return;
      }
      if (act === "undo-canvas") {
        const ur = restoreCanvasSnapshot({
          app,
          setNodeWidgetVal,
          onPromptRestored: (txt) => onUndoApplied?.({ prompt: txt }),
          onResolutionRestored: (w, h) => onUndoApplied?.({ width: w, height: h }),
        });
        updateUndoBtn();
        showFooterToast(ur.message, !ur.ok);
        return;
      }
      if (act === "copy-prompt") {
        const card = getSelectedCard();
        const txt = assembleEncoderPrompt(card).trim();
        if (!txt) return;
        try {
          await navigator.clipboard.writeText(txt);
          showFooterToast("📋 已复制完整三段拼接提示词（可直接粘贴进正面提示词编码器）！");
        } catch {
          showFooterToast("复制失败，请手动全选复制。", true);
        }
        return;
      }
      if (act === "copy-template") {
        const card = getSelectedCard();
        const txt = assembleAnnotatedTemplate(card).trim();
        if (!txt) return;
        try {
          await navigator.clipboard.writeText(txt);
          showFooterToast("🧩 已复制带【② 角色替换区】标注的分段模板，以后改角色一眼定位！");
        } catch {
          showFooterToast("复制失败，请手动复制。", true);
        }
        return;
      }
    }

    // Collector dropzone click
    const dropEl = e.target.closest('[data-g="col-drop"]');
    if (dropEl) {
      dropEl.querySelector('[data-g="col-file"]')?.click();
      return;
    }

    // Gallery card click (Tab 1)
    const cardEl = e.target.closest(".rslg-card[data-gid]");
    if (cardEl) {
      gState.selectedId = cardEl.dataset.gid;
      renderGrid();
      renderInspector();
    }
  });

  // --- Input & Change Listeners ---
  backdrop.addEventListener("input", (e) => {
    const t = e.target;
    if (t.matches('[data-g="search"]')) {
      gState.search = t.value;
      renderGrid();
      return;
    }
    if (t.matches('[data-g="char-search-input"]')) {
      gState.charSearch = t.value;
      renderCharacterTab();
      return;
    }
    if (t.matches('[data-g="block1-triggers"]')) {
      const card = getSelectedCard();
      if (card) gState.cardTriggersOverride[card.id] = t.value;
      updateLiveEncoderPreviewOnly();
      return;
    }
    if (t.matches('[data-g="block2-char"]')) {
      gState.charMode = "custom";
      gState.selectedBuiltinId = "";
      gState.customCharText = t.value;
      updateTopFormulaStrip();
      updateLiveEncoderPreviewOnly();
      return;
    }
    if (t.matches('[data-g="block3-scene"]')) {
      const card = getSelectedCard();
      if (card) gState.cardSceneOverride[card.id] = t.value;
      updateLiveEncoderPreviewOnly();
      return;
    }
    if (t.matches("[data-glora-str]")) {
      const card = getSelectedCard();
      if (!card) return;
      const idx = Number(t.dataset.gloraStr);
      const loras = ensureCardLoraState(card);
      if (loras[idx]) {
        loras[idx].strength = Number(t.value);
        const num = $g(`[data-glora-num="${idx}"]`);
        if (num) num.textContent = Number(t.value).toFixed(2);
      }
      return;
    }
  });

  backdrop.addEventListener("change", async (e) => {
    const t = e.target;
    if (t.matches('[data-g="col-file"]')) {
      await handleCollectorFile(t.files?.[0]);
      return;
    }
    if (t.matches('[data-g="col-strip-char"]')) {
      await runCollectorPreviewParse();
      return;
    }
    if (t.matches("[data-glora-chk]")) {
      const card = getSelectedCard();
      if (!card) return;
      const idx = Number(t.dataset.gloraChk);
      const loras = ensureCardLoraState(card);
      if (loras[idx]) loras[idx].checked = Boolean(t.checked);
      return;
    }
    if (t.matches('[data-g="char-outfit-global"]') || t.matches('[data-g="char-outfit-right"]')) {
      gState.builtinKeepOutfit = Boolean(t.checked);
      const gChk = $g('[data-g="char-outfit-global"]');
      const rChk = $g('[data-g="char-outfit-right"]');
      if (gChk) gChk.checked = gState.builtinKeepOutfit;
      if (rChk) rChk.checked = gState.builtinKeepOutfit;
      renderInspector();
      return;
    }
  });

  // Drag & drop support for collector dropzone
  backdrop.addEventListener("dragover", (e) => {
    const drop = e.target.closest('[data-g="col-drop"]');
    if (!drop) return;
    e.preventDefault();
    e.stopPropagation();
    drop.classList.add("dragover");
  });
  backdrop.addEventListener("dragleave", (e) => {
    const drop = e.target.closest('[data-g="col-drop"]');
    if (drop) drop.classList.remove("dragover");
  });
  backdrop.addEventListener("drop", async (e) => {
    const drop = e.target.closest('[data-g="col-drop"]');
    if (!drop) return;
    e.preventDefault();
    e.stopPropagation();
    drop.classList.remove("dragover");
    const file = e.dataTransfer?.files?.[0];
    if (file) await handleCollectorFile(file);
  });

  await loadData();
}
