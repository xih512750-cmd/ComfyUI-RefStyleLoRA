/**
 * ComfyUI-RefStyleLoRA — Settings Drawer, Status Sync, Self-Check & GitHub Auto-Updater Component (v2.2.1)
 * Pure native ES Module (zero side effects on import).
 */

import { app } from "../../../../scripts/app.js";
import { apiGet, apiPost, escapeHtml, safeHttpUrl } from "../core/api.js";
import { FRONTEND_VERSION, getSelectedBaseModelInfo } from "../core/store.js";
import {
  findPrimaryNegativePromptWidget,
  findPrimaryPositivePromptWidget,
  findPrimaryResolutionTarget,
} from "../core/canvas/index.js";

export function createSettingsUpdaterController(ctx) {
  const { root, state, $ } = ctx;

  async function refreshStatus() {
    try {
      const data = await apiGet("/refstyle/status");
      if (!data.ok) return;
      state.statusData = data;
      const vTag = $('[data-role="version-tag"]');
      const backendVer = String(data.version || "").trim();
      const isStale = !Array.isArray(data.base_model_presets) || !backendVer || backendVer !== FRONTEND_VERSION;
      state.backendOutdated = isStale;
      const restartBanner = $('[data-role="restart-banner"]');
      if (restartBanner) {
        restartBanner.classList.toggle("rsl-hidden", !isStale);
        if (isStale) {
          restartBanner.innerHTML = `⚠️ <b>检测到 ComfyUI 后台尚未重启！</b><br/>前端已更新至 <code>v${FRONTEND_VERSION}</code>，但后台仍在运行 <code>${escapeHtml(backendVer ? "v" + backendVer : "旧版")}</code>。请<b>彻底重启 ComfyUI</b> 并强刷页面。`;
        }
      }
      if (vTag) {
        vTag.textContent = isStale ? `v${FRONTEND_VERSION} (待重启)` : `v${backendVer}`;
        vTag.style.color = isStale ? "#fca5a5" : "#64748b";
      }
      const pPill = $('[data-role="provider-pill"]');
      const guideBanner = $('[data-role="api-guide-banner"]');
      const ps = data.provider_status || {};
      if (ps.ready) {
        pPill.className = "rsl-pill rsl-pill-ok";
        pPill.textContent = `● ${ps.model || ps.active_provider}`;
        guideBanner?.classList.add("rsl-hidden");
      } else {
        pPill.className = "rsl-pill rsl-pill-warn";
        pPill.textContent = "🔑 未接 API";
        guideBanner?.classList.remove("rsl-hidden");
      }

      if (!state.baseModelInitialized) {
        state.baseModelInitialized = true;
        let savedBm = "";
        let savedCustom = "";
        try {
          savedBm = localStorage.getItem("rsl_base_model") || "";
          savedCustom = localStorage.getItem("rsl_custom_base_model") || "";
        } catch {}
        const initBm = savedBm || data.defaults?.base_model || "krea2";
        const bmSel = $('[data-in="base_model"]');
        if (bmSel && [...bmSel.options].some((o) => o.value === initBm)) bmSel.value = initBm;
        const customIn = $('[data-in="custom_base_model"]');
        if (customIn && (savedCustom || data.defaults?.custom_base_model)) customIn.value = savedCustom || data.defaults.custom_base_model;
        ctx.wizardNav.syncBaseModelUI(true);
      } else {
        ctx.wizardNav.syncBaseModelUI(false);
      }
    } catch (e) {
      ctx.wizardNav.showToast("main-msg", `状态读取失败：${e}`, "err");
    }
  }

  async function checkForUpdates(force = false) {
    try {
      const res = await apiGet(force ? "/refstyle/check_update?force=1" : "/refstyle/check_update");
      if (!res?.ok) return;
      const banner = $('[data-role="update-banner"]');
      const txt = $('[data-role="update-text"]');
      const lnk = $('[data-role="update-link"]');
      const applyBtn = $('[data-role="apply-update-btn"]');
      if (res.pending_restart_version && !res.has_update) {
        if (txt) txt.textContent = `✅ 已更新至 v${res.pending_restart_version}，请重启 ComfyUI 并强刷网页生效！`;
        if (applyBtn) applyBtn.classList.add("rsl-hidden");
        if (banner) {
          banner.style.borderColor = "rgba(52,211,153,0.55)";
          banner.style.background = "rgba(16,185,129,0.16)";
          banner.style.color = "#a7f3d0";
          banner.classList.remove("rsl-hidden");
        }
        return;
      }
      if (!res.has_update) {
        if (force) {
          ctx.wizardNav.showToast(
            "main-msg",
            res.checked
              ? `✅ 当前已是最新版本 v${res.current_version}（GitHub 最新：v${res.latest_version}）。`
              : "⚠️ 暂时无法连接 GitHub 检查更新，请稍后重试。",
            res.checked ? "ok" : "info"
          );
        }
        return;
      }
      if (txt) {
        txt.textContent = `🆕 发现新版本 v${res.latest_version}（当前 v${res.current_version}）`;
        if (res.release_summary) txt.title = res.release_summary;
      }
      if (lnk) {
        const safeUrl = safeHttpUrl(res.release_url);
        lnk.setAttribute("href", safeUrl === "#" ? "https://github.com/xih512750-cmd/ComfyUI-RefStyleLoRA/releases" : safeUrl);
      }
      if (applyBtn) {
        applyBtn.disabled = false;
        applyBtn.textContent = "⬇️ 一键更新";
        applyBtn.classList.remove("rsl-hidden");
      }
      banner?.classList.remove("rsl-hidden");
    } catch {}
  }

  async function applyOneClickUpdate() {
    const banner = $('[data-role="update-banner"]');
    const txt = $('[data-role="update-text"]');
    const applyBtn = $('[data-role="apply-update-btn"]');
    if (applyBtn) {
      applyBtn.disabled = true;
      applyBtn.textContent = "⏳ 更新中...";
    }
    ctx.wizardNav.showToast("main-msg", "⬇️ 正在从 GitHub 官方 Release 拉取新版并安全覆盖（仓外密钥与记忆完好保留）...", "info");
    try {
      const res = await apiPost("/refstyle/apply_update", {});
      if (res?.ok && res.updated) {
        if (txt) txt.textContent = `✅ 已更新至 v${res.to_version}！请重启 ComfyUI 并按 Ctrl+Shift+R 生效`;
        if (applyBtn) applyBtn.classList.add("rsl-hidden");
        if (banner) {
          banner.style.borderColor = "rgba(52,211,153,0.55)";
          banner.style.background = "rgba(16,185,129,0.16)";
          banner.style.color = "#a7f3d0";
        }
        ctx.wizardNav.showToast("main-msg", res.message || `✅ 已自动更新至 v${res.to_version}，请重启 ComfyUI 生效！`, "ok");
      } else if (res?.ok && res.already_latest) {
        banner?.classList.add("rsl-hidden");
        ctx.wizardNav.showToast("main-msg", res.message || "✅ 当前已是最新版本。", "ok");
      } else {
        if (applyBtn) {
          applyBtn.disabled = false;
          applyBtn.textContent = "⬇️ 重试更新";
        }
        ctx.wizardNav.showToast("main-msg", res?.error || "自动更新失败，可点右侧「日志 ↗」手动下载覆盖。", "err");
      }
    } catch (e) {
      if (applyBtn) {
        applyBtn.disabled = false;
        applyBtn.textContent = "⬇️ 重试更新";
      }
      ctx.wizardNav.showToast("main-msg", `自动更新异常：${e}`, "err");
    }
  }

  function populateProviderForm(pid) {
    const cfg = state.cachedConfig;
    if (!cfg?.providers) return;
    const p = cfg.providers[pid] || {};
    $('[data-cfg="protocol"]').value = p.protocol || "openai";
    $('[data-cfg="api_base"]').value = p.api_base || "";
    $('[data-cfg="model"]').value = p.model || "";
    $('[data-cfg="api_key"]').value = "";
    const kState = $('[data-role="vlm-key-state"]');
    const isLocalEp = /(127\.0\.0\.1|localhost|0\.0\.0\.0|\[::1\])/i.test(String(p.api_base || "")) || String(p.protocol || "") === "ollama";
    kState.textContent = p.has_key ? `（已保存：${p.key_masked}）` : isLocalEp ? "（本机免 Key）" : "（未配置）";
  }

  async function openSettings(forceOpen = false, focusKey = true) {
    const drawer = $('[data-role="settings-drawer"]');
    if (!forceOpen && !drawer.classList.contains("rsl-hidden")) {
      drawer.classList.add("rsl-hidden");
      ctx.wizardNav.syncSettingsToggleBtn();
      return;
    }
    try {
      const res = await apiGet("/refstyle/config");
      if (!res.ok) {
        ctx.wizardNav.showToast("main-msg", res.error || "无法读取配置", "err");
        return;
      }
      state.cachedConfig = res.config;
      const cfg = res.config;
      const sel = $('[data-cfg="active_provider"]');
      const styleSel = $('[data-cfg="style_provider_override"]');
      const charSel = $('[data-cfg="character_provider_override"]');
      sel.innerHTML = "";
      if (styleSel) styleSel.innerHTML = `<option value="">跟随主服务商（默认）</option>`;
      if (charSel) charSel.innerHTML = `<option value="">跟随主服务商（默认）</option>`;
      for (const [pid, p] of Object.entries(cfg.providers || {})) {
        const opt = document.createElement("option");
        opt.value = pid;
        opt.textContent = p.label || pid;
        sel.appendChild(opt);
        if (styleSel) styleSel.appendChild(opt.cloneNode(true));
        if (charSel) charSel.appendChild(opt.cloneNode(true));
      }
      sel.value = cfg.active_provider || "deepseek";
      if (styleSel) styleSel.value = cfg.style_provider_override || "";
      if (charSel) charSel.value = cfg.character_provider_override || "";
      populateProviderForm(sel.value);
      $('[data-cfg="thinking_mode"]').value = cfg.thinking_mode || "high";
      $('[data-cfg="http_proxy"]').value = cfg.http_proxy || "";
      $('[data-cfg="civitai_api_key"]').value = "";
      $('[data-role="civ-key-state"]').textContent = cfg.civitai_has_key ? `（${cfg.civitai_key_masked}）` : "（可选）";
      $('[data-cfg="default_lora_subfolder"]').value = cfg.default_lora_subfolder || "";
      $('[data-cfg="default_exclude_subfolders"]').value = cfg.default_exclude_subfolders || "";
      $('[data-role="settings-msg"]').classList.add("rsl-hidden");
      drawer.classList.remove("rsl-hidden");
      ctx.wizardNav.syncSettingsToggleBtn();
      if (forceOpen && focusKey) {
        root.scrollTo({ top: 0, behavior: "smooth" });
        setTimeout(() => $('[data-cfg="api_key"]')?.focus(), 120);
      }
    } catch (e) {
      ctx.wizardNav.showToast("main-msg", `读取设置失败：${e}`, "err");
    }
  }

  async function ensureApiReadyOrPrompt(extraToastRole = "") {
    if (!state.statusData) await refreshStatus();
    if (state.statusData?.provider_status?.ready) return true;
    const msg = "🔑 请先在「⚙️ 设置」中接入并点击「💾 安全保存」视觉 API（支持 DeepSeek / Gemini / 本机 Ollama / LM Studio），已为你展开设置。";
    if (extraToastRole) ctx.wizardNav.showToast(extraToastRole, msg, "err");
    ctx.wizardNav.showToast("main-msg", msg, "info");
    await openSettings(true);
    return false;
  }

  async function clearVlmKey() {
    const pid = $('[data-cfg="active_provider"]').value;
    const res = await apiPost("/refstyle/config", { providers: { [pid]: { api_key: "__CLEAR__" } } });
    if (res.ok) {
      state.cachedConfig = res.config;
      populateProviderForm(pid);
      await refreshStatus();
      ctx.wizardNav.showToast("settings-msg", "已清除该服务商密钥。", "ok");
    }
  }

  async function clearCivKey() {
    const res = await apiPost("/refstyle/config", { civitai_api_key: "__CLEAR__" });
    if (res.ok) {
      state.cachedConfig = res.config;
      $('[data-cfg="civitai_api_key"]').value = "";
      $('[data-role="civ-key-state"]').textContent = "（可选）";
      ctx.wizardNav.showToast("settings-msg", "已清除 Civitai Key。", "ok");
    }
  }

  async function saveSettings(btn) {
    btn.disabled = true;
    try {
      const pid = $('[data-cfg="active_provider"]').value;
      const res = await apiPost("/refstyle/config", {
        active_provider: pid,
        style_provider_override: $('[data-cfg="style_provider_override"]')?.value || "",
        character_provider_override: $('[data-cfg="character_provider_override"]')?.value || "",
        thinking_mode: $('[data-cfg="thinking_mode"]').value || "high",
        http_proxy: $('[data-cfg="http_proxy"]').value.trim(),
        civitai_api_key: $('[data-cfg="civitai_api_key"]').value.trim(),
        default_lora_subfolder: $('[data-cfg="default_lora_subfolder"]').value.trim(),
        default_exclude_subfolders: $('[data-cfg="default_exclude_subfolders"]').value.trim(),
        providers: {
          [pid]: {
            protocol: $('[data-cfg="protocol"]').value,
            api_base: $('[data-cfg="api_base"]').value.trim(),
            model: $('[data-cfg="model"]').value.trim(),
            api_key: $('[data-cfg="api_key"]').value.trim(),
          },
        },
      });
      if (res.ok) {
        state.cachedConfig = res.config;
        populateProviderForm(pid);
        ctx.wizardNav.showToast("settings-msg", "✅ 已安全保存！", "ok");
        await refreshStatus();
      } else {
        ctx.wizardNav.showToast("settings-msg", res.error || "保存失败", "err");
      }
    } finally {
      btn.disabled = false;
    }
  }

  async function testApi(btn) {
    btn.disabled = true;
    ctx.wizardNav.showToast("settings-msg", "🔌 正在测试识图连通性...", "info");
    try {
      const pid = $('[data-cfg="active_provider"]').value;
      const res = await apiPost("/refstyle/test_api", {
        provider: pid,
        override_config: {
          protocol: $('[data-cfg="protocol"]').value,
          api_base: $('[data-cfg="api_base"]').value.trim(),
          model: $('[data-cfg="model"]').value.trim(),
          api_key: $('[data-cfg="api_key"]').value.trim(),
          http_proxy: $('[data-cfg="http_proxy"]').value.trim(),
        },
      });
      ctx.wizardNav.showToast("settings-msg", res.message || "完成", res.ok ? "ok" : "err");
    } finally {
      btn.disabled = false;
    }
  }

  async function enrichNotes(btn) {
    const bm = getSelectedBaseModelInfo(state, root);
    if (bm.mode === "nai_prompt") {
      ctx.wizardNav.showToast("settings-msg", "NAI 模式无需补档。", "info");
      return;
    }
    if (!(await ensureApiReadyOrPrompt())) return;
    btn.disabled = true;
    ctx.wizardNav.showToast("settings-msg", `✨ 正在为「${bm.displayName}」缺少说明的本地 LoRA 批量生成风格档案...`, "info");
    try {
      const res = await apiPost("/refstyle/enrich_notes", {
        profile_name: $('[data-in="profile_name"]').value.trim(),
        base_model: bm.id,
        custom_base_model: bm.customName,
        overwrite_existing: false,
      });
      ctx.wizardNav.showToast("settings-msg", `${res.report || res.error || "完成"}${ctx.wizardNav.recordAndFormatTokens(res.token_usage)}`, res.ok ? "ok" : "err");
      if (res.ok) await refreshStatus();
    } finally {
      btn.disabled = false;
    }
  }

  async function runIndex(btn) {
    const bm = getSelectedBaseModelInfo(state, root);
    if (bm.mode === "nai_prompt") {
      ctx.wizardNav.showToast("main-msg", "NAI 模式无需扫描本地 LoRA。", "info");
      return;
    }
    btn.disabled = true;
    ctx.wizardNav.showToast("main-msg", `🔄 正在按「${bm.displayName}」增量扫描本地画风 LoRA...`, "info");
    try {
      const res = await apiPost("/refstyle/index", {
        profile_name: $('[data-in="profile_name"]').value.trim(),
        base_model: bm.id,
        custom_base_model: bm.customName,
        force_rebuild: false,
      });
      ctx.wizardNav.showToast("main-msg", res.ok ? res.report : res.error || "扫库失败", res.ok ? "ok" : "err");
      if (res.ok) await refreshStatus();
    } finally {
      btn.disabled = false;
    }
  }

  async function runSelfCheck(btn) {
    const box = $('[data-role="selfcheck-box"]');
    if ($('[data-role="settings-drawer"]').classList.contains("rsl-hidden")) await openSettings(true, false);
    if (box) {
      box.classList.remove("rsl-hidden");
      box.innerHTML = `<div style="color:#93c5fd;">🩺 正在全面体检...</div>`;
    }
    btn.disabled = true;
    try {
      const graph = app?.graph;
      const nodes = (graph?._nodes || []).filter((n) => n && n.mode !== 2 && n.mode !== 4);
      const loraNode = nodes.find(
        (n) =>
          n.comfyClass === "Krea2MultiLoraLoader" ||
          n.type === "Krea2MultiLoraLoader" ||
          (typeof n.type === "string" && n.type.includes("Power Lora Loader")) ||
          n.type === "LoraLoaderModelOnly" ||
          n.type === "LoraLoader"
      );
      const pHit = findPrimaryPositivePromptWidget();
      const nHit = findPrimaryNegativePromptWidget();
      const rHit = findPrimaryResolutionTarget();
      const canvasItem = {
        title: "当前画布目标节点",
        status: loraNode && pHit.ok ? (rHit.ok ? "ok" : "warn") : "err",
        detail: [
          loraNode ? "LoRA✅" : "LoRA❌",
          pHit.ok ? "正面词✅" : "正面词❌",
          nHit.ok ? "负面词✅" : nHit.zeroOut ? "Turbo零负向" : "负面词⚠️",
          rHit.ok ? "画幅✅" : "画幅⚠️",
        ].join(" ｜ "),
        hint: loraNode && pHit.ok ? "" : "可拖入插件目录 workflows/ 的极简工作流测试。",
      };
      let backendItems = [];
      try {
        const res = await apiGet("/refstyle/self_check?network=1");
        backendItems = res?.ok && Array.isArray(res.checks) ? res.checks : [{ title: "后台接口", status: "err", detail: res?.error || "返回异常" }];
      } catch (err) {
        backendItems = [{ title: "后台接口", status: "err", detail: `${err}`, hint: "请重启 ComfyUI。" }];
      }
      const allItems = [...backendItems, canvasItem];
      const iconMap = { ok: "✅", warn: "⚠️", err: "❌" };
      const colorMap = { ok: "#6ee7b7", warn: "#fcd34d", err: "#fca5a5" };
      if (box) {
        box.innerHTML = `
          <div style="display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid #1f2d44; padding-bottom:4px;">
            <b style="color:#6ee7b7;">🩺 环境自检结果</b>
            <button type="button" class="rsl-btn rsl-btn-sm" style="padding:1px 6px;" data-act="close-selfcheck">✕</button>
          </div>
          ${allItems
            .map(
              (it) =>
                `<div style="padding:4px 6px; border-radius:6px; background:#111827; border:1px solid #1e293b;"><div><b style="color:${colorMap[it.status] || "#cbd5e1"};">${iconMap[it.status] || "•"} ${escapeHtml(it.title)}</b>：${escapeHtml(it.detail)}</div>${it.hint ? `<div style="color:#94a3b8; margin-top:2px;">💡 ${escapeHtml(it.hint)}</div>` : ""}</div>`
            )
            .join("")}`;
      }
    } finally {
      btn.disabled = false;
    }
  }

  return {
    refreshStatus,
    checkForUpdates,
    applyOneClickUpdate,
    populateProviderForm,
    openSettings,
    ensureApiReadyOrPrompt,
    clearVlmKey,
    clearCivKey,
    saveSettings,
    testApi,
    enrichNotes,
    runIndex,
    runSelfCheck,
  };
}
