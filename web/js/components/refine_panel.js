/**
 * ComfyUI-RefStyleLoRA — Step 4 Visual Diff QA Refine & Auto-Refine Closed Loop Component (v2.2.1)
 * Pure native ES Module (zero side effects on import).
 */

import { apiPost, compressImageDataUrl, escapeHtml } from "../core/api.js";
import { getSelectedBaseModelInfo } from "../core/store.js";
import {
  applyLorasToCanvas,
  grabLatestComfyOutput,
  lockCanvasSeed,
  pushHistorySnapshot,
  readActiveLorasFromCanvas,
  readPromptFromCanvas,
  submitGraphAndWaitForOutput,
  writeNegativePromptToCanvas,
  writePromptToCanvas,
} from "../core/canvas/index.js";

export function createRefinePanelController(ctx) {
  const { root, state, $, pwEditor } = ctx;

  function renderRefineResultPanel(res) {
    state.lastRefineResult = res;
    const panel = $('[data-role="refine-result"]');
    const scorePill = $('[data-role="refine-score-pill"]');
    const sc = Number(res.similarity_score || 0);
    scorePill.textContent = `当前契合度 ${sc}/100`;
    scorePill.className = `rsl-pill ${sc >= 88 ? "rsl-pill-ok" : sc >= 70 ? "rsl-pill-warn" : "rsl-pill-err"}`;
    $('[data-role="refine-verdict"]').textContent = res.verdict_summary || "";
    $('[data-role="refine-diffs"]').innerHTML = (res.diffs || [])
      .map((d) => {
        const st = String(d.status || "");
        const cls = st.includes("到位") || st.includes("良好") ? "rsl-diff-ok" : st.includes("偏移") || st.includes("过强") ? "rsl-diff-err" : "rsl-diff-warn";
        return `<div class="rsl-diff-row"><span class="rsl-diff-tag ${cls}">${escapeHtml(d.dim)}·${escapeHtml(st)}</span><span>${escapeHtml(d.finding)}</span></div>`;
      })
      .join("");
    const adjRows = (res.lora_adjustments || []).map((a) => {
      const badge =
        a.action === "add"
          ? `<span style="color:#6ee7b7; font-weight:700;">+ 新增 ${Number(a.new_weight).toFixed(2)}</span>`
          : a.action === "remove"
            ? `<span style="color:#fca5a5; font-weight:700;">✕ 移除 (原 ${Number(a.old_weight).toFixed(2)})</span>`
            : a.action === "adjust"
              ? `<span style="color:${a.delta > 0 ? "#fde68a" : "#93c5fd"}; font-weight:700;">${Number(a.old_weight).toFixed(2)} → ${Number(a.new_weight).toFixed(2)} ${a.delta > 0 ? "▲" : "▼"}</span>`
              : `<span style="color:#94a3b8;">保持 ${Number(a.new_weight).toFixed(2)}</span>`;
      return `<div class="rsl-adj-item"><b>${escapeHtml(a.display_name || a.filename)}</b> · ${badge}<div style="color:#94a3b8; margin-top:2px;">${escapeHtml(a.reason || "")}</div></div>`;
    });
    $('[data-role="refine-adjs"]').innerHTML = adjRows.length
      ? `<div style="font-size:11px; font-weight:600; color:#a5b4fc;">🎛️ LoRA 权重精修建议：</div>${adjRows.join("")}`
      : "";
    const pNotes = res.prompt_patch_notes || [];
    const negStr = String(res.negative_prompt_patch_str || "").trim();
    $('[data-role="refine-patches"]').innerHTML =
      (pNotes.length
        ? `<div style="font-weight:600; color:#7dd3fc; margin-bottom:3px;">✍️ 提示词补丁：</div>${pNotes.map((x) => `<div>• ${escapeHtml(x)}</div>`).join("")}`
        : "已生成优化后的精修提示词。") +
      (negStr ? `<div style="margin-top:4px; color:#fda4af;"><b>🛡️ 负面词补丁：</b><code>${escapeHtml(negStr)}</code></div>` : "") +
      (res.recommended_next_step ? `<div style="color:#a5b4fc; margin-top:4px;">💡 ${escapeHtml(res.recommended_next_step)}</div>` : "");

    const civBox = $('[data-role="refine-civitai-box"]');
    const cg = res.civitai_gap_recommendations || {};
    if (civBox && cg.triggered && ((cg.results || []).length > 0 || cg.gap_reason)) {
      const tone = ["replace", "add", "keep"].includes(cg.verdict_tone) ? cg.verdict_tone : "add";
      civBox.innerHTML = `
        <div style="font-size:11.5px; font-weight:700; color:#fde68a;">🏆 质检 C 站补差对比推荐</div>
        ${cg.gap_reason ? `<div style="font-size:11px; color:#cbd5e1;">缺口：${escapeHtml(cg.gap_reason)}</div>` : ""}
        ${cg.replacement_summary ? `<div class="rsl-civ-verdict tone-${tone}">${escapeHtml(cg.replacement_summary)}</div>` : ""}
        <div data-role="refine-civ-list" style="display:flex; flex-direction:column; gap:5px;"></div>`;
      ctx.civitaiList.renderCivitaiListItemsInto(civBox.querySelector('[data-role="refine-civ-list"]'), cg, "qa_gap");
      civBox.classList.remove("rsl-hidden");
    } else if (civBox) {
      civBox.innerHTML = "";
      civBox.classList.add("rsl-hidden");
    }
    panel.classList.remove("rsl-hidden");
    ctx.wizardNav.updateStepSummaries();
  }

  function applyRefinePlanToCanvas(rf, { snapshotLabel = "精修方案应用", lockSeed = true } = {}) {
    if (!rf) return { ok: false, message: "暂无精修方案。" };
    try {
      pushHistorySnapshot(snapshotLabel);
      ctx.historyDrawer.syncUndoHistoryUI();
    } catch {}
    const msgs = [];
    let allOk = true;
    const bm = getSelectedBaseModelInfo(state, root);
    const normItem = (x) => {
      const rp = String(x?.rel_path || x?.rel_posix || x?.filename || "").trim();
      const fn = String(x?.filename || (rp ? rp.replace(/\\/g, "/").split("/").pop() : "")).trim();
      const sm = Number.isFinite(Number(x?.strength_model)) ? Number(x.strength_model) : 0.5;
      return {
        ...x,
        rel_path: rp || fn,
        filename: fn || rp,
        strength_model: sm,
        strength_clip: Number.isFinite(Number(x?.strength_clip)) ? Number(x.strength_clip) : Number((sm * 0.6).toFixed(2)),
        checked: true,
      };
    };
    if (Array.isArray(rf.updated_style_loras)) {
      state.editedMatches = rf.updated_style_loras.map(normItem).filter((x) => x.rel_path);
      ctx.matchCards.renderEditableStyleMatchesList(bm.displayName);
    }
    if (Array.isArray(rf.updated_char_loras) && rf.updated_char_loras.length) {
      state.editedCharMatches = rf.updated_char_loras.map(normItem).filter((x) => x.rel_path);
    }
    const combined = [...state.editedCharMatches.filter((m) => m.checked), ...state.editedMatches.filter((m) => m.checked)];
    if (combined.length) {
      const lr = applyLorasToCanvas(
        combined,
        Boolean($('[data-in="replace_style_slots"]')?.checked ?? true),
        state.editedCharMatches.some((m) => m.checked)
      );
      msgs.push(lr.message);
      if (!lr.ok) allOk = false;
    }
    const cleanRefined = String(rf.refined_prompt || "").trim();
    if (cleanRefined) {
      ctx.charHighlight.setPromptWithSegments(cleanRefined);
      const pr = writePromptToCanvas(cleanRefined);
      msgs.push(pr.message);
      if (!pr.ok) allOk = false;
    }
    const negStr = String(rf.negative_prompt_patch_str || "").trim();
    if (negStr) {
      const nr = writeNegativePromptToCanvas(negStr, true);
      if (nr.ok) msgs.push(nr.message);
    }
    if (lockSeed) {
      const sr = lockCanvasSeed(state.refineGenSeed);
      if (sr.ok) msgs.push(sr.message);
    }
    return { ok: allOk, message: msgs.join("\n") || "✅ 精修方案已应用！" };
  }

  function showCompareSlider(beforeB64, afterB64, scoreLabel) {
    const box = $('[data-role="refine-compare-box"]');
    const bImg = $('[data-role="compare-before-img"]');
    const aImg = $('[data-role="compare-after-img"]');
    const div = $('[data-role="compare-divider"]');
    const sl = $('[data-in="compare_slider"]');
    if (!box || !bImg || !aImg) return;
    bImg.src = beforeB64;
    aImg.src = afterB64;
    if (sl) sl.value = "50";
    aImg.style.clipPath = "inset(0 0 0 50%)";
    if (div) div.style.left = "50%";
    const sp = $('[data-role="refine-compare-score"]');
    if (sp) sp.textContent = scoreLabel || "左右拖动对比";
    box.classList.remove("rsl-hidden");
  }

  async function grabLatestOutput(btn) {
    btn.disabled = true;
    ctx.wizardNav.showRefineStatus("📸 正在抓取 ComfyUI 最新成图...", "info");
    try {
      const g = await grabLatestComfyOutput();
      if (g.ok && g.imageB64) {
        state.refineGenSeed = g.seed ?? null;
        ctx.wizardNav.setMiniSlotImage("refine_gen", g.imageB64);
        ctx.wizardNav.showRefineStatus(g.message, "ok");
      } else {
        ctx.wizardNav.showRefineStatus(g.message, "err");
      }
    } catch (err) {
      ctx.wizardNav.showRefineStatus(`❌ 抓取最新成图失败：${err?.message || err}`, "err");
    } finally {
      btn.disabled = false;
    }
  }

  async function runRefineDiff(btn) {
    if (state.refineRunning) return;
    if (!state.imageB64) {
      ctx.wizardNav.showRefineStatus("请先在第 1 步放入目标参考图！", "err");
      return;
    }
    if (!state.refineGenB64) {
      ctx.wizardNav.showRefineStatus("请先点「📸 一键抓取刚生成的最新成图」或拖入成图！", "err");
      return;
    }
    if (!(await ctx.settingsUpdater.ensureApiReadyOrPrompt("refine-msg"))) return;
    state.refineRunning = true;
    btn.disabled = true;
    const origLabel = btn.textContent || "🔬 开始视觉质检 & 补差对比";
    const startedAt = Date.now();
    btn.textContent = "⏳ 视觉质检中 (0s)...";
    const tickTimer = setInterval(() => {
      const sec = Math.max(1, Math.floor((Date.now() - startedAt) / 1000));
      btn.textContent = `⏳ 视觉质检与补差中 (${sec}s)...`;
    }, 1000);
    ctx.wizardNav.showRefineStatus("🔬 正在截取 48% 特写对参考图与成图进行深度视觉找茬（若勾选 C 站补差将同步联网对比）...", "info");
    try {
      const bm = getSelectedBaseModelInfo(state, root);
      let curPrompt = pwEditor.value.trim();
      if (!curPrompt) {
        const cr = readPromptFromCanvas();
        if (cr.ok && cr.text) {
          curPrompt = cr.text;
          pwEditor.value = curPrompt;
        }
      }
      let activeLoras = [...state.editedCharMatches.filter((m) => m.checked), ...state.editedMatches.filter((m) => m.checked)];
      if (!activeLoras.length) {
        try {
          activeLoras = readActiveLorasFromCanvas();
        } catch {
          activeLoras = [];
        }
      }
      const [refCompressed, genCompressed] = await Promise.all([
        compressImageDataUrl(state.imageB64, 1536, 0.9),
        compressImageDataUrl(state.refineGenB64, 1536, 0.9),
      ]);
      const res = await apiPost("/refstyle/refine_diff", {
        ref_image_b64: refCompressed,
        gen_image_b64: genCompressed,
        current_loras: activeLoras,
        current_prompt: curPrompt,
        profile_name: $('[data-in="profile_name"]')?.value?.trim() || "",
        base_model: bm.id,
        custom_base_model: bm.customName,
        style_mode: $('[data-pw="style_mode"]')?.value || "natural_en",
        user_feedback: ($('[data-in="refine_feedback"]')?.value || "").trim(),
        max_single_weight: Number($('[data-in="max_single_weight"]')?.value || 1.0),
        max_total_weight: Number($('[data-in="max_total_weight"]')?.value || 3.5),
        search_civitai_on_gap: Boolean($('[data-in="refine_search_civitai"]')?.checked ?? true),
      });
      if (res && res.ok) {
        renderRefineResultPanel(res);
        ctx.wizardNav.showRefineStatus(
          `✅ 视觉质检完成（${res.elapsed_sec}s${ctx.wizardNav.recordAndFormatTokens(res.token_usage)}）！点下方「⚡ 一键应用精修方案」即可复跑。`,
          "ok"
        );
        $('[data-role="refine-result"]')?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      } else {
        ctx.wizardNav.showRefineStatus(`❌ 质检失败：${res?.error || "后台未返回有效结果，请检查 API 设置与 ComfyUI 控制台日志"}`, "err");
      }
    } catch (err) {
      console.error("[RefStyleLoRA] refine-run error:", err);
      ctx.wizardNav.showRefineStatus(`❌ 质检请求异常：${err?.message || err}`, "err");
    } finally {
      clearInterval(tickTimer);
      state.refineRunning = false;
      btn.disabled = false;
      btn.textContent = origLabel;
    }
  }

  async function runAutoRefineLoop() {
    if (state.autoRefineRunning) return;
    if (!state.imageB64) {
      ctx.wizardNav.showRefineStatus("请先在第 1 步放入目标参考图！", "err");
      return;
    }
    if (!(await ctx.settingsUpdater.ensureApiReadyOrPrompt("refine-msg"))) return;
    state.autoRefineRunning = true;
    state.autoRefineStopFlag = false;
    const runBtn = $('[data-role="auto-refine-btn"]');
    const stopBtn = $('[data-role="auto-refine-stop-btn"]');
    if (runBtn) runBtn.disabled = true;
    stopBtn?.classList.remove("rsl-hidden");
    const bm = getSelectedBaseModelInfo(state, root);
    const shouldStop = () => state.autoRefineStopFlag;
    try {
      pushHistorySnapshot("全自动闭环初图前");
      ctx.historyDrawer.syncUndoHistoryUI();
      let currentImgB64 = state.refineGenB64;
      let firstImgB64 = currentImgB64;
      if (!currentImgB64) {
        ctx.wizardNav.showRefineStatus("🤖 正在提交 ComfyUI 生成初图...", "info");
        const gen0 = await submitGraphAndWaitForOutput(180000, shouldStop);
        if (!gen0.ok) {
          ctx.wizardNav.showRefineStatus(gen0.stopped ? "⏹ 已停止全自动闭环。" : `❌ 初图生成失败：${gen0.error}`, gen0.stopped ? "info" : "err");
          return;
        }
        currentImgB64 = gen0.imageB64;
        firstImgB64 = currentImgB64;
        state.refineGenSeed = gen0.seed ?? null;
        ctx.wizardNav.setMiniSlotImage("refine_gen", currentImgB64);
      }
      const scores = [];
      let latestImgB64 = currentImgB64;
      const refCompressed = await compressImageDataUrl(state.imageB64, 1536, 0.9);
      for (let round = 1; round <= 2; round++) {
        if (shouldStop()) break;
        ctx.wizardNav.showRefineStatus(`🤖 [第 ${round}/2 轮] 正在视觉找茬并对比 C 站...`, "info");
        let curPrompt = pwEditor.value.trim();
        if (!curPrompt) {
          const cr = readPromptFromCanvas();
          if (cr.ok && cr.text) {
            curPrompt = cr.text;
            pwEditor.value = curPrompt;
          }
        }
        let activeLoras = [...state.editedCharMatches.filter((m) => m.checked), ...state.editedMatches.filter((m) => m.checked)];
        if (!activeLoras.length) activeLoras = readActiveLorasFromCanvas();
        const genCompressed = await compressImageDataUrl(latestImgB64, 1536, 0.9);
        const rf = await apiPost("/refstyle/refine_diff", {
          ref_image_b64: refCompressed,
          gen_image_b64: genCompressed,
          current_loras: activeLoras,
          current_prompt: curPrompt,
          profile_name: $('[data-in="profile_name"]')?.value?.trim() || "",
          base_model: bm.id,
          custom_base_model: bm.customName,
          style_mode: $('[data-pw="style_mode"]')?.value || "natural_en",
          user_feedback: ($('[data-in="refine_feedback"]')?.value || "").trim(),
          max_single_weight: Number($('[data-in="max_single_weight"]')?.value || 1.0),
          max_total_weight: Number($('[data-in="max_total_weight"]')?.value || 3.5),
          search_civitai_on_gap: Boolean($('[data-in="refine_search_civitai"]')?.checked ?? true),
        });
        if (!rf?.ok) {
          ctx.wizardNav.showRefineStatus(`❌ 第 ${round} 轮质检失败：${rf?.error || "未知错误"}`, "err");
          break;
        }
        renderRefineResultPanel(rf);
        ctx.wizardNav.recordAndFormatTokens(rf.token_usage);
        const sc = Number(rf.similarity_score || 0);
        scores.push(sc);
        if (sc >= 90) {
          ctx.wizardNav.showRefineStatus(`🎉 契合度达 ${sc}/100，全自动精修完成！`, "ok");
          break;
        }
        if (shouldStop()) break;
        ctx.wizardNav.showRefineStatus(`🤖 当前 ${sc} 分 → 应用精修并锁种复跑第 ${round} 轮...`, "info");
        applyRefinePlanToCanvas(rf, { snapshotLabel: `自动闭环第${round}轮`, lockSeed: true });
        const genNext = await submitGraphAndWaitForOutput(180000, shouldStop);
        if (!genNext.ok) {
          ctx.wizardNav.showRefineStatus(genNext.stopped ? "⏹ 已停止。" : `❌ 复跑失败：${genNext.error}`, genNext.stopped ? "info" : "err");
          break;
        }
        latestImgB64 = genNext.imageB64;
        if (genNext.seed != null) state.refineGenSeed = genNext.seed;
        ctx.wizardNav.setMiniSlotImage("refine_gen", latestImgB64);
        showCompareSlider(firstImgB64, latestImgB64, `📈 ${scores.join("分 → ")}分 · 第 ${round} 轮完成`);
      }
    } catch (err) {
      console.error("[RefStyleLoRA] runAutoRefineLoop error:", err);
      ctx.wizardNav.showRefineStatus(`❌ 全自动精修异常：${err?.message || err}`, "err");
    } finally {
      state.autoRefineRunning = false;
      state.autoRefineStopFlag = false;
      if (runBtn) runBtn.disabled = false;
      stopBtn?.classList.add("rsl-hidden");
    }
  }

  return {
    renderRefineResultPanel,
    applyRefinePlanToCanvas,
    showCompareSlider,
    grabLatestOutput,
    runRefineDiff,
    runAutoRefineLoop,
  };
}
