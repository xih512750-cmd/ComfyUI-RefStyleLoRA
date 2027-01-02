/**
 * ComfyUI-RefStyleLoRA — 4-Step Wizard Navigation, Toasts, Workflow Aspect Sync & Image Slots (v2.2.1)
 * Pure native ES Module (zero side effects on import).
 */

import { escapeHtml } from "../core/api.js";
import { expectedProfileForBase, getSelectedBaseModelInfo } from "../core/store.js";
import {
  applyResolutionToCanvas,
  computeAlignedResolution,
  findClosestRatioPreset,
  readResolutionFromCanvas,
} from "../core/canvas/index.js";

export function createWizardNavController(ctx) {
  const { root, state, $, pwEditor } = ctx;

  function showToast(role, text, kind = "info") {
    const el = $(`[data-role="${role}"]`) || $('[data-role="main-msg"]');
    if (!el) return;
    el.className = `rsl-toast rsl-toast-${kind}`;
    el.textContent = text;
    el.classList.remove("rsl-hidden");
  }

  function showRefineStatus(text, kind = "info") {
    showToast("refine-msg", text, kind);
    showToast("main-msg", text, kind);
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

  function syncActiveWorkflowAspect(silent = true) {
    const r = readResolutionFromCanvas();
    const badge = $('[data-role="workflow-ar-badge"]');
    if (r.ok && r.width >= 256 && r.height >= 256) {
      state.workflowW = Math.round(r.width);
      state.workflowH = Math.round(r.height);
      state.workflowNodeName = r.nodeName || "";
      const cl = findClosestRatioPreset(state.workflowW, state.workflowH);
      state.workflowArId = cl.preset?.id || (state.workflowW > state.workflowH ? "16:9" : state.workflowW < state.workflowH ? "2:3" : "1:1");
      const ori = state.workflowW > state.workflowH ? "横图" : state.workflowW < state.workflowH ? "竖图" : "方图";
      if (badge) {
        badge.style.color = "#6ee7b7";
        badge.textContent = `📐 自动跟随当前工作流：${state.workflowW}×${state.workflowH}（${ori} ${state.workflowArId}）`;
        badge.title = `读取自画布节点「${state.workflowNodeName}」`;
      }
      const wIn = $('[data-in="ar_width"]');
      const hIn = $('[data-in="ar_height"]');
      if (wIn) wIn.value = String(state.workflowW);
      if (hIn) hIn.value = String(state.workflowH);
      if (!silent) showToast("main-msg", `📥 已读取当前工作流尺寸：${state.workflowW}×${state.workflowH}（${state.workflowNodeName}）`, "ok");
    } else if (badge) {
      badge.style.color = "#94a3b8";
      badge.textContent = `📐 暂未检测到画布分辨率节点（默认 ${state.workflowW}×${state.workflowH}）`;
    }
  }

  function applyUserResolution(w, h, toast = true) {
    const cw = Math.max(256, Math.min(4096, Math.round((Number(w) || 1024) / 8) * 8));
    const ch = Math.max(256, Math.min(4096, Math.round((Number(h) || 1024) / 8) * 8));
    state.workflowW = cw;
    state.workflowH = ch;
    state.arModifiedByUser = true;
    const cl = findClosestRatioPreset(cw, ch);
    state.workflowArId = cl.preset?.id || "custom";
    const wIn = $('[data-in="ar_width"]');
    const hIn = $('[data-in="ar_height"]');
    if (wIn) wIn.value = String(cw);
    if (hIn) hIn.value = String(ch);
    const res = applyResolutionToCanvas(cw, ch);
    const badge = $('[data-role="workflow-ar-badge"]');
    if (badge) {
      const ori = cw > ch ? "横图" : cw < ch ? "竖图" : "方图";
      badge.style.color = res.ok ? "#6ee7b7" : "#fde68a";
      badge.textContent = `📐 当前画幅：${cw}×${ch}（${ori} ${state.workflowArId}）`;
    }
    if (toast) showToast("main-msg", res.message, res.ok ? "ok" : "info");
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
    txt.textContent = `原图 ${state.refNaturalW}×${state.refNaturalH} · 约 ${cl.preset.label} ${orient} → 推荐 ${tw}×${th}`;
    bar.classList.remove("rsl-hidden");
  }

  function updateStepSummaries() {
    const bm = getSelectedBaseModelInfo(state, root);
    const s1 = $('[data-role="step1-summary"]');
    const b1 = $('[data-role="step1-badge"]');
    if (s1) {
      if (state.imageB64) {
        const dim = state.refNaturalW ? `${state.refNaturalW}×${state.refNaturalH}` : "已上传";
        s1.innerHTML = `<b>① 参考图</b>：${dim} · 底模 ${escapeHtml(bm.displayName)}`;
      } else {
        s1.innerHTML = `<b>① 放参考图</b>：拖入/粘贴参考图并选择底模`;
      }
    }
    if (b1) {
      b1.className = state.stepDone[1] ? "rsl-pill rsl-pill-ok" : "rsl-pill rsl-pill-slot";
      b1.textContent = state.activeStep === 1 ? "进行中" : state.stepDone[1] ? "✓ 修改" : "待上传";
    }

    const s2 = $('[data-role="step2-summary"]');
    const b2 = $('[data-role="step2-badge"]');
    const checkedStyleCnt = state.editedMatches.filter((m) => m.checked).length;
    const checkedCharCnt = state.editedCharMatches.filter((c) => c.checked).length;
    if (s2) {
      if (state.lastNaiRecipe) {
        s2.innerHTML = `<b>② 配方</b>：NAI 专属画师串${state.naiCharTags.length ? ` + ${state.naiCharTags.length} 角色标签` : ""}`;
      } else if (checkedStyleCnt || checkedCharCnt) {
        const topNames = state.editedMatches.filter((m) => m.checked).slice(0, 2).map((x) => x.display_name || x.filename).join(" + ");
        s2.innerHTML = `<b>② 配比</b>：画风 ${checkedStyleCnt} 款${topNames ? `（${escapeHtml(topNames)}）` : ""}${checkedCharCnt ? ` + 角色 ${checkedCharCnt}` : ""}`;
      } else {
        s2.innerHTML = `<b>② 核对 LoRA</b>：${state.stepDone[1] ? "暂未勾选本地 LoRA（可看 C 站推荐）" : "等待第 1 步解析"}`;
      }
    }
    if (b2) {
      b2.className = state.stepDone[2] ? "rsl-pill rsl-pill-ok" : state.stepDone[1] ? "rsl-pill rsl-pill-warn" : "rsl-pill rsl-pill-slot";
      b2.textContent = state.activeStep === 2 ? "进行中" : state.stepDone[2] ? "✓ 修改" : state.stepDone[1] ? "待核对" : "待解析";
    }

    const s3 = $('[data-role="step3-summary"]');
    const b3 = $('[data-role="step3-badge"]');
    const pLen = pwEditor.value.trim().length;
    const cSpanCnt = state.promptSegments.filter((s) => s.is_char && s.text.trim()).length;
    if (s3) {
      if (pLen > 0) {
        s3.innerHTML = `<b>③ 提示词</b>：已就绪（${pLen} 字${cSpanCnt ? ` · 🖍️标出 ${cSpanCnt} 处角色词` : ""}）`;
      } else {
        s3.innerHTML = `<b>③ 提示词写画布</b>：角色词彩色高亮、一键替换与写入`;
      }
    }
    if (b3) {
      b3.className = state.stepDone[3] ? "rsl-pill rsl-pill-ok" : pLen ? "rsl-pill rsl-pill-ok" : "rsl-pill rsl-pill-slot";
      b3.textContent = state.activeStep === 3 ? "进行中" : state.stepDone[3] ? "已写入" : pLen ? "已就绪" : "待整理";
    }

    const b4 = $('[data-role="step4-badge"]');
    if (b4) {
      const sc = state.lastRefineResult?.similarity_score;
      b4.className = sc >= 88 ? "rsl-pill rsl-pill-ok" : sc ? "rsl-pill rsl-pill-warn" : "rsl-pill rsl-pill-slot";
      b4.textContent = state.activeStep === 4 ? "当前步骤" : sc ? `${sc}分` : "可选";
    }

    root.querySelectorAll('[data-act="goto-step"]').forEach((p) => {
      if (!p.classList.contains("rsl-step-pill")) return;
      const sn = Number(p.getAttribute("data-step"));
      p.classList.toggle("active", sn === state.activeStep);
      p.classList.toggle("done", sn !== state.activeStep && Boolean(state.stepDone[sn]));
    });
  }

  function setActiveStep(stepNum) {
    state.activeStep = Math.max(1, Math.min(4, Number(stepNum) || 1));
    for (let i = 1; i <= 4; i++) {
      const card = $(`[data-role="step-card-${i}"]`);
      const body = $(`[data-role="step${i}-body"]`);
      if (card) card.classList.toggle("active", i === state.activeStep);
      if (body) body.classList.toggle("rsl-hidden", i !== state.activeStep);
    }
    if (state.activeStep === 3) {
      if (!state.arModifiedByUser) syncActiveWorkflowAspect(true);
      ctx.charHighlight.renderCharacterHighlightPanel();
      ctx.loraAudit.renderLoraAuditBars();
    }
    updateStepSummaries();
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
        updateStepSummaries();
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
    if (slot !== "refine_gen") return;
    const applyDataUrl = (dataUrl) => {
      state.refineGenB64 = dataUrl;
      const img = $('[data-role="refine-gen-img"]');
      const hint = $('[data-role="refine-gen-hint"]');
      if (img) { img.src = dataUrl; img.classList.remove("rsl-hidden"); }
      if (hint) hint.classList.add("rsl-hidden");
    };
    if (typeof fileOrDataUrl === "string") { applyDataUrl(fileOrDataUrl); return; }
    if (!fileOrDataUrl || !fileOrDataUrl.type?.startsWith("image/")) return;
    const reader = new FileReader();
    reader.onload = () => applyDataUrl(String(reader.result || ""));
    reader.readAsDataURL(fileOrDataUrl);
  }

  function clearMiniSlotImage(slot) {
    if (slot !== "refine_gen") return;
    state.refineGenB64 = "";
    state.refineGenSeed = null;
    $('[data-role="refine-gen-img"]')?.classList.add("rsl-hidden");
    $('[data-role="refine-gen-hint"]')?.classList.remove("rsl-hidden");
  }

  function syncBaseModelUI(autoSwitchPromptMode = false) {
    const bm = getSelectedBaseModelInfo(state, root);
    const isNai = bm.mode === "nai_prompt";
    const isCustom = bm.id === "custom";

    $('[data-in="custom_base_model"]')?.classList.toggle("rsl-hidden", !isCustom);

    const charLbl = $('[data-role="char-toggle-label"]');
    if (charLbl) charLbl.textContent = isNai ? "顺便识别角色标签" : "顺便识别图里的角色";

    const matchBtn = $('[data-role="match-btn"]');
    if (matchBtn) {
      matchBtn.textContent = isNai
        ? "✨ 生成 NAI 画师串与角色配方"
        : `✨ 超清解析（${bm.displayName} · 画风 + 角色 + 提示词）`;
    }

    if (autoSwitchPromptMode) {
      const pwSel = $('[data-pw="style_mode"]');
      if (pwSel && bm.default_prompt_mode) pwSel.value = bm.default_prompt_mode;
    }

    const summaryEl = $('[data-role="profile-summary"]');
    const enrichBtn = $('[data-role="enrich-btn"]');
    const subline = $('[data-role="workbench-subline"]');
    const memSum = state.statusData?.memory_summary || {};
    const catLinked = Boolean(state.statusData?.catalog_linkage?.linked) && bm.enable_krea2_catalog;
    if (subline) {
      const bits = ["永久超清精审", "100%异步C站对比"];
      if (catLinked) bits.push(`图鉴联动(${state.statusData.catalog_linkage.entries})`);
      if (Number(memSum.total_anchors || 0) > 0) bits.push(`记忆${memSum.total_anchors}条`);
      subline.textContent = bits.join(" · ");
    }

    if (summaryEl) {
      if (isNai) {
        summaryEl.textContent = "NAI 免本地 LoRA";
        enrichBtn?.classList.add("rsl-hidden");
      } else {
        enrichBtn?.classList.remove("rsl-hidden");
        const profiles = state.statusData?.profiles || [];
        const manualProf = ($('[data-in="profile_name"]')?.value || "").trim();
        const targetProf = manualProf || expectedProfileForBase(state, bm);
        const curProf = profiles.find((p) => p.profile_name === targetProf && (!p.base_model || p.base_model === bm.id));
        summaryEl.textContent = curProf ? `本机 ${curProf.count} 款 LoRA` : "首次自动扫库";
        if (enrichBtn) {
          const unnoted = Number(curProf?.unnoted_count || 0);
          enrichBtn.textContent = unnoted > 0 ? `✨ AI 批量补档(${unnoted})` : "✨ AI 批量补档";
          enrichBtn.style.borderColor = unnoted > 0 ? "rgba(251,191,36,0.5)" : "";
        }
      }
    }
    updateStepSummaries();
  }

  function syncSettingsToggleBtn() {
    const drawer = $('[data-role="settings-drawer"]');
    const sBtn = $('[data-role="settings-toggle-btn"]');
    if (!drawer || !sBtn) return;
    sBtn.textContent = drawer.classList.contains("rsl-hidden") ? "⚙️ 设置 ▾" : "⚙️ 收起 ▴";
  }

  return {
    showToast,
    showRefineStatus,
    recordAndFormatTokens,
    syncActiveWorkflowAspect,
    applyUserResolution,
    updateRefImageMetaBar,
    updateStepSummaries,
    setActiveStep,
    setReferenceImageFile,
    setMiniSlotImage,
    clearMiniSlotImage,
    syncBaseModelUI,
    syncSettingsToggleBtn,
  };
}
