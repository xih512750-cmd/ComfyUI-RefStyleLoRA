/**
 * ComfyUI-RefStyleLoRA — 15-Step Recipe History Snapshot & Restore Stack (v2.2.1)
 * Pure native ES Module (zero side effects on import).
 */

import { app } from "../../../../../scripts/app.js";
import {
  collectCanvasNodes,
  getGraphNodeById,
  getLoraManagerArrayInfo,
  getLoraManagerTextWidget,
  getSingleLoraWidgets,
  isKreaMultiNode,
  isLoraManagerNode,
  isPowerLoraNode,
  isSingleLoraNode,
  isStackerNode,
  parseLoraTagsFromText,
  readStackerSlots,
  setNodeWidgetVal,
} from "./graph_nodes.js";
import {
  findPrimaryNegativePromptWidget,
  findPrimaryPositivePromptWidget,
} from "./prompt_io.js";
import { findPrimaryResolutionTarget } from "./resolution_seed.js";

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
  const kreaLoaders = sortActiveFirst(nodes.filter(isKreaMultiNode));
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
    const powerLoaders = sortActiveFirst(nodes.filter(isPowerLoraNode));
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
      const lmLoaders = sortActiveFirst(nodes.filter(isLoraManagerNode));
      if (lmLoaders.length > 0) {
        const node = lmLoaders[0];
        const arrInfo = getLoraManagerArrayInfo(node);
        const textW = getLoraManagerTextWidget(node);
        const itemsCopy = arrInfo?.items ? arrInfo.items.map((x) => (x && typeof x === "object" ? { ...x } : x)) : null;
        snap.loraCount = itemsCopy ? itemsCopy.filter((x) => x?.active !== false && x?.name).length : parseLoraTagsFromText(textW?.value).length;
        snap.loraKind = "loramanager";
        snap.loraNodeId = node.id;
        snap.loraData = { mode: node.mode, wrapped: Boolean(arrInfo?.wrapped), items: itemsCopy, text: textW?.value };
      } else {
        const stackerLoaders = sortActiveFirst(nodes.filter(isStackerNode));
        if (stackerLoaders.length > 0) {
          const node = stackerLoaders[0];
          const slots = readStackerSlots(node).map((sl) => ({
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
          const nativeLoaders = sortActiveFirst(nodes.filter(isSingleLoraNode));
          if (nativeLoaders.length > 0) {
            const entries = nativeLoaders.map((node) => {
              const sw = getSingleLoraWidgets(node);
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

  try {
    const pf = findPrimaryPositivePromptWidget();
    if (pf && pf.ok && pf.node && pf.widget) {
      snap.promptNodeId = pf.node.id;
      snap.promptWidgetName = pf.widget.name;
      snap.promptText = String(pf.widget.value ?? "");
    }
  } catch {}

  try {
    const nf = findPrimaryNegativePromptWidget();
    if (nf && nf.ok && nf.node && nf.widget) {
      snap.negNodeId = nf.node.id;
      snap.negWidgetName = nf.widget.name;
      snap.negText = String(nf.widget.value ?? "");
    }
  } catch {}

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
        const arrInfo = getLoraManagerArrayInfo(node);
        const textW = getLoraManagerTextWidget(node);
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
