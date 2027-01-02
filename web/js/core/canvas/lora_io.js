/**
 * ComfyUI-RefStyleLoRA — Canvas LoRA Read / Write I/O across 5 Loader Families (v2.2.1)
 * Pure native ES Module (zero side effects on import).
 */

import { app } from "../../../../../scripts/app.js";
import {
  collectCanvasNodes,
  getLoraManagerArrayInfo,
  getLoraManagerTextWidget,
  getSingleLoraWidgets,
  isCharacterLora,
  isKreaMultiNode,
  isLoraManagerNode,
  isPowerLoraNode,
  isSingleLoraNode,
  isSkippedReadToolLora,
  isStackerNode,
  isSwitchOn,
  isToolOrControlLora,
  normLoraStemKey,
  parseLoraTagsFromText,
  readStackerSlots,
  setNodeWidgetVal,
} from "./graph_nodes.js";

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
    if (isSkippedReadToolLora(lp)) return;
    const sm = Number.isFinite(Number(strengthModel)) ? Number(strengthModel) : 0.6;
    const sc = Number.isFinite(Number(strengthClip)) ? Number(strengthClip) : Number((sm * 0.6).toFixed(2));
    if (Math.abs(sm) < 1e-4 && Math.abs(sc) < 1e-4) return;
    const dedupKey = normLoraStemKey(lp) || lp.toLowerCase();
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

    if (isKreaMultiNode(n)) {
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

    if (isPowerLoraNode(n)) {
      for (const w of n.widgets || []) {
        if (w && typeof w.name === "string" && w.name.startsWith("lora_") && w.value && typeof w.value === "object" && w.value.on && w.value.lora) {
          addEntry(w.value.lora, w.value.strength ?? 0.6, w.value.strengthTwo ?? w.value.strength ?? 0.6, lTitle);
        }
      }
      continue;
    }

    if (isLoraManagerNode(n)) {
      const arrInfo = getLoraManagerArrayInfo(n);
      if (arrInfo && arrInfo.items.length > 0) {
        for (const item of arrInfo.items) {
          if (!item || typeof item !== "object" || item.active === false || !item.name) continue;
          addEntry(item.name, item.strength ?? 1.0, item.clipStrength ?? item.strength ?? 1.0, lTitle);
        }
      } else {
        const tw = getLoraManagerTextWidget(n);
        if (tw && typeof tw.value === "string") {
          for (const tag of parseLoraTagsFromText(tw.value)) {
            addEntry(tag.name, tag.strength, tag.clipStrength, lTitle);
          }
        }
      }
      continue;
    }

    if (isStackerNode(n)) {
      for (const sl of readStackerSlots(n)) {
        if (!isSwitchOn(sl.swW)) continue;
        const lv = String(sl.loraW?.value || "").trim();
        if (!lv || /^none$/i.test(lv)) continue;
        addEntry(lv, sl.mW?.value ?? 0.6, sl.cW?.value ?? sl.mW?.value ?? 0.6, lTitle);
      }
      continue;
    }

    if (isSingleLoraNode(n)) {
      const sw = getSingleLoraWidgets(n);
      if (sw && isSwitchOn(sw.wOn) && sw.wName?.value && !/^none$/i.test(String(sw.wName.value).trim())) {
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
  const kreaMultiLoaders = sortActiveFirst(nodes.filter(isKreaMultiNode));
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
  const powerLoaders = sortActiveFirst(nodes.filter(isPowerLoraNode));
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
  const lmLoaders = sortActiveFirst(nodes.filter(isLoraManagerNode));
  if (lmLoaders.length > 0) {
    const node = lmLoaders[0];
    if (node.mode === 4) node.mode = 0;
    const arrInfo = getLoraManagerArrayInfo(node);
    const textW = getLoraManagerTextWidget(node);
    const existingList = arrInfo?.items?.length
      ? arrInfo.items.map((x) => ({ ...x }))
      : textW
        ? parseLoraTagsFromText(textW.value)
        : [];
    const existingNameByStem = new Map();
    for (const ex of existingList) {
      if (ex?.name) existingNameByStem.set(normLoraStemKey(ex.name), String(ex.name));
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
      const stemK = normLoraStemKey(rawPath);
      const lmName =
        existingNameByStem.get(stemK) ||
        rawPath.replace(/\\/g, "/").replace(/\.(?:safetensors|pt|ckpt)$/i, "");
      const sm = Number.isFinite(Number(item.strength_model)) ? Number(item.strength_model) : 0.6;
      const sc = Number.isFinite(Number(item.strength_clip)) ? Number(item.strength_clip) : sm;
      const hit = merged.find((x) => normLoraStemKey(x.name) === stemK);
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
  const stackerLoaders = sortActiveFirst(nodes.filter(isStackerNode));
  if (stackerLoaders.length > 0) {
    const node = stackerLoaders[0];
    if (node.mode === 4) node.mode = 0;
    const slots = readStackerSlots(node);
    const kept = [];
    for (const sl of slots) {
      const curLora = String(sl.loraW?.value || "").trim();
      if (!curLora || /^none$/i.test(curLora)) continue;
      const isOn = isSwitchOn(sl.swW);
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
      const sk = normLoraStemKey(rawPath);
      const sm = Number.isFinite(Number(item.strength_model)) ? Number(item.strength_model) : 0.6;
      const sc = Number.isFinite(Number(item.strength_clip)) ? Number(item.strength_clip) : sm;
      const hit = merged.find((x) => normLoraStemKey(x.lora) === sk);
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
  const allSingle = sortActiveFirst(nodes.filter(isSingleLoraNode));
  const activeSingle = allSingle.filter((n) => n.mode !== 2 && n.mode !== 4);
  const nativeLoaders = activeSingle.length ? activeSingle : allSingle;
  if (nativeLoaders.length > 0) {
    if (!selectedItems.length && allowEmptyClear) {
      for (const node of nativeLoaders) {
        const sw = getSingleLoraWidgets(node);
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
      return { ok: true, message: "🧹 已将画布原生 LoRA 节点权重归零。" };
    }

    const usedNodeIds = new Set();
    const pendingItems = [];
    let writtenCount = 0;

    for (const item of selectedItems) {
      const rawPath = String(item?.rel_path || item?.rel_posix || item?.filename || "").trim();
      if (!rawPath) continue;
      const sk = normLoraStemKey(rawPath);
      const existingNode = nativeLoaders.find((n) => !usedNodeIds.has(n.id) && normLoraStemKey(getSingleLoraWidgets(n)?.wName?.value) === sk);
      if (existingNode) {
        const sw = getSingleLoraWidgets(existingNode);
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
      const cur = String(getSingleLoraWidgets(n)?.wName?.value || "");
      if (replaceOldStyleLoras && isToolOrControlLora(cur)) return false;
      if (replaceOldStyleLoras && isCharacterLora(cur) && !hasNewCharacterLora) return false;
      return true;
    });
    for (let i = 0; i < pendingItems.length && i < freeNodes.length; i++) {
      const item = pendingItems[i];
      const node = freeNodes[i];
      const sw = getSingleLoraWidgets(node);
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
        const sw = getSingleLoraWidgets(node);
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
