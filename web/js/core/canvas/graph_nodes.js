/**
 * ComfyUI-RefStyleLoRA — Canvas Graph Node Discovery, Classifiers & Presets (v2.2.1)
 * Pure native ES Module (zero side effects on import).
 */

import { app } from "../../../../../scripts/app.js";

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

export function isSkippedReadToolLora(loraName) {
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

export function nodeIdentStr(n) {
  return `${n?.comfyClass || ""} ${n?.type || ""}`.trim();
}

export function normLoraStemKey(p) {
  const base = String(p || "").replace(/\\/g, "/").split("/").pop() || "";
  return base.replace(/\.(?:safetensors|pt|ckpt)$/i, "").trim().toLowerCase();
}

export function parseLoraTagsFromText(text) {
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

export function getLoraManagerArrayInfo(node) {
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

export function getLoraManagerTextWidget(node) {
  const ws = node?.widgets || [];
  return (
    ws.find((w) => w && typeof w.value === "string" && ["text", "lora_syntax", "lora_tags"].includes(String(w.name || "").toLowerCase())) ||
    ws.find((w) => w && typeof w.value === "string" && w.value.includes("<lora:")) ||
    null
  );
}

export function isKreaMultiNode(n) {
  return Boolean(n && (n.comfyClass === "Krea2MultiLoraLoader" || n.type === "Krea2MultiLoraLoader"));
}

export function isPowerLoraNode(n) {
  if (!n) return false;
  return (
    (typeof n.type === "string" && n.type.includes("Power Lora Loader")) ||
    (typeof n.comfyClass === "string" && n.comfyClass.includes("Power Lora Loader"))
  );
}

export function isLoraManagerNode(n) {
  if (!n || isKreaMultiNode(n) || isPowerLoraNode(n)) return false;
  const ident = `${nodeIdentStr(n)} ${n.title || ""}`;
  if (/loramanager|lora\s*loader\s*\(text\)|loratagloader/i.test(ident)) return true;
  if (getLoraManagerArrayInfo(n) !== null) return true;
  if (/lora/i.test(ident) && getLoraManagerTextWidget(n)?.value?.includes("<lora:")) return true;
  return false;
}

export function readStackerSlots(node) {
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

export function isStackerNode(n) {
  if (!n || isKreaMultiNode(n) || isPowerLoraNode(n) || isLoraManagerNode(n)) return false;
  return readStackerSlots(n).length > 0;
}

export function getSingleLoraWidgets(node) {
  const ws = node?.widgets || [];
  const findBy = (names) => ws.find((w) => w && typeof w.name === "string" && names.includes(w.name.toLowerCase())) || null;
  const wName = findBy(["lora_name", "lora", "lora_path", "lora_file", "model_name"]);
  if (!wName || typeof wName.value !== "string") return null;
  const wOn = findBy(["enabled", "switch", "on", "active"]);
  const wModel = findBy(["strength_model", "strength", "lora_strength", "model_weight", "lora_wt", "weight"]);
  const wClip = findBy(["strength_clip", "clip_strength", "clip_weight"]);
  return { wName, wOn, wModel, wClip };
}

export function isSingleLoraNode(n) {
  if (!n || isKreaMultiNode(n) || isPowerLoraNode(n) || isLoraManagerNode(n) || isStackerNode(n)) return false;
  const ident = nodeIdentStr(n);
  if (
    /^(?:LoraLoader|LoraLoaderModelOnly)(?:\|.+)?$/i.test(String(n.type || "")) ||
    /^(?:LoraLoader|LoraLoaderModelOnly)$/i.test(String(n.comfyClass || "")) ||
    /(?:FluxLoraLoader|NunchakuFluxLoraLoader|WanVideoLoraSelect|EasyLoraLoader|LoraLoaderSimple|LoraLoaderStacked)/i.test(ident)
  ) {
    return getSingleLoraWidgets(n) !== null;
  }
  const full = `${ident} ${n.title || ""}`;
  if (/lora/i.test(full) && !/(?:prompt|trigger|info|save|preview|combiner|metadata)/i.test(full)) {
    return getSingleLoraWidgets(n) !== null;
  }
  return false;
}

export function isSwitchOn(swWidget) {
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
