/**
 * ComfyUI-RefStyleLoRA — Thin Sidebar Entrypoint Shell (v2.2.1)
 *
 * ONLY file under web/js/ that calls app.registerExtension(...).
 * All business logic, canvas I/O, state, styles, and UI components live in
 * pure side-effect-free ES modules under ./core/ and ./components/.
 */

import { app } from "../../../scripts/app.js";
import { injectStyles } from "./core/styles.js";
import {
  _RSL_PROVENANCE_B64,
  _RSL_PROVENANCE_ID,
  createInitialState,
  getCheckedTriggersString,
  getSelectedBaseModelInfo,
} from "./core/store.js";
import {
  applyLorasToCanvas,
  computeAlignedResolution,
  readPromptFromCanvas,
  writePromptToCanvas,
} from "./core/canvas/index.js";
import { buildSidebarTemplateHtml } from "./components/template_shell.js";
import { createWizardNavController } from "./components/wizard_nav.js";
import { createCharHighlightController, mergeAdjacentSegments } from "./components/char_highlight.js";
import { createLoraAuditController } from "./components/lora_audit.js";
import { createHistoryDrawerController } from "./components/history_drawer.js";
import { createCivitaiListController } from "./components/civitai_list.js";
import { createMatchCardsController } from "./components/match_cards.js";
import { createRefinePanelController } from "./components/refine_panel.js";
import { createSettingsUpdaterController } from "./components/settings_updater.js";

let _persistedSidebarInstance = null;

function bindDropzone(el, inputEl, pasteKey, onFile, state) {
  if (!el || !inputEl) return;
  el.addEventListener("mouseenter", () => { state.activePasteTarget = pasteKey; });
  el.addEventListener("click", (e) => {
    if (!e.target.closest("[data-act]")) { state.activePasteTarget = pasteKey; inputEl.click(); }
  });
  inputEl.addEventListener("change", () => { if (inputEl.files?.[0]) onFile(inputEl.files[0]); inputEl.value = ""; });
  el.addEventListener("dragover", (e) => { e.preventDefault(); el.classList.add("dragover"); });
  el.addEventListener("dragleave", () => el.classList.remove("dragover"));
  el.addEventListener("drop", (e) => {
    e.preventDefault();
    el.classList.remove("dragover");
    if (e.dataTransfer?.files?.[0]) onFile(e.dataTransfer.files[0]);
  });
}

function renderRefStylePanel(container) {
  if (!container) return;
  injectStyles();
  if (_persistedSidebarInstance) {
    if (_persistedSidebarInstance.root.parentNode === container) return;
    container.innerHTML = "";
    container.appendChild(_persistedSidebarInstance.root);
    _persistedSidebarInstance.onReattach();
    return;
  }
  container.innerHTML = "";

  const root = document.createElement("div");
  root.className = "rsl-root";
  root.dataset.rslSig = _RSL_PROVENANCE_ID;
  root.dataset.rslOrigin = _RSL_PROVENANCE_B64.slice(0, 12);
  root.tabIndex = 0;
  root.innerHTML = buildSidebarTemplateHtml();
  container.appendChild(root);

  const $ = (sel) => root.querySelector(sel);
  const pwEditor = $('[data-pw="editor"]');
  const state = createInitialState();

  const ctx = { root, state, $, pwEditor };
  ctx.wizardNav = createWizardNavController(ctx);
  ctx.charHighlight = createCharHighlightController(ctx);
  ctx.loraAudit = createLoraAuditController(ctx);
  ctx.historyDrawer = createHistoryDrawerController(ctx);
  ctx.civitaiList = createCivitaiListController(ctx);
  ctx.matchCards = createMatchCardsController(ctx);
  ctx.refinePanel = createRefinePanelController(ctx);
  ctx.settingsUpdater = createSettingsUpdaterController(ctx);

  const { wizardNav, charHighlight, loraAudit, historyDrawer, civitaiList, matchCards, refinePanel, settingsUpdater } = ctx;

  // Dropzones & Clipboard Paste
  bindDropzone($('[data-role="dropzone"]'), $('[data-role="file-input"]'), "ref_a", (f) => wizardNav.setReferenceImageFile(f), state);
  bindDropzone($('[data-role="refine-gen-drop"]'), $('[data-role="refine-gen-input"]'), "refine_gen", (f) => wizardNav.setMiniSlotImage("refine_gen", f), state);
  root.addEventListener("paste", (e) => {
    for (const it of e.clipboardData?.items || []) {
      if (it.type && it.type.startsWith("image/")) {
        const f = it.getAsFile();
        if (f) {
          if (state.activePasteTarget === "refine_gen") {
            wizardNav.setMiniSlotImage("refine_gen", f);
            wizardNav.showToast("main-msg", "🖼️ 已粘贴到「刚生成成图」。", "info");
          } else {
            wizardNav.setReferenceImageFile(f);
            wizardNav.showToast("main-msg", "🖼️ 已从剪贴板粘贴参考图。", "info");
          }
          break;
        }
      }
    }
  });

  // Live Input, Keyboard & Slider Listeners
  pwEditor.addEventListener("input", () => charHighlight.handleEditorInputSync());
  $('[data-pw="strip_outfit"]')?.addEventListener("change", () => loraAudit.renderLoraAuditBars());
  $('[data-in="char_manual_query"]')?.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") { ev.preventDefault(); matchCards.runCharacterLookup($('[data-in="char_manual_query"]').value); }
  });
  $('[data-in="char_swap_input"]')?.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") { ev.preventDefault(); charHighlight.replaceAllCharacterSpansInPrompt($('[data-in="char_swap_input"]').value); }
  });
  $('[data-cfg="active_provider"]')?.addEventListener("change", (ev) => settingsUpdater.populateProviderForm(ev.target.value));
  $('[data-in="base_model"]')?.addEventListener("change", () => {
    const bm = getSelectedBaseModelInfo(state, root);
    try { localStorage.setItem("rsl_base_model", bm.id); } catch {}
    if (bm.id === "sd15") state.arTier = "sd15";
    else if (state.arTier === "sd15") state.arTier = "1k";
    wizardNav.updateRefImageMetaBar();
    wizardNav.syncBaseModelUI(true);
  });
  $('[data-in="custom_base_model"]')?.addEventListener("input", () => {
    try { localStorage.setItem("rsl_custom_base_model", ($('[data-in="custom_base_model"]').value || "").trim()); } catch {}
    wizardNav.syncBaseModelUI(false);
  });
  root.addEventListener("input", (e) => {
    if (e.target.matches('[data-in="compare_slider"]')) {
      const pct = Math.max(0, Math.min(100, Number(e.target.value || 50)));
      const aImg = $('[data-role="compare-after-img"]');
      const div = $('[data-role="compare-divider"]');
      if (aImg) aImg.style.clipPath = `inset(0 0 0 ${pct}%)`;
      if (div) div.style.left = `${pct}%`;
    }
  });

  // Unified data-act Action Dispatch Table
  const actions = {
    settings: () => settingsUpdater.openSettings(false),
    "open-settings-pill": () => settingsUpdater.openSettings(true),
    "close-settings": () => { $('[data-role="settings-drawer"]').classList.add("rsl-hidden"); wizardNav.syncSettingsToggleBtn(); },
    "dismiss-update": () => $('[data-role="update-banner"]').classList.add("rsl-hidden"),
    "check-update": async () => { wizardNav.showToast("main-msg", "🔄 正在检查 GitHub 最新版本...", "info"); await settingsUpdater.checkForUpdates(true); },
    "apply-update": () => settingsUpdater.applyOneClickUpdate(),
    "goto-step": (btn) => wizardNav.setActiveStep(Number(btn.getAttribute("data-step") || 1)),
    "confirm-step-2": () => { state.stepDone[2] = true; wizardNav.setActiveStep(3); },
    "clear-vlm-key": () => settingsUpdater.clearVlmKey(),
    "clear-civ-key": () => settingsUpdater.clearCivKey(),
    "save-settings": (btn) => settingsUpdater.saveSettings(btn),
    "test-api": (btn) => settingsUpdater.testApi(btn),
    "enrich-notes": (btn) => settingsUpdater.enrichNotes(btn),
    index: (btn) => settingsUpdater.runIndex(btn),
    match: () => matchCards.runMainMatch(false),
    "match-force": () => matchCards.runMainMatch(true),
    "char-lookup": (btn) => matchCards.runCharacterLookup($('[data-in="char_manual_query"]').value, btn),
    "nai-copy-full": () => matchCards.handleNaiAction("nai-copy-full"),
    "nai-copy-artists": () => matchCards.handleNaiAction("nai-copy-artists"),
    "nai-copy-neg": () => matchCards.handleNaiAction("nai-copy-neg"),
    "nai-to-pw": () => matchCards.handleNaiAction("nai-to-pw"),
    "copy-text": async (btn) => { const t = btn.getAttribute("data-copy") || ""; if (t) try { await navigator.clipboard.writeText(t); wizardNav.showToast("main-msg", `📋 已复制：${t}`, "ok"); } catch {} },
    "append-pw": (btn) => { const t = (btn.getAttribute("data-copy") || "").trim(); if (t) { const c = pwEditor.value.trim(); charHighlight.setPromptWithSegments(c ? `${t}, ${c}` : t); wizardNav.showToast("main-msg", `✅ 已插入：${t}`, "ok"); } },
    "apply-canvas": () => { const cc = state.editedCharMatches.filter((m) => m.checked); const r = applyLorasToCanvas([...cc, ...state.editedMatches.filter((m) => m.checked)], $('[data-in="replace_style_slots"]').checked, cc.length > 0); wizardNav.showToast("main-msg", r.message, r.ok ? "ok" : "err"); },
    "copy-triggers": async () => { const t = getCheckedTriggersString(state); if (!t) { wizardNav.showToast("main-msg", "当前勾选的 LoRA 无强制触发词。", "info"); return; } try { await navigator.clipboard.writeText(t); wizardNav.showToast("main-msg", `📋 已复制触发词：${t}`, "ok"); } catch {} },
    "apply-lora-audit-fixes": () => loraAudit.applyLoraAuditFixes(),
    "retag-char-hl": () => charHighlight.retagCharacterHighlights(),
    "click-char-span": (btn) => charHighlight.handleCharSpanClick(Number(btn.getAttribute("data-cspan"))),
    "char-swap-from-step2": () => { const h = charHighlight.getStep2CharacterReplacementHint(); const i = $('[data-in="char_swap_input"]'); if (i && h) { i.value = h; i.focus(); } },
    "char-swap-apply": () => charHighlight.replaceAllCharacterSpansInPrompt($('[data-in="char_swap_input"]')?.value || ""),
    "copy-non-char": async () => { const t = charHighlight.extractPromptByCharRole(false); if (!t) { wizardNav.showToast("main-msg", "没有可复制的非角色词。", "info"); return; } try { await navigator.clipboard.writeText(t); wizardNav.showToast("main-msg", "📋 已复制【纯画风/场景词（已去除粉色角色部分）】！", "ok"); } catch {} },
    "copy-char-only": async () => { const t = charHighlight.extractPromptByCharRole(true); if (!t) { wizardNav.showToast("main-msg", "没有粉色标记的角色词。", "info"); return; } try { await navigator.clipboard.writeText(t); wizardNav.showToast("main-msg", `📋 已只复制粉色角色词：${t.slice(0, 60)}${t.length > 60 ? "..." : ""}`, "ok"); } catch {} },
    "pw-read-canvas": () => { const r = readPromptFromCanvas(); if (r.ok) { charHighlight.setPromptWithSegments(r.text); wizardNav.showToast("main-msg", `📥 已读取「${r.nodeName}」当前提示词并标出角色词。`, "ok"); } else wizardNav.showToast("main-msg", r.message, "err"); },
    "pw-add-triggers": () => { const trigs = getCheckedTriggersString(state); if (!trigs) { wizardNav.showToast("main-msg", "当前勾选的 LoRA 无强制触发词。", "info"); return; } const cur = pwEditor.value.trim(); const toAdd = trigs.split(",").map((s) => s.trim()).filter((s) => s && !cur.toLowerCase().includes(s.toLowerCase())); if (!toAdd.length) { wizardNav.showToast("main-msg", "触发词已在提示词里了。", "info"); return; } const pfx = `${toAdd.join(", ")}, `; const segs = state.promptSegments.length ? mergeAdjacentSegments([{ text: pfx, is_char: false, replaced: false }, ...state.promptSegments]) : null; charHighlight.setPromptWithSegments(cur ? `${pfx}${cur}` : toAdd.join(", "), segs); wizardNav.showToast("main-msg", `✅ 已插入触发词：${toAdd.join(", ")}`, "ok"); },
    "pw-reverse-full": (btn) => matchCards.handlePromptReverse("pw-reverse-full", btn),
    "pw-reverse-style": (btn) => matchCards.handlePromptReverse("pw-reverse-style", btn),
    "pw-enhance": (btn) => matchCards.handlePromptOptimize("pw-enhance", btn),
    "pw-fuse-ref": (btn) => matchCards.handlePromptOptimize("pw-fuse-ref", btn),
    "pw-translate": (btn) => matchCards.handlePromptOptimize("pw-translate", btn),
    "pw-concise": (btn) => matchCards.handlePromptOptimize("pw-concise", btn),
    "ar-match-ref": (_btn, ev) => { ev.stopPropagation(); if (!state.refNaturalW || !state.refNaturalH) { wizardNav.showToast("main-msg", "请先在第 1 步放入参考图。", "info"); return; } const [nw, nh] = computeAlignedResolution(state.refNaturalW, state.refNaturalH, state.arTier); wizardNav.applyUserResolution(nw, nh, true); },
    "ar-read-canvas": () => { state.arModifiedByUser = false; wizardNav.syncActiveWorkflowAspect(false); },
    "toggle-ar-custom": () => { const dr = $('[data-role="ar-custom-drawer"]'); const tg = $('[data-role="ar-custom-toggle"]'); if (dr) { const hidden = dr.classList.toggle("rsl-hidden"); if (tg) tg.textContent = hidden ? "改尺寸 ▾" : "收起 ▴"; } },
    "ar-tier": (btn) => { state.arTier = btn.getAttribute("data-tier") || "1k"; try { localStorage.setItem("rsl_ar_tier", state.arTier); } catch {} root.querySelectorAll('[data-act="ar-tier"]').forEach((b) => b.classList.toggle("active", b.getAttribute("data-tier") === state.arTier)); wizardNav.updateRefImageMetaBar(); if (state.refNaturalW && state.refNaturalH) { const [nw, nh] = computeAlignedResolution(state.refNaturalW, state.refNaturalH, state.arTier); wizardNav.applyUserResolution(nw, nh, true); } },
    "ar-swap": () => wizardNav.applyUserResolution(state.workflowH, state.workflowW, true),
    "ar-apply-canvas": () => wizardNav.applyUserResolution(Number($('[data-in="ar_width"]')?.value || state.workflowW), Number($('[data-in="ar_height"]')?.value || state.workflowH), true),
    "undo-canvas-write": () => historyDrawer.undoLastWrite(),
    "toggle-history": () => historyDrawer.toggleHistoryDrawer(),
    "restore-history-snap": (btn) => historyDrawer.restoreSnapshotById(btn.getAttribute("data-snapid") || ""),
    "pw-write-canvas": () => { const r = writePromptToCanvas(pwEditor.value); wizardNav.showToast("main-msg", r.message, r.ok ? "ok" : "err"); },
    "pw-apply-all": () => matchCards.handleApplyAllToCanvas(),
    "pw-copy": async () => { if (pwEditor.value.trim()) try { await navigator.clipboard.writeText(pwEditor.value.trim()); wizardNav.showToast("main-msg", "📋 已复制完整提示词！", "ok"); } catch {} },
    "civitai-install": (btn) => { const vk = btn.getAttribute("data-vidkey") || ""; if (vk) return civitaiList.runCivitaiInstall(btn, vk); },
    "refine-grab-latest": (btn) => refinePanel.grabLatestOutput(btn),
    "refine-clear-gen": () => wizardNav.clearMiniSlotImage("refine_gen"),
    "refine-run": (btn) => refinePanel.runRefineDiff(btn),
    "refine-auto-loop": () => refinePanel.runAutoRefineLoop(),
    "refine-auto-stop": () => { state.autoRefineStopFlag = true; wizardNav.showRefineStatus("⏹ 正在等待当前步骤结束后停止...", "info"); },
    "refine-apply": () => { const ar = refinePanel.applyRefinePlanToCanvas(state.lastRefineResult, { lockSeed: Boolean($('[data-in="refine_lock_seed"]')?.checked) }); wizardNav.showRefineStatus(ar.message, ar.ok ? "ok" : "err"); },
    "flag-pitfall": (btn) => matchCards.handleFlagPitfall(Number(btn.getAttribute("data-midx"))),
    "save-recipe-memory": () => matchCards.handleSaveRecipeMemory(false),
    "save-refine-memory": () => matchCards.handleSaveRecipeMemory(true),
    "run-self-check": (btn) => settingsUpdater.runSelfCheck(btn),
    "close-selfcheck": () => $('[data-role="selfcheck-box"]')?.classList.add("rsl-hidden"),
  };

  root.addEventListener("click", async (ev) => {
    const btn = ev.target.closest("[data-act]");
    if (!btn) return;
    const act = btn.getAttribute("data-act");
    const handler = actions[act];
    if (!handler) return;
    try {
      await handler(btn, ev);
    } catch (err) {
      console.error(`[RefStyleLoRA] action "${act}" failed:`, err);
      const errMsg = `❌ 操作失败（${act}）：${err?.message || err}`;
      wizardNav.showToast("main-msg", errMsg, "err");
      if (String(act || "").startsWith("refine")) wizardNav.showToast("refine-msg", errMsg, "err");
    }
  });

  let savedScrollTop = 0;
  root.addEventListener("scroll", () => { savedScrollTop = root.scrollTop; }, { passive: true });
  _persistedSidebarInstance = {
    root,
    onReattach() {
      requestAnimationFrame(() => {
        root.scrollTop = savedScrollTop;
        if (!state.arModifiedByUser) wizardNav.syncActiveWorkflowAspect(true);
        historyDrawer.syncUndoHistoryUI();
      });
    },
  };

  root.querySelectorAll('[data-act="ar-tier"]').forEach((b) => b.classList.toggle("active", b.getAttribute("data-tier") === state.arTier));
  historyDrawer.syncUndoHistoryUI();
  settingsUpdater.refreshStatus();
  settingsUpdater.checkForUpdates();
  wizardNav.syncActiveWorkflowAspect(true);
  setTimeout(() => { if (!state.arModifiedByUser) wizardNav.syncActiveWorkflowAspect(true); }, 900);
}

app.registerExtension({
  name: "RefStyleLoRA.Sidebar",
  setup() {
    if (app.extensionManager?.registerSidebarTab) {
      app.extensionManager.registerSidebarTab({
        id: "refstyle-lora-sidebar",
        icon: "pi pi-palette",
        title: "画风识别",
        tooltip: "RefStyleLoRA · 纯在线 4 步超清画风识别与角色标色提示词工作台",
        type: "custom",
        render: (el) => { renderRefStylePanel(el); },
      });
    }
  },
});
