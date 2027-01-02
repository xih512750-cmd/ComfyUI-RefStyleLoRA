/**
 * ComfyUI-RefStyleLoRA — Step 2 Match Cards, Character Lookup, Main Match & Prompt Workbench Actions (v2.2.1)
 * Pure native ES Module (zero side effects on import).
 */

import { apiPost, buildApiUrl, escapeHtml, safeHttpUrl } from "../core/api.js";
import {
  computePromptGuardOptions,
  getCheckedTriggersString,
  getSelectedBaseModelInfo,
} from "../core/store.js";
import {
  applyLorasToCanvas,
  applyResolutionToCanvas,
  pushHistorySnapshot,
  writePromptToCanvas,
} from "../core/canvas/index.js";

export function createMatchCardsController(ctx) {
  const { root, state, $, pwEditor } = ctx;

  function renderCharacterMatchCard(cm) {
    const charList = $('[data-role="character-list"]');
    const charBadge = $('[data-role="char-badge"]');
    charList.innerHTML = "";
    state.editedCharMatches = [];
    state.naiCharTags = [];
    if (!cm) {
      charBadge.className = "rsl-pill rsl-pill-slot";
      charBadge.textContent = "待识别";
      return;
    }
    if (cm.ok === false) {
      charBadge.className = "rsl-pill rsl-pill-warn";
      charBadge.textContent = "未执行";
      charList.innerHTML = `<div style="color:#94a3b8; font-size:11px;">${escapeHtml(cm.report || "请先配置视觉 API")}</div>`;
    } else if (!cm.has_known_character || !(cm.characters || []).length) {
      charBadge.className = "rsl-pill rsl-pill-slot";
      charBadge.textContent = "原创 / 无特定角色";
      charList.innerHTML = `<div style="color:#94a3b8; font-size:11px;">未识别到已知作品角色（可在下方搜角色名，或直接在第 3 步用粉色高亮一键替换角色词）。</div>`;
    } else {
      const foundCnt = cm.characters.filter((c) => c.status === "found_local" && c.local_lora).length;
      const naiTagCnt = cm.characters.filter((c) => c.status === "nai_tag").length;
      if (naiTagCnt > 0) {
        charBadge.className = "rsl-pill rsl-pill-ok";
        charBadge.textContent = `NAI 标签 ${naiTagCnt} 个`;
      } else if (foundCnt > 0) {
        charBadge.className = "rsl-pill rsl-pill-ok";
        charBadge.textContent = `本机角色 LoRA ${foundCnt} 个`;
      } else {
        charBadge.className = "rsl-pill rsl-pill-warn";
        charBadge.textContent = "未安装 · 已查 C 站";
      }

      for (const ch of cm.characters) {
        const titleStr = [ch.name_zh, ch.name_en].filter(Boolean).join(" / ") || "未知角色";
        const franStr = [ch.franchise_zh, ch.franchise_en].filter(Boolean).join(" · ");
        if (ch.status === "nai_tag") {
          const ntag = String(ch.nai_tag || ch.name_en || "").trim();
          if (ntag && !state.naiCharTags.includes(ntag)) state.naiCharTags.push(ntag);
          const box = document.createElement("div");
          box.style.cssText = "background:#171324; border:1px solid rgba(168,85,247,0.55); border-radius:8px; padding:7px; display:flex; flex-direction:column; gap:5px;";
          box.innerHTML = `
            <div class="rsl-lora-head">
              <span class="rsl-lora-name" style="color:#f9a8d4;">${escapeHtml(titleStr)}</span>
              <span class="rsl-pill rsl-pill-ok">NAI 标签 · ${Number(ch.confidence || 0)}%</span>
            </div>
            ${ntag ? `<div style="background:#0d121d; border:1px solid #312e81; border-radius:5px; padding:4px 7px; font-size:11px; color:#e9d5ff; user-select:all;">${escapeHtml(ntag)}</div>` : ""}
            ${ntag ? `<div class="rsl-btn-row" style="gap:5px;"><button type="button" class="rsl-btn rsl-btn-sm" data-act="copy-text" data-copy="${escapeHtml(ntag)}">📋 复制</button><button type="button" class="rsl-btn rsl-btn-sm" data-act="append-pw" data-copy="${escapeHtml(ntag)}">+ 插入提示词</button></div>` : ""}
          `;
          charList.appendChild(box);
        } else if (ch.status === "found_local" && ch.local_lora) {
          const loc = ch.local_lora;
          const cIdx = state.editedCharMatches.length;
          state.editedCharMatches.push({
            ...loc,
            nameZh: ch.name_zh || "",
            nameEn: ch.name_en || "",
            franchise: franStr || "",
            display_name: `${titleStr} (${loc.filename})`,
            slot: "character",
            checked: true,
          });
          const row = document.createElement("div");
          row.className = "rsl-lora-item";
          row.style.borderColor = "rgba(236, 72, 153, 0.55)";
          const thumbUrl = loc.preview_path ? buildApiUrl(`/refstyle/preview?path=${encodeURIComponent(loc.preview_path)}`) : "";
          const trigText = (loc.triggers || []).join(", ");
          row.innerHTML = `
            ${thumbUrl ? `<img class="rsl-lora-thumb" src="${escapeHtml(thumbUrl)}" alt="" />` : `<div class="rsl-lora-thumb" style="color:#f472b6;">👤</div>`}
            <div>
              <div class="rsl-lora-head">
                <label class="rsl-check-row" style="gap:5px;">
                  <input type="checkbox" data-ccheck="${cIdx}" checked />
                  <span class="rsl-lora-name">${escapeHtml(titleStr)}</span>
                </label>
                <span class="rsl-pill rsl-pill-ok">本机 · ${Number(ch.confidence || 0)}%</span>
              </div>
              <div class="rsl-lora-meta">
                <b style="color:#f9a8d4;">${escapeHtml(franStr || "本地角色")}</b> · <code>${escapeHtml(loc.filename)}</code>
                ${trigText ? `<br/>触发词: <span style="color:#93c5fd;">${escapeHtml(trigText)}</span>` : ""}
              </div>
              <div class="rsl-slider-row">
                <span style="font-size:11px; color:#94a3b8;">权重</span>
                <input type="range" min="0.20" max="1.20" step="0.05" value="${Number(loc.strength_model || 0.85).toFixed(2)}" data-cslider="${cIdx}" />
                <span class="rsl-slider-val" data-cval="${cIdx}">${Number(loc.strength_model || 0.85).toFixed(2)}</span>
              </div>
            </div>`;
          row.querySelector(`[data-ccheck="${cIdx}"]`).addEventListener("change", (ev) => {
            state.editedCharMatches[cIdx].checked = ev.target.checked;
            ctx.loraAudit.renderLoraAuditBars();
            ctx.charHighlight.renderCharacterHighlightPanel();
            ctx.wizardNav.updateStepSummaries();
          });
          row.querySelector(`[data-cslider="${cIdx}"]`).addEventListener("input", (ev) => {
            const v = Number(ev.target.value);
            state.editedCharMatches[cIdx].strength_model = v;
            state.editedCharMatches[cIdx].strength_clip = v;
            row.querySelector(`[data-cval="${cIdx}"]`).textContent = v.toFixed(2);
            ctx.loraAudit.renderLoraAuditBars();
          });
          charList.appendChild(row);
        } else {
          const box = document.createElement("div");
          box.style.cssText = "background:#171324; border:1px solid rgba(168,85,247,0.55); border-radius:8px; padding:7px; display:flex; flex-direction:column; gap:6px;";
          const links = ch.search_links || {};
          let dlHtml = "";
          for (const d of ch.civitai_downloads || []) {
            const tw = (d.trained_words || []).join(", ");
            const prevSrc = String(d.preview_b64 || "").startsWith("data:image/") ? escapeHtml(d.preview_b64) : "";
            const vidKey = `char:${d.version_id || d.model_id || d.name}`;
            state.civitaiInstallItems[vidKey] = { ...d, category: "character" };
            dlHtml += `
              <div class="rsl-lora-item" style="background:#0f131f;">
                ${prevSrc ? `<img class="rsl-lora-thumb" src="${prevSrc}" alt="" />` : `<div class="rsl-lora-thumb" style="color:#c084fc;">⬇</div>`}
                <div>
                  <div class="rsl-lora-name">${escapeHtml(d.name)}</div>
                  <div class="rsl-lora-meta"><b style="color:#fcd34d;">${escapeHtml(d.base_model)}</b> · ${escapeHtml(d.size_mb)}MB${tw ? `<br/>触发词: <span style="color:#93c5fd;">${escapeHtml(tw)}</span>` : ""}</div>
                  <div class="rsl-btn-row" style="margin-top:4px; gap:6px;">
                    <button type="button" class="rsl-btn rsl-btn-sm rsl-btn-install" data-act="civitai-install" data-vidkey="${escapeHtml(vidKey)}">⬇️ 一键安装入库</button>
                    <a class="rsl-link" href="${safeHttpUrl(d.civitai_url)}" target="_blank" rel="noopener noreferrer">原页 ↗</a>
                  </div>
                </div>
              </div>`;
          }
          box.innerHTML = `
            <div class="rsl-lora-head">
              <span class="rsl-lora-name" style="color:#f9a8d4;">${escapeHtml(titleStr)}</span>
              <span class="rsl-pill rsl-pill-warn">未安装 · ${Number(ch.confidence || 0)}%</span>
            </div>
            <div class="rsl-lora-meta"><b>${escapeHtml(franStr || "角色")}</b>${ch.civitai_note ? ` · ${escapeHtml(ch.civitai_note)}` : ""}</div>
            ${dlHtml}
            <div class="rsl-btn-row">
              ${links.civitai_search ? `<a class="rsl-btn rsl-btn-sm rsl-link" href="${safeHttpUrl(links.civitai_search)}" target="_blank" rel="noopener noreferrer">🔍 Civitai ↗</a>` : ""}
              ${links.huggingface_search ? `<a class="rsl-btn rsl-btn-sm rsl-link" href="${safeHttpUrl(links.huggingface_search)}" target="_blank" rel="noopener noreferrer">🤗 HuggingFace ↗</a>` : ""}
              ${links.liblib_search ? `<a class="rsl-btn rsl-btn-sm rsl-link" href="${safeHttpUrl(links.liblib_search)}" target="_blank" rel="noopener noreferrer">🔍 Liblib ↗</a>` : ""}
            </div>`;
          charList.appendChild(box);
        }
      }
    }
    ctx.loraAudit.renderLoraAuditBars();
    ctx.charHighlight.renderCharacterHighlightPanel();
    ctx.wizardNav.updateStepSummaries();
  }

  function renderEditableStyleMatchesList(baseLabel = "") {
    const card = $('[data-role="results-card"]');
    const list = $('[data-role="matches-list"]');
    if (!list) return;
    list.innerHTML = "";
    if (!state.editedMatches.length) {
      list.innerHTML = `<div style="color:#94a3b8; font-size:11px;">本机暂未找到匹配的 ${escapeHtml(baseLabel || "")} 画风 LoRA（可看下方 C 站对比推荐，支持一键安装入库）。</div>`;
    } else {
      state.editedMatches.forEach((m, idx) => {
        const row = document.createElement("div");
        row.className = "rsl-lora-item";
        const thumbUrl = m.preview_path ? buildApiUrl(`/refstyle/preview?path=${encodeURIComponent(m.preview_path)}`) : "";
        const origModel = Number(m.strength_model || 0);
        const origClip = Number(m.strength_clip || 0);
        const clipRatio = origModel > 1e-4 ? origClip / origModel : 0.6;
        const trigText = (m.triggers || []).join(", ");
        row.innerHTML = `
          ${thumbUrl ? `<img class="rsl-lora-thumb" src="${escapeHtml(thumbUrl)}" alt="" />` : `<div class="rsl-lora-thumb">🎨</div>`}
          <div>
            <div class="rsl-lora-head">
              <label class="rsl-check-row" style="gap:5px;">
                <input type="checkbox" data-mcheck="${idx}" ${m.checked !== false ? "checked" : ""} />
                <span class="rsl-lora-name">${escapeHtml(m.display_name || m.filename)}</span>
                ${m.recalled_from_civitai ? `<span class="rsl-pill rsl-pill-ok" style="font-size:9.5px; padding:1px 5px;">♻️ 本机召回</span>` : ""}
              </label>
              <div style="display:flex; align-items:center; gap:4px;">
                <span class="rsl-pill rsl-pill-slot">${escapeHtml(m.slot_label || m.slot || "画风")}</span>
                <button type="button" class="rsl-pitfall-btn" data-act="flag-pitfall" data-midx="${idx}" title="标记此 LoRA 在该画风下易串风，记入避坑">👎 避坑</button>
              </div>
            </div>
            <div class="rsl-lora-meta">
              ${m.vlm_reason ? escapeHtml(m.vlm_reason) : ""}
              ${m.sweetspot_range ? `<span class="rsl-sweetspot-tag">🍬 甜点 ${escapeHtml(m.sweetspot_range)}</span>` : ""}
              ${trigText ? `${m.vlm_reason || m.sweetspot_range ? "<br/>" : ""}触发词: <span style="color:#93c5fd;">${escapeHtml(trigText)}</span>` : ""}
            </div>
            <div class="rsl-slider-row">
              <span style="font-size:11px; color:#94a3b8;">权重</span>
              <input type="range" min="0.05" max="1.50" step="0.05" value="${Number(m.strength_model || 0.5).toFixed(2)}" data-mslider="${idx}" />
              <span class="rsl-slider-val" data-mval="${idx}">${Number(m.strength_model || 0.5).toFixed(2)}</span>
            </div>
          </div>`;
        row.querySelector(`[data-mcheck="${idx}"]`).addEventListener("change", (ev) => {
          state.editedMatches[idx].checked = ev.target.checked;
          ctx.loraAudit.renderLoraAuditBars();
          ctx.wizardNav.updateStepSummaries();
        });
        row.querySelector(`[data-mslider="${idx}"]`).addEventListener("input", (ev) => {
          const v = Number(ev.target.value);
          state.editedMatches[idx].strength_model = v;
          state.editedMatches[idx].strength_clip = Number((v * clipRatio).toFixed(2));
          row.querySelector(`[data-mval="${idx}"]`).textContent = v.toFixed(2);
          ctx.loraAudit.renderLoraAuditBars();
        });
        list.appendChild(row);
      });
    }
    card?.classList.remove("rsl-hidden");
    ctx.loraAudit.renderLoraAuditBars();
    ctx.wizardNav.updateStepSummaries();
  }

  function renderMatchResults(data) {
    const card = $('[data-role="results-card"]');
    const naiCard = $('[data-role="nai-card"]');
    state.lastResult = data;
    state.lastNaiRecipe = data.nai_recipe || null;
    state.editedMatches = (data.matches || []).map((m) => ({ ...m, checked: true }));
    if (data.character_match !== undefined) renderCharacterMatchCard(data.character_match);

    const anaCard = $('[data-role="analysis-card"]');
    const anaBody = $('[data-role="analysis-body"]');
    const ana = data.style_analysis || {};
    const anaDims = [["lighting", "光影"], ["color", "色彩"], ["brushwork", "笔触"], ["style", "画风"], ["shadows", "阴影"], ["texture", "材质"]].filter(([k]) => ana[k]);
    if (anaDims.length > 0) {
      anaBody.innerHTML = anaDims.map(([k, lbl]) => `<div><b style="color:#93c5fd;">${lbl}：</b>${escapeHtml(ana[k])}</div>`).join("");
      anaCard.classList.remove("rsl-hidden");
    } else anaCard.classList.add("rsl-hidden");

    if ((data.base_model_mode === "nai_prompt" || Boolean(data.nai_recipe)) && data.nai_recipe) {
      const nr = data.nai_recipe;
      $('[data-role="nai-artist-box"]').textContent = nr.artist_string || "(无)";
      $('[data-role="nai-style-box"]').textContent = nr.style_tags || "(无)";
      $('[data-role="nai-neg-box"]').textContent = nr.negative_tags || "";
      $('[data-role="nai-breakdown"]').innerHTML = (nr.artist_breakdown || [])
        .map((b) => `<div><code style="color:#e9d5ff;">${escapeHtml(b.syntax || b.artist)}</code>${b.role ? ` — ${escapeHtml(b.role)}` : ""}</div>`)
        .join("");
      naiCard.classList.remove("rsl-hidden");
      card.classList.add("rsl-hidden");
    } else {
      naiCard.classList.add("rsl-hidden");
      const cov = Number(data.local_coverage || Math.round(Number(data.fit_score || 0) * 100));
      const badge = $('[data-role="fit-badge"]');
      if (data.metadata_hit) {
        badge.className = "rsl-pill rsl-pill-ok";
        badge.textContent = "⚡ PNG 元数据 100% 还原";
      } else if (state.editedMatches.length) {
        badge.className = `rsl-pill ${cov >= 70 ? "rsl-pill-ok" : "rsl-pill-warn"}`;
        badge.textContent = `匹配 ${cov}% · ${state.editedMatches.length} 款`;
      } else {
        badge.className = "rsl-pill rsl-pill-warn";
        badge.textContent = "本机暂无匹配";
      }
      renderEditableStyleMatchesList(data.base_model_label || "");
    }
    ctx.civitaiList.renderCivitaiCard(data.civitai || {});
  }

  async function runCharacterLookup(queryStr, triggerBtn = null) {
    const q = String(queryStr || "").trim();
    if (!q) {
      ctx.wizardNav.showToast("main-msg", "请输入角色名（如：芙宁娜 / 知更鸟 / 守岸人）。", "err");
      return;
    }
    const bm = getSelectedBaseModelInfo(state, root);
    if (triggerBtn) triggerBtn.disabled = true;
    ctx.wizardNav.showToast("main-msg", `🔍 正在按「${bm.displayName}」查找「${q}」（本机优先 → 无则查 C 站）...`, "info");
    try {
      const res = await apiPost("/refstyle/character_lookup", { query: q, base_model: bm.id, custom_base_model: bm.customName });
      if (res.ok) {
        renderCharacterMatchCard(res);
        ctx.wizardNav.showToast("main-msg", `${res.report || "✅ 查找完成。"}${ctx.wizardNav.recordAndFormatTokens(res.token_usage)}`, "ok");
      } else {
        ctx.wizardNav.showToast("main-msg", res.error || "查找失败", "err");
      }
    } finally {
      if (triggerBtn) triggerBtn.disabled = false;
    }
  }

  async function runMainMatch(forceRefresh = false) {
    if (!state.imageB64) {
      ctx.wizardNav.showToast("main-msg", "请先拖入或粘贴一张参考图！", "err");
      return;
    }
    const bm = getSelectedBaseModelInfo(state, root);
    if (bm.id === "custom" && !bm.customName) {
      ctx.wizardNav.showToast("main-msg", "请输入自定义底模名称。", "err");
      $('[data-in="custom_base_model"]')?.focus();
      return;
    }
    const manualQ = $('[data-in="manual_query"]').value.trim();
    if (!manualQ && !$('[data-in="read_png_metadata"]').checked && !(await ctx.settingsUpdater.ensureApiReadyOrPrompt())) return;
    const matchBtn = $('[data-role="match-btn"]');
    const forceBtn = $('[data-role="match-force-btn"]');
    if (matchBtn) matchBtn.disabled = true;
    if (forceBtn) forceBtn.disabled = true;
    const skipCiv = Boolean($('[data-in="skip_civitai"]')?.checked);
    const wantRev = !manualQ && bm.mode !== "nai_prompt";
    const guards = computePromptGuardOptions(state, root, bm);
    ctx.wizardNav.showToast("main-msg", `⚡ 正在三线超清解析「${bm.displayName}」（画风 LoRA + 角色 + 角色标色提示词）...`, "info");
    try {
      const res = await apiPost("/refstyle/match", {
        image_b64: state.imageB64,
        profile_name: $('[data-in="profile_name"]').value.trim(),
        base_model: bm.id,
        custom_base_model: bm.customName,
        max_loras: Number($('[data-in="max_loras"]').value || 8),
        max_single_weight: Number($('[data-in="max_single_weight"]').value || 1.0),
        max_total_weight: Number($('[data-in="max_total_weight"]').value || 3.5),
        read_png_metadata: $('[data-in="read_png_metadata"]').checked,
        enable_character_match: $('[data-in="enable_character_match"]').checked,
        exclude_loras: $('[data-in="exclude_loras"]').value.trim(),
        manual_query: manualQ,
        coverage_threshold_mode: "manual",
        coverage_threshold: skipCiv ? 0 : 100,
        skip_civitai: skipCiv,
        force_refresh: forceRefresh,
        hd_precision_mode: true,
        defer_civitai: !manualQ && bm.mode !== "nai_prompt" && !skipCiv,
        include_prompt_reverse: wantRev,
        style_mode: $('[data-pw="style_mode"]')?.value || bm.default_prompt_mode || "natural_en",
        lora_first_purify: guards.lora_first_purify,
        strip_outfit: guards.strip_outfit,
        aspect_id: guards.aspect_id,
        framing_hint: "",
      });
      if (res.ok) {
        renderMatchResults(res);
        const stripOutfitEl = $('[data-pw="strip_outfit"]');
        if (stripOutfitEl && state.editedCharMatches.some((c) => c.checked && c.rel_path)) stripOutfitEl.checked = true;
        const rpr = res.reversed_prompt_result;
        if (rpr?.ok && rpr.prompt) {
          ctx.charHighlight.setPromptWithSegments(rpr.prompt, rpr.prompt_segments, rpr.char_span_source);
        }
        forceBtn?.classList.remove("rsl-hidden");
        state.stepDone[1] = true;
        ctx.wizardNav.setActiveStep(2);
        const tokStr = ctx.wizardNav.recordAndFormatTokens(res.token_usage);
        ctx.wizardNav.showToast(
          "main-msg",
          res.vlm_error
            ? `⚠️ ${res.vlm_error}`
            : res.cache_hit
              ? "⚡ 命中同图本地缓存（0 Token 秒出）！请在第 2 步核对 LoRA，第 3 步已自动用粉色标出角色词。"
              : `✅ 超清解析完成${tokStr}！请在第 2 步核对 LoRA 与角色（C 站对比在后台加载，第 3 步已自动标好角色色）。`,
          res.vlm_error ? "err" : "ok"
        );
        if (res.civitai?.deferred) ctx.civitaiList.runDeferredCivitaiBackground(res.civitai, bm, res.cache_key || "");
        if ($('[data-in="auto_write_after_match"]')?.checked && !res.vlm_error) $('[data-act="pw-apply-all"]')?.click();
        await ctx.settingsUpdater.refreshStatus();
      } else {
        ctx.wizardNav.showToast("main-msg", res.error || "解析失败", "err");
      }
    } catch (e) {
      ctx.wizardNav.showToast("main-msg", `解析异常：${e}`, "err");
    } finally {
      if (matchBtn) matchBtn.disabled = false;
      if (forceBtn) forceBtn.disabled = false;
    }
  }

  async function handleNaiAction(act) {
    const nr = state.lastNaiRecipe;
    if (!nr) return;
    if (act === "nai-to-pw") {
      const combined = [nr.artist_string, state.naiCharTags.join(", "), nr.style_tags].filter(Boolean).join(", ") || nr.full_positive_recipe || "";
      ctx.charHighlight.setPromptWithSegments(combined);
      state.stepDone[2] = true;
      ctx.wizardNav.setActiveStep(3);
      ctx.wizardNav.showToast("main-msg", "✅ 已将 NAI 画师串与标签送入第 3 步提示词框！", "ok");
    } else {
      const val =
        act === "nai-copy-artists"
          ? nr.artist_string
          : act === "nai-copy-neg"
            ? nr.negative_tags
            : nr.full_positive_recipe || [nr.artist_string, nr.style_tags].filter(Boolean).join(", ");
      if (val) {
        try {
          await navigator.clipboard.writeText(val);
          ctx.wizardNav.showToast("main-msg", "📋 已复制到剪贴板！", "ok");
        } catch {}
      }
    }
  }

  async function handlePromptReverse(act, btn) {
    if (!(await ctx.settingsUpdater.ensureApiReadyOrPrompt())) return;
    if (!state.imageB64) {
      ctx.wizardNav.showToast("main-msg", "请先在第 1 步放入参考图！", "err");
      return;
    }
    btn.disabled = true;
    const scope = act === "pw-reverse-style" ? "style_only" : "full";
    ctx.wizardNav.showToast("main-msg", scope === "style_only" ? "🎨 正在反推纯画风/光影词（不含角色）..." : "🖼️ 正在反推全图提示词并标记角色色...", "info");
    try {
      const bm = getSelectedBaseModelInfo(state, root);
      const guards = computePromptGuardOptions(state, root, bm);
      const res = await apiPost("/refstyle/prompt_reverse", {
        image_b64: state.imageB64,
        style_mode: $('[data-pw="style_mode"]').value,
        reverse_scope: scope,
        triggers: scope === "full" ? getCheckedTriggersString(state) : "",
        base_model: bm.id,
        custom_base_model: bm.customName,
        mark_character_spans: scope === "full",
        ...guards,
      });
      if (res.ok && res.prompt) {
        ctx.charHighlight.setPromptWithSegments(res.prompt, res.prompt_segments, res.char_span_source);
        const tokStr = ctx.wizardNav.recordAndFormatTokens(res.token_usage);
        const hlCnt = (res.character_spans || []).length;
        ctx.wizardNav.showToast("main-msg", `✅ 反推完成（${res.elapsed_sec}s${tokStr}${hlCnt ? ` · 🖍️已用粉色标出 ${hlCnt} 处角色词` : ""}）！`, "ok");
      } else {
        ctx.wizardNav.showToast("main-msg", res.error || "反推失败", "err");
      }
    } finally {
      btn.disabled = false;
    }
  }

  async function handlePromptOptimize(act, btn) {
    if (!(await ctx.settingsUpdater.ensureApiReadyOrPrompt())) return;
    const draft = pwEditor.value.trim();
    if (!draft) {
      ctx.wizardNav.showToast("main-msg", "提示词框为空。", "err");
      return;
    }
    const map = {
      "pw-enhance": ["enhance", "✨ 正在扩写润色..."],
      "pw-fuse-ref": ["fuse_ref", "🎭 正在融合参考图画风..."],
      "pw-translate": ["translate_en", "🌐 正在英译..."],
      "pw-concise": ["concise", "✂️ 正在精简..."],
    };
    const [apiAct, msgTxt] = map[act];
    if (apiAct === "fuse_ref" && !state.imageB64) {
      ctx.wizardNav.showToast("main-msg", "「融画风」需要先在第 1 步放入参考图！", "err");
      return;
    }
    btn.disabled = true;
    ctx.wizardNav.showToast("main-msg", msgTxt, "info");
    try {
      const bm = getSelectedBaseModelInfo(state, root);
      const guards = computePromptGuardOptions(state, root, bm);
      const res = await apiPost("/refstyle/prompt_optimize", {
        draft_prompt: draft,
        action: apiAct,
        style_mode: apiAct === "translate_en" ? "natural_en" : $('[data-pw="style_mode"]').value,
        image_b64: apiAct === "fuse_ref" ? state.imageB64 : "",
        triggers: getCheckedTriggersString(state),
        base_model: bm.id,
        custom_base_model: bm.customName,
        ...guards,
      });
      if (res.ok && res.prompt) {
        ctx.charHighlight.setPromptWithSegments(res.prompt);
        ctx.wizardNav.showToast("main-msg", `✅ 优化完成（${res.elapsed_sec}s${ctx.wizardNav.recordAndFormatTokens(res.token_usage)}）！`, "ok");
      } else {
        ctx.wizardNav.showToast("main-msg", res.error || "优化失败", "err");
      }
    } finally {
      btn.disabled = false;
    }
  }

  function handleApplyAllToCanvas() {
    pushHistorySnapshot("一键写入画布");
    ctx.historyDrawer.syncUndoHistoryUI();
    const msgs = [];
    let allOk = true;
    const checkedChars = state.editedCharMatches.filter((m) => m.checked);
    const combined = [...checkedChars, ...state.editedMatches.filter((m) => m.checked)];
    if (combined.length) {
      const lr = applyLorasToCanvas(combined, $('[data-in="replace_style_slots"]').checked, checkedChars.length > 0);
      msgs.push(lr.message);
      if (!lr.ok) allOk = false;
    }
    if (pwEditor.value.trim()) {
      const pr = writePromptToCanvas(pwEditor.value.trim());
      msgs.push(pr.message);
      if (!pr.ok) allOk = false;
    }
    if (state.arModifiedByUser) {
      const arRes = applyResolutionToCanvas(state.workflowW, state.workflowH);
      if (arRes.ok) msgs.push(arRes.message);
    }
    state.stepDone[3] = allOk && msgs.length > 0;
    ctx.wizardNav.updateStepSummaries();
    ctx.wizardNav.showToast(
      "main-msg",
      msgs.length
        ? `${msgs.join("\n")}\n💡 出完初图后如想继续拉高相似度，可点下方「④ 质检精修」。`
        : "请先解析出 LoRA 或输入提示词。",
      allOk ? "ok" : "err"
    );
  }

  async function handleFlagPitfall(idx) {
    const m = state.editedMatches[idx];
    if (!m) return;
    const bm = getSelectedBaseModelInfo(state, root);
    const safeCap = Math.max(0, Number((Number(m.strength_model || 0.5) - 0.15).toFixed(2)));
    const res = await apiPost("/refstyle/memory/flag_pitfall", {
      lora_filename: m.filename || m.rel_path,
      display_name: m.display_name || m.filename,
      base_model: bm.id,
      reason: `用户标记易串风（原权重 ${Number(m.strength_model || 0.5).toFixed(2)}）`,
      style_context: state.lastResult?.style_analysis?.style || "",
      max_safe_weight: safeCap,
    });
    if (res?.ok) {
      m.checked = false;
      renderEditableStyleMatchesList(bm.displayName);
      ctx.wizardNav.showToast("main-msg", `👎 已将《${m.display_name || m.filename}》记入避坑记忆。`, "info");
    }
  }

  async function handleSaveRecipeMemory(isFromRefine = false) {
    const imgData = isFromRefine ? state.refineGenB64 || state.imageB64 : state.imageB64;
    const activeLoras = state.editedMatches.filter((m) => m.checked);
    if (!imgData || !activeLoras.length) {
      ctx.wizardNav.showToast("main-msg", "需要参考图与至少 1 款勾选的画风 LoRA。", "info");
      return;
    }
    const res = await apiPost("/refstyle/memory/save", {
      image_b64: imgData,
      loras: activeLoras,
      base_model: getSelectedBaseModelInfo(state, root).id,
      style_summary: state.lastResult?.style_analysis?.style || "",
      source: isFromRefine ? "visual_qc" : "manual_match",
    });
    ctx.wizardNav.showToast(
      "main-msg",
      res?.ok ? `⭐ 已记住这套好配方（用户记忆 ${res.total_user_memories} 条），越用越准！` : res?.error || "保存失败",
      res?.ok ? "ok" : "err"
    );
    if (res?.ok) await ctx.settingsUpdater.refreshStatus();
  }

  return {
    renderCharacterMatchCard,
    renderEditableStyleMatchesList,
    renderMatchResults,
    runCharacterLookup,
    runMainMatch,
    handleNaiAction,
    handlePromptReverse,
    handlePromptOptimize,
    handleApplyAllToCanvas,
    handleFlagPitfall,
    handleSaveRecipeMemory,
  };
}
