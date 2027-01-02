/**
 * ComfyUI-RefStyleLoRA — Civitai Visual Comparison Leaderboard & 1-Click Install Component (v2.2.1)
 * Pure native ES Module (zero side effects on import).
 */

import { apiGet, apiPost, escapeHtml, safeHttpUrl } from "../core/api.js";
import { expectedProfileForBase, getSelectedBaseModelInfo } from "../core/store.js";

export function createCivitaiListController(ctx) {
  const { root, state, $ } = ctx;

  function renderCivitaiListItemsInto(containerEl, civ, scopePrefix = "style") {
    if (!containerEl) return;
    containerEl.innerHTML = "";
    const rankMedals = { 1: "🥇 #1", 2: "🥈 #2", 3: "🥉 #3" };
    (civ?.results || []).forEach((item, idx) => {
      const crow = document.createElement("div");
      crow.className = "rsl-lora-item";
      const rankNum = Number(item.rank || idx + 1);
      const rankCls = rankNum <= 3 ? `rsl-rank-${rankNum}` : "rsl-rank-n";
      const scoreVal = Number(item.vlm_fit_score ?? Math.round(Number(item.visual_similarity || 0) * 100));
      const recWeight = Number(item.recommended_weight || 0.6);
      const tw = (item.trained_words || []).join(", ");
      const prevSrc = String(item.preview_b64 || "").startsWith("data:image/") ? escapeHtml(item.preview_b64) : "";
      const vidKey = `${scopePrefix}:${item.version_id || item.model_id || item.name}`;
      state.civitaiInstallItems[vidKey] = { ...item, category: "style" };
      const isInstalled = Boolean(item.already_installed);
      const act = isInstalled ? "installed_local" : String(item.replacement_action || "keep");

      const decisionHtml = isInstalled
        ? `<div class="rsl-act-box" style="background:rgba(16,185,129,0.12); border:1px solid rgba(52,211,153,0.35); color:#6ee7b7;"><b>✅ 本机已有</b>${item.auto_recalled ? " · 已自动召回进上方列表" : ""}</div>`
        : act === "replace" && item.replace_target_name
          ? `<div class="rsl-act-box rsl-act-replace"><b>🔄 建议替换原《${escapeHtml(item.replace_target_name)}》</b>${item.replace_reason ? `<br/>${escapeHtml(item.replace_reason)}` : ""}</div>`
          : act === "add"
            ? `<div class="rsl-act-box rsl-act-add"><b>➕ 建议补缺新增</b>${item.fit_reason ? `<br/>${escapeHtml(item.fit_reason)}` : ""}</div>`
            : `<div class="rsl-act-box rsl-act-keep"><b>⏸️ 原有已够用（仅备选）</b>${item.fit_reason ? `<br/>${escapeHtml(item.fit_reason)}` : ""}</div>`;

      const actionBtn = isInstalled
        ? `<span class="rsl-pill rsl-pill-ok">✅ 本机已安装</span>`
        : act === "replace" && item.replace_target_name
          ? `<button type="button" class="rsl-btn rsl-btn-sm rsl-btn-install" style="border-color:rgba(251,191,36,0.65); color:#fde68a;" data-act="civitai-install" data-vidkey="${escapeHtml(vidKey)}">🔄 一键安装并替换原 LoRA</button>`
          : `<button type="button" class="rsl-btn rsl-btn-sm ${act === "add" ? "rsl-btn-install" : ""}" data-act="civitai-install" data-vidkey="${escapeHtml(vidKey)}">${act === "add" ? "⬇️ 一键安装入库" : "⬇️ 安装作备选"}</button>`;

      crow.innerHTML = `
        ${prevSrc ? `<img class="rsl-lora-thumb" src="${prevSrc}" alt="" />` : `<div class="rsl-lora-thumb">🌐</div>`}
        <div>
          <div class="rsl-rank-row">
            <span class="rsl-rank-badge ${rankCls}">${rankMedals[rankNum] || `#${rankNum}`}</span>
            <span class="rsl-pill ${scoreVal >= 80 ? "rsl-pill-ok" : "rsl-pill-warn"}" style="padding:1px 6px; font-size:10px;">${civ.vlm_ranked ? `视觉 ${scoreVal}分` : `色调 ${scoreVal}%`}</span>
            <span style="font-size:10.5px; color:#94a3b8;">建议 ${recWeight.toFixed(2)}</span>
          </div>
          <div class="rsl-lora-name">${escapeHtml(item.name)}</div>
          <div class="rsl-lora-meta"><b style="color:#6ee7b7;">${escapeHtml(item.base_model)}</b> · ${escapeHtml(item.size_mb)}MB${tw ? `<br/>触发词: <span style="color:#93c5fd;">${escapeHtml(tw)}</span>` : ""}</div>
          ${decisionHtml}
          <div class="rsl-btn-row" style="margin-top:5px; gap:6px;">
            ${actionBtn}
            <a class="rsl-link" href="${safeHttpUrl(item.civitai_url)}" target="_blank" rel="noopener noreferrer">原页 ↗</a>
          </div>
        </div>`;
      containerEl.appendChild(crow);
    });
  }

  function renderCivitaiCard(civ) {
    const civCard = $('[data-role="civitai-card"]');
    const civList = $('[data-role="civitai-list"]');
    const civNote = $('[data-role="civitai-note"]');
    const civVerdict = $('[data-role="civitai-verdict"]');
    const civLinks = $('[data-role="civitai-links"]');
    const civTitle = $('[data-role="civitai-title"]');
    if (!civCard) return;
    civ = civ || {};
    civList.innerHTML = "";
    civLinks.innerHTML = "";
    const slinks = civ.search_links || {};
    const hasSearchLinks = Boolean(slinks.civitai_search || slinks.huggingface_search || slinks.liblib_search);

    if (civ.deferred) {
      if (civTitle) civTitle.textContent = `⏳ 正在后台检索 C 站「${civ.base_model || ""}」视觉对比榜单...`;
      if (civVerdict) {
        civVerdict.className = "rsl-civ-verdict tone-add";
        civVerdict.textContent = "⚡ 本机 LoRA 与角色标色提示词已就绪（可直接进入第 3 步），C 站视觉对比正在后台加载...";
      }
      civNote.textContent = civ.keywords?.length ? `检索词：${civ.keywords.join(", ")}` : "";
      civCard.classList.remove("rsl-hidden");
      return;
    }

    if ((civ.results && civ.results.length > 0) || (civ.triggered && hasSearchLinks)) {
      if (civTitle) civTitle.textContent = `🏆 C 站画风对比榜单（${civ.base_model || ""}${civ.vlm_ranked ? " · 视觉精选" : ""}）`;
      if (civVerdict) {
        const sumText = String(civ.replacement_summary || "").trim();
        if (sumText) {
          const tone = ["replace", "add", "keep"].includes(civ.verdict_tone) ? civ.verdict_tone : "keep";
          civVerdict.className = `rsl-civ-verdict tone-${tone}`;
          civVerdict.textContent = sumText;
        } else civVerdict.className = "rsl-civ-verdict rsl-hidden";
      }
      civNote.textContent = [civ.recall_note, civ.platform_note, civ.elapsed_sec ? `耗时 ${civ.elapsed_sec}s` : ""].filter(Boolean).join("\n");
      renderCivitaiListItemsInto(civList, civ, "style");
      if (hasSearchLinks) {
        civLinks.innerHTML = [
          slinks.civitai_search ? `<a class="rsl-btn rsl-btn-sm rsl-link" href="${safeHttpUrl(slinks.civitai_search)}" target="_blank" rel="noopener noreferrer">🔍 Civitai ↗</a>` : "",
          slinks.huggingface_search ? `<a class="rsl-btn rsl-btn-sm rsl-link" href="${safeHttpUrl(slinks.huggingface_search)}" target="_blank" rel="noopener noreferrer">🤗 HuggingFace ↗</a>` : "",
          slinks.liblib_search ? `<a class="rsl-btn rsl-btn-sm rsl-link" href="${safeHttpUrl(slinks.liblib_search)}" target="_blank" rel="noopener noreferrer">🔍 LiblibAI ↗</a>` : "",
        ].filter(Boolean).join("");
      }
      civCard.classList.remove("rsl-hidden");
    } else {
      civCard.classList.add("rsl-hidden");
    }
  }

  async function runDeferredCivitaiBackground(civMeta, bm, cacheKey = "") {
    const mySeq = ++state.asyncCivSeq;
    try {
      const res = await apiPost("/refstyle/civitai_search_async", {
        image_b64: state.imageB64,
        keywords: civMeta.keywords || [],
        existing_local_matches: state.editedMatches,
        profile_name: $('[data-in="profile_name"]')?.value?.trim() || expectedProfileForBase(state, bm),
        base_model: bm.id,
        custom_base_model: bm.customName,
        style_prompt: civMeta.style_prompt || "",
        cache_key: cacheKey || "",
        max_loras: Number($('[data-in="max_loras"]')?.value || 8),
        max_single_weight: Number($('[data-in="max_single_weight"]')?.value || 1.0),
        max_total_weight: Number($('[data-in="max_total_weight"]')?.value || 3.5),
      });
      if (mySeq !== state.asyncCivSeq) return;
      if (res?.ok && res.civitai) {
        if (Array.isArray(res.recalled_local_names) && res.recalled_local_names.length && Array.isArray(res.updated_matches)) {
          state.editedMatches = res.updated_matches.map((m) => ({ ...m, checked: m.checked !== false }));
          ctx.matchCards.renderEditableStyleMatchesList(bm.displayName);
        }
        renderCivitaiCard(res.civitai);
        ctx.wizardNav.recordAndFormatTokens(res.token_usage);
      } else {
        renderCivitaiCard({ ...(civMeta || {}), deferred: false, results: [] });
      }
    } catch {
      if (mySeq === state.asyncCivSeq) renderCivitaiCard({ ...(civMeta || {}), deferred: false, results: [] });
    }
  }

  async function runCivitaiInstall(btn, vidKey) {
    const item = state.civitaiInstallItems[vidKey];
    if (!item) return;
    const bm = getSelectedBaseModelInfo(state, root);
    const vid = Number(item.version_id || 0);
    btn.disabled = true;
    btn.textContent = "⬇️ 下载中...";
    ctx.wizardNav.showToast("main-msg", `⬇️ 正在下载「${item.name}」并自动入库补档...`, "info");
    let pollTimer = null;
    if (vid > 0) {
      pollTimer = setInterval(async () => {
        try {
          const st = await apiGet(`/refstyle/download_status?version_id=${encodeURIComponent(String(vid))}`);
          if (st?.ok && st.found && st.status === "downloading") {
            btn.textContent = st.total_mb > 0 ? `⬇️ ${st.percent}%` : `⬇️ ${st.downloaded_mb}M`;
          }
        } catch {}
      }, 700);
    }
    try {
      const res = await apiPost("/refstyle/download_lora", {
        download_url: item.download_url || "",
        version_id: vid,
        model_id: Number(item.model_id || 0),
        name: item.name || "",
        filename: item.filename || "",
        civitai_base_model: item.base_model || "",
        trained_words: item.trained_words || [],
        preview_b64: item.preview_b64 || "",
        preview_url: item.best_preview_url || (item.preview_urls || [])[0] || "",
        civitai_url: item.civitai_url || "",
        category: item.category || "style",
        profile_name: $('[data-in="profile_name"]')?.value?.trim() || "",
        base_model: bm.id,
        custom_base_model: bm.customName,
        auto_enrich_note: true,
      });
      if (res.ok && res.installed_lora) {
        const recW = Number(item.recommended_weight);
        const inst = {
          ...res.installed_lora,
          checked: true,
          ...(Number.isFinite(recW) && recW >= 0.15 && recW <= 1.0
            ? { strength_model: Number(recW.toFixed(2)), strength_clip: Number((recW * 0.6).toFixed(2)) }
            : {}),
        };
        let replacedOld = "";
        if (inst.category === "character") {
          const ei = state.editedCharMatches.findIndex((x) => x.filename === inst.filename);
          if (ei >= 0) state.editedCharMatches[ei] = inst;
          else state.editedCharMatches.push(inst);
        } else {
          if (item.replacement_action === "replace" && (item.replace_target_filename || item.replace_target_rel_path)) {
            const normP = (s) => String(s || "").replace(/\\/g, "/").toLowerCase();
            const oldIt = state.editedMatches.find(
              (m) =>
                (item.replace_target_rel_path && normP(m.rel_path) === normP(item.replace_target_rel_path)) ||
                (item.replace_target_filename && String(m.filename || "").toLowerCase() === String(item.replace_target_filename).toLowerCase())
            );
            if (oldIt) {
              oldIt.checked = false;
              replacedOld = oldIt.display_name || oldIt.filename;
            }
          }
          const ei = state.editedMatches.findIndex((x) => x.filename === inst.filename);
          if (ei >= 0) state.editedMatches[ei] = inst;
          else state.editedMatches.unshift(inst);
          ctx.matchCards.renderEditableStyleMatchesList(bm.displayName);
        }
        btn.textContent = replacedOld ? "✅ 已安装并替换" : "✅ 已入库";
        ctx.wizardNav.showToast(
          "main-msg",
          `${res.report}${replacedOld ? `\n🔄 已自动取消原《${replacedOld}》并换上新装 LoRA！` : ""}`,
          "ok"
        );
        await ctx.settingsUpdater.refreshStatus();
      } else {
        btn.disabled = false;
        btn.textContent = "⬇️ 重试";
        ctx.wizardNav.showToast("main-msg", `❌ 安装失败：${res.error || "未知错误"}`, "err");
      }
    } finally {
      if (pollTimer) clearInterval(pollTimer);
    }
  }

  return {
    renderCivitaiListItemsInto,
    renderCivitaiCard,
    runDeferredCivitaiBackground,
    runCivitaiInstall,
  };
}
