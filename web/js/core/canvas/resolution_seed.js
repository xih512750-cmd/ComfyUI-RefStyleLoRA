/**
 * ComfyUI-RefStyleLoRA — Aspect Ratio, Resolution Wiring, Seed Locking,
 *                        Output Grabbing & Auto-Queue Graph Runner (v2.2.1)
 * Pure native ES Module (zero side effects on import).
 */

import { app } from "../../../../../scripts/app.js";
import { apiGet, apiPost, buildApiUrl, blobUrlToDataUrl } from "../api.js";
import {
  ASPECT_RATIO_PRESETS,
  getGraphLinkById,
  getGraphNodeById,
  setNodeWidgetVal,
} from "./graph_nodes.js";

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
