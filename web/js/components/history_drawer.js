/**
 * ComfyUI-RefStyleLoRA — 15-Step Recipe History Snapshot Drawer Component (v2.2.1)
 * Pure native ES Module (zero side effects on import).
 */

import { escapeHtml } from "../core/api.js";
import {
  hasHistoryUndo,
  listHistorySnapshots,
  restoreHistorySnapshot,
} from "../core/canvas/index.js";

export function createHistoryDrawerController(ctx) {
  const { state, $ } = ctx;

  function renderHistoryDrawer() {
    const drawer = $('[data-role="history-drawer"]');
    if (!drawer) return;
    const snaps = listHistorySnapshots();
    if (!snaps.length) {
      drawer.innerHTML = `<div style="color:#64748b; text-align:center; padding:8px; font-size:11px;">暂无历史快照——每次点击「一键写入画布 / 应用精修」会自动存档（最多 15 步）。</div>`;
      return;
    }
    drawer.innerHTML =
      `<div style="display:flex; justify-content:space-between; align-items:center; font-size:11px; color:#93c5fd; font-weight:600; padding-bottom:3px; border-bottom:1px solid #1e293b;">
         <span>📜 配方历史快照（${snaps.length}/15 步）</span>
         <button type="button" class="rsl-btn rsl-btn-sm" style="padding:1px 6px;" data-act="toggle-history">收起</button>
       </div>` +
      snaps
        .map((s) => {
          const pSnip = (s.promptText || "").slice(0, 46);
          const resTxt = s.resData ? `${s.resData.wVal}×${s.resData.hVal}` : "";
          return `
            <div class="rsl-history-item">
              <div style="min-width:0; flex:1;">
                <div style="color:#e2e8f0; font-weight:600;">${escapeHtml(s.label)} <span style="color:#64748b; font-weight:400;">· ${escapeHtml(s.timeStr)}</span></div>
                <div style="color:#94a3b8; font-size:10.5px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">LoRA ${s.loraCount}款${resTxt ? ` · ${resTxt}` : ""}${pSnip ? ` · ${escapeHtml(pSnip)}...` : ""}</div>
              </div>
              <button type="button" class="rsl-btn rsl-btn-sm" data-act="restore-history-snap" data-snapid="${escapeHtml(s.id)}" style="white-space:nowrap;">↩ 恢复</button>
            </div>`;
        })
        .join("");
  }

  function syncUndoHistoryUI() {
    const ub = $('[data-role="sidebar-undo-btn"]');
    const hb = $('[data-role="sidebar-history-btn"]');
    const snaps = listHistorySnapshots();
    if (ub) ub.disabled = !hasHistoryUndo();
    if (hb) hb.textContent = snaps.length ? `📜 历史(${snaps.length})` : "📜 历史";
    const drawer = $('[data-role="history-drawer"]');
    if (drawer && !drawer.classList.contains("rsl-hidden")) renderHistoryDrawer();
  }

  function restoreSnapshotById(snapId = null) {
    const ur = restoreHistorySnapshot(snapId, {
      onPromptRestored: (t) => ctx.charHighlight.setPromptWithSegments(t),
      onResolutionRestored: (w, h) => {
        state.workflowW = w;
        state.workflowH = h;
        ctx.wizardNav.syncActiveWorkflowAspect(true);
      },
    });
    syncUndoHistoryUI();
    ctx.wizardNav.showToast("main-msg", ur.message, ur.ok ? "ok" : "err");
  }

  function toggleHistoryDrawer() {
    const drawer = $('[data-role="history-drawer"]');
    if (drawer) {
      const willOpen = drawer.classList.contains("rsl-hidden");
      drawer.classList.toggle("rsl-hidden", !willOpen);
      if (willOpen) renderHistoryDrawer();
    }
  }

  return {
    syncUndoHistoryUI,
    renderHistoryDrawer,
    undoLastWrite: () => restoreSnapshotById(null),
    toggleHistoryDrawer,
    restoreSnapshotById,
  };
}
