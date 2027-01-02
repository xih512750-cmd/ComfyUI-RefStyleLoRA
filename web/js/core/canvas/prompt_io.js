/**
 * ComfyUI-RefStyleLoRA — Canvas Positive & Negative Prompt Read / Write I/O (v2.2.1)
 * Pure native ES Module (zero side effects on import).
 */

import { app } from "../../../../../scripts/app.js";
import {
  collectCanvasNodes,
  getGraphLinkById,
  getGraphNodeById,
  setNodeWidgetVal,
} from "./graph_nodes.js";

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
  return { ok: true, text: found.widget.value || "", nodeName: found.node.title || found.node.type };
}

export function writePromptToCanvas(newPrompt) {
  const clean = (newPrompt || "").trim();
  if (!clean) return { ok: false, message: "提示词框为空，无法写入画布。" };
  const found = findPrimaryPositivePromptWidget();
  if (!found.ok) return found;
  setNodeWidgetVal(found.node, found.widget, clean);
  found.node.setDirtyCanvas?.(true, true);
  found.graph.setDirtyCanvas?.(true, true);
  app?.canvas?.setDirty?.(true, true);
  return { ok: true, message: `✍️ 已写入正面提示词到「${found.node.title || found.node.type}」！` };
}

export function findPrimaryNegativePromptWidget() {
  const graph = app?.graph;
  if (!graph || !Array.isArray(graph._nodes)) {
    return { ok: false, message: "未检测到当前画布。" };
  }
  const scored = [];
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
