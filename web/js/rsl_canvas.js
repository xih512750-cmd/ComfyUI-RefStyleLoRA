/**
 * ComfyUI-RefStyleLoRA — Canvas Graph I/O, Negative Prompt Wiring, Auto-Queue Runner
 *                        & 15-Step Recipe History Snapshot Stack (v1.8.1)
 *
 * Pure native ES Module (zero build step).
 */

import { app } from "../../../scripts/app.js";
import { apiGet, apiPost, buildApiUrl, blobUrlToDataUrl } from "./rsl_api.js";

export const _RSL_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE";
export const _RSL_PROVENANCE_ID = "e8478709cbd04b662557c67d";

export const ASPECT_RATIO_PRESETS = [
  { id: "2:3",  label: "2:3",  tag: "竖图", rw: 2,  rh: 3,  sizes: { "1k": [832, 1248],  "1.5k": [1024, 1536], "sd15": [512, 768] } },
  { id: "3:4",  label: "3:4",  tag: "人像", rw: 3,  rh: 4,  sizes: { "1k": [896, 1152],  "1.5k": [1088, 1472], "sd15": [576, 768] } },
  { id: "9:16", label: "9:16", tag: "竖屏", rw: 9,  rh: 16, sizes: { "1k": [768, 1344],  "1.5k": [896, 1600],  "sd15": [512, 896] } },
  { id: "1:1",  label: "1:1",  tag: "方图", rw: 1,  rh: 1,  sizes: { "1k": [1024, 1024], "1.5k": [1280, 1280], "sd15": [512, 512] } },
  { id: "4:3",  label: "4:3",  tag: "经典", rw: 4,  rh: 3,  sizes: { "1k": [1152, 896],  "1.5k": [1472, 1088], "sd15": [768, 576] } },
  { id: "3:2",  label: "3:2",  tag: "摄影", rw: 3,  rh: 2,  sizes: { "1k": [1248, 832],  "1.5k": [1536, 1024], "sd15": [768, 512] } },
  { id: "16:9", label: "16:9", tag: "宽屏", rw: 16, rh: 9,  sizes: { "1k": [1344, 768],  "1.5k": [1600, 896],  "sd15": [896, 512] } },
  { id: "21:9", label: "21:9", tag: "电影", rw: 21, rh: 9,  sizes: { "1k": [1536, 640],  "1.5k": [1792, 768],  "sd15": [1024, 448] } },
];

export const QUICK_FRAMING_CHIPS = [
  { id: "closeup",   label: "特写",       promptHint: "close-up portrait framing" },
  { id: "halfbody",  label: "半身",       promptHint: "upper body / waist-up medium shot" },
  { id: "fullbody",  label: "全身",       promptHint: "full-body shot showing full silhouette" },
  { id: "highangle", label: "俯拍",       promptHint: "high-angle bird's-eye camera perspective" },
  { id: "lowangle",  label: "仰拍",       promptHint: "dramatic low-angle camera looking up" },
  { id: "cinematic", label: "电影广角",   promptHint: "cinematic wide-angle composition with strong depth of field" },
  { id: "notext",    label: "🚫 无画面文字", promptHint: "clean illustration with strictly no text, no watermark, no typography, no logos" },
];

export function isCharacterLora(loraName) {
  const low = String(loraName || "").toLowerCase();
  const hints = [
    "01_角色", "\\角色\\", "/角色/", "character", "/char/", "\\char\\", "/cos", "\\cos",
    "鸣潮", "wuwa", "绝区零", "zzz", "原神", "genshin", "星铁", "崩铁", "hsr",
    "碧蓝档案", "blue_archive", "明日方舟", "arknights", "碧蓝航线", "azur_lane",
    "nikke", "妮姬", "fgo", "fate", "赛马娘", "东方", "touhou", "pokemon",
    "hololive", "vtuber", "动漫角色", "国漫",
  ];
  return hints.some((h) => low.includes(h));
}

export function isToolOrControlLora(loraName) {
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

function _isSkippedReadToolLora(loraName) {
  const low = String(loraName || "").toLowerCase();
  if (low.includes("fisheye") || low.includes("鱼眼") || low.includes("expression") || low.includes("表情")) return false;
  return (
    low.includes("08_功能与工具") ||
    low.includes("krea2_control") ||
    low.includes("slider") ||
    low.includes("refusal")
  );
}

export function collectCanvasNodes() {
  const primaryGraph = app?.canvas?.graph || app?.graph || null;
  const roots = [];
  if (primaryGraph && Array.isArray(primaryGraph._nodes)) roots.push(primaryGraph);
  if (app?.graph && app.graph !== primaryGraph && Array.isArray(app.graph._nodes)) roots.push(app.graph);
  const visitedGraphs = new Set();
  const nodes = [];
  const walk = (g) => {
    if (!g || visitedGraphs.has(g) || !Array.isArray(g._nodes)) return;
    visitedGraphs.add(g);
    for (const n of g._nodes) {
      if (!n) continue;
      nodes.push(n);
      if (n.mode !== 2 && n.mode !== 4) {
        const sub = n.subgraph || (typeof n.getInnerGraph === "function" ? n.getInnerGraph() : null);
        if (sub && sub !== g) walk(sub);
      }
    }
  };
  roots.forEach(walk);
  return { graph: primaryGraph || app?.graph || null, nodes };
}

function _nodeIdentStr(n) {
  return `${n?.comfyClass || ""} ${n?.type || ""}`.trim();
}

function _normLoraStemKey(p) {
  const base = String(p || "").replace(/\\/g, "/").split("/").pop() || "";
  return base.replace(/\.(?:safetensors|pt|ckpt)$/i, "").trim().toLowerCase();
}

function _parseLoraTagsFromText(text) {
  const out = [];
  const s = String(text || "");
  if (!s.includes("<lora:")) return out;
  const re = /<lora:([^:>]+):(-?[\d.]+)(?::(-?[\d.]+))?>/gi;
  let m;
  while ((m = re.exec(s)) !== null) {
    const name = String(m[1] || "").trim();
    const sm = Number(m[2]);
    const sc = m[3] !== undefined ? Number(m[3]) : sm;
    if (name) {
      out.push({
        name,
        strength: Number.isFinite(sm) ? sm : 1.0,
        clipStrength: Number.isFinite(sc) ? sc : (Number.isFinite(sm) ? sm : 1.0),
        active: true,
      });
    }
  }
  return out;
}

function _getLoraManagerArrayInfo(node) {
  for (const w of node?.widgets || []) {
    if (!w) continue;
    const wn = String(w.name || "").toLowerCase();
    const wt = String(w.type || "").toLowerCase();
    if (wn === "loras" || wt === "loras" || wt === "custom_loras") {
      if (Array.isArray(w.value)) return { widget: w, wrapped: false, items: w.value };
      if (w.value && typeof w.value === "object" && Array.isArray(w.value.__value__)) {
        return { widget: w, wrapped: true, items: w.value.__value__ };
      }
    }
  }
  return null;
}

function _getLoraManagerTextWidget(node) {
  const ws = node?.widgets || [];
  return (
    ws.find((w) => w && typeof w.value === "string" && ["text", "lora_syntax", "lora_tags"].includes(String(w.name || "").toLowerCase())) ||
    ws.find((w) => w && typeof w.value === "string" && w.value.includes("<lora:")) ||
    null
  );
}

function _isKreaMultiNode(n) {
  return Boolean(n && (n.comfyClass === "Krea2MultiLoraLoader" || n.type === "Krea2MultiLoraLoader"));
}

function _isPowerLoraNode(n) {
  if (!n) return false;
  return (
    (typeof n.type === "string" && n.type.includes("Power Lora Loader")) ||
    (typeof n.comfyClass === "string" && n.comfyClass.includes("Power Lora Loader"))
  );
}

function _isLoraManagerNode(n) {
  if (!n || _isKreaMultiNode(n) || _isPowerLoraNode(n)) return false;
  const ident = `${_nodeIdentStr(n)} ${n.title || ""}`;
  if (/loramanager|lora\s*loader\s*\(text\)|loratagloader/i.test(ident)) return true;
  if (_getLoraManagerArrayInfo(n) !== null) return true;
  if (/lora/i.test(ident) && _getLoraManagerTextWidget(n)?.value?.includes("<lora:")) return true;
  return false;
}

function _readStackerSlots(node) {
  const ws = node?.widgets || [];
  const slots = [];
  const byName = new Map();
  for (const w of ws) {
    if (w && typeof w.name === "string") byName.set(w.name.toLowerCase(), w);
  }
  for (let i = 1; i <= 50; i++) {
    const k1 = String(i);
    const k2 = i < 10 ? `0${i}` : k1;
    const loraW =
      byName.get(`lora_name_${k1}`) ||
      byName.get(`lora_name_${k2}`) ||
      byName.get(`lora_${k1}`) ||
      byName.get(`lora_${k2}`);
    if (!loraW || typeof loraW.value !== "string") continue;
    const swW =
      byName.get(`switch_${k1}`) ||
      byName.get(`switch_${k2}`) ||
      byName.get(`lora_${k1}_on`) ||
      byName.get(`lora_${k2}_on`) ||
      byName.get(`toggle_${k1}`) ||
      byName.get(`enabled_${k1}`) ||
      null;
    const mW =
      byName.get(`model_weight_${k1}`) ||
      byName.get(`model_weight_${k2}`) ||
      byName.get(`strength_model_${k1}`) ||
      byName.get(`lora_wt_${k1}`) ||
      byName.get(`lora_wt_${k2}`) ||
      byName.get(`strength_${k1}`) ||
      byName.get(`strength_${k2}`) ||
      byName.get(`weight_${k1}`) ||
      null;
    const cW =
      byName.get(`clip_weight_${k1}`) ||
      byName.get(`clip_weight_${k2}`) ||
      byName.get(`strength_clip_${k1}`) ||
      byName.get(`clip_str_${k1}`) ||
      null;
    slots.push({ idx: i, loraW, swW, mW, cW });
  }
  return slots;
}

function _isStackerNode(n) {
  if (!n || _isKreaMultiNode(n) || _isPowerLoraNode(n) || _isLoraManagerNode(n)) return false;
  return _readStackerSlots(n).length > 0;
}

function _getSingleLoraWidgets(node) {
  const ws = node?.widgets || [];
  const findBy = (names) => ws.find((w) => w && typeof w.name === "string" && names.includes(w.name.toLowerCase())) || null;
  const wName = findBy(["lora_name", "lora", "lora_path", "lora_file", "model_name"]);
  if (!wName || typeof wName.value !== "string") return null;
  const wOn = findBy(["enabled", "switch", "on", "active"]);
  const wModel = findBy(["strength_model", "strength", "lora_strength", "model_weight", "lora_wt", "weight"]);
  const wClip = findBy(["strength_clip", "clip_strength", "clip_weight"]);
  return { wName, wOn, wModel, wClip };
}

function _isSingleLoraNode(n) {
  if (!n || _isKreaMultiNode(n) || _isPowerLoraNode(n) || _isLoraManagerNode(n) || _isStackerNode(n)) return false;
  const ident = _nodeIdentStr(n);
  if (
    /^(?:LoraLoader|LoraLoaderModelOnly)(?:\|.+)?$/i.test(String(n.type || "")) ||
    /^(?:LoraLoader|LoraLoaderModelOnly)$/i.test(String(n.comfyClass || "")) ||
    /(?:FluxLoraLoader|NunchakuFluxLoraLoader|WanVideoLoraSelect|EasyLoraLoader|LoraLoaderSimple|LoraLoaderStacked)/i.test(ident)
  ) {
    return _getSingleLoraWidgets(n) !== null;
  }
  const full = `${ident} ${n.title || ""}`;
  if (/lora/i.test(full) && !/(?:prompt|trigger|info|save|preview|combiner|metadata)/i.test(full)) {
    return _getSingleLoraWidgets(n) !== null;
  }
  return false;
}

function _isSwitchOn(swWidget) {
  if (!swWidget) return true;
  const v = swWidget.value;
  if (typeof v === "boolean") return v;
  if (typeof v === "number") return v !== 0;
  return /^(?:on|true|yes|1|enable|enabled)$/i.test(String(v || "").trim());
}

export function setNodeWidgetVal(node, widget, val) {
  if (!widget) return;
  widget.value = val;
  if (typeof widget.callback === "function") {
    try {
      widget.callback(val, app?.canvas, node, [0, 0], null);
    } catch {}
  }
  widget.triggerDraw?.();
}

export function resolveComboLoraPath(loraWidget, relPath) {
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

export function readActiveLorasFromCanvas() {
  const { nodes } = collectCanvasNodes();
  if (!nodes.length) return [];
  const out = [];
  const seenKeys = new Set();

  const addEntry = (loraPath, strengthModel, strengthClip = null, loaderTitle = "") => {
    const lp = String(loraPath || "").trim();
    if (!lp || /^none$/i.test(lp)) return;
    if (_isSkippedReadToolLora(lp)) return;
    const sm = Number.isFinite(Number(strengthModel)) ? Number(strengthModel) : 0.6;
    const sc = Number.isFinite(Number(strengthClip)) ? Number(strengthClip) : Number((sm * 0.6).toFixed(2));
    if (Math.abs(sm) < 1e-4 && Math.abs(sc) < 1e-4) return;
    const dedupKey = _normLoraStemKey(lp) || lp.toLowerCase();
    if (seenKeys.has(dedupKey)) return;
    seenKeys.add(dedupKey);
    const fn = lp.replace(/\\/g, "/").split("/").pop() || lp;
    const isChar = isCharacterLora(lp);
    out.push({
      rel_path: lp,
      rel_posix: lp.replace(/\\/g, "/"),
      filename: fn,
      display_name: fn.replace(/\.(?:safetensors|pt|ckpt)$/i, ""),
      slot: isChar ? "character" : "general",
      slot_label: isChar ? "角色" : "画布已挂载",
      strength_model: sm,
      strength_clip: sc,
      loader_title: loaderTitle,
      checked: true,
    });
  };

  for (const n of nodes) {
    if (!n || n.mode === 2 || n.mode === 4) continue;
    const lTitle = String(n.title || n.type || n.comfyClass || "");

    if (_isKreaMultiNode(n)) {
      const ws = n.widgets || [];
      for (let i = 1; i <= 10; i++) {
        const onW = ws.find((w) => w && w.name === `lora_${i}_on`);
        const loraW = ws.find((w) => w && w.name === `lora_${i}`);
        const strW = ws.find((w) => w && w.name === `strength_${i}`);
        if (onW?.value && loraW?.value && loraW.value !== "None") {
          addEntry(loraW.value, strW?.value ?? 0.6, null, lTitle);
        }
      }
      continue;
    }

    if (_isPowerLoraNode(n)) {
      for (const w of n.widgets || []) {
        if (w && typeof w.name === "string" && w.name.startsWith("lora_") && w.value && typeof w.value === "object" && w.value.on && w.value.lora) {
          addEntry(w.value.lora, w.value.strength ?? 0.6, w.value.strengthTwo ?? w.value.strength ?? 0.6, lTitle);
        }
      }
      continue;
    }

    if (_isLoraManagerNode(n)) {
      const arrInfo = _getLoraManagerArrayInfo(n);
      if (arrInfo && arrInfo.items.length > 0) {
        for (const item of arrInfo.items) {
          if (!item || typeof item !== "object" || item.active === false || !item.name) continue;
          addEntry(item.name, item.strength ?? 1.0, item.clipStrength ?? item.strength ?? 1.0, lTitle);
        }
      } else {
        const tw = _getLoraManagerTextWidget(n);
        if (tw && typeof tw.value === "string") {
          for (const tag of _parseLoraTagsFromText(tw.value)) {
            addEntry(tag.name, tag.strength, tag.clipStrength, lTitle);
          }
        }
      }
      continue;
    }

    if (_isStackerNode(n)) {
      for (const sl of _readStackerSlots(n)) {
        if (!_isSwitchOn(sl.swW)) continue;
        const lv = String(sl.loraW?.value || "").trim();
        if (!lv || /^none$/i.test(lv)) continue;
        addEntry(lv, sl.mW?.value ?? 0.6, sl.cW?.value ?? sl.mW?.value ?? 0.6, lTitle);
      }
      continue;
    }

    if (_isSingleLoraNode(n)) {
      const sw = _getSingleLoraWidgets(n);
      if (sw && _isSwitchOn(sw.wOn) && sw.wName?.value && !/^none$/i.test(String(sw.wName.value).trim())) {
        addEntry(sw.wName.value, sw.wModel?.value ?? 0.6, sw.wClip?.value ?? sw.wModel?.value ?? 0.6, lTitle);
      }
    }
  }
  return out;
}

export function applyLorasToCanvas(
  selectedItems,
  replaceOldStyleLoras = true,
  hasNewCharacterLora = false,
  allowEmptyClear = false
) {
  const { graph, nodes } = collectCanvasNodes();
  if (!graph || !nodes.length) {
    return { ok: false, message: "未检测到当前画布，请先打开一个工作流。" };
  }
  if (!selectedItems.length && !allowEmptyClear) {
    return { ok: false, message: "请至少勾选 1 个 LoRA。" };
  }
  const sortActiveFirst = (arr) => arr.sort((a, b) => (a.mode === 0 ? 0 : 1) - (b.mode === 0 ? 0 : 1));

  // 1. Krea2MultiLoraLoader
  const kreaMultiLoaders = sortActiveFirst(nodes.filter(_isKreaMultiNode));
  if (kreaMultiLoaders.length > 0) {
    const node = kreaMultiLoaders[0];
    if (node.mode === 4) node.mode = 0;
    const ws = node.widgets || [];
    let slotCount = 0;
    while (ws.some((w) => w && w.name === `lora_${slotCount + 1}`)) slotCount++;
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
      kept.push({ on: isOn, lora: curLora, strength: Number(strW?.value ?? 0.6) });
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
        merged.push({ on: true, lora: rawPath, strength: Number(item.strength_model ?? 0.6) });
      }
    }

    const finalSlots = merged.slice(0, slotCount);
    const skippedCount = Math.max(0, merged.length - slotCount);
    for (let i = 1; i <= slotCount; i++) {
      const { onW, loraW, strW } = getSlotWidgets(i);
      const slot = finalSlots[i - 1];
      if (slot) {
        setNodeWidgetVal(node, onW, Boolean(slot.on));
        setNodeWidgetVal(node, loraW, resolveComboLoraPath(loraW, slot.lora));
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
    try { window.dispatchEvent(new CustomEvent("krea2-catalog-stack-changed")); } catch {}
    const writtenNew = Math.min(selectedItems.length, finalSlots.length);
    const overflowHint = skippedCount > 0 ? `（当前原生加载器共 ${slotCount} 槽，已写入前 ${slotCount} 槽）` : "";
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
  const powerLoaders = sortActiveFirst(nodes.filter(_isPowerLoraNode));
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
    try { window.dispatchEvent(new CustomEvent("krea2-catalog-stack-changed")); } catch {}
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

  // 3. ComfyUI-Lora-Manager (Lora Loader / Lora Stacker) & <lora:...> tag loaders
  const lmLoaders = sortActiveFirst(nodes.filter(_isLoraManagerNode));
  if (lmLoaders.length > 0) {
    const node = lmLoaders[0];
    if (node.mode === 4) node.mode = 0;
    const arrInfo = _getLoraManagerArrayInfo(node);
    const textW = _getLoraManagerTextWidget(node);
    const existingList = arrInfo?.items?.length
      ? arrInfo.items.map((x) => ({ ...x }))
      : textW
        ? _parseLoraTagsFromText(textW.value)
        : [];
    const existingNameByStem = new Map();
    for (const ex of existingList) {
      if (ex?.name) existingNameByStem.set(_normLoraStemKey(ex.name), String(ex.name));
    }

    const kept = [];
    for (const ex of existingList) {
      if (!ex?.name) continue;
      if (replaceOldStyleLoras) {
        const keepTool = isToolOrControlLora(ex.name);
        const keepChar = isCharacterLora(ex.name) && !hasNewCharacterLora;
        if (!keepTool && !keepChar) continue;
      }
      kept.push({ ...ex });
    }

    const merged = [...kept];
    for (const item of selectedItems) {
      const rawPath = String(item?.canvas_raw_name || item?.rel_path || item?.rel_posix || item?.filename || "").trim();
      if (!rawPath) continue;
      const stemK = _normLoraStemKey(rawPath);
      const lmName =
        existingNameByStem.get(stemK) ||
        rawPath.replace(/\\/g, "/").replace(/\.(?:safetensors|pt|ckpt)$/i, "");
      const sm = Number.isFinite(Number(item.strength_model)) ? Number(item.strength_model) : 0.6;
      const sc = Number.isFinite(Number(item.strength_clip)) ? Number(item.strength_clip) : sm;
      const hit = merged.find((x) => _normLoraStemKey(x.name) === stemK);
      if (hit) {
        hit.active = true;
        hit.strength = sm;
        hit.clipStrength = sc;
      } else {
        merged.push({ name: lmName, strength: sm, clipStrength: sc, active: true, expanded: false, locked: false });
      }
    }

    const tagText = merged
      .filter((e) => e.active !== false && e.name)
      .map((e) => {
        const sm = Number(e.strength ?? 1.0);
        const sc = Number(e.clipStrength ?? sm);
        return Math.abs(sc - sm) > 0.01
          ? `<lora:${e.name}:${sm.toFixed(2)}:${sc.toFixed(2)}>`
          : `<lora:${e.name}:${sm.toFixed(2)}>`;
      })
      .join(" ");

    if (arrInfo?.widget) {
      const nextArrVal = arrInfo.wrapped ? { ...arrInfo.widget.value, __value__: merged } : merged;
      setNodeWidgetVal(node, arrInfo.widget, nextArrVal);
    }
    if (textW) {
      setNodeWidgetVal(node, textW, tagText);
    }
    node.setDirtyCanvas?.(true, true);
    graph.setDirtyCanvas?.(true, true);
    app?.canvas?.setDirty?.(true, true);
    try { graph.change?.(); } catch {}
    if (selectedItems.length === 0 && allowEmptyClear) {
      return { ok: true, message: `🧹 已清理「${node.title || node.type}」的旧风格 LoRA（保留角色/工具）。` };
    }
    return {
      ok: true,
      message: hasNewCharacterLora
        ? `⚡ 已将 ${selectedItems.length} 款 LoRA（含角色 + 风格）写入「${node.title || node.type}」！`
        : `⚡ 已将 ${selectedItems.length} 款风格 LoRA 写入「${node.title || node.type}」！（已保留角色/工具）`,
    };
  }

  // 4. Multi-slot Stackers (CR LoRA Stack / easy loraStack / LoRA Stacker)
  const stackerLoaders = sortActiveFirst(nodes.filter(_isStackerNode));
  if (stackerLoaders.length > 0) {
    const node = stackerLoaders[0];
    if (node.mode === 4) node.mode = 0;
    const slots = _readStackerSlots(node);
    const kept = [];
    for (const sl of slots) {
      const curLora = String(sl.loraW?.value || "").trim();
      if (!curLora || /^none$/i.test(curLora)) continue;
      const isOn = _isSwitchOn(sl.swW);
      if (replaceOldStyleLoras) {
        const keepTool = isToolOrControlLora(curLora);
        const keepChar = isCharacterLora(curLora) && !hasNewCharacterLora;
        if (!keepTool && !keepChar) continue;
      } else if (!isOn) {
        continue;
      }
      kept.push({ on: isOn, lora: curLora, sm: Number(sl.mW?.value ?? 0.6), sc: Number(sl.cW?.value ?? sl.mW?.value ?? 0.6) });
    }
    const merged = [...kept];
    for (const item of selectedItems) {
      const rawPath = String(item?.rel_path || item?.rel_posix || item?.filename || "").trim();
      if (!rawPath) continue;
      const sk = _normLoraStemKey(rawPath);
      const sm = Number.isFinite(Number(item.strength_model)) ? Number(item.strength_model) : 0.6;
      const sc = Number.isFinite(Number(item.strength_clip)) ? Number(item.strength_clip) : sm;
      const hit = merged.find((x) => _normLoraStemKey(x.lora) === sk);
      if (hit) { hit.on = true; hit.sm = sm; hit.sc = sc; }
      else merged.push({ on: true, lora: rawPath, sm, sc });
    }
    const setSw = (swW, on) => {
      if (!swW) return;
      const val = typeof swW.value === "boolean" ? Boolean(on) : on ? "On" : "Off";
      setNodeWidgetVal(node, swW, val);
    };
    slots.forEach((sl, idx) => {
      const row = merged[idx];
      if (row) {
        setSw(sl.swW, row.on);
        setNodeWidgetVal(node, sl.loraW, resolveComboLoraPath(sl.loraW, row.lora));
        if (sl.mW) setNodeWidgetVal(node, sl.mW, row.sm);
        if (sl.cW) setNodeWidgetVal(node, sl.cW, row.sc);
      } else {
        setSw(sl.swW, false);
        setNodeWidgetVal(node, sl.loraW, "None");
        if (sl.mW) setNodeWidgetVal(node, sl.mW, 0.0);
        if (sl.cW) setNodeWidgetVal(node, sl.cW, 0.0);
      }
    });
    node.setDirtyCanvas?.(true, true);
    graph.setDirtyCanvas?.(true, true);
    app?.canvas?.setDirty?.(true, true);
    try { graph.change?.(); } catch {}
    return {
      ok: true,
      message: `⚡ 已将 ${Math.min(selectedItems.length, slots.length)} 款 LoRA 写入堆叠器「${node.title || node.type}」！`,
    };
  }

  // 5. Chained Native ComfyUI LoraLoaderModelOnly / LoraLoader & custom single-slot loaders
  const allSingle = sortActiveFirst(nodes.filter(_isSingleLoraNode));
  const activeSingle = allSingle.filter((n) => n.mode !== 2 && n.mode !== 4);
  const nativeLoaders = activeSingle.length ? activeSingle : allSingle;
  if (nativeLoaders.length > 0) {
    if (!selectedItems.length && allowEmptyClear) {
      for (const node of nativeLoaders) {
        const sw = _getSingleLoraWidgets(node);
        if (!sw) continue;
        const cur = String(sw.wName?.value || "");
        if (isToolOrControlLora(cur)) continue;
        if (isCharacterLora(cur) && !hasNewCharacterLora) continue;
        if (sw.wModel) setNodeWidgetVal(node, sw.wModel, 0);
        if (sw.wClip) setNodeWidgetVal(node, sw.wClip, 0);
        node.setDirtyCanvas?.(true, true);
      }
      graph.setDirtyCanvas?.(true, true);
      app?.canvas?.setDirty?.(true, true);
      return { ok: true, message: `🧹 已将画布原生 LoRA 节点权重归零。` };
    }

    const usedNodeIds = new Set();
    const pendingItems = [];
    let writtenCount = 0;

    for (const item of selectedItems) {
      const rawPath = String(item?.rel_path || item?.rel_posix || item?.filename || "").trim();
      if (!rawPath) continue;
      const sk = _normLoraStemKey(rawPath);
      const existingNode = nativeLoaders.find((n) => !usedNodeIds.has(n.id) && _normLoraStemKey(_getSingleLoraWidgets(n)?.wName?.value) === sk);
      if (existingNode) {
        const sw = _getSingleLoraWidgets(existingNode);
        const sm = Number.isFinite(Number(item.strength_model)) ? Number(item.strength_model) : 0.6;
        const sc = Number.isFinite(Number(item.strength_clip)) ? Number(item.strength_clip) : sm;
        if (sw.wModel) setNodeWidgetVal(existingNode, sw.wModel, sm);
        if (sw.wClip) setNodeWidgetVal(existingNode, sw.wClip, sc);
        if (existingNode.mode === 4) existingNode.mode = 0;
        existingNode.setDirtyCanvas?.(true, true);
        usedNodeIds.add(existingNode.id);
        writtenCount++;
      } else {
        pendingItems.push(item);
      }
    }

    const freeNodes = nativeLoaders.filter((n) => {
      if (usedNodeIds.has(n.id)) return false;
      const cur = String(_getSingleLoraWidgets(n)?.wName?.value || "");
      if (replaceOldStyleLoras && isToolOrControlLora(cur)) return false;
      if (replaceOldStyleLoras && isCharacterLora(cur) && !hasNewCharacterLora) return false;
      return true;
    });
    for (let i = 0; i < pendingItems.length && i < freeNodes.length; i++) {
      const item = pendingItems[i];
      const node = freeNodes[i];
      const sw = _getSingleLoraWidgets(node);
      const p = String(item?.rel_path || item?.rel_posix || item?.filename || "").trim();
      const sm = Number.isFinite(Number(item.strength_model)) ? Number(item.strength_model) : 0.6;
      const sc = Number.isFinite(Number(item.strength_clip)) ? Number(item.strength_clip) : sm;
      if (sw.wName && p) setNodeWidgetVal(node, sw.wName, resolveComboLoraPath(sw.wName, p));
      if (sw.wModel) setNodeWidgetVal(node, sw.wModel, sm);
      if (sw.wClip) setNodeWidgetVal(node, sw.wClip, sc);
      if (node.mode === 4) node.mode = 0;
      node.setDirtyCanvas?.(true, true);
      usedNodeIds.add(node.id);
      writtenCount++;
    }

    if (replaceOldStyleLoras) {
      for (const node of freeNodes) {
        if (usedNodeIds.has(node.id)) continue;
        const sw = _getSingleLoraWidgets(node);
        if (sw?.wModel) setNodeWidgetVal(node, sw.wModel, 0);
        if (sw?.wClip) setNodeWidgetVal(node, sw.wClip, 0);
        node.setDirtyCanvas?.(true, true);
      }
    }

    graph.setDirtyCanvas?.(true, true);
    app?.canvas?.setDirty?.(true, true);
    try { graph.change?.(); } catch {}
    try { window.dispatchEvent(new CustomEvent("krea2-catalog-stack-changed")); } catch {}
    const extraHint =
      selectedItems.length > writtenCount
        ? `（画布上仅有 ${nativeLoaders.length} 个原生 LoRA 节点，已写入前 ${writtenCount} 款；多款叠加推荐用 LoraManager / Power Lora Loader）`
        : "";
    return {
      ok: true,
      message: `⚡ 已写入 ${writtenCount} 个原生 LoRA 加载器节点！${extraHint}`,
    };
  }

  return {
    ok: false,
    message: "未在画布中找到 LoRA 加载器（支持 LoraManager、Power Lora Loader、Krea2MultiLoraLoader、CR LoRA Stack 与原生 LoraLoader）。",
  };
}

export function findPrimaryPositivePromptWidget() {
  const { graph, nodes } = collectCanvasNodes();
  if (!graph || !nodes.length) {
    return { ok: false, message: "未检测到当前画布，请先打开一个工作流。" };
  }
  const candidates = nodes.filter((n) => {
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

export function readPromptFromCanvas() {
  const found = findPrimaryPositivePromptWidget();
  if (!found.ok) return found;
  const target = resolvePromptWriteTarget(found);
  return { ok: true, text: target.widget.value || "", nodeName: target.node.title || target.node.type, via: target.via };
}

export function writePromptToCanvas(newPrompt) {
  const clean = (newPrompt || "").trim();
  if (!clean) return { ok: false, message: "提示词框为空，无法写入画布。" };
  const found = findPrimaryPositivePromptWidget();
  if (!found.ok) return found;
  const target = resolvePromptWriteTarget(found);
  setNodeWidgetVal(target.node, target.widget, clean);
  target.node.setDirtyCanvas?.(true, true);
  target.graph.setDirtyCanvas?.(true, true);
  app?.canvas?.setDirty?.(true, true);
  const extra = target.via === "k2_editorial_override" ? "（覆盖提示词）" : (target.via === "upstream_text" ? "（上游文本框）" : "");
  return { ok: true, message: `✍️ 已写入正面提示词到「${target.node.title || target.node.type}」${extra}！` };
}

// ---------------------------------------------------------------------------
// Negative Prompt Node Discovery & Safe Wiring (v1.8.1)
// ---------------------------------------------------------------------------

export function getGraphLinkById(graph, linkId) {
  if (linkId == null || !graph?.links) return null;
  if (typeof graph.links.get === "function") return graph.links.get(linkId) || null;
  return graph.links[linkId] || null;
}

export function getGraphNodeById(graph, nodeId) {
  if (nodeId == null) return null;
  if (graph) {
    if (typeof graph.getNodeById === "function") {
      const hit = graph.getNodeById(nodeId);
      if (hit) return hit;
    }
    const localHit = (graph._nodes || []).find((n) => n && n.id === nodeId);
    if (localHit) return localHit;
  }
  return collectCanvasNodes().nodes.find((n) => n && n.id === nodeId) || null;
}

function _promptLinkOriginNode(graph, linkId) {
  const lk = getGraphLinkById(graph, linkId);
  if (!lk) return null;
  const originId = Array.isArray(lk) ? lk[1] : lk.origin_id;
  return getGraphNodeById(graph, originId);
}

function _promptInputIsLinked(node, widgetName) {
  return (node?.inputs || []).some((inp) => inp && inp.name === widgetName && inp.link != null);
}

/**
 * Find where the positive prompt text REALLY lives.
 *
 * In K2-Editorial workflows the CLIPTextEncode node ("正向编码") has its `text`
 * input wired to a chain of StringConcatenate nodes, ending at the
 * K2EditorialBuilder's 「覆盖提示词」 field.  A linked widget's value is ignored
 * by ComfyUI, so writing to CLIPTextEncode.text does nothing.
 *
 * Walk upstream through the text links and:
 *   1) prefer K2EditorialBuilder → 「覆盖提示词」 (override prompt)
 *   2) else any upstream node with a writable prompt-ish text widget
 *   3) else fall back to the old target (direct write).
 */
export function resolvePromptWriteTarget(found = null) {
  const f = found || findPrimaryPositivePromptWidget();
  if (!f || !f.ok) return f;
  const graph = f.graph;
  if (!_promptInputIsLinked(f.node, f.widget.name)) return { ...f, via: "direct" };

  const textInputs = (f.node.inputs || []).filter((i) => i && i.link != null &&
    ["text", "prompt"].includes(String(i.name || "").toLowerCase()));
  const seedInputs = textInputs.length ? textInputs : (f.node.inputs || []).filter((i) => i && i.link != null);
  if (!seedInputs.length) return { ...f, via: "direct" };

  const visited = new Set([f.node]);
  const queue = [];
  for (const inp of seedInputs) {
    const up = _promptLinkOriginNode(graph, inp.link);
    if (up && !visited.has(up)) queue.push(up);
  }
  let bestText = null;
  let editorial = null;
  while (queue.length) {
    const node = queue.shift();
    if (!node || visited.has(node)) continue;
    visited.add(node);
    // Muted / bypassed nodes do not contribute to the queued prompt — never write there.
    if (node.mode === 2 || node.mode === 4) continue;
    const ty = String(node.type || "");
    if (ty === "K2EditorialBuilder" || /editorial/i.test(ty)) {
      const w = (node.widgets || []).find((x) => x && /覆盖提示词|override/i.test(String(x.name || "")));
      if (w && typeof w.value === "string" && !_promptInputIsLinked(node, w.name)) editorial = { node, widget: w };
    }
    // A StringConcatenate node whose string_a/string_b field already holds a long literal prompt
    // (e.g. 「全局正文」 typed straight into the node when the K2 template is bypassed).
    for (const w of (node.widgets || [])) {
      if (!w || typeof w.value !== "string" || _promptInputIsLinked(node, w.name)) continue;
      const nm = String(w.name || "");
      const valLen = w.value.trim().length;
      if (valLen <= 0) continue;
      const namedPrompt = /提示词|正文|^prompt$|^text$/i.test(nm) ||
        (/string|text|prompt/i.test(ty) && nm.toLowerCase() === "value");
      const concatLiteral = /^string_[ab]$/i.test(nm);
      if (!namedPrompt && !concatLiteral) continue;
      if (!bestText || valLen > bestText.len) bestText = { node, widget: w, len: valLen };
    }
    for (const inp of (node.inputs || [])) {
      if (!inp || inp.link == null) continue;
      const nm = String(inp.name || "").toLowerCase();
      if (["clip", "model", "vae", "conditioning", "latent", "mask"].includes(nm)) continue;
      const up = _promptLinkOriginNode(graph, inp.link);
      if (up && !visited.has(up)) queue.push(up);
    }
  }
  // If an ACTIVE K2 editorial builder is in the chain, its 「覆盖提示词」 is the intended override field.
  // If it is bypassed / absent and a StringConcatenate field already holds literal prompt text
  // (e.g. 「全局正文」 typed straight into the node), write into that field instead.
  if (editorial) return { ok: true, graph, node: editorial.node, widget: editorial.widget, via: "k2_editorial_override" };
  if (bestText) return { ok: true, graph, node: bestText.node, widget: bestText.widget, via: "upstream_text" };
  return { ...f, via: "direct" };
}

export function findPrimaryNegativePromptWidget() {
  const graph = app?.graph;
  if (!graph || !Array.isArray(graph._nodes)) {
    return { ok: false, message: "未检测到当前画布。" };
  }
  const scored = [];
  // 1) Trace KSampler's `negative` input upstream if linked to a real CLIPTextEncode (ignore ConditioningZeroOut!)
  for (const n of graph._nodes) {
    if (!n || n.mode === 2 || n.mode === 4) continue;
    const negIn = (n.inputs || []).find((inp) => inp && String(inp.name || "").toLowerCase() === "negative" && inp.link != null);
    if (!negIn) continue;
    const lk = getGraphLinkById(graph, negIn.link);
    const up = lk ? getGraphNodeById(graph, lk.origin_id) : null;
    if (!up || up.mode === 2 || up.mode === 4) continue;
    const upType = String(up.type || "");
    if (upType === "ConditioningZeroOut") {
      return { ok: false, zeroOut: true, message: "当前工作流使用空负向条件（Turbo CFG=1），自动跳过负面词写入。" };
    }
    const w = (up.widgets || []).find((x) => x && (x.name === "text" || x.name === "value") && typeof x.value === "string");
    if (w) scored.push({ score: 100, graph, node: up, widget: w });
  }
  // 2) Fallback: match by node title containing 负 / neg
  for (const n of graph._nodes) {
    if (!n || n.mode === 2 || n.mode === 4) continue;
    const t = String(n.title || "").toLowerCase();
    const nt = String(n.type || "");
    if (!(t.includes("负") || t.includes("neg"))) continue;
    if (!(nt === "CLIPTextEncode" || nt === "PrimitiveStringMultiline" || nt.includes("TextEncode") || nt.includes("StringMultiline"))) continue;
    const w = (n.widgets || []).find((x) => x && (x.name === "text" || x.name === "value" || typeof x.value === "string"));
    if (w && typeof w.value === "string") {
      scored.push({ score: 80, graph, node: n, widget: w });
    }
  }
  if (!scored.length) {
    return { ok: false, message: "当前画布未检测到负面提示词节点（Turbo 零负向工作流可忽略）。" };
  }
  scored.sort((a, b) => b.score - a.score);
  return { ok: true, ...scored[0] };
}

export function readNegativePromptFromCanvas() {
  const found = findPrimaryNegativePromptWidget();
  if (!found.ok) return found;
  return { ok: true, text: found.widget.value || "", nodeName: found.node.title || found.node.type };
}

export function writeNegativePromptToCanvas(negText, append = true) {
  const clean = String(negText || "").trim();
  if (!clean) return { ok: false, skipped: true, message: "" };
  const found = findPrimaryNegativePromptWidget();
  if (!found.ok) return found;
  let finalVal = clean;
  if (append) {
    const existing = String(found.widget.value || "").trim();
    const parts = clean.split(",").map((s) => s.trim()).filter(Boolean);
    const toAdd = parts.filter((p) => !existing.toLowerCase().includes(p.toLowerCase()));
    if (!toAdd.length) {
      return { ok: true, message: `🛡️ 负面提示词节点「${found.node.title || found.node.type}」已包含所建议的负向补丁。` };
    }
    finalVal = existing ? `${existing}, ${toAdd.join(", ")}` : toAdd.join(", ");
  }
  setNodeWidgetVal(found.node, found.widget, finalVal);
  found.node.setDirtyCanvas?.(true, true);
  found.graph.setDirtyCanvas?.(true, true);
  app?.canvas?.setDirty?.(true, true);
  return { ok: true, message: `🛡️ 已同步负向补丁到「${found.node.title || found.node.type}」！` };
}

// ---------------------------------------------------------------------------
// Aspect Ratio & Resolution Node Wiring
// ---------------------------------------------------------------------------

export function computeAlignedResolution(srcW, srcH, tier = "1k") {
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

export function findClosestRatioPreset(w, h) {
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

function resolveNumericInputTarget(graph, node, inputNames, widgetNames) {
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
  const w = (node.widgets || []).find(
    (x) => x && typeof x.value === "number" && widgetNames.includes(String(x.name || "").toLowerCase())
  );
  if (w) return { node, widget: w, viaLink: false };
  return null;
}

export function findPrimaryResolutionTarget() {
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
    const titleLow = String(n.title || "").toLowerCase();
    if (blockedTypeHints.some((b) => ntLow.includes(b))) continue;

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
      titleLow.includes("分辨率") || titleLow.includes("初采") || titleLow.includes("画幅") ||
      titleLow.includes("尺寸") || titleLow.includes("宽高") || titleLow.includes("latent")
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
    return { ok: false, message: "当前画布未检测到分辨率节点（支持 EmptyLatentImage / EmptySD3LatentImage / EasySize 等）。" };
  }
  scored.sort((a, b) => b.score - a.score);
  return { ok: true, ...scored[0] };
}

export function readResolutionFromCanvas() {
  const found = findPrimaryResolutionTarget();
  if (!found.ok) return found;
  const w = Math.round(Number(found.wTarget.widget.value) || 0);
  const h = Math.round(Number(found.hTarget.widget.value) || 0);
  if (w < 64 || h < 64) return { ok: false, message: "画布节点宽高数值无效。" };
  return { ok: true, width: w, height: h, nodeName: found.node.title || found.node.type, nodeType: found.node.type };
}

export function applyResolutionToCanvas(width, height) {
  const w = Math.max(64, Math.min(4096, Math.round((Number(width) || 1024) / 8) * 8));
  const h = Math.max(64, Math.min(4096, Math.round((Number(height) || 1024) / 8) * 8));
  const found = findPrimaryResolutionTarget();
  if (!found.ok) return found;
  if (found.kind === "easysize" && found.customToggle) {
    setNodeWidgetVal(found.node, found.customToggle, true);
  }
  setNodeWidgetVal(found.wTarget.node, found.wTarget.widget, w);
  setNodeWidgetVal(found.hTarget.node, found.hTarget.widget, h);
  found.node.setDirtyCanvas?.(true, true);
  found.graph.setDirtyCanvas?.(true, true);
  app?.canvas?.setDirty?.(true, true);
  const label = found.node.title || found.node.type;
  return { ok: true, width: w, height: h, nodeName: label, message: `📐 已将画幅 ${w}×${h} 写入画布节点「${label}」！` };
}

export function lockCanvasSeed(preferredSeed = null) {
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
    const isSeedNode = nt === "Seed (rgthree)" || ntLow.includes("sampler") || ntLow.includes("randomnoise") || ntLow.includes("seed");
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

export function extractSeedFromHistoryPrompt(promptGraph) {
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

export async function grabLatestComfyOutput() {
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
      const picked = imgs.find((x) => x.type === "output") || imgs[imgs.length - 1];
      const viewUrl = buildApiUrl(
        `/view?filename=${encodeURIComponent(picked.filename)}&subfolder=${encodeURIComponent(picked.subfolder || "")}&type=${encodeURIComponent(picked.type || "output")}`
      );
      const dataUrl = await blobUrlToDataUrl(viewUrl);
      const seed = extractSeedFromHistoryPrompt(entry.prompt?.[2]);
      return {
        ok: true,
        imageB64: dataUrl,
        filename: picked.filename,
        seed,
        message: `📸 已自动抓取最新成图：${picked.filename}${seed !== null ? ` (Seed: ${seed})` : ""}`,
      };
    }
  } catch {}

  try {
    const nodes = app?.graph?._nodes || [];
    for (let i = nodes.length - 1; i >= 0; i--) {
      const n = nodes[i];
      if (!n || !Array.isArray(n.imgs) || !n.imgs.length) continue;
      const imgEl = n.imgs[n.imgs.length - 1];
      if (imgEl && imgEl.src) {
        const dataUrl = await blobUrlToDataUrl(imgEl.src);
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

/**
 * Submit current ComfyUI graph to queue and poll `/history/{prompt_id}` until the output image finishes.
 * Powers both Auto-Refine Loop and Standardized Benchmark Cover Runner.
 */
export async function submitGraphAndWaitForOutput(timeoutMs = 180000, shouldStop = null) {
  if (typeof app?.graphToPrompt !== "function") {
    return { ok: false, error: "当前 ComfyUI 前端版本不支持自动提交队列（缺少 app.graphToPrompt）。" };
  }
  const pObj = await app.graphToPrompt();
  const qRes = await apiPost("/prompt", {
    prompt: pObj.output,
    extra_data: { extra_pnginfo: { workflow: pObj.workflow } },
  });
  const pid = qRes?.prompt_id;
  if (!pid) {
    return { ok: false, error: `提交生图队列失败：${JSON.stringify(qRes?.node_errors || qRes?.error || "未知错误").slice(0, 160)}` };
  }
  const tStart = Date.now();
  while (Date.now() - tStart < timeoutMs) {
    if (typeof shouldStop === "function" && shouldStop()) {
      return { ok: false, stopped: true, error: "已手动停止。" };
    }
    await new Promise((r) => setTimeout(r, 1200));
    try {
      const h = await apiGet(`/history/${encodeURIComponent(pid)}`);
      const rec = h?.[pid];
      if (!rec) continue;
      if (rec.status?.status_str === "error") {
        return { ok: false, error: "ComfyUI 执行生图报错，请检查画布节点。" };
      }
      const imgs = [];
      for (const nodeOut of Object.values(rec.outputs || {})) {
        if (Array.isArray(nodeOut?.images)) {
          for (const im of nodeOut.images) if (im?.filename) imgs.push(im);
        }
      }
      if (imgs.length) {
        const picked = imgs.find((x) => x.type === "output") || imgs[imgs.length - 1];
        const viewUrl = buildApiUrl(
          `/view?filename=${encodeURIComponent(picked.filename)}&subfolder=${encodeURIComponent(picked.subfolder || "")}&type=${encodeURIComponent(picked.type || "output")}`
        );
        const dataUrl = await blobUrlToDataUrl(viewUrl);
        const seed = extractSeedFromHistoryPrompt(rec.prompt?.[2]);
        return { ok: true, promptId: pid, imageB64: dataUrl, filename: picked.filename, seed };
      }
    } catch {}
  }
  return { ok: false, error: "等待 ComfyUI 出图超时（>180s）。" };
}

// ---------------------------------------------------------------------------
// 15-Step Recipe History Snapshot Stack (Shared across Sidebar & Style Gallery)
// ---------------------------------------------------------------------------

const MAX_HISTORY_SNAPSHOTS = 15;
const _historyStack = [];

export function hasHistoryUndo() {
  return _historyStack.length > 0;
}

export function listHistorySnapshots() {
  return _historyStack.slice().reverse();
}

export function pushHistorySnapshot(label = "画布写入") {
  const { graph, nodes } = collectCanvasNodes();
  if (!graph || !nodes.length) return null;

  const snap = {
    id: `snap_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
    ts: Date.now(),
    timeStr: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }),
    label: String(label || "画布写入"),
    loraCount: 0,
    loraKind: null,
    loraNodeId: null,
    loraData: null,
    promptNodeId: null,
    promptWidgetName: null,
    promptText: null,
    negNodeId: null,
    negWidgetName: null,
    negText: null,
    resData: null,
  };

  const sortActiveFirst = (arr) => arr.sort((a, b) => (a.mode === 0 ? 0 : 1) - (b.mode === 0 ? 0 : 1));
  // 1. Capture active LoRA loader state
  const kreaLoaders = sortActiveFirst(nodes.filter(_isKreaMultiNode));
  if (kreaLoaders.length > 0) {
    const node = kreaLoaders[0];
    const slots = [];
    for (let i = 1; i <= 10; i++) {
      const onW = (node.widgets || []).find((w) => w && w.name === `lora_${i}_on`);
      const loraW = (node.widgets || []).find((w) => w && w.name === `lora_${i}`);
      const strW = (node.widgets || []).find((w) => w && w.name === `strength_${i}`);
      if (!loraW) break;
      const isOn = Boolean(onW?.value);
      const lVal = String(loraW.value ?? "None");
      if (isOn && lVal && lVal !== "None") snap.loraCount++;
      slots.push({ idx: i, on: isOn, lora: lVal, strength: Number(strW?.value ?? 0.6) });
    }
    snap.loraKind = "krea2";
    snap.loraNodeId = node.id;
    snap.loraData = { mode: node.mode, slots };
  } else {
    const powerLoaders = sortActiveFirst(nodes.filter(_isPowerLoraNode));
    if (powerLoaders.length > 0) {
      const node = powerLoaders[0];
      const rows = (node.widgets || [])
        .filter((w) => w && typeof w.name === "string" && w.name.startsWith("lora_") && w.value && typeof w.value === "object")
        .map((w) => ({ name: w.name, value: { ...w.value } }));
      snap.loraCount = rows.filter((r) => r.value?.on && r.value?.lora).length;
      snap.loraKind = "rgthree";
      snap.loraNodeId = node.id;
      snap.loraData = { mode: node.mode, rows };
    } else {
      const lmLoaders = sortActiveFirst(nodes.filter(_isLoraManagerNode));
      if (lmLoaders.length > 0) {
        const node = lmLoaders[0];
        const arrInfo = _getLoraManagerArrayInfo(node);
        const textW = _getLoraManagerTextWidget(node);
        const itemsCopy = arrInfo?.items ? arrInfo.items.map((x) => (x && typeof x === "object" ? { ...x } : x)) : null;
        snap.loraCount = itemsCopy ? itemsCopy.filter((x) => x?.active !== false && x?.name).length : _parseLoraTagsFromText(textW?.value).length;
        snap.loraKind = "loramanager";
        snap.loraNodeId = node.id;
        snap.loraData = { mode: node.mode, wrapped: Boolean(arrInfo?.wrapped), items: itemsCopy, text: textW?.value };
      } else {
        const stackerLoaders = sortActiveFirst(nodes.filter(_isStackerNode));
        if (stackerLoaders.length > 0) {
          const node = stackerLoaders[0];
          const slots = _readStackerSlots(node).map((sl) => ({
            loraName: sl.loraW?.name, loraVal: sl.loraW?.value,
            swName: sl.swW?.name, swVal: sl.swW?.value,
            mName: sl.mW?.name, mVal: sl.mW?.value,
            cName: sl.cW?.name, cVal: sl.cW?.value,
          }));
          snap.loraCount = slots.filter((s) => s.loraVal && !/^none$/i.test(String(s.loraVal))).length;
          snap.loraKind = "stacker";
          snap.loraNodeId = node.id;
          snap.loraData = { mode: node.mode, slots };
        } else {
          const nativeLoaders = sortActiveFirst(nodes.filter(_isSingleLoraNode));
          if (nativeLoaders.length > 0) {
            const entries = nativeLoaders.map((node) => {
              const sw = _getSingleLoraWidgets(node);
              return {
                nodeId: node.id,
                mode: node.mode,
                wNameKey: sw?.wName?.name, loraVal: sw?.wName?.value,
                wModelKey: sw?.wModel?.name, mVal: sw?.wModel?.value,
                wClipKey: sw?.wClip?.name, cVal: sw?.wClip?.value,
              };
            });
            snap.loraCount = entries.filter((e) => e.loraVal && !/^none$/i.test(String(e.loraVal)) && Number(e.mVal || 0) !== 0).length;
            snap.loraKind = "native_multi";
            snap.loraNodeId = nativeLoaders[0].id;
            snap.loraData = { entries };
          }
        }
      }
    }
  }

  // 2. Positive prompt
  try {
    const pf = findPrimaryPositivePromptWidget();
    if (pf && pf.ok && pf.node && pf.widget) {
      const pt = resolvePromptWriteTarget(pf);
      snap.promptNodeId = pt.node.id;
      snap.promptWidgetName = pt.widget.name;
      snap.promptText = String(pt.widget.value ?? "");
    }
  } catch {}

  // 3. Negative prompt
  try {
    const nf = findPrimaryNegativePromptWidget();
    if (nf && nf.ok && nf.node && nf.widget) {
      snap.negNodeId = nf.node.id;
      snap.negWidgetName = nf.widget.name;
      snap.negText = String(nf.widget.value ?? "");
    }
  } catch {}

  // 4. Resolution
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

  _historyStack.push(snap);
  while (_historyStack.length > MAX_HISTORY_SNAPSHOTS) _historyStack.shift();
  return snap;
}

export function restoreHistorySnapshot(snapId = null, { onPromptRestored, onResolutionRestored } = {}) {
  if (!_historyStack.length) {
    return { ok: false, message: "暂无可撤销的画布写入记录。" };
  }
  const snap = snapId
    ? _historyStack.find((s) => s.id === snapId)
    : _historyStack[_historyStack.length - 1];
  if (!snap) {
    return { ok: false, message: "未找到对应的历史快照。" };
  }
  const graph = app?.graph;
  if (!graph || !Array.isArray(graph._nodes)) {
    return { ok: false, message: "未检测到当前画布。" };
  }
  const getNode = (id) => getGraphNodeById(graph, id);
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
            w.value = snapMap.has(w.name) ? { ...snapMap.get(w.name) } : { ...w.value, on: false };
            w.triggerDraw?.();
          }
        }
        restoredParts.push("LoRA 列表");
      } else if (snap.loraKind === "loramanager") {
        const arrInfo = _getLoraManagerArrayInfo(node);
        const textW = _getLoraManagerTextWidget(node);
        if (arrInfo?.widget && Array.isArray(snap.loraData.items)) {
          const restoredArr = snap.loraData.items.map((x) => (x && typeof x === "object" ? { ...x } : x));
          setNodeWidgetVal(node, arrInfo.widget, snap.loraData.wrapped ? { ...arrInfo.widget.value, __value__: restoredArr } : restoredArr);
        }
        if (textW && snap.loraData.text !== undefined) {
          setNodeWidgetVal(node, textW, snap.loraData.text);
        }
        restoredParts.push("LoraManager 列表");
      } else if (snap.loraKind === "stacker") {
        for (const s of snap.loraData.slots || []) {
          const ws = node.widgets || [];
          const byN = (k) => (k ? ws.find((w) => w && w.name === k) : null);
          if (s.swName) setNodeWidgetVal(node, byN(s.swName), s.swVal);
          if (s.loraName) setNodeWidgetVal(node, byN(s.loraName), s.loraVal);
          if (s.mName) setNodeWidgetVal(node, byN(s.mName), s.mVal);
          if (s.cName) setNodeWidgetVal(node, byN(s.cName), s.cVal);
        }
        restoredParts.push("LoRA 堆叠器");
      } else if (snap.loraKind === "native_multi") {
        for (const e of snap.loraData.entries || []) {
          const tn = getNode(e.nodeId);
          if (!tn) continue;
          tn.mode = e.mode;
          const ws = tn.widgets || [];
          const byN = (k) => (k ? ws.find((w) => w && w.name === k) : null);
          if (e.wNameKey && e.loraVal !== undefined) setNodeWidgetVal(tn, byN(e.wNameKey), e.loraVal);
          if (e.wModelKey && e.mVal !== undefined) setNodeWidgetVal(tn, byN(e.wModelKey), e.mVal);
          if (e.wClipKey && e.cVal !== undefined) setNodeWidgetVal(tn, byN(e.wClipKey), e.cVal);
          tn.setDirtyCanvas?.(true, true);
        }
        restoredParts.push("原生 LoRA 节点");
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

  if (snap.negNodeId != null && snap.negWidgetName) {
    const nNode = getNode(snap.negNodeId);
    const nW = (nNode?.widgets || []).find((w) => w && w.name === snap.negWidgetName);
    if (nNode && nW) {
      setNodeWidgetVal(nNode, nW, snap.negText ?? "");
      nNode.setDirtyCanvas?.(true, true);
      restoredParts.push("负面提示词");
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
      restoredParts.push(`画幅(${snap.resData.wVal}×${snap.resData.hVal})`);
    }
  }

  graph.setDirtyCanvas?.(true, true);
  app?.canvas?.setDirty?.(true, true);
  try { window.dispatchEvent(new CustomEvent("krea2-catalog-stack-changed")); } catch {}
  if (!snapId && _historyStack.length > 0) {
    _historyStack.pop();
  }
  return {
    ok: true,
    message: `↩ 已还原快照「${snap.label} · ${snap.timeStr}」（${restoredParts.join(" + ") || "画布"}）！`,
  };
}
