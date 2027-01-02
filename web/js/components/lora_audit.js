/**
 * ComfyUI-RefStyleLoRA — Zero-Token Live LoRA Conflict Auditor Component (v2.2.1)
 * Pure native ES Module (zero side effects on import).
 */

import { escapeHtml } from "../core/api.js";
import { getSelectedBaseModelInfo } from "../core/store.js";
import { readActiveLorasFromCanvas } from "../core/canvas/index.js";

const _DARK_LORA_RE = /(?:chiaroscuro|drkm4ge|dark[_ -]?mood|dark[_ -]?style|noir|gothic|gloomy|abyss|shadow[_ -]?light|high[_ -]?contrast|暗调|明暗对照|暗黑|深渊|黑金暗调)/i;
const _EXPR_LORA_RE = /(?:better[-_ ]?expression|expression|facial[-_ ]?expr|emotion[-_ ]?slider|表情)/i;
const _CHAR_PATH_RE = /(?:^|[/\\])(?:01_角色|characters?|char)(?:[/\\]|$)|(?:_char_|character[-_ ]?lora)/i;

export function classifyLoraRoleClient(item) {
  const exp = String(item?.role || item?.category || "").toLowerCase();
  if (exp === "character" || exp === "char") return "character";
  const blob = [item?.rel_path, item?.filename, item?.display_name, item?.style_note, item?.vlm_reason].filter(Boolean).join(" ");
  if (_CHAR_PATH_RE.test(blob)) return "character";
  if (_EXPR_LORA_RE.test(blob)) return "expression";
  if (_DARK_LORA_RE.test(blob)) return "dark_contrast";
  return "style";
}

export function createLoraAuditController(ctx) {
  const { root, state, $ } = ctx;

  function collectActiveLorasForAudit() {
    const out = [];
    const seen = new Set();
    const pushItem = (it, source, forcedRole = "") => {
      const rel = String(it?.rel_path || it?.filename || it?.name || "").trim();
      if (!rel) return;
      const key = rel.replace(/\\/g, "/").toLowerCase();
      if (seen.has(key)) return;
      seen.add(key);
      const role = forcedRole || classifyLoraRoleClient(it);
      out.push({
        source,
        role,
        checked: it?.checked !== false && it?.on !== false,
        rel_path: rel,
        filename: String(it?.filename || rel.replace(/\\/g, "/").split("/").pop() || rel),
        display_name: String(it?.display_name || it?.filename || rel),
        strength_model: Number(it?.strength_model ?? it?.strength ?? it?.weight ?? 0.5),
        strength_clip: Number(it?.strength_clip ?? it?.strength_model ?? 0.5),
        triggers: Array.isArray(it?.triggers) ? it.triggers : [],
      });
    };
    state.editedCharMatches.forEach((c) => { if (c.checked) pushItem(c, "char", "character"); });
    state.editedMatches.forEach((m) => { if (m.checked) pushItem(m, "style"); });
    try {
      (readActiveLorasFromCanvas() || []).forEach((cl) => {
        const role = classifyLoraRoleClient(cl);
        if (role === "character" || role === "expression") pushItem(cl, "canvas", role);
      });
    } catch {}
    return out;
  }

  function computeLocalLoraConflictAudit() {
    const enabled = collectActiveLorasForAudit().filter((x) => x.checked && x.strength_model > 0.01);
    const warnings = [];
    const stripOutfit = Boolean($('[data-pw="strip_outfit"]')?.checked);
    const maxTot = Math.max(1.0, Number($('[data-in="max_total_weight"]')?.value || 3.5));

    const chars = enabled.filter((x) => x.role === "character");
    if (chars.length > 1) {
      const sorted = [...chars].sort((a, b) => b.strength_model - a.strength_model);
      const keepName = sorted[0].display_name;
      sorted.slice(1).forEach((ex) => {
        warnings.push({
          kind: "multi_char", severity: "err",
          title: `多角色 LoRA 同时开启易串脸：${ex.display_name}`,
          detail: `当前同时开启了 ${chars.length} 个角色 LoRA，建议保留《${keepName}》并关闭《${ex.display_name}》。`,
          source: ex.source, lora_key: ex.rel_path || ex.filename, suggested_weight: 0, action: "disable",
        });
      });
    }
    if (stripOutfit) {
      chars.forEach((ch) => {
        if (ch.strength_model > 0.78) {
          warnings.push({
            kind: "char_weight_high", severity: "warn",
            title: `换衣服时角色权重偏高（${ch.strength_model.toFixed(2)}）`,
            detail: `《${ch.display_name}》高于 0.78 易拉回原皮衣服，建议降至 0.72。`,
            source: ch.source, lora_key: ch.rel_path || ch.filename, suggested_weight: 0.72, action: "adjust",
          });
        }
      });
    }
    enabled.filter((x) => x.role === "expression").forEach((ex) => {
      if (ex.strength_model > 0.85) {
        warnings.push({
          kind: "expr_weight_high", severity: "warn",
          title: `表情 LoRA 权重过高（${ex.strength_model.toFixed(2)}）`,
          detail: `《${ex.display_name}》超过 0.85 易鬼脸，建议降至 0.78。`,
          source: ex.source, lora_key: ex.rel_path || ex.filename, suggested_weight: 0.78, action: "adjust",
        });
      }
    });
    const styleItems = enabled.filter((x) => x.role === "style" || x.role === "dark_contrast");
    const styleSum = Number(styleItems.reduce((acc, x) => acc + x.strength_model, 0).toFixed(2));
    if (styleItems.length && styleSum > maxTot + 0.05) {
      const ratio = Number((maxTot / styleSum).toFixed(3));
      warnings.push({
        kind: "total_weight_high", severity: "warn",
        title: `画风 LoRA 总权重偏高（${styleSum.toFixed(2)} > ${maxTot.toFixed(2)}）`,
        detail: `建议按 ${Math.round(ratio * 100)}% 整体收低，防止过拟合打架。`,
        source: "style_all", lora_key: "__ALL_STYLE__", suggested_weight: maxTot, scale_ratio: ratio, action: "scale_down",
      });
    }
    return {
      has_conflicts: warnings.length > 0,
      severity: warnings.some((w) => w.severity === "err") ? "err" : warnings.length ? "warn" : "ok",
      warnings,
    };
  }

  function renderLoraAuditBars() {
    const audit = computeLocalLoraConflictAudit();
    state.lastLoraAudit = audit;
    const bars = [$('[data-role="lora-audit-bar"]'), $('[data-role="pw-audit-bar"]')].filter(Boolean);
    for (const bar of bars) {
      if (!audit.has_conflicts) {
        bar.classList.add("rsl-hidden");
        bar.innerHTML = "";
        continue;
      }
      bar.className = `rsl-audit-bar${audit.severity === "err" ? " rsl-audit-err" : ""}`;
      bar.innerHTML = `
        <div style="display:flex; align-items:center; justify-content:space-between; gap:6px;">
          <b>🩺 LoRA 冲突提醒（${audit.warnings.length} 项 · 0 Token）</b>
          <button type="button" class="rsl-btn rsl-btn-sm rsl-btn-accent" style="padding:2px 8px; font-size:10.5px; white-space:nowrap;" data-act="apply-lora-audit-fixes">⚡ 一键调到安全权重</button>
        </div>
        ${audit.warnings.map((w) => `<div class="rsl-audit-item">${w.severity === "err" ? "🔴" : "⚠️"} <b>${escapeHtml(w.title)}</b>：${escapeHtml(w.detail)}</div>`).join("")}
      `;
      bar.classList.remove("rsl-hidden");
    }
  }

  function applyLoraAuditFixes() {
    const audit = state.lastLoraAudit || computeLocalLoraConflictAudit();
    if (!audit?.warnings?.length) return;
    let changedStyle = false;
    const normKey = (s) => String(s || "").replace(/\\/g, "/").toLowerCase();
    for (const w of audit.warnings) {
      const targetK = normKey(w.lora_key);
      if (w.action === "scale_down" && Number(w.scale_ratio) > 0) {
        state.editedMatches.forEach((m) => {
          if (!m.checked) return;
          const nw = Math.max(0.1, Number((Number(m.strength_model || 0.5) * Number(w.scale_ratio)).toFixed(2)));
          const ratio = Number(m.strength_model || 0) > 1e-4 ? Number(m.strength_clip || nw) / Number(m.strength_model) : 0.6;
          m.strength_model = nw;
          m.strength_clip = Number((nw * ratio).toFixed(2));
          changedStyle = true;
        });
        continue;
      }
      const cIdx = state.editedCharMatches.findIndex((c) => normKey(c.rel_path) === targetK || normKey(c.filename) === targetK);
      if (cIdx >= 0) {
        if (w.action === "disable") {
          state.editedCharMatches[cIdx].checked = false;
          const chk = $(`[data-ccheck="${cIdx}"]`);
          if (chk) chk.checked = false;
        } else if (w.action === "adjust") {
          const nw = Number(w.suggested_weight || 0.72);
          state.editedCharMatches[cIdx].strength_model = nw;
          state.editedCharMatches[cIdx].strength_clip = nw;
          const sl = $(`[data-cslider="${cIdx}"]`);
          const vl = $(`[data-cval="${cIdx}"]`);
          if (sl) sl.value = nw.toFixed(2);
          if (vl) vl.textContent = nw.toFixed(2);
        }
        continue;
      }
      const sIdx = state.editedMatches.findIndex((m) => normKey(m.rel_path) === targetK || normKey(m.filename) === targetK);
      if (sIdx >= 0) {
        if (w.action === "disable") state.editedMatches[sIdx].checked = false;
        else if (w.action === "adjust") {
          const m = state.editedMatches[sIdx];
          const nw = Number(w.suggested_weight || 0.25);
          m.strength_model = nw;
          m.strength_clip = Number((nw * 0.6).toFixed(2));
        }
        changedStyle = true;
      }
    }
    if (changedStyle) ctx.matchCards.renderEditableStyleMatchesList(getSelectedBaseModelInfo(state, root).displayName);
    renderLoraAuditBars();
    ctx.wizardNav.showToast("main-msg", "✅ 已按冲突体检建议自动调到安全权重！", "ok");
  }

  return {
    collectActiveLorasForAudit,
    computeLocalLoraConflictAudit,
    renderLoraAuditBars,
    applyLoraAuditFixes,
  };
}
