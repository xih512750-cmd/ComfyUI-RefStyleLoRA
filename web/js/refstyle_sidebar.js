/**
 * ComfyUI-RefStyleLoRA — Modular Online-First AI Director Workbench Sidebar (v1.8.2)
 *
 * Modularized native ES Modules (zero build tools):
 *   - ./rsl_styles.js          (Sidebar CSS + comparison slider + history + vibe chips)
 *   - ./rsl_api.js             (Safe HTTP wrappers & HTML/URL sanitizers)
 *   - ./rsl_canvas.js          (ComfyUI Graph I/O: LoRAs, Pos/Neg Prompt, Aspect, Seed, Auto-Queue, 15-Step History)
 *   - ./refstyle_gallery_modal.js (Fullscreen 72-card Corridor + 136 Characters + Pack Share + Unlimited Outfits)
 */

import { app } from "../../../scripts/app.js";
import { injectStyles } from "./rsl_styles.js";
import {
  escapeHtml,
  safeHttpUrl,
  buildApiUrl,
  apiGet,
  apiPost,
  apiDelete,
} from "./rsl_api.js";
import {
  ASPECT_RATIO_PRESETS,
  QUICK_FRAMING_CHIPS,
  readActiveLorasFromCanvas,
  setNodeWidgetVal,
  applyLorasToCanvas,
  findPrimaryPositivePromptWidget,
  readPromptFromCanvas,
  writePromptToCanvas,
  findPrimaryNegativePromptWidget,
  writeNegativePromptToCanvas,
  computeAlignedResolution,
  findClosestRatioPreset,
  findPrimaryResolutionTarget,
  readResolutionFromCanvas,
  applyResolutionToCanvas,
  lockCanvasSeed,
  grabLatestComfyOutput,
  submitGraphAndWaitForOutput,
  pushHistorySnapshot,
  listHistorySnapshots,
  restoreHistorySnapshot,
  hasHistoryUndo,
} from "./rsl_canvas.js";
import {
  openStyleGalleryModal,
  snapshotCanvasState,
  restoreCanvasSnapshot,
  hasCanvasUndo,
} from "./refstyle_gallery_modal.js";

const _RSL_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE";
const _RSL_PROVENANCE_ID = "e8478709cbd04b662557c67d";

// Persist live sidebar root & state across ComfyUI Vue ExtensionSlot inline-ref re-renders
let _persistedSidebarInstance = null;

function renderRefStylePanel(container) {
  if (!container) return;
  injectStyles();
  if (_persistedSidebarInstance) {
    if (_persistedSidebarInstance.root.parentNode === container) {
      return;
    }
    container.innerHTML = "";
    container.appendChild(_persistedSidebarInstance.root);
    _persistedSidebarInstance.onReattach();
    return;
  }
  container.innerHTML = "";

  const root = document.createElement("div");
  root.className = "rsl-root";
  root.dataset.rslSig = _RSL_PROVENANCE_ID;
  root.tabIndex = 0;

  const FRONTEND_VERSION = "1.8.2";
  const state = {
    imageB64: "",
    refNaturalW: 0,
    refNaturalH: 0,
    dirCompB64: "",
    dirCompW: 0,
    dirCompH: 0,
    dirCharB64: "",
    lastDirectorAspect: null,
    refineGenB64: "",
    refineGenSeed: null,
    lastRefineResult: null,
    autoRefineRunning: false,
    autoRefineStopFlag: false,
    civitaiInstallItems: {},
    activePasteTarget: "ref_a",
    arTier: "1k",
    arId: "2:3",
    arWidth: 832,
    arHeight: 1248,
    arAutoSync: true,
    covMode: "auto",
    covThreshold: 65,
    uiMode: "speed",
    hdPrecisionMode: false,
    outfitCatalog: null,
    selectedOutfitId: "",
    selectedVibeId: "daily",
    lastGeneratedOutfit: null,
    recentOutfits: [],
    lastAppliedOutfitText: "",
    benchRunning: false,
    benchStopFlag: false,
    activeFramingIds: [],
    lastResult: null,
    editedMatches: [],
    editedCharMatches: [],
    editedBuiltinChars: [],
    naiCharTags: [],
    lastNaiRecipe: null,
    builtinCatalog: null,
    builtinFranchiseFilter: "全部",
    builtinFidelityFilter: "all",
    statusData: null,
    cachedConfig: null,
    sessionTokens: 0,
    baseModelInitialized: false,
    backendOutdated: false,
    asyncCivSeq: 0,
  };
  try {
    const savedTier = localStorage.getItem("rsl_ar_tier");
    if (savedTier === "1k" || savedTier === "1.5k" || savedTier === "sd15") state.arTier = savedTier;
    const savedW = Number(localStorage.getItem("rsl_ar_w"));
    const savedH = Number(localStorage.getItem("rsl_ar_h"));
    if (savedW >= 256 && savedH >= 256) {
      state.arWidth = savedW;
      state.arHeight = savedH;
      const closest = findClosestRatioPreset(savedW, savedH);
      state.arId = closest.exactish ? closest.preset.id : "custom";
    }
    const savedSync = localStorage.getItem("rsl_ar_auto_sync");
    if (savedSync === "0") state.arAutoSync = false;
    const savedCovMode = localStorage.getItem("rsl_cov_mode");
    if (savedCovMode === "auto" || savedCovMode === "manual") state.covMode = savedCovMode;
    const savedCovThr = localStorage.getItem("rsl_cov_threshold");
    if (savedCovThr !== null && savedCovThr !== "" && Number.isFinite(Number(savedCovThr))) {
      state.covThreshold = Math.max(0, Math.min(100, Math.round(Number(savedCovThr))));
    }
    const savedUiMode = localStorage.getItem("rsl_ui_mode");
    if (savedUiMode === "speed" || savedUiMode === "director") state.uiMode = savedUiMode;
    const savedHd = localStorage.getItem("rsl_hd_precision");
    if (savedHd === "1") state.hdPrecisionMode = true;
  } catch {}

  const DEFAULT_BASE_PRESETS = {
    krea2: { id: "krea2", label: "Krea 2", mode: "lora", default_prompt_mode: "natural_en", enable_krea2_catalog: true },
    moss: { id: "moss", label: "MOSS-Image", mode: "lora", default_prompt_mode: "moss_tags", enable_krea2_catalog: false },
    nai: { id: "nai", label: "NAI (NovelAI V4/V4.5)", mode: "nai_prompt", default_prompt_mode: "nai_artist", enable_krea2_catalog: false },
    illustrious: { id: "illustrious", label: "Illustrious (IL)", mode: "lora", default_prompt_mode: "danbooru_tags", enable_krea2_catalog: false },
    noobai: { id: "noobai", label: "NoobAI", mode: "lora", default_prompt_mode: "danbooru_tags", enable_krea2_catalog: false },
    pony: { id: "pony", label: "Pony", mode: "lora", default_prompt_mode: "danbooru_tags", enable_krea2_catalog: false },
    flux: { id: "flux", label: "Flux.1 D", mode: "lora", default_prompt_mode: "natural_en", enable_krea2_catalog: false },
    sdxl: { id: "sdxl", label: "SDXL 1.0", mode: "lora", default_prompt_mode: "danbooru_tags", enable_krea2_catalog: false },
    zimage: { id: "zimage", label: "Z-Image / Qwen", mode: "lora", default_prompt_mode: "natural_en", enable_krea2_catalog: false },
    sd15: { id: "sd15", label: "SD 1.5", mode: "lora", default_prompt_mode: "danbooru_tags", enable_krea2_catalog: false },
    all: { id: "all", label: "All (全部底模)", mode: "lora", default_prompt_mode: "natural_en", enable_krea2_catalog: false },
    custom: { id: "custom", label: "自定义底模", mode: "lora", default_prompt_mode: "natural_en", enable_krea2_catalog: false },
  };

  root.innerHTML = `
    <!-- Clean 1-Line Header + Speed / Director Mode Switch -->
    <div class="rsl-header">
      <div class="rsl-title">🎨 RefStyle 画风识别 <span data-role="version-tag" data-act="check-update" title="点击手动检查 GitHub 最新版本" style="font-size:11px; font-weight:500; color:#64748b; cursor:pointer;">v1.8.2</span></div>
      <div class="rsl-btn-row" style="gap:4px;">
        <button class="rsl-btn rsl-btn-sm" data-act="open-gallery" data-role="gallery-btn" title="打开大屏可视化风格走廊（72 套精选实战大片 · 0 API 纯离线一键出图 + 抽卡 + 轮跑）" style="border-color:rgba(56,189,248,0.48); background:rgba(14,116,144,0.22); color:#bae6fd;">🏛️ 走廊</button>
        <button class="rsl-btn rsl-btn-sm" data-act="index" title="按当前所选底模秒速增量扫库（自动挖掘训练风格词）">🔄 扫库</button>
        <button class="rsl-btn rsl-btn-sm" data-director-only="1" data-act="enrich-notes" data-role="enrich-btn" title="一键用极速视觉模型为缺少中文说明的本地 LoRA 批量生成六维风格档案">✨ 补档</button>
        <button class="rsl-btn rsl-btn-sm" data-director-only="1" data-act="run-self-check" title="一键环境自检（本地 LoRA 目录 / 视觉 API / C 站代理 / 当前画布目标节点）">🩺 自检</button>
        <button class="rsl-btn rsl-btn-sm" data-act="settings" data-role="settings-toggle-btn" title="展开/收起视觉 API、目录与环境自检设置">⚙️ 设置 ▾</button>
      </div>
    </div>

    <!-- P1 Speed / Director Mode Segmented Switch (Default: Speed Mode for minimal cognitive load!) -->
    <div style="display:flex; align-items:center; justify-content:space-between; gap:6px; background:#0c1220; border:1px solid #202d44; border-radius:8px; padding:4px 6px;">
      <div class="rsl-tier-group" data-role="ui-mode-group" style="flex:1; display:flex;">
        <button type="button" class="rsl-tier-btn active" style="flex:1; text-align:center;" data-act="set-ui-mode" data-umode="speed" title="极速三步流：选参考图/走廊 → 选角色换装与画幅 → 一键写入画布">⚡ 极速模式</button>
        <button type="button" class="rsl-tier-btn" style="flex:1; text-align:center;" data-act="set-ui-mode" data-umode="director" title="展开多图解耦导演台、成图质检自动精修、超清精审、同种基准体检、识别度门槛与 Token 账单">🎬 导演模式</button>
      </div>
      <span data-role="memory-pill" style="font-size:10.5px; color:#94a3b8; white-space:nowrap;" title="实战 Few-Shot 记忆标尺数（走廊+收藏+你记住的正确配方）">🧠 记忆 --</span>
    </div>

    <!-- Backend Stale / Restart Required Guard Banner -->
    <div data-role="restart-banner" class="rsl-toast rsl-toast-err rsl-hidden" style="line-height:1.5;">
      ⚠️ <b>请重启 ComfyUI！</b><br/>
      前端界面已更新至 v1.8.2，但当前 ComfyUI 后台进程仍加载着旧版插件代码，<b>走廊换角防陌生武器、侧边栏下拉指引、同图缓存回写与无限大类抽卡等新能力可能无法生效</b>。请彻底关闭 ComfyUI 窗口并重新启动，再刷新浏览器。
    </div>

    <!-- Auto Update Notice Banner (Only visible when a newer GitHub Release exists) -->
    <div data-role="update-banner" class="rsl-toast rsl-toast-info rsl-hidden" style="display:flex; align-items:center; justify-content:space-between; gap:6px; border-color:rgba(99,102,241,0.55); background:rgba(79,70,229,0.16); color:#e0e7ff;">
      <span data-role="update-text">🆕 发现新版本</span>
      <div class="rsl-btn-row" style="gap:4px; flex-wrap:nowrap;">
        <a data-role="update-link" class="rsl-btn rsl-btn-sm rsl-link" style="color:#a5b4fc; white-space:nowrap;" href="#" target="_blank" rel="noopener noreferrer">查看更新 ↗</a>
        <button class="rsl-btn rsl-btn-sm" data-act="dismiss-update" title="本次隐藏" style="padding:2px 6px;">✕</button>
      </div>
    </div>

    <!-- Subtle Status Strip -->
    <div class="rsl-status-strip">
      <span class="rsl-pill rsl-pill-warn" data-role="provider-pill" data-act="open-settings-pill">检测模型配置...</span>
      <div class="rsl-btn-row" style="gap:5px;">
        <span class="rsl-pill rsl-pill-slot" data-role="ar-top-pill" data-act="scroll-ar" style="cursor:pointer;" title="点击跳转到画面比例选择器">📐 832×1248</span>
        <span class="rsl-pill rsl-pill-link rsl-hidden" data-role="catalog-pill" title="已自动联动 Krea2 图鉴插件（仅 Krea 2 底模生效）">🔗 图鉴联动</span>
        <span class="rsl-pill rsl-pill-slot rsl-hidden" data-role="nai-pill" title="NAI 画师串模式：无需本地 LoRA，直接输出画师串与标签配方">✨ NAI 画师串</span>
        <span style="font-size:11px; color:#94a3b8;" data-role="profile-summary"></span>
      </div>
    </div>

    <!-- Zero-API Friendly Cold-Start Hero Card (Shown automatically when no API key & no local Ollama/LM Studio is active) -->
    <div data-role="api-guide-banner" class="rsl-card rsl-hidden" style="border-color:rgba(56,189,248,0.48); background:linear-gradient(135deg, rgba(14,116,144,0.22), rgba(30,41,59,0.85)); gap:7px;">
      <div class="rsl-card-head">
        <span class="rsl-card-title" style="color:#7dd3fc;">🚀 零 API 立刻开画（纯离线 · 0 显存 · 0 费用）</span>
        <span class="rsl-pill rsl-pill-ok">开箱即用</span>
      </div>
      <div style="font-size:11.5px; color:#cbd5e1; line-height:1.45;">
        无需填任何 API Key，直接用 <b>72 套大屏风格走廊 + 136 位内置角色 + 画幅联动</b> 一键写入画布出图；想识自定义参考图时再按需接入在线 API 或本机 <b>Ollama / LM Studio</b>。
      </div>
      <div class="rsl-btn-row" style="gap:5px;">
        <button class="rsl-btn rsl-btn-primary rsl-btn-sm" style="flex:1; padding:6px 8px;" data-act="open-gallery">🏛️ 逛 72 套风格走廊</button>
        <button class="rsl-btn rsl-btn-accent rsl-btn-sm" style="flex:1; padding:6px 8px;" data-act="open-gallery-chars">🎭 挑 136 位角色</button>
      </div>
      <div style="display:flex; justify-content:flex-end;">
        <button class="rsl-btn rsl-btn-sm" data-act="open-settings-pill" style="font-size:11px; color:#fde68a; border-color:rgba(251,191,36,0.42);">🔑 接入在线 API / 本机 Ollama · LM Studio</button>
      </div>
    </div>

    <!-- Settings Drawer (Hidden by default) -->
    <div class="rsl-card rsl-hidden" data-role="settings-drawer">
      <div class="rsl-card-head">
        <span class="rsl-card-title">⚙️ 在线视觉 API 与目录设置</span>
        <button class="rsl-btn rsl-btn-sm" data-act="close-settings">收起</button>
      </div>
      <div class="rsl-sec-note">
        🔒 密钥仅存放在插件仓外的 <code>ComfyUI/user/.../secrets.json</code>，绝不进工作流与 PNG；回显永久脱敏，仅本机可读写。
      </div>
      <div class="rsl-grid2">
        <div class="rsl-field">
          <label>视觉服务商（推荐 DeepSeek / Gemini）</label>
          <select class="rsl-select" data-cfg="active_provider"></select>
        </div>
        <div class="rsl-field">
          <label>思考强度</label>
          <select class="rsl-select" data-cfg="thinking_mode">
            <option value="high">高度思考 · 最准（推荐）</option>
            <option value="low">轻度思考 · 均衡</option>
            <option value="disabled">关闭思考 · 极速</option>
          </select>
        </div>
      </div>
      <div class="rsl-grid2">
        <div class="rsl-field">
          <label>视觉模型名</label>
          <input class="rsl-input" data-cfg="model" placeholder="deepseek-flash" />
        </div>
        <div class="rsl-field">
          <label>协议</label>
          <select class="rsl-select" data-cfg="protocol">
            <option value="openai">OpenAI 兼容</option>
            <option value="ollama">Ollama 原生</option>
          </select>
        </div>
      </div>
      <div class="rsl-field">
        <label>API Base URL</label>
        <input class="rsl-input" data-cfg="api_base" placeholder="https://api.deepseek.com/v1" />
      </div>
      <div class="rsl-field">
        <label>API Key <span data-role="vlm-key-state" style="color:#6ee7b7;"></span></label>
        <div style="display:flex; gap:6px;">
          <input type="password" class="rsl-input" data-cfg="api_key" placeholder="留空保持原密钥；输入新密钥以保存" autocomplete="new-password" />
          <button class="rsl-btn rsl-btn-danger rsl-btn-sm" data-act="clear-vlm-key">清除</button>
        </div>
      </div>
      <details class="rsl-details">
        <summary>目录、双模型分派、代理与 C 站 Key（可选）</summary>
        <div style="display:flex; flex-direction:column; gap:7px; margin-top:7px;">
          <div class="rsl-grid2">
            <div class="rsl-field">
              <label>画风专用服务商（可选分派）</label>
              <select class="rsl-select" data-cfg="style_provider_override"></select>
            </div>
            <div class="rsl-field">
              <label>角色专用服务商（可选分派）</label>
              <select class="rsl-select" data-cfg="character_provider_override"></select>
            </div>
          </div>
          <div class="rsl-grid2">
            <div class="rsl-field">
              <label>LoRA 扫描子目录（留空扫全库）</label>
              <input class="rsl-input" data-cfg="default_lora_subfolder" placeholder="留空扫全库，或填 3d渲染2d" />
            </div>
            <div class="rsl-field">
              <label>排除子目录（逗号分隔）</label>
              <input class="rsl-input" data-cfg="default_exclude_subfolders" placeholder="01_角色, 08_功能与工具" />
            </div>
          </div>
          <div class="rsl-grid2">
            <div class="rsl-field">
              <label>HTTP 代理（可选）</label>
              <input class="rsl-input" data-cfg="http_proxy" placeholder="留空走系统代理" />
            </div>
            <div class="rsl-field">
              <label>Civitai Key <span data-role="civ-key-state" style="color:#6ee7b7;"></span></label>
              <div style="display:flex; gap:4px;">
                <input type="password" class="rsl-input" data-cfg="civitai_api_key" placeholder="可选" autocomplete="new-password" />
                <button class="rsl-btn rsl-btn-danger rsl-btn-sm" data-act="clear-civ-key">清</button>
              </div>
            </div>
          </div>
        </div>
      </details>
      <div class="rsl-btn-row">
        <button class="rsl-btn rsl-btn-accent" style="flex:1;" data-act="save-settings">💾 安全保存</button>
        <button class="rsl-btn" data-act="test-api">🔌 测试识图</button>
        <button class="rsl-btn" data-act="run-self-check" title="一键排查本地 LoRA 目录、外置配置、API 连通性、C 站代理与当前画布目标节点">🩺 环境自检</button>
      </div>
      <div data-role="settings-msg" class="rsl-toast rsl-toast-info rsl-hidden"></div>
      <div data-role="selfcheck-box" class="rsl-hidden" style="display:flex; flex-direction:column; gap:5px; background:#0b101b; border:1px solid #26354d; border-radius:8px; padding:8px; font-size:11px;"></div>
    </div>

    <!-- Main Recognition Card (Clean & Minimal) -->
    <div class="rsl-card">
      <div class="rsl-dropzone" data-role="dropzone">
        <input type="file" accept="image/*" data-role="file-input" class="rsl-hidden" />
        <div class="rsl-drop-hint" data-role="drop-hint">
          <b>点击 / 拖入参考图</b>，或按 <b>Ctrl+V</b> 粘贴截图<br/>
          <span style="font-size:11px; color:#64748b;">多底模自选 · 六维画风审查 · 可视化画幅联动 · 0 显存</span>
        </div>
        <img data-role="preview-img" class="rsl-hidden" />
      </div>
      <div class="rsl-ref-meta-bar rsl-hidden" data-role="ref-meta-bar">
        <span data-role="ref-meta-text">原图尺寸</span>
        <button type="button" class="rsl-btn rsl-btn-sm" data-act="ar-match-ref" style="padding:2px 7px; font-size:11px; border-color:rgba(129,140,248,0.5); color:#c7d2fe;">📐 套用原图画幅</button>
      </div>

      <!-- Single-Row Target Base Model Selector -->
      <div style="display:flex; align-items:center; gap:6px;">
        <label style="font-size:11.5px; color:#94a3b8; white-space:nowrap;">🎯 目标底模</label>
        <select class="rsl-select" data-in="base_model" style="flex:1;">
          <option value="krea2">Krea 2</option>
          <option value="moss">MOSS-Image</option>
          <option value="nai">NAI (NovelAI V4/V4.5 · 画师串)</option>
          <option value="illustrious">Illustrious (IL)</option>
          <option value="noobai">NoobAI</option>
          <option value="pony">Pony</option>
          <option value="flux">Flux.1 D</option>
          <option value="sdxl">SDXL 1.0</option>
          <option value="zimage">Z-Image / Qwen</option>
          <option value="sd15">SD 1.5</option>
          <option value="all">All (全部底模)</option>
          <option value="custom">自定义底模...</option>
        </select>
      </div>
      <input class="rsl-input rsl-hidden" data-in="custom_base_model" placeholder="输入自定义底模名称（如：HiDream / Chroma / Lumina 2）" />

      <div class="rsl-toggles">
        <label class="rsl-check-row">
          <input type="checkbox" data-in="enable_character_match" checked />
          <span data-role="char-toggle-label">识别角色 LoRA</span>
        </label>
        <label class="rsl-check-row" data-role="slot-toggle-wrap">
          <input type="checkbox" data-in="slot_exclusive" checked />
          <span>4槽防打架</span>
        </label>
      </div>

      <!-- Adaptive / Manual Local Coverage Recognition Threshold (Director Mode) -->
      <div data-role="cov-policy-wrap" data-director-only="1" style="background:#0d1320; border:1px solid #223047; border-radius:7px; padding:6px 8px; display:flex; flex-direction:column; gap:5px;">
        <div style="display:flex; align-items:center; justify-content:space-between; gap:6px;">
          <span style="font-size:11px; color:#cbd5e1; font-weight:600;" title="控制本地风格 LoRA 覆盖度低于多少时自动去 C 站补充更适配的模型（不再固定死卡 60%）">🎯 本地识别度门槛</span>
          <div class="rsl-tier-group" data-role="cov-mode-group">
            <button type="button" class="rsl-tier-btn active" data-act="cov-mode" data-cmode="auto" title="按本地库容、多层命中强度、画风缺口与底模生态智能动态计算 50%–85% 门槛">🤖 自动调节</button>
            <button type="button" class="rsl-tier-btn" data-act="cov-mode" data-cmode="manual" title="手动滑动 0%–100% 精准控制触发 C 站补搜的覆盖度门槛">🎛️ 手动滑块</button>
          </div>
        </div>
        <div data-role="cov-auto-hint" style="font-size:10.5px; color:#94a3b8; line-height:1.35;">
          🤖 智能动态评估：按库容、多层命中与画风缺口自动升降（50%–85%），不因死卡 60% 错过更优模型
        </div>
        <div data-role="cov-manual-box" class="rsl-hidden" style="display:flex; flex-direction:column; gap:4px;">
          <div style="display:flex; align-items:center; gap:6px;">
            <input type="range" data-in="cov_threshold" min="0" max="100" step="5" value="65" style="flex:1; accent-color:#6366f1;" />
            <span data-role="cov-threshold-val" style="min-width:36px; text-align:right; font-family:Consolas,monospace; font-size:11.5px; font-weight:700; color:#a5b4fc;">65%</span>
          </div>
          <div style="display:flex; gap:4px; flex-wrap:wrap;">
            <button type="button" class="rsl-chip" data-act="cov-preset" data-cval="0" title="仅用本地，绝不触发 C 站补搜">仅本地 0%</button>
            <button type="button" class="rsl-chip" data-act="cov-preset" data-cval="55" title="偏宽松，优先用本地现成 LoRA">宽松 55%</button>
            <button type="button" class="rsl-chip" data-act="cov-preset" data-cval="65" title="标准均衡">均衡 65%</button>
            <button type="button" class="rsl-chip" data-act="cov-preset" data-cval="80" title="偏严格，稍有差距就去 C 站找更适配的">严格 80%</button>
            <button type="button" class="rsl-chip" data-act="cov-preset" data-cval="100" title="每次都同步去 C 站检索对比推荐">必搜对比 100%</button>
          </div>
        </div>
      </div>

      <details class="rsl-details" data-director-only="1">
        <summary>高级选项（超清精审 / 同种基准体检 / 档案 / 权重上限 / PNG直读）</summary>
        <div style="display:flex; flex-direction:column; gap:7px; margin-top:7px;">
          <label class="rsl-check-row" style="color:#c4b5fd; font-weight:600;" title="开启后以 1536px 高清传输，并对选中的 Top 3 争议 LoRA 追加 1v1 独立 512px 大图决胜复核，极限拉高复杂画风准度">
            <input type="checkbox" data-in="hd_precision_mode" />
            <span>🔬 超清精审模式（1536px + Top 3 1v1 极高清决胜）</span>
          </label>
          <div style="background:#0b1120; border:1px solid #1e324d; border-radius:7px; padding:6px 8px; display:flex; flex-direction:column; gap:5px;">
            <div style="display:flex; align-items:center; justify-content:space-between; gap:6px;">
              <span style="font-size:11px; color:#7dd3fc; font-weight:600;">🧪 同图同种基准封面体检</span>
              <span data-role="bench-status-pill" style="font-size:10.5px; color:#94a3b8;">未检测</span>
            </div>
            <div style="font-size:10.5px; color:#94a3b8; line-height:1.35;">
              用当前画布工作流以固定提示词+固定种子为每款本地风格 LoRA 跑 1 张同构图样图，彻底消除官方封面题材偏差（断点续跑、不改原画布）。
            </div>
            <div class="rsl-btn-row" style="gap:4px;">
              <button type="button" class="rsl-btn rsl-btn-sm" style="flex:1; border-color:rgba(56,189,248,0.45); color:#bae6fd;" data-act="bench-run" data-role="bench-run-btn">▶ 生成缺失基准封面</button>
              <button type="button" class="rsl-btn rsl-btn-sm rsl-hidden" data-act="bench-stop" data-role="bench-stop-btn" style="color:#fda4af;">⏹ 停止</button>
              <button type="button" class="rsl-btn rsl-btn-sm" data-act="bench-clear" title="清空当前档案基准封面">🗑️</button>
            </div>
            <div data-role="bench-msg" class="rsl-toast rsl-toast-info rsl-hidden" style="padding:4px 6px; font-size:10.5px;"></div>
          </div>
          <div class="rsl-field">
            <label>本地档案名（留空按当前底模自动隔离防串库）</label>
            <input class="rsl-input" data-in="profile_name" value="" placeholder="留空自动隔离（Krea 2 用默认档案）" />
          </div>
          <div class="rsl-grid2">
            <div class="rsl-field">
              <label>最多推荐数（上限）</label>
              <input type="number" class="rsl-input" data-in="max_loras" value="8" min="1" max="8" />
            </div>
            <div class="rsl-field">
              <label>总权重上限 / 单款上限</label>
              <div style="display:flex; gap:4px;">
                <input type="number" class="rsl-input" data-in="max_total_weight" value="3.50" min="0.3" max="5.0" step="0.1" title="总权重安全上限" />
                <input type="number" class="rsl-input" data-in="max_single_weight" value="1.00" min="0.2" max="1.5" step="0.05" title="单款安全上限" />
              </div>
            </div>
          </div>
          <label class="rsl-check-row">
            <input type="checkbox" data-in="read_png_metadata" />
            <span>优先读取 ComfyUI PNG 原图元数据</span>
          </label>
          <div class="rsl-grid2">
            <div class="rsl-field">
              <label>屏蔽关键词</label>
              <input class="rsl-input" data-in="exclude_loras" placeholder="如：Dino, wet" />
            </div>
            <div class="rsl-field">
              <label>免VLM搜C站词（可选）</label>
              <input class="rsl-input" data-in="manual_query" placeholder="如：watercolor" />
            </div>
          </div>
        </div>
      </details>

      <div class="rsl-toggles">
        <label class="rsl-check-row" style="font-size:11.5px;" title="识画风 + 认角色 + 净化反推词三线并发一次出齐，大幅减少等待时间">
          <input type="checkbox" data-in="concurrent_reverse" checked />
          <span style="color:#7dd3fc;">⚡ 并发反推净化词</span>
        </label>
        <label class="rsl-check-row" style="font-size:11.5px;" title="解析完成后自动把 LoRA + 净化提示词 + 画幅直接写入画布">
          <input type="checkbox" data-in="auto_write_after_match" />
          <span>解析完自动写画布</span>
        </label>
      </div>

      <div class="rsl-btn-row" style="gap:5px;">
        <button class="rsl-btn rsl-btn-primary" style="flex:1;" data-act="match" data-role="match-btn">✨ 一键解析画风 · 角色 · 提示词</button>
        <button class="rsl-btn rsl-btn-sm rsl-hidden" data-act="match-force" data-role="match-force-btn" title="跳过同图本地缓存，重新联网调用视觉模型计算" style="white-space:nowrap; padding:8px 9px;">🔄 重算</button>
      </div>

      <!-- Collapsible Multi-Image Decoupled Director Studio (Director Mode) -->
      <details class="rsl-details" data-role="director-details" data-director-only="1" style="margin-top:2px;">
        <summary style="color:#c4b5fd; font-weight:600;">🎭 多图解耦导演台（图 A 画风 + 图 B 构图动作 + 图 C 角色）</summary>
        <div style="display:flex; flex-direction:column; gap:7px; margin-top:7px;">
          <div style="font-size:11px; color:#94a3b8; line-height:1.4;">
            上方主图固定作 <b>🎨 图 A（只抽画风/光影）</b>；下方可按需放入 <b>图 B（只抽构图姿态）</b> 与 <b>图 C（只抽角色外观）</b>，跨图混搭原创不串戏：
          </div>
          <div class="rsl-mini-drop-grid">
            <div class="rsl-mini-drop" data-role="dir-b-drop" tabindex="0" title="点击、拖入或选中后 Ctrl+V 粘贴构图/姿态参考图">
              <input type="file" accept="image/*" data-role="dir-b-input" class="rsl-hidden" />
              <div data-role="dir-b-hint" style="font-size:11px; color:#94a3b8;">
                <b style="color:#93c5fd;">🎬 图 B · 构图/姿态</b><br/><span style="font-size:10px; color:#64748b;">点击/拖入/粘贴</span>
              </div>
              <img data-role="dir-b-img" class="rsl-hidden" />
              <button type="button" class="rsl-mini-clear rsl-hidden" data-act="dir-clear-b" title="清除图 B">✕</button>
            </div>
            <div class="rsl-mini-drop" data-role="dir-c-drop" tabindex="0" title="点击、拖入或选中后 Ctrl+V 粘贴角色参考图（可选；留空则沿用下方已选角色）">
              <input type="file" accept="image/*" data-role="dir-c-input" class="rsl-hidden" />
              <div data-role="dir-c-hint" style="font-size:11px; color:#94a3b8;">
                <b style="color:#f9a8d4;">👤 图 C · 角色（可选）</b><br/><span style="font-size:10px; color:#64748b;">留空沿用下方角色</span>
              </div>
              <img data-role="dir-c-img" class="rsl-hidden" />
              <button type="button" class="rsl-mini-clear rsl-hidden" data-act="dir-clear-c" title="清除图 C">✕</button>
            </div>
          </div>
          <label class="rsl-check-row" style="font-size:11px; color:#cbd5e1;">
            <input type="checkbox" data-in="dir_keep_outfit" checked />
            <span>保留图 C 原作服装（取消勾选则仅锁定图 C 脸/发/瞳特征，自由换装）</span>
          </label>
          <input class="rsl-input" data-in="dir_note" placeholder="导演补充指令（可选）：如「背景换霓虹雨夜、表情改微笑」" />
          <div class="rsl-btn-row" style="gap:5px;">
            <button class="rsl-btn rsl-btn-primary rsl-btn-sm" style="flex:1; padding:6px 8px;" data-act="director-run-all">🎭 导演台一键合片（LoRA+提示词）</button>
            <button class="rsl-btn rsl-btn-sm" data-act="director-prompt-only" title="不重算 LoRA，仅极速合成多图解耦提示词">✍️ 仅合提示词</button>
          </div>
          <div data-role="director-plan-box" class="rsl-toast rsl-toast-info rsl-hidden" style="border-color:rgba(167,139,250,0.45); background:rgba(76,29,149,0.22); color:#ede9fe;"></div>
        </div>
      </details>
    </div>

    <!-- Visual Aspect Ratio & Canvas Resolution Card (Real ComfyUI Latent Node Sync) -->
    <div class="rsl-card" data-role="aspect-card">
      <div class="rsl-card-head">
        <span class="rsl-card-title" style="color:#a5b4fc;">📐 画面比例 · 画布联动</span>
        <div class="rsl-tier-group" data-role="ar-tier-group">
          <button type="button" class="rsl-tier-btn active" data-act="ar-tier" data-tier="1k" title="约 100 万像素（Krea 2 / SDXL / IL 推荐初采尺寸）">1K标准</button>
          <button type="button" class="rsl-tier-btn" data-act="ar-tier" data-tier="1.5k" title="约 160 万像素（Flux / MOSS / Qwen 高清直出）">1.5K精绘</button>
          <button type="button" class="rsl-tier-btn" data-act="ar-tier" data-tier="sd15" title="512 基准尺寸（SD 1.5）">SD1.5</button>
        </div>
      </div>

      <div class="rsl-ar-grid" data-role="ar-grid"></div>

      <div class="rsl-ar-dimbar">
        <span style="font-size:11px; color:#94a3b8;">宽</span>
        <input type="number" class="rsl-input" data-in="ar_width" value="832" min="256" max="4096" step="16" />
        <button type="button" class="rsl-btn rsl-btn-sm" data-act="ar-swap" title="横竖一键互换" style="padding:2px 6px;">⇄</button>
        <span style="font-size:11px; color:#94a3b8;">高</span>
        <input type="number" class="rsl-input" data-in="ar_height" value="1248" min="256" max="4096" step="16" />
        <button type="button" class="rsl-btn rsl-btn-sm" data-act="ar-read-canvas" title="读取当前画布分辨率节点" style="margin-left:auto;">📥 读</button>
        <button type="button" class="rsl-btn rsl-btn-sm" data-act="ar-apply-canvas" title="立即写入画布 Latent 分辨率节点" style="border-color:rgba(52,211,153,0.45); color:#6ee7b7;">⚡ 写入</button>
      </div>

      <div class="rsl-ar-canvas-bar">
        <label class="rsl-check-row" style="font-size:11px; color:#94a3b8;">
          <input type="checkbox" data-in="ar_auto_sync" checked />
          <span>点选即同步画布宽高</span>
        </label>
        <span data-role="ar-canvas-node" style="font-size:10.5px; color:#64748b; text-align:right; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; max-width:56%;">检测画布节点...</span>
      </div>
      <div data-role="ar-msg" class="rsl-toast rsl-toast-info rsl-hidden" style="padding:5px 8px; font-size:11px;"></div>
    </div>

    <div data-role="main-msg" class="rsl-toast rsl-toast-info rsl-hidden"></div>
    <div data-role="token-bar" data-director-only="1" class="rsl-token-bar rsl-hidden"></div>

    <!-- 6-Dimension Visual Breakdown (Shown after recognition) -->
    <details class="rsl-card rsl-details rsl-hidden" data-role="analysis-card" open>
      <summary style="color:#a5b4fc; font-weight:700; font-size:12.5px;">🔎 六维视觉画风拆解</summary>
      <div data-role="analysis-body" style="display:flex; flex-direction:column; gap:4px; font-size:11.5px; line-height:1.45; color:#cbd5e1; margin-top:4px;"></div>
    </details>

    <!-- NAI (NovelAI V4/V4.5) Direct Artist String & Tag Recipe Card -->
    <div class="rsl-card rsl-hidden" data-role="nai-card" style="border-color:rgba(168,85,247,0.55);">
      <div class="rsl-card-head">
        <span class="rsl-card-title" style="color:#d8b4fe;">✨ NAI 专属画师串与风格配方</span>
        <span class="rsl-pill rsl-pill-ok">免本地 LoRA</span>
      </div>
      <div class="rsl-field">
        <label>画师串（Artist Blend）</label>
        <div data-role="nai-artist-box" style="background:#0d121d; border:1px solid #312e81; border-radius:6px; padding:7px 8px; font-size:11.5px; color:#e9d5ff; word-break:break-word; user-select:all;"></div>
      </div>
      <div data-role="nai-breakdown" style="display:flex; flex-direction:column; gap:3px; font-size:11px; color:#cbd5e1;"></div>
      <div class="rsl-field">
        <label>画风 / 光影 / 构图 Danbooru 标签</label>
        <div data-role="nai-style-box" style="background:#0d121d; border:1px solid #25324a; border-radius:6px; padding:7px 8px; font-size:11.5px; color:#93c5fd; word-break:break-word; user-select:all;"></div>
      </div>
      <div class="rsl-field">
        <label>负面词建议（Undesired Content）</label>
        <div data-role="nai-neg-box" style="background:#0d121d; border:1px solid #3f2233; border-radius:6px; padding:6px 8px; font-size:11px; color:#fda4af; word-break:break-word; user-select:all;"></div>
      </div>
      <div class="rsl-btn-row" style="gap:5px;">
        <button class="rsl-btn rsl-btn-accent rsl-btn-sm" style="flex:1;" data-act="nai-copy-full">📋 复制完整 NAI 正面串</button>
        <button class="rsl-btn rsl-btn-sm" data-act="nai-to-pw" title="填入下方提示词工坊继续微调">✍️ 送入工坊</button>
      </div>
      <div class="rsl-btn-row" style="gap:5px;">
        <button class="rsl-btn rsl-btn-sm" style="flex:1;" data-act="nai-copy-artists">复制画师串</button>
        <button class="rsl-btn rsl-btn-sm" style="flex:1;" data-act="nai-copy-neg">复制负面词</button>
      </div>
    </div>

    <!-- Character Card: Local LoRA -> Built-in Krea2 Native-Strong -> Civitai Direct Download -->
    <div class="rsl-card" data-role="character-card">
      <div class="rsl-card-head">
        <span class="rsl-card-title" style="color:#f472b6;">👤 角色（本地 / 内置强识别 / C 站直链）</span>
        <span class="rsl-pill rsl-pill-slot" data-role="char-badge">内置速选</span>
      </div>
      <div data-role="character-list" style="display:flex; flex-direction:column; gap:6px;"></div>
      <div style="display:flex; gap:6px;">
        <input class="rsl-input" data-in="char_manual_query" placeholder="搜角色：本地优先 → 内置免LoRA → 无则直出C站下载" />
        <button class="rsl-btn rsl-btn-sm" data-act="char-lookup" style="white-space:nowrap;">🔍 查找</button>
      </div>
      <details class="rsl-details" data-role="builtin-picker-details">
        <summary data-role="builtin-picker-summary">浏览内置角色库（高度还原 / 中度还原 · 其余直出 C 站）</summary>
        <div style="display:flex; flex-direction:column; gap:5px; margin-top:6px;">
          <div style="display:flex; align-items:center; justify-content:space-between; gap:5px; flex-wrap:wrap;">
            <div class="rsl-chip-bar" data-role="builtin-fidelity-bar" style="flex:1;"></div>
            <div class="rsl-btn-row" style="gap:4px;">
              <button type="button" class="rsl-btn rsl-btn-sm" data-act="extlib-import-btn" title="导入自定义 JSON 或 CSV 外置角色/服装词库（内置 136 角色始终保持最高优先级精品档）" style="border-color:rgba(167,139,250,0.45); color:#ddd6fe;">📥 导入词库</button>
              <input type="file" accept=".json,.csv" data-role="extlib-file-input" class="rsl-hidden" />
              <button type="button" class="rsl-btn rsl-btn-sm" data-act="open-gallery-chars" style="border-color:rgba(52,211,153,0.48); color:#a7f3d0; white-space:nowrap;" title="打开大屏分界面浏览全部角色并搭配走廊画风">🖥️ 大屏选角</button>
            </div>
          </div>
          <input class="rsl-input" data-in="builtin_char_filter" placeholder="筛选角色名 / 作品（含外置词库，如：芙宁娜 / 阿蕾奇诺 / 2B / 原神）" />
          <div class="rsl-chip-bar" data-role="builtin-franchise-bar"></div>
          <div class="rsl-char-grid" data-role="builtin-char-grid"></div>
        </div>
      </details>

      <!-- v1.8.1 Unlimited Broad-Vibe Fashion Gacha (Above & Beyond the 45 Static Presets!) -->
      <div style="display:flex; flex-direction:column; gap:5px; padding-top:6px; border-top:1px solid #1e293b;">
        <div style="display:flex; align-items:center; justify-content:space-between; gap:4px;">
          <span style="font-size:11px; color:#f472b6; font-weight:700;">🎲 穿搭大类 · 无上限灵感抽卡</span>
          <span style="font-size:10px; color:#94a3b8;">选大类 → API 无限原创 / 离线万种组合</span>
        </div>
        <div class="rsl-chip-bar" data-role="vibe-theme-bar" style="margin:0;"></div>
        <div style="display:flex; gap:5px;">
          <input class="rsl-input" data-in="outfit_vibe_hint" style="flex:1; padding:3px 7px; font-size:11px;" placeholder="可选灵感词（如：雨天约会 / 软萌 / 露肩 / 冬日）" />
          <button type="button" class="rsl-btn rsl-btn-sm" data-act="generate-unlimited-outfit" data-role="outfit-gacha-btn" style="border-color:rgba(244,114,182,0.58); background:rgba(236,72,153,0.18); color:#fbcfe8; font-weight:600; white-space:nowrap;">🎲 无限抽卡</button>
        </div>
        <div data-role="outfit-gacha-result" class="rsl-hidden" style="background:#171122; border:1px solid rgba(244,114,182,0.45); border-radius:7px; padding:6px 8px; display:flex; flex-direction:column; gap:4px; font-size:11px;"></div>
        <details class="rsl-details">
          <summary style="font-size:11px; color:#94a3b8;">或从 45 套固定换装预设库精挑</summary>
          <div style="display:flex; align-items:center; gap:5px; margin-top:5px;">
            <select class="rsl-select" data-in="outfit_preset_select" style="flex:1; padding:3px 6px; font-size:11px;">
              <option value="">不换装（保持原设）</option>
            </select>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="apply-outfit-to-pw" title="将所选固定预设写入提示词工坊，并自动开启「服装让位」" style="white-space:nowrap;">套用</button>
          </div>
        </details>
      </div>
    </div>

    <!-- Local Matched Style LoRAs Card -->
    <div class="rsl-card rsl-hidden" data-role="results-card">
      <div class="rsl-card-head">
        <span class="rsl-card-title">🎨 推荐画风 LoRA</span>
        <span class="rsl-pill rsl-pill-ok" data-role="fit-badge"></span>
      </div>
      <div data-role="matches-list" style="display:flex; flex-direction:column; gap:6px;"></div>
      <label class="rsl-check-row" style="font-size:11.5px; color:#94a3b8;">
        <input type="checkbox" data-in="replace_style_slots" checked />
        <span>写入时关闭旧风格（自动保留角色与工具 LoRA）</span>
      </label>
      <div class="rsl-btn-row">
        <button class="rsl-btn" style="flex:1;" data-act="apply-canvas">⚡ 仅写入 LoRA</button>
        <button class="rsl-btn" data-act="save-recipe-memory" title="把当前参考图 + 满意的 LoRA 权重存入 Few-Shot 实战记忆库，以后识同类画风越来越准！">⭐ 记住配方</button>
        <button class="rsl-btn" data-act="copy-triggers">📋 复制词</button>
      </div>
    </div>

    <!-- Civitai / Multi-Platform Online Recommendations Leaderboard (Only shown when needed) -->
    <div class="rsl-card rsl-hidden" data-role="civitai-card">
      <span class="rsl-card-title" style="color:#fcd34d;" data-role="civitai-title">🏆 在线画风推荐榜单</span>
      <div data-role="civitai-verdict" class="rsl-civ-verdict rsl-hidden"></div>
      <div data-role="civitai-note" style="font-size:11px; color:#94a3b8; white-space:pre-wrap;"></div>
      <div data-role="civitai-list" style="display:flex; flex-direction:column; gap:6px;"></div>
      <div data-role="civitai-links" class="rsl-btn-row" style="gap:5px;"></div>
    </div>

    <!-- Minimalist Unified Prompt Workbench -->
    <div class="rsl-card" data-role="prompt-workbench">
      <div class="rsl-card-head">
        <span class="rsl-card-title" style="color:#38bdf8;">✍️ 提示词工坊</span>
        <div class="rsl-btn-row" style="gap:4px;">
          <select class="rsl-select" data-pw="style_mode" style="width:auto; padding:2px 6px; font-size:11px;">
            <option value="natural_en">自然英文</option>
            <option value="natural_zh">中文自然语言</option>
            <option value="moss_tags">MOSS 结构标签</option>
            <option value="nai_artist">NAI 画师串+标签</option>
            <option value="danbooru_tags">Danbooru标签</option>
          </select>
          <button class="rsl-btn rsl-btn-sm" data-act="pw-read-canvas" title="读取画布正面提示词">📥 读画布</button>
          <button class="rsl-btn rsl-btn-sm" data-act="pw-add-triggers" title="插入已选 LoRA 触发词或 NAI 画师串">+触发词</button>
        </div>
      </div>

      <div class="rsl-btn-row">
        <button class="rsl-btn" style="flex:1;" data-act="pw-reverse-full">🖼️ 反推全图</button>
        <button class="rsl-btn" style="flex:1;" data-act="pw-reverse-style">🎨 仅反推画风</button>
      </div>

      <!-- P0 Anti-Conflict Purifier & Framing Alignment Switches -->
      <div style="display:flex; flex-wrap:wrap; gap:8px; padding:4px 6px; background:#0d1320; border:1px solid #202d42; border-radius:6px; font-size:11px; color:#cbd5e1;">
        <label class="rsl-check-row" style="font-size:11px;" title="挂载画风 LoRA 时自动剥离 anime illustration / watercolor / cel shading 等媒介词，把画风渲染权完全交还给 LoRA（自动保护触发词）">
          <input type="checkbox" data-pw="lora_first_purify" checked />
          <span>LoRA优先·去媒介词</span>
        </label>
        <label class="rsl-check-row" style="font-size:11px;" title="启用角色 LoRA 或换装时自动剥离参考图里的原图服装描述，防止串色打架">
          <input type="checkbox" data-pw="strip_outfit" />
          <span>服装让位</span>
        </label>
        <label class="rsl-check-row" style="font-size:11px;" title="根据当前画幅与所选景别，首句锁死景别并省略画外肢体描述，降低肢体崩坏率">
          <input type="checkbox" data-pw="align_framing" checked />
          <span>锁画幅景别</span>
        </label>
      </div>

      <textarea class="rsl-textarea" data-pw="editor" placeholder="输入画面想法，或点上方「反推全图 / 仅反推画风」..."></textarea>

      <!-- Visual Shot / Framing / Clean-Text Quick Chips -->
      <div class="rsl-chip-bar" data-role="framing-chips-bar" style="margin:0;"></div>

      <input class="rsl-input" data-pw="instruction" placeholder="微调指令（可选）：如「改成雨夜霓虹」「保留构图换人」" />

      <div class="rsl-btn-row" style="gap:4px;">
        <button class="rsl-btn rsl-btn-sm" style="flex:1;" data-act="pw-enhance">✨ 扩写</button>
        <button class="rsl-btn rsl-btn-sm" style="flex:1;" data-act="pw-fuse-ref">🎭 融合画风</button>
        <button class="rsl-btn rsl-btn-sm" data-act="pw-translate">🌐 英译</button>
        <button class="rsl-btn rsl-btn-sm" data-act="pw-concise">✂️ 精简</button>
      </div>

      <div data-role="pw-msg" class="rsl-toast rsl-toast-info rsl-hidden"></div>

      <div class="rsl-btn-row">
        <button class="rsl-btn rsl-btn-accent" style="flex:1;" data-act="pw-apply-all">🚀 全套一键写入（LoRA + 提示词 + 画幅）</button>
        <button class="rsl-btn rsl-btn-sm" data-act="undo-canvas-write" data-role="sidebar-undo-btn" title="撤销上一次画布一键写入（还原 LoRA、正负面词与画幅）" disabled>↩ 撤销</button>
        <button class="rsl-btn rsl-btn-sm" data-act="toggle-history" data-role="sidebar-history-btn" title="展开最近 15 步配方历史快照栈，随时一键回溯任意历史版本">📜 历史</button>
        <button class="rsl-btn rsl-btn-sm" data-act="pw-write-canvas" title="仅写入画布提示词">写词</button>
        <button class="rsl-btn rsl-btn-sm" data-act="pw-copy" title="复制提示词">复制</button>
      </div>
      <div data-role="history-drawer" class="rsl-history-drawer rsl-hidden"></div>
    </div>

    <!-- Collapsible Visual Diff QA & Auto-Refinement Loop (Director Mode) -->
    <details class="rsl-card rsl-details" data-role="refine-card" data-director-only="1">
      <summary style="color:#6ee7b7; font-weight:700; font-size:12.5px;">🔬 成图质检 · 全自动闭环 & C 站补差对比（90% → 98%+）</summary>
      <div style="display:flex; flex-direction:column; gap:7px; margin-top:7px;">
        <div style="font-size:11px; color:#94a3b8; line-height:1.4;">
          支持手动抓图质检，或直接点 <b>「🤖 全自动闭环出图」</b>（自动出初图 → 48% 特写找茬 + C 站补差对比 → 写入正负面词与权重 → 锁种复跑精修图 → 左右滑动对比）。
        </div>
        <div class="rsl-btn-row" style="gap:5px;">
          <button class="rsl-btn rsl-btn-sm" style="flex:1; border-color:rgba(52,211,153,0.5); color:#6ee7b7;" data-act="refine-grab-latest">📸 一键抓取刚生成的最新成图</button>
          <button class="rsl-btn rsl-btn-sm" data-act="refine-clear-gen" title="清空已抓取的成图">清空</button>
        </div>
        <div class="rsl-mini-drop-grid">
          <div class="rsl-mini-drop" style="cursor:default; border-style:solid; border-color:#243249;">
            <div data-role="refine-ref-hint" style="font-size:10.5px; color:#64748b;">目标参考图<br/>（自动同步上方）</div>
            <img data-role="refine-ref-img" class="rsl-hidden" />
          </div>
          <div class="rsl-mini-drop" data-role="refine-gen-drop" tabindex="0" title="点击、拖入或粘贴刚生成的成图">
            <input type="file" accept="image/*" data-role="refine-gen-input" class="rsl-hidden" />
            <div data-role="refine-gen-hint" style="font-size:10.5px; color:#94a3b8;">
              <b style="color:#fde68a;">🖼️ 刚生成成图</b><br/><span style="font-size:10px; color:#64748b;">点上方抓取或拖入</span>
            </div>
            <img data-role="refine-gen-img" class="rsl-hidden" />
          </div>
        </div>
        <input class="rsl-input" data-in="refine_feedback" placeholder="可选吐槽（优先修复）：如「逆光不够炸、脸色偏灰、线稿偏粗」" />
        <label class="rsl-check-row" style="font-size:11px; color:#93c5fd;">
          <input type="checkbox" data-in="refine_search_civitai" checked />
          <span>🌐 本地 LoRA 不足补齐差距时，同步搜 C 站做视觉对比排榜推荐</span>
        </label>
        <div class="rsl-btn-row" style="gap:5px;">
          <button class="rsl-btn rsl-btn-primary" style="flex:1;" data-act="refine-run">🔬 开始视觉质检 & 补差对比</button>
        </div>
        <div class="rsl-btn-row" style="gap:5px;">
          <button class="rsl-btn rsl-btn-accent rsl-btn-sm" style="flex:1; padding:7px 9px;" data-act="refine-auto-loop" data-role="auto-refine-btn" title="自动跑初图 → 视觉找茬微调权重与正负面词 → 锁种复跑精修图（最多 2 轮，达 ≥90 分即止）">🤖 全自动闭环出图（初图→精修→对比 · 最多2轮）</button>
          <button class="rsl-btn rsl-btn-sm rsl-btn-danger rsl-hidden" data-act="refine-auto-stop" data-role="auto-refine-stop-btn">⏹ 停止</button>
        </div>
        <div data-role="refine-msg" class="rsl-toast rsl-toast-info rsl-hidden"></div>

        <!-- Before / After Comparison Slider (Auto-Refine Loop) -->
        <div data-role="refine-compare-box" class="rsl-hidden" style="display:flex; flex-direction:column; gap:5px; border-top:1px solid #243044; padding-top:7px;">
          <div class="rsl-card-head">
            <span class="rsl-card-title" style="font-size:11.5px; color:#7dd3fc;">↔️ 初图 vs 精修图滑动对比</span>
            <span class="rsl-pill rsl-pill-ok" data-role="refine-compare-score">提升对比</span>
          </div>
          <div class="rsl-compare-wrap" data-role="compare-wrap">
            <img data-role="compare-before-img" alt="Before" />
            <img data-role="compare-after-img" class="rsl-compare-after" alt="After" />
            <div class="rsl-compare-divider" data-role="compare-divider"></div>
            <span class="rsl-compare-lbl" style="left:6px; color:#fde68a;">左：初图</span>
            <span class="rsl-compare-lbl" style="right:6px; color:#6ee7b7;">右：精修图</span>
          </div>
          <input type="range" min="0" max="100" value="50" data-in="compare_slider" style="width:100%; accent-color:#38bdf8;" />
        </div>

        <div data-role="refine-result" class="rsl-hidden" style="display:flex; flex-direction:column; gap:6px; border-top:1px solid #243044; padding-top:7px;">
          <div class="rsl-card-head">
            <span class="rsl-card-title" style="font-size:12px; color:#fde68a;">📊 视觉差距诊断与精修补丁</span>
            <span class="rsl-pill rsl-pill-warn" data-role="refine-score-pill">相似度 --</span>
          </div>
          <div data-role="refine-verdict" style="font-size:11.5px; color:#e2e8f0; line-height:1.45;"></div>
          <div data-role="refine-diffs" style="display:flex; flex-direction:column; gap:4px;"></div>
          <div data-role="refine-adjs" style="display:flex; flex-direction:column; gap:4px;"></div>
          <div data-role="refine-patches" style="font-size:11px; color:#93c5fd; line-height:1.45; background:#0d1423; border:1px solid #1e3354; border-radius:6px; padding:6px 8px;"></div>
          <div data-role="refine-civitai-box" class="rsl-hidden" style="display:flex; flex-direction:column; gap:5px; background:#141322; border:1px solid rgba(251,191,36,0.42); border-radius:8px; padding:7px;"></div>
          <label class="rsl-check-row" style="font-size:11px; color:#cbd5e1;">
            <input type="checkbox" data-in="refine_lock_seed" checked />
            <span>🔒 应用精修时同步锁定画布随机种子（保持构图不变，专注对比画风提升）</span>
          </label>
          <div class="rsl-btn-row" style="gap:5px;">
            <button class="rsl-btn rsl-btn-accent" style="flex:1;" data-act="refine-apply">⚡ 一键应用精修方案（权重 + 正负面词 + 写画布）</button>
            <button class="rsl-btn rsl-btn-sm" data-act="save-refine-memory" title="将精修满意的最终 LoRA 权重存入 Few-Shot 记忆库，越用越准！">🧠 记住精修</button>
          </div>
        </div>
      </div>
    </details>

    <!-- Speed-Mode Quick Discovery Dock (So novices can spot & jump directly into QA / Director Studio / Self-Check) -->
    <div class="rsl-quick-dock" data-speed-only="1">
      <div style="display:flex; align-items:center; justify-content:space-between; gap:6px;">
        <span style="font-size:11px; color:#93c5fd; font-weight:700;">🧭 进阶导演工具（点击一键展开）</span>
        <span style="font-size:10px; color:#64748b;">当前为极速模式</span>
      </div>
      <div class="rsl-btn-row" style="gap:5px;">
        <button type="button" class="rsl-btn rsl-btn-sm" style="flex:1; border-color:rgba(52,211,153,0.45); color:#6ee7b7;" data-act="jump-director-refine" title="切换到导演模式并直接展开「成图质检 · 全自动闭环 & C 站补差对比」">🔬 成图质检 ▾</button>
        <button type="button" class="rsl-btn rsl-btn-sm" style="flex:1; border-color:rgba(167,139,250,0.45); color:#c4b5fd;" data-act="jump-director-studio" title="切换到导演模式并直接展开「多图解耦导演台（图 A 画风 + 图 B 构图 + 图 C 角色）」">🎭 多图导演台 ▾</button>
        <button type="button" class="rsl-btn rsl-btn-sm" data-act="run-self-check" title="一键体检本地 LoRA 目录 / 视觉 API / C 站代理 / 当前画布目标节点">🩺 环境自检</button>
      </div>
    </div>
  `;

  container.appendChild(root);

  const $ = (sel) => root.querySelector(sel);

  function showToast(role, text, kind = "info") {
    const el = $(`[data-role="${role}"]`);
    if (!el) return;
    el.className = `rsl-toast rsl-toast-${kind}`;
    el.textContent = text;
    el.classList.remove("rsl-hidden");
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

  function saveAspectPrefs() {
    try {
      localStorage.setItem("rsl_ar_tier", state.arTier);
      localStorage.setItem("rsl_ar_w", String(state.arWidth));
      localStorage.setItem("rsl_ar_h", String(state.arHeight));
      localStorage.setItem("rsl_ar_auto_sync", state.arAutoSync ? "1" : "0");
    } catch {}
  }

  function updateCanvasResolutionBadge() {
    const el = $('[data-role="ar-canvas-node"]');
    if (!el) return;
    const found = findPrimaryResolutionTarget();
    if (found.ok) {
      const cw = Math.round(Number(found.wTarget.widget.value) || 0);
      const ch = Math.round(Number(found.hTarget.widget.value) || 0);
      const name = found.node.title || found.node.type;
      el.style.color = "#6ee7b7";
      el.textContent = `🟢 ${name} (${cw}×${ch})`;
      el.title = `已检测到画布分辨率节点：${name} (${found.node.type})，当前 ${cw}×${ch}`;
    } else {
      el.style.color = "#94a3b8";
      el.textContent = "⚪ 未检测到分辨率节点";
      el.title = found.message || "打开含 EmptyLatentImage 的工作流后自动联动";
    }
  }

  function renderAspectRatioGrid() {
    const grid = $('[data-role="ar-grid"]');
    if (!grid) return;
    grid.innerHTML = ASPECT_RATIO_PRESETS.map((p) => {
      const [w, h] = p.sizes[state.arTier] || p.sizes["1k"];
      const active = state.arId === p.id;
      const scale = Math.min(24 / p.rw, 20 / p.rh);
      const fw = Math.max(8, Math.round(p.rw * scale));
      const fh = Math.max(7, Math.round(p.rh * scale));
      return `
        <button type="button" class="rsl-ar-tile ${active ? "active" : ""}" data-act="ar-pick" data-arid="${p.id}" title="${p.label} ${p.tag}（${w}×${h}）">
          <div class="rsl-ar-frame-wrap">
            <div class="rsl-ar-frame" style="width:${fw}px; height:${fh}px;"></div>
          </div>
          <div class="rsl-ar-label">${p.label} <span style="font-weight:400; font-size:10px; opacity:0.85;">${p.tag}</span></div>
          <div class="rsl-ar-sub">${w}×${h}</div>
        </button>
      `;
    }).join("");

    root.querySelectorAll('[data-act="ar-tier"]').forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-tier") === state.arTier);
    });

    const wIn = $('[data-in="ar_width"]');
    const hIn = $('[data-in="ar_height"]');
    if (wIn) wIn.value = String(state.arWidth);
    if (hIn) hIn.value = String(state.arHeight);
    const syncCb = $('[data-in="ar_auto_sync"]');
    if (syncCb) syncCb.checked = state.arAutoSync;

    const topPill = $('[data-role="ar-top-pill"]');
    if (topPill) {
      const ratioTxt = state.arId && state.arId !== "custom" ? `${state.arId} · ` : "";
      topPill.textContent = `📐 ${ratioTxt}${state.arWidth}×${state.arHeight}`;
    }
    updateCanvasResolutionBadge();
  }

  function setAspectDimensions(w, h, arId = "", syncNow = false, silentNoCanvas = false) {
    const cw = Math.max(256, Math.min(4096, Math.round((Number(w) || 1024) / 8) * 8));
    const ch = Math.max(256, Math.min(4096, Math.round((Number(h) || 1024) / 8) * 8));
    state.arWidth = cw;
    state.arHeight = ch;
    if (arId) {
      state.arId = arId;
    } else {
      const cl = findClosestRatioPreset(cw, ch);
      state.arId = cl.exactish ? cl.preset.id : "custom";
    }
    saveAspectPrefs();
    renderAspectRatioGrid();

    if (syncNow) {
      const r = applyResolutionToCanvas(cw, ch);
      updateCanvasResolutionBadge();
      if (r.ok) {
        showToast("ar-msg", r.message, "ok");
      } else if (!silentNoCanvas) {
        showToast("ar-msg", r.message, "info");
      }
    }
  }

  function renderCoveragePolicyUI(livePolicy = null) {
    const isAuto = state.covMode !== "manual";
    root.querySelectorAll('[data-act="cov-mode"]').forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-cmode") === (isAuto ? "auto" : "manual"));
    });
    const autoHint = $('[data-role="cov-auto-hint"]');
    const manualBox = $('[data-role="cov-manual-box"]');
    if (autoHint) {
      autoHint.classList.toggle("rsl-hidden", !isAuto);
      if (isAuto && livePolicy && livePolicy.reason) {
        autoHint.style.color = livePolicy.passed ? "#6ee7b7" : "#fcd34d";
        autoHint.textContent = `🤖 ${livePolicy.reason}`;
      } else if (isAuto && !livePolicy) {
        autoHint.style.color = "#94a3b8";
        autoHint.textContent = "🤖 智能动态评估：按库容、多层命中与画风缺口自动升降（50%–85%），不因死卡 60% 错过更优模型";
      }
    }
    if (manualBox) {
      manualBox.classList.toggle("rsl-hidden", isAuto);
      const sl = $('[data-in="cov_threshold"]');
      const vl = $('[data-role="cov-threshold-val"]');
      if (sl) sl.value = String(state.covThreshold);
      if (vl) vl.textContent = `${state.covThreshold}%`;
      manualBox.querySelectorAll('[data-act="cov-preset"]').forEach((p) => {
        p.classList.toggle("on", Number(p.getAttribute("data-cval")) === state.covThreshold);
      });
    }
  }

  function saveCoveragePolicyPrefs() {
    try {
      localStorage.setItem("rsl_cov_mode", state.covMode);
      localStorage.setItem("rsl_cov_threshold", String(state.covThreshold));
    } catch {}
  }

  function renderFramingChips() {
    const bar = $('[data-role="framing-chips-bar"]');
    if (!bar) return;
    bar.innerHTML = QUICK_FRAMING_CHIPS.map((c) => {
      const on = state.activeFramingIds.includes(c.id);
      return `<button type="button" class="rsl-shot-chip ${on ? "on" : ""}" data-act="toggle-framing" data-fid="${c.id}" title="${escapeHtml(c.promptHint)}">${c.label}</button>`;
    }).join("");
  }

  function buildCombinedPromptInstruction() {
    const manual = ($('[data-pw="instruction"]')?.value || "").trim();
    const chipHints = QUICK_FRAMING_CHIPS
      .filter((c) => state.activeFramingIds.includes(c.id))
      .map((c) => c.promptHint);
    return [manual, ...chipHints].filter(Boolean).join("; ");
  }

  function getActiveFramingHint() {
    const shotIds = new Set(["closeup", "halfbody", "fullbody", "highangle", "lowangle", "cinematic"]);
    return QUICK_FRAMING_CHIPS
      .filter((c) => shotIds.has(c.id) && state.activeFramingIds.includes(c.id))
      .map((c) => c.promptHint)
      .join(", ");
  }

  function computePromptGuardOptions(bmInfo) {
    const isNai = bmInfo?.mode === "nai_prompt";
    const hasActiveStyleLoras = state.editedMatches.some((m) => m.checked);
    const loraFirstChk = $('[data-pw="lora_first_purify"]')?.checked ?? true;
    const loraFirstPurify = Boolean(loraFirstChk && !isNai && (hasActiveStyleLoras || state.lastResult?.matches?.length > 0));
    const hasLocalCharLora = state.editedCharMatches.some((c) => c.checked && c.rel_path);
    const hasSwapOutfitBuiltin = state.editedBuiltinChars.some((b) => b.checked && !b.includeOutfit);
    const stripOutfitChk = Boolean($('[data-pw="strip_outfit"]')?.checked);
    const stripOutfit = Boolean(stripOutfitChk || hasLocalCharLora || hasSwapOutfitBuiltin);
    const alignFraming = Boolean($('[data-pw="align_framing"]')?.checked ?? true);
    return {
      lora_first_purify: loraFirstPurify,
      strip_outfit: stripOutfit,
      aspect_id: alignFraming ? (state.arId || "") : "",
      framing_hint: alignFraming ? getActiveFramingHint() : "",
    };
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
    txt.textContent = `原图 ${state.refNaturalW}×${state.refNaturalH} · 约 ${cl.preset.label} ${orient} → 建议 ${tw}×${th}`;
    bar.classList.remove("rsl-hidden");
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
    const applyDataUrl = (dataUrl) => {
      if (slot === "dir_b") {
        state.dirCompB64 = dataUrl;
        const img = $('[data-role="dir-b-img"]');
        img.onload = () => {
          state.dirCompW = img.naturalWidth || 0;
          state.dirCompH = img.naturalHeight || 0;
        };
        img.src = dataUrl;
        img.classList.remove("rsl-hidden");
        $('[data-role="dir-b-hint"]')?.classList.add("rsl-hidden");
        $('[data-act="dir-clear-b"]')?.classList.remove("rsl-hidden");
      } else if (slot === "dir_c") {
        state.dirCharB64 = dataUrl;
        const img = $('[data-role="dir-c-img"]');
        img.src = dataUrl;
        img.classList.remove("rsl-hidden");
        $('[data-role="dir-c-hint"]')?.classList.add("rsl-hidden");
        $('[data-act="dir-clear-c"]')?.classList.remove("rsl-hidden");
      } else if (slot === "refine_gen") {
        state.refineGenB64 = dataUrl;
        const img = $('[data-role="refine-gen-img"]');
        img.src = dataUrl;
        img.classList.remove("rsl-hidden");
        $('[data-role="refine-gen-hint"]')?.classList.add("rsl-hidden");
      }
    };
    if (typeof fileOrDataUrl === "string") {
      applyDataUrl(fileOrDataUrl);
      return;
    }
    if (!fileOrDataUrl || !fileOrDataUrl.type?.startsWith("image/")) return;
    const reader = new FileReader();
    reader.onload = () => applyDataUrl(String(reader.result || ""));
    reader.readAsDataURL(fileOrDataUrl);
  }

  function clearMiniSlotImage(slot) {
    if (slot === "dir_b") {
      state.dirCompB64 = "";
      state.dirCompW = 0;
      state.dirCompH = 0;
      $('[data-role="dir-b-img"]')?.classList.add("rsl-hidden");
      $('[data-role="dir-b-hint"]')?.classList.remove("rsl-hidden");
      $('[data-act="dir-clear-b"]')?.classList.add("rsl-hidden");
    } else if (slot === "dir_c") {
      state.dirCharB64 = "";
      $('[data-role="dir-c-img"]')?.classList.add("rsl-hidden");
      $('[data-role="dir-c-hint"]')?.classList.remove("rsl-hidden");
      $('[data-act="dir-clear-c"]')?.classList.add("rsl-hidden");
    } else if (slot === "refine_gen") {
      state.refineGenB64 = "";
      state.refineGenSeed = null;
      $('[data-role="refine-gen-img"]')?.classList.add("rsl-hidden");
      $('[data-role="refine-gen-hint"]')?.classList.remove("rsl-hidden");
      $('[data-role="refine-result"]')?.classList.add("rsl-hidden");
    }
  }

  function getSelectedBaseModelInfo() {
    const bid = ($('[data-in="base_model"]')?.value || "krea2").trim();
    const customName = ($('[data-in="custom_base_model"]')?.value || "").trim();
    const presetsList = state.statusData?.base_model_presets || [];
    const found = presetsList.find((p) => p.id === bid) || DEFAULT_BASE_PRESETS[bid] || DEFAULT_BASE_PRESETS.krea2;
    const displayName = bid === "custom" ? (customName || "自定义底模") : (found.display_name || found.label || bid);
    return { ...found, id: bid, customName, displayName };
  }

  function expectedProfileForBase(bmInfo) {
    const defProf = state.statusData?.defaults?.profile_name || "default_style";
    if (bmInfo.id === "krea2" || bmInfo.id === "all") return defProf;
    if (bmInfo.id === "custom") {
      const slug = (bmInfo.customName || "custom").toLowerCase().replace(/[^a-z0-9\u4e00-\u9fff_-]+/g, "_").replace(/^_+|_+$/g, "") || "custom";
      return `style_custom_${slug.slice(0, 28)}`;
    }
    return `style_${bmInfo.id}`;
  }

  function syncBaseModelUI(autoSwitchPromptMode = false) {
    const bm = getSelectedBaseModelInfo();
    const isNai = bm.mode === "nai_prompt";
    const isCustom = bm.id === "custom";

    const customIn = $('[data-in="custom_base_model"]');
    if (customIn) customIn.classList.toggle("rsl-hidden", !isCustom);

    const slotWrap = $('[data-role="slot-toggle-wrap"]');
    if (slotWrap) slotWrap.classList.toggle("rsl-hidden", isNai);
    const covWrap = $('[data-role="cov-policy-wrap"]');
    if (covWrap) covWrap.classList.toggle("rsl-hidden", isNai);

    const charLbl = $('[data-role="char-toggle-label"]');
    if (charLbl) charLbl.textContent = isNai ? "识别角色标签" : "识别角色 LoRA";

    const matchBtn = $('[data-role="match-btn"]');
    if (matchBtn) {
      matchBtn.textContent = isNai
        ? "✨ 生成 NAI 画师串与角色配方"
        : `✨ 开始识别画风与角色（${bm.displayName}）`;
    }

    const naiPill = $('[data-role="nai-pill"]');
    if (naiPill) naiPill.classList.toggle("rsl-hidden", !isNai);

    const catPill = $('[data-role="catalog-pill"]');
    if (catPill) {
      const linked = Boolean(state.statusData?.catalog_linkage?.linked);
      if (linked && bm.enable_krea2_catalog) {
        catPill.classList.remove("rsl-hidden");
        catPill.textContent = `🔗 图鉴联动 (${state.statusData.catalog_linkage.entries})`;
      } else {
        catPill.classList.add("rsl-hidden");
      }
    }

    if (autoSwitchPromptMode) {
      const pwSel = $('[data-pw="style_mode"]');
      if (pwSel && bm.default_prompt_mode) {
        pwSel.value = bm.default_prompt_mode;
      }
    }

    const summaryEl = $('[data-role="profile-summary"]');
    const enrichBtn = $('[data-role="enrich-btn"]');
    if (summaryEl) {
      if (isNai) {
        summaryEl.textContent = "免本地 LoRA";
        if (enrichBtn) enrichBtn.classList.add("rsl-hidden");
      } else {
        if (enrichBtn) enrichBtn.classList.remove("rsl-hidden");
        const profiles = state.statusData?.profiles || [];
        const manualProf = ($('[data-in="profile_name"]')?.value || "").trim();
        const targetProf = manualProf || expectedProfileForBase(bm);
        const curProf = profiles.find((p) => p.profile_name === targetProf && (!p.base_model || p.base_model === bm.id));
        summaryEl.textContent = curProf ? `${curProf.count} 款 LoRA` : "首次自动扫库";
        if (enrichBtn) {
          const unnoted = Number(curProf?.unnoted_count || 0);
          enrichBtn.textContent = unnoted > 0 ? `✨ 补档(${unnoted})` : "✨ 补档";
          enrichBtn.style.borderColor = unnoted > 0 ? "rgba(251,191,36,0.5)" : "";
        }
      }
    }
  }

  function applyUiModeUI() {
    const isDirector = state.uiMode === "director";
    root.querySelectorAll('[data-act="set-ui-mode"]').forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-umode") === state.uiMode);
    });
    root.querySelectorAll('[data-director-only="1"]').forEach((el) => {
      if (el.getAttribute("data-role") === "token-bar") {
        el.classList.toggle("rsl-hidden", !isDirector || !state.sessionTokens);
      } else {
        el.classList.toggle("rsl-hidden", !isDirector);
      }
    });
    root.querySelectorAll('[data-speed-only="1"]').forEach((el) => {
      el.classList.toggle("rsl-hidden", isDirector);
    });
    const hdChk = $('[data-in="hd_precision_mode"]');
    if (hdChk) hdChk.checked = Boolean(state.hdPrecisionMode);
    if (isDirector) refreshBenchmarkStatus();
  }

  function syncSettingsToggleBtn() {
    const drawer = $('[data-role="settings-drawer"]');
    const sBtn = $('[data-role="settings-toggle-btn"]');
    if (!drawer || !sBtn) return;
    const isOpen = !drawer.classList.contains("rsl-hidden");
    sBtn.textContent = isOpen ? "⚙️ 收起 ▴" : "⚙️ 设置 ▾";
  }

  function applyOutfitPromptToEditor(outfitPrompt) {
    const cleanNew = String(outfitPrompt || "").trim();
    if (!cleanNew) return;
    let cur = pwEditor.value.trim();
    const prev = String(state.lastAppliedOutfitText || "").trim();
    if (prev && cur.includes(prev)) {
      cur = cur.replace(prev, cleanNew);
      pwEditor.value = cur.replace(/,\s*,+/g, ", ").replace(/^,\s*|\s*,\s*$/g, "");
    } else if (!cur.toLowerCase().includes(cleanNew.slice(0, 32).toLowerCase())) {
      pwEditor.value = cur ? `${cur}, ${cleanNew}` : cleanNew;
    }
    state.lastAppliedOutfitText = cleanNew;
  }

  function renderVibeThemeChips() {
    const bar = $('[data-role="vibe-theme-bar"]');
    if (!bar) return;
    const themes = state.outfitCatalog?.vibe_themes || [
      { id: "random", icon: "🎲", label: "全类盲盒", desc: "全风格随机原创发散" },
      { id: "daily", icon: "☕", label: "日常系", desc: "松弛日常穿搭" },
      { id: "girlfriend", icon: "💕", label: "女友系", desc: "温柔约会心动感" },
      { id: "ancient_cn", icon: "🏮", label: "古风系", desc: "汉服与新中式" },
      { id: "campus", icon: "🎓", label: "学院系", desc: "水手服/英伦学院" },
      { id: "sweet_cool", icon: "⚡", label: "甜酷辣妹系", desc: "Y2K 甜酷叠穿" },
      { id: "luxury_gown", icon: "✨", label: "轻奢礼服系", desc: "高定礼服晚宴" },
      { id: "cyber_tech", icon: "🛸", label: "赛博机能系", desc: "机能冲锋与科幻" },
      { id: "fantasy_magic", icon: "🔮", label: "幻想魔法系", desc: "魔女/骑士/森系" },
      { id: "office_lady", icon: "💼", label: "职场御姐系", desc: "利落剪裁气质" },
      { id: "vacation", icon: "🏖️", label: "度假海岛系", desc: "碎花长裙/浴衣" },
      { id: "gothic_dark", icon: "🥀", label: "暗黑哥特系", desc: "蕾丝丝绒哥特" },
      { id: "sporty", icon: "🎾", label: "运动活力系", desc: "网球/棒球/芭蕾运动" },
    ];
    bar.innerHTML = themes
      .map(
        (t) =>
          `<button type="button" class="rsl-vibe-chip ${state.selectedVibeId === t.id ? "on" : ""}" data-act="pick-vibe-theme" data-vid="${escapeHtml(t.id)}" title="${escapeHtml(t.desc || t.label)}">${t.icon} ${escapeHtml(t.label)}</button>`
      )
      .join("");
  }

  function syncUndoHistoryUI() {
    const ub = $('[data-role="sidebar-undo-btn"]');
    const hb = $('[data-role="sidebar-history-btn"]');
    const snaps = listHistorySnapshots();
    if (ub) ub.disabled = !hasHistoryUndo();
    if (hb) hb.textContent = snaps.length ? `📜 历史(${snaps.length})` : "📜 历史";
    const drawer = $('[data-role="history-drawer"]');
    if (drawer && !drawer.classList.contains("rsl-hidden")) {
      renderHistoryDrawer();
    }
  }

  function renderHistoryDrawer() {
    const drawer = $('[data-role="history-drawer"]');
    if (!drawer) return;
    const snaps = listHistorySnapshots();
    if (!snaps.length) {
      drawer.innerHTML = `<div style="color:#64748b; text-align:center; padding:8px; font-size:11px;">暂无历史快照——每次点击「🚀 全套一键写入 / 应用精修 / 走廊写入」都会自动存盘（保留最近 15 步）。</div>`;
      return;
    }
    drawer.innerHTML =
      `<div style="display:flex; justify-content:space-between; align-items:center; font-size:11px; color:#93c5fd; font-weight:600; padding-bottom:3px; border-bottom:1px solid #1e293b;">
         <span>📜 配方历史快照栈（最近 ${snaps.length}/15 步）</span>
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
            </div>
          `;
        })
        .join("");
  }

  async function loadOutfitsCatalog(force = false) {
    if (state.outfitCatalog && !force) return;
    try {
      const res = await apiGet("/refstyle/outfits");
      if (!res?.ok) return;
      state.outfitCatalog = res;
      renderVibeThemeChips();
      const sel = $('[data-in="outfit_preset_select"]');
      if (!sel) return;
      const prev = sel.value;
      const cats = res.categories || [];
      const items = res.items || [];
      sel.innerHTML =
        `<option value="">不换装（保持原设 · 共 ${items.length} 套可选）</option>` +
        cats
          .map(
            (cat) =>
              `<optgroup label="${escapeHtml(cat)}">${items
                .filter((o) => o.category === cat)
                .map((o) => `<option value="${escapeHtml(o.id)}">${escapeHtml(o.name_zh)}</option>`)
                .join("")}</optgroup>`
          )
          .join("");
      if (prev) sel.value = prev;
    } catch {}
  }

  async function runUnlimitedOutfitGacha(triggerBtn = null) {
    const btn = triggerBtn || $('[data-role="outfit-gacha-btn"]');
    if (btn) {
      btn.disabled = true;
      btn.textContent = "🎲 灵感发散中...";
    }
    try {
      const bm = getSelectedBaseModelInfo();
      const charHint = [
        ...state.editedBuiltinChars.filter((b) => b.checked).map((b) => `${b.nameZh}(${b.nameEn})`),
        ...state.editedCharMatches.filter((c) => c.checked).map((c) => c.display_name || c.filename),
      ].join(", ");
      const res = await apiPost("/refstyle/outfits/generate", {
        theme_id: state.selectedVibeId || "daily",
        custom_hint: ($('[data-in="outfit_vibe_hint"]')?.value || "").trim(),
        character_hint: charHint,
        base_model: bm.id,
        style_mode: $('[data-pw="style_mode"]')?.value || bm.default_prompt_mode || "natural_en",
        avoid_recent: state.recentOutfits.slice(-10),
        use_api: true,
      });
      if (res?.ok && res.prompt_en) {
        state.lastGeneratedOutfit = res;
        state.recentOutfits.push(res.title_zh || res.prompt_en.slice(0, 60));
        if (state.recentOutfits.length > 25) state.recentOutfits.shift();
        const tokStr = recordAndFormatTokens(res.token_usage);
        const modeBadge = res.mode === "api_unlimited"
          ? `<span class="rsl-pill rsl-pill-ok" style="font-size:10px; padding:1px 6px;">✨ AI 无限原创</span>`
          : `<span class="rsl-pill rsl-pill-slot" style="font-size:10px; padding:1px 6px;">🧩 离线万种组合</span>`;
        const fallbackHtml = res.fallback_reason
          ? `<div style="color:#fcd34d; font-size:10px; line-height:1.35;">ℹ️ ${escapeHtml(res.fallback_reason)}</div>`
          : "";
        const box = $('[data-role="outfit-gacha-result"]');
        if (box) {
          box.innerHTML = `
            <div style="display:flex; justify-content:space-between; align-items:center; gap:5px;">
              <b style="color:#fbcfe8;">${escapeHtml(res.title_zh || "新穿搭灵感")}</b>
              ${modeBadge}
            </div>
            <div style="color:#cbd5e1; font-size:10.5px;">${escapeHtml(res.summary_zh || "")}${res.palette ? ` · 🎨 ${escapeHtml(res.palette)}` : ""}</div>
            ${fallbackHtml}
            <div style="background:#0d101b; border:1px solid #2b2240; border-radius:5px; padding:5px 7px; color:#e9d5ff; font-size:10.5px; line-height:1.4; user-select:all;">${escapeHtml(res.prompt_en)}</div>
            <div class="rsl-btn-row" style="gap:5px;">
              <button type="button" class="rsl-btn rsl-btn-sm rsl-btn-accent" style="padding:3px 9px;" data-act="apply-gen-outfit-to-pw">✍️ 写入工坊（自动服装让位）</button>
              <button type="button" class="rsl-btn rsl-btn-sm" data-act="generate-unlimited-outfit">🎲 换一套</button>
              <button type="button" class="rsl-btn rsl-btn-sm" data-act="copy-text" data-copy="${escapeHtml(res.prompt_en)}">📋 复制</button>
            </div>
          `;
          box.classList.remove("rsl-hidden");
        }
        showToast("pw-msg", `🎲 已在「${res.theme_label}」抽中原创穿搭：${res.title_zh}${tokStr}！点「✍️ 写入工坊」即可一键换装。`, "ok");
      } else {
        showToast("pw-msg", `❌ 穿搭发散失败：${res?.error || "未知错误"}`, "err");
      }
    } catch (e) {
      showToast("pw-msg", `❌ 穿搭发散异常：${e}`, "err");
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = "🎲 无限抽卡";
      }
    }
  }

  async function refreshBenchmarkStatus() {
    try {
      const bm = getSelectedBaseModelInfo();
      const prof = ($('[data-in="profile_name"]')?.value || "").trim() || expectedProfileForBase(bm);
      const res = await apiGet(
        `/refstyle/benchmark/status?profile_name=${encodeURIComponent(prof)}&base_model=${encodeURIComponent(bm.id)}&custom_base_model=${encodeURIComponent(bm.customName || "")}`
      );
      if (!res?.ok) return;
      const pill = $('[data-role="bench-status-pill"]');
      if (pill) {
        pill.textContent = `已建 ${res.done_count}/${res.total_count} 款`;
        pill.style.color = res.done_count > 0 && res.missing_count === 0 ? "#6ee7b7" : "#93c5fd";
      }
    } catch {}
  }

  async function runBenchmarkBatch() {
    if (state.benchRunning) return;
    if (typeof app?.graphToPrompt !== "function") {
      showToast("bench-msg", "当前 ComfyUI 前端不支持 graphToPrompt，无法自动批跑。", "err");
      return;
    }
    const bm = getSelectedBaseModelInfo();
    const prof = ($('[data-in="profile_name"]')?.value || "").trim() || expectedProfileForBase(bm);
    const st = await apiGet(
      `/refstyle/benchmark/status?profile_name=${encodeURIComponent(prof)}&base_model=${encodeURIComponent(bm.id)}&custom_base_model=${encodeURIComponent(bm.customName || "")}`
    );
    if (!st?.ok) {
      showToast("bench-msg", "读取基准封面状态失败。", "err");
      return;
    }
    const todo = st.missing_items || [];
    if (!todo.length) {
      showToast("bench-msg", `✅ 当前档案全部 ${st.total_count} 款风格 LoRA 均已有同种基准封面！`, "ok");
      return;
    }
    state.benchRunning = true;
    state.benchStopFlag = false;
    const runBtn = $('[data-role="bench-run-btn"]');
    const stopBtn = $('[data-role="bench-stop-btn"]');
    if (runBtn) runBtn.disabled = true;
    stopBtn?.classList.remove("rsl-hidden");

    pushHistorySnapshot("基准体检前");
    syncUndoHistoryUI();
    let savedCnt = 0;
    try {
      for (let i = 0; i < todo.length; i++) {
        if (state.benchStopFlag) break;
        const item = todo[i];
        showToast("bench-msg", `🧪 正在生成 (${i + 1}/${todo.length})：${item.display_name}...`, "info");
        applyLorasToCanvas(
          [{ rel_path: item.rel_path, display_name: item.display_name, strength_model: st.default_strength || 0.75, strength_clip: 0.45 }],
          true,
          true,
          true
        );
        const trigPrefix = (item.triggers || []).filter(Boolean).join(", ");
        const benchPrompt = trigPrefix ? `${trigPrefix}, ${st.default_prompt}` : st.default_prompt;
        writePromptToCanvas(benchPrompt);
        lockCanvasSeed(st.default_seed || 20261228);

        const pObj = await app.graphToPrompt();
        const qRes = await apiPost("/prompt", {
          prompt: pObj.output,
          extra_data: { extra_pnginfo: { workflow: pObj.workflow } },
        });
        const promptId = qRes?.prompt_id;
        if (!promptId) throw new Error(qRes?.error?.message || "队列提交失败");

        // Poll /history/{promptId} up to 120s
        let imgInfo = null;
        for (let t = 0; t < 120; t++) {
          if (state.benchStopFlag) break;
          await new Promise((r) => setTimeout(r, 1000));
          const h = await apiGet(`/history/${encodeURIComponent(promptId)}`);
          const rec = h?.[promptId];
          if (rec?.outputs) {
            for (const out of Object.values(rec.outputs)) {
              if (Array.isArray(out?.images) && out.images.length) {
                imgInfo = out.images[out.images.length - 1];
                break;
              }
            }
            if (imgInfo) break;
          }
        }
        if (state.benchStopFlag) break;
        if (imgInfo?.filename) {
          const imgUrl = buildApiUrl(
            `/view?filename=${encodeURIComponent(imgInfo.filename)}&subfolder=${encodeURIComponent(imgInfo.subfolder || "")}&type=${encodeURIComponent(imgInfo.type || "output")}`
          );
          const resp = await fetch(imgUrl);
          const blob = await resp.blob();
          const b64 = await new Promise((resolve) => {
            const fr = new FileReader();
            fr.onload = () => resolve(String(fr.result || ""));
            fr.readAsDataURL(blob);
          });
          const sv = await apiPost("/refstyle/benchmark/save_capture", {
            profile_name: prof,
            lora_filename: item.filename,
            image_b64: b64,
          });
          if (sv?.ok) savedCnt++;
        }
      }
      restoreCanvasSnapshot({ app, setNodeWidgetVal });
      await refreshBenchmarkStatus();
      showToast(
        "bench-msg",
        state.benchStopFlag
          ? `⏹ 已手动停止（本次已完成 ${savedCnt} 款基准封面，已还原你的原画布）。`
          : `✅ 已生成 ${savedCnt}/${todo.length} 款同图同种基准封面并还原原画布！后续终审自动优先采用 [基准] 图对比。`,
        "ok"
      );
    } catch (e) {
      try { restoreCanvasSnapshot({ app, setNodeWidgetVal }); } catch {}
      showToast("bench-msg", `⚠️ 基准体检中断（已保存 ${savedCnt} 款，已还原画布）：${e}`, "err");
    } finally {
      state.benchRunning = false;
      state.benchStopFlag = false;
      if (runBtn) runBtn.disabled = false;
      stopBtn?.classList.add("rsl-hidden");
    }
  }

  async function refreshStatus() {
    try {
      const data = await apiGet("/refstyle/status");
      if (!data.ok) return;
      state.statusData = data;
      const vTag = $('[data-role="version-tag"]');
      const backendVer = String(data.version || "").trim();
      const hasMultiBaseBackend = Array.isArray(data.base_model_presets) && data.base_model_presets.length > 0;
      const isStale = !hasMultiBaseBackend || !backendVer || backendVer !== FRONTEND_VERSION;
      state.backendOutdated = isStale;
      const restartBanner = $('[data-role="restart-banner"]');
      if (restartBanner) {
        restartBanner.classList.toggle("rsl-hidden", !isStale);
        if (isStale) {
          restartBanner.innerHTML = `⚠️ <b>检测到 ComfyUI 后台尚未重启！</b><br/>前端已更新至 <code>v${FRONTEND_VERSION}</code>，但后台仍在运行旧版（<code>${escapeHtml(backendVer ? "v" + backendVer : "旧版无底模隔离")}</code>），此时切换 MOSS / NAI 等底模会被旧后台忽略。请<b>彻底关闭并重启 ComfyUI</b> 后再强刷页面。`;
        }
      }
      if (vTag) {
        vTag.textContent = isStale ? `v${FRONTEND_VERSION} (待重启)` : `v${backendVer}`;
        vTag.style.color = isStale ? "#fca5a5" : "#64748b";
      }
      const gCounts = data.gallery_counts || {};
      const gBtn = $('[data-role="gallery-btn"]');
      if (gBtn && Number(gCounts.total_count || 0) > 0) {
        gBtn.textContent = `🏛️ 走廊(${gCounts.total_count})`;
      }
      const memSum = data.memory_summary || {};
      const memPill = $('[data-role="memory-pill"]');
      if (memPill) {
        const totAnchors = Number(memSum.total_anchors || 0);
        const usrMem = Number(memSum.user_memory_count || 0);
        memPill.textContent = usrMem > 0 ? `🧠 记忆 ${totAnchors} (+${usrMem})` : `🧠 记忆 ${totAnchors}`;
      }
      const bCounts = data.builtin_character_counts || {};
      const bTot = Number(bCounts.total || data.builtin_character_count || 0);
      const bHigh = Number(bCounts.high || 0);
      const bMed = Number(bCounts.medium || 0);
      const bSum = $('[data-role="builtin-picker-summary"]');
      if (bSum && bTot > 0) {
        bSum.textContent = bMed > 0
          ? `浏览内置角色库（🟢 高度 ${bHigh} / 🟡 中度 ${bMed} · 其余直出 C 站）`
          : `浏览内置角色库（${bTot} 位 · 免 LoRA 速选）`;
      }

      const pPill = $('[data-role="provider-pill"]');
      const guideBanner = $('[data-role="api-guide-banner"]');
      const ps = data.provider_status || {};
      const tmLabel = ps.thinking_mode === "high" ? "高度思考" : ps.thinking_mode === "low" ? "轻度思考" : "极速";
      if (ps.ready) {
        pPill.className = "rsl-pill rsl-pill-ok";
        pPill.textContent = `● ${ps.model || ps.active_provider} · ${tmLabel}`;
        guideBanner?.classList.add("rsl-hidden");
      } else {
        pPill.className = "rsl-pill rsl-pill-slot";
        pPill.textContent = "🏛️ 离线走廊可用 · 点此接 API";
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
        if (bmSel && [...bmSel.options].some((o) => o.value === initBm)) {
          bmSel.value = initBm;
        }
        const customIn = $('[data-in="custom_base_model"]');
        if (customIn && (savedCustom || data.defaults?.custom_base_model)) {
          customIn.value = savedCustom || data.defaults.custom_base_model;
        }
        syncBaseModelUI(true);
      } else {
        syncBaseModelUI(false);
      }
    } catch (e) {
      showToast("main-msg", `状态读取失败：${e}`, "err");
    }
  }

  async function checkForUpdates(force = false) {
    try {
      const res = await apiGet(force ? "/refstyle/check_update?force=1" : "/refstyle/check_update");
      if (!res?.ok) return;
      if (!res.has_update) {
        if (force) {
          showToast(
            "main-msg",
            res.checked
              ? `✅ 当前已是最新版本 v${res.current_version}（GitHub 最新：v${res.latest_version}）。`
              : "⚠️ 暂时无法连接 GitHub 检查更新，请稍后重试。",
            res.checked ? "ok" : "info"
          );
        }
        return;
      }
      const banner = $('[data-role="update-banner"]');
      const txt = $('[data-role="update-text"]');
      const lnk = $('[data-role="update-link"]');
      if (txt) {
        txt.textContent = `🆕 发现新版本 v${res.latest_version}（当前 v${res.current_version}）`;
        if (res.release_summary) txt.title = res.release_summary;
      }
      if (lnk) {
        const safeUrl = safeHttpUrl(res.release_url);
        lnk.setAttribute("href", safeUrl === "#" ? "https://github.com/xih512750-cmd/ComfyUI-RefStyleLoRA/releases" : res.release_url);
      }
      banner?.classList.remove("rsl-hidden");
    } catch {
      // Silently ignore offline/network errors
    }
  }

  function populateProviderForm(pid) {
    const cfg = state.cachedConfig;
    if (!cfg || !cfg.providers) return;
    const p = cfg.providers[pid] || {};
    $('[data-cfg="protocol"]').value = p.protocol || "openai";
    $('[data-cfg="api_base"]').value = p.api_base || "";
    $('[data-cfg="model"]').value = p.model || "";
    $('[data-cfg="api_key"]').value = "";
    const kState = $('[data-role="vlm-key-state"]');
    const isLocalEp = /(127\.0\.0\.1|localhost|0\.0\.0\.0|\[::1\])/i.test(String(p.api_base || "")) || String(p.protocol || "") === "ollama";
    kState.textContent = p.has_key
      ? `（已保存：${p.key_masked}）`
      : isLocalEp
        ? "（本机免 Key · 0 费用）"
        : "（未配置）";
  }

  async function openSettings(forceOpen = false, focusKey = true) {
    const drawer = $('[data-role="settings-drawer"]');
    if (!forceOpen && !drawer.classList.contains("rsl-hidden")) {
      drawer.classList.add("rsl-hidden");
      syncSettingsToggleBtn();
      return;
    }
    try {
      const res = await apiGet("/refstyle/config");
      if (!res.ok) {
        showToast("main-msg", res.error || "无法读取配置", "err");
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
        if (styleSel) {
          const o2 = opt.cloneNode(true);
          styleSel.appendChild(o2);
        }
        if (charSel) {
          const o3 = opt.cloneNode(true);
          charSel.appendChild(o3);
        }
      }
      sel.value = cfg.active_provider || "deepseek";
      if (styleSel) styleSel.value = cfg.style_provider_override || "";
      if (charSel) charSel.value = cfg.character_provider_override || "";
      populateProviderForm(sel.value);
      $('[data-cfg="thinking_mode"]').value = cfg.thinking_mode || "high";
      $('[data-cfg="http_proxy"]').value = cfg.http_proxy || "";
      $('[data-cfg="civitai_api_key"]').value = "";
      $('[data-role="civ-key-state"]').textContent = cfg.civitai_has_key
        ? `（${cfg.civitai_key_masked}）`
        : "（可选）";
      $('[data-cfg="default_lora_subfolder"]').value = cfg.default_lora_subfolder || "";
      $('[data-cfg="default_exclude_subfolders"]').value = cfg.default_exclude_subfolders || "";
      $('[data-role="settings-msg"]').classList.add("rsl-hidden");
      drawer.classList.remove("rsl-hidden");
      syncSettingsToggleBtn();
      if (forceOpen && focusKey) {
        root.scrollTo({ top: 0, behavior: "smooth" });
        setTimeout(() => $('[data-cfg="api_key"]')?.focus(), 120);
      }
    } catch (e) {
      showToast("main-msg", `读取设置失败：${e}`, "err");
    }
  }

  async function ensureApiReadyOrPrompt(toastRole = "main-msg") {
    const ps = state.statusData?.provider_status || {};
    if (ps.ready) return true;
    showToast(
      toastRole,
      "💡 当前操作需要视觉模型（已为你展开设置）：可接入在线 DeepSeek / Gemini，也可直接选本机 Ollama / LM Studio 免 Key 零费用运行！（离线走廊与 136 位内置角色无需 API）",
      "info"
    );
    await openSettings(true);
    showToast("settings-msg", "👇 选在线服务商粘贴 API Key，或直接切「本机 Ollama / LM Studio」点「🔌 测试识图」并「💾 安全保存」即可。", "info");
    return false;
  }

  function renderBuiltinPickerGrid() {
    const cat = state.builtinCatalog;
    const fidBar = $('[data-role="builtin-fidelity-bar"]');
    const bar = $('[data-role="builtin-franchise-bar"]');
    const grid = $('[data-role="builtin-char-grid"]');
    if (!cat || !bar || !grid) return;

    if (fidBar) {
      const tiers = [
        ["all", `全部 (${cat.total || 0})`],
        ["high", `🟢 高度还原 (${cat.high_count || 0})`],
        ["medium", `🟡 中度还原 (${cat.medium_count || 0})`],
      ];
      fidBar.innerHTML = tiers
        .map(
          ([k, lbl]) =>
            `<button type="button" class="rsl-chip ${state.builtinFidelityFilter === k ? "on" : ""}" data-act="builtin-fidelity" data-fidelity="${k}">${lbl}</button>`
        )
        .join("");
    }

    const franchises = ["全部", ...(cat.franchises || [])];
    bar.innerHTML = franchises
      .map(
        (fr) =>
          `<button type="button" class="rsl-chip ${state.builtinFranchiseFilter === fr ? "on" : ""}" data-act="builtin-franchise" data-franchise="${escapeHtml(fr)}">${escapeHtml(fr)}</button>`
      )
      .join("");

    const kw = ($('[data-in="builtin_char_filter"]')?.value || "").trim().toLowerCase();
    const filtered = (cat.items || []).filter((it) => {
      if (state.builtinFidelityFilter !== "all" && (it.fidelity || "high") !== state.builtinFidelityFilter) {
        return false;
      }
      const grp = it.group || it.franchise_zh;
      if (state.builtinFranchiseFilter !== "全部" && grp !== state.builtinFranchiseFilter) {
        return false;
      }
      if (!kw) return true;
      const hay = [it.name_zh, it.name_en, it.franchise_zh, it.franchise_en, ...(it.aliases || [])]
        .join(" ")
        .toLowerCase();
      return hay.includes(kw);
    });

    if (!filtered.length) {
      grid.innerHTML = `<span style="font-size:11px; color:#94a3b8; padding:4px;">内置角色库（高度/中度）未找到该角色——请在上方输入框点「🔍 查找」直出 C 站下载链！</span>`;
      return;
    }
    grid.innerHTML = filtered
      .map((it) => {
        const isMed = it.fidelity === "medium";
        const dot = isMed ? "🟡" : "🟢";
        const cls = isMed ? "rsl-char-chip tier-medium" : "rsl-char-chip tier-high";
        return `<button type="button" class="${cls}" data-act="pick-builtin-char" data-cid="${escapeHtml(it.id)}" title="[${escapeHtml(it.fidelity_label || "高度还原")}] ${escapeHtml(it.franchise_zh)} · ${escapeHtml(it.hair_eye_lock)}">${dot} ${escapeHtml(it.name_zh)}</button>`;
      })
      .join("");
  }

  async function ensureBuiltinCatalogLoaded() {
    if (state.builtinCatalog) {
      renderBuiltinPickerGrid();
      return;
    }
    const grid = $('[data-role="builtin-char-grid"]');
    if (grid) grid.innerHTML = `<span style="font-size:11px; color:#94a3b8;">加载内置角色库...</span>`;
    try {
      const res = await apiGet("/refstyle/builtin_characters");
      if (res?.ok) {
        state.builtinCatalog = res;
        renderBuiltinPickerGrid();
      }
    } catch {
      if (grid) grid.innerHTML = `<span style="font-size:11px; color:#fda4af;">加载失败，请确认 ComfyUI 已重启。</span>`;
    }
  }

  function renderCharacterMatchCard(cm) {
    const charCard = $('[data-role="character-card"]');
    const charList = $('[data-role="character-list"]');
    const charBadge = $('[data-role="char-badge"]');
    charList.innerHTML = "";
    state.editedCharMatches = [];
    state.editedBuiltinChars = [];
    state.naiCharTags = [];
    charCard.classList.remove("rsl-hidden");
    if (!cm) {
      charBadge.className = "rsl-pill rsl-pill-slot";
      charBadge.textContent = "内置速选";
      return;
    }
    if (cm.ok === false) {
      charBadge.className = "rsl-pill rsl-pill-warn";
      charBadge.textContent = "未执行";
      charList.innerHTML = `<div style="color:#94a3b8; font-size:11.5px;">${escapeHtml(cm.report || "请先配置视觉 API")}</div>`;
    } else if (!cm.has_known_character || !(cm.characters || []).length) {
      charBadge.className = "rsl-pill rsl-pill-slot";
      charBadge.textContent = "原创 / 无IP角色";
      charList.innerHTML = `<div style="color:#94a3b8; font-size:11.5px;">未识别到已知游戏/动漫角色（如需指定可在下方搜索或从内置库点选）。</div>`;
    } else {
      const foundCnt = cm.characters.filter((c) => c.status === "found_local" && c.local_lora).length;
      const builtinCnt = cm.characters.filter((c) => c.status === "builtin_native" && c.builtin_char).length;
      const naiTagCnt = cm.characters.filter((c) => c.status === "nai_tag").length;
      if (naiTagCnt > 0) {
        charBadge.className = "rsl-pill rsl-pill-ok";
        charBadge.textContent = `NAI 标签 ${naiTagCnt} 个`;
      } else if (foundCnt > 0 && builtinCnt > 0) {
        charBadge.className = "rsl-pill rsl-pill-ok";
        charBadge.textContent = `本地 ${foundCnt} · 内置 ${builtinCnt}`;
      } else if (foundCnt > 0) {
        charBadge.className = "rsl-pill rsl-pill-ok";
        charBadge.textContent = `本地 LoRA ${foundCnt} 个`;
      } else if (builtinCnt > 0) {
        charBadge.className = "rsl-pill rsl-pill-ok";
        charBadge.textContent = `✨ 内置强识别 ${builtinCnt} 个`;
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
          box.style.cssText = "background:#171324; border:1px solid rgba(168,85,247,0.55); border-radius:8px; padding:8px; display:flex; flex-direction:column; gap:5px;";
          box.innerHTML = `
            <div class="rsl-lora-head">
              <span class="rsl-lora-name" style="color:#f9a8d4;">${escapeHtml(titleStr)}</span>
              <span class="rsl-pill rsl-pill-ok">NAI 标签 · ${Number(ch.confidence || 0)}%</span>
            </div>
            <div class="rsl-lora-meta">
              <b>${escapeHtml(franStr || "已知角色")}</b>${ch.reason ? ` · ${escapeHtml(ch.reason)}` : ""}
            </div>
            ${ntag ? `<div style="background:#0d121d; border:1px solid #312e81; border-radius:5px; padding:5px 7px; font-size:11.5px; color:#e9d5ff; user-select:all;">${escapeHtml(ntag)}</div>` : ""}
            ${ntag ? `
              <div class="rsl-btn-row" style="gap:5px;">
                <button class="rsl-btn rsl-btn-sm" data-act="copy-text" data-copy="${escapeHtml(ntag)}">📋 复制角色标签</button>
                <button class="rsl-btn rsl-btn-sm" data-act="append-pw" data-copy="${escapeHtml(ntag)}">+ 插入工坊</button>
              </div>
            ` : ""}
          `;
          charList.appendChild(box);
        } else if (ch.status === "builtin_native" && ch.builtin_char) {
          const bc = ch.builtin_char;
          const bIdx = state.editedBuiltinChars.length;
          const isMed = bc.fidelity === "medium";
          state.editedBuiltinChars.push({
            id: bc.id,
            nameZh: bc.name_zh || ch.name_zh,
            nameEn: bc.name_en || ch.name_en,
            fidelity: bc.fidelity || "high",
            checked: true,
            includeOutfit: true,
            promptWithOutfit: bc.prompt_with_outfit || bc.identity_anchor || "",
            promptIdentityOnly: bc.prompt_identity_only || bc.identity_anchor || "",
          });
          const box = document.createElement("div");
          box.style.cssText = isMed
            ? "background:#1e1910; border:1px solid rgba(251,191,36,0.55); border-radius:8px; padding:8px; display:flex; flex-direction:column; gap:6px;"
            : "background:#0e1a28; border:1px solid rgba(56,189,248,0.55); border-radius:8px; padding:8px; display:flex; flex-direction:column; gap:6px;";
          const forceQuery = bc.name_en || bc.name_zh || ch.name_zh;
          const pillCls = isMed ? "rsl-pill rsl-pill-warn" : "rsl-pill rsl-pill-ok";
          const pillTxt = isMed ? "🟡 中度还原 · 可选 LoRA" : "🟢 高度还原 · 免 LoRA";
          const nameColor = isMed ? "#fde68a" : "#7dd3fc";
          const boxBorder = isMed ? "#4d3a15" : "#1e3a5f";
          const boxTextColor = isMed ? "#fef3c7" : "#bae6fd";
          box.innerHTML = `
            <div class="rsl-lora-head">
              <label class="rsl-check-row" style="gap:5px;">
                <input type="checkbox" data-bcheck="${bIdx}" checked />
                <span class="rsl-lora-name" style="color:${nameColor};">${escapeHtml(titleStr)}</span>
              </label>
              <span class="${pillCls}">${pillTxt}</span>
            </div>
            <div class="rsl-lora-meta">
              <b style="color:${boxTextColor};">${escapeHtml(franStr || "内置角色")}</b> · ${escapeHtml(bc.hair_eye_lock || "")}
            </div>
            <label class="rsl-check-row" style="font-size:11px; color:#cbd5e1;">
              <input type="checkbox" data-boutfit="${bIdx}" checked />
              <span>附带原作服装（取消勾选则仅保留脸/发/瞳特征，方便自由换装）</span>
            </label>
            <div data-bprompt="${bIdx}" style="background:#09101a; border:1px solid ${boxBorder}; border-radius:6px; padding:6px 7px; font-size:11px; color:${boxTextColor}; line-height:1.4; word-break:break-word; user-select:all;">${escapeHtml(bc.prompt_with_outfit || bc.identity_anchor || "")}</div>
            <div class="rsl-btn-row" style="gap:5px;">
              <button class="rsl-btn rsl-btn-sm" data-act="builtin-copy" data-bidx="${bIdx}">📋 复制角色词</button>
              <button class="rsl-btn rsl-btn-sm" data-act="builtin-to-pw" data-bidx="${bIdx}">+ 插入工坊</button>
              <button class="rsl-btn rsl-btn-sm" style="${isMed ? "border-color:rgba(251,191,36,0.55); color:#fde68a;" : ""}" data-act="char-force-civitai" data-query="${escapeHtml(forceQuery)}" title="去 C 站严格搜索适配当前底模的专用角色 LoRA 直链">🌐 ${isMed ? "搜 C 站 LoRA 增强" : "搜 C 站 LoRA"}</button>
            </div>
          `;
          box.querySelector(`[data-bcheck="${bIdx}"]`).addEventListener("change", (ev) => {
            state.editedBuiltinChars[bIdx].checked = ev.target.checked;
          });
          box.querySelector(`[data-boutfit="${bIdx}"]`).addEventListener("change", (ev) => {
            const on = ev.target.checked;
            state.editedBuiltinChars[bIdx].includeOutfit = on;
            const pEl = box.querySelector(`[data-bprompt="${bIdx}"]`);
            if (pEl) {
              pEl.textContent = on
                ? state.editedBuiltinChars[bIdx].promptWithOutfit
                : state.editedBuiltinChars[bIdx].promptIdentityOnly;
            }
          });
          charList.appendChild(box);
        } else if (ch.status === "found_local" && ch.local_lora) {
          const loc = ch.local_lora;
          const cIdx = state.editedCharMatches.length;
          state.editedCharMatches.push({
            ...loc,
            display_name: `${titleStr} (${loc.filename})`,
            slot: "character",
            slot_label: `角色·${ch.franchise_zh || loc.folder_tag || "本地"}`,
            checked: true,
          });
          const row = document.createElement("div");
          row.className = "rsl-lora-item";
          row.style.borderColor = "rgba(236, 72, 153, 0.55)";
          const thumbUrl = loc.preview_path
            ? buildApiUrl(`/refstyle/preview?path=${encodeURIComponent(loc.preview_path)}`)
            : "";
          const trigText = (loc.triggers || []).join(", ");
          row.innerHTML = `
            ${thumbUrl
              ? `<img class="rsl-lora-thumb" src="${escapeHtml(thumbUrl)}" alt="" />`
              : `<div class="rsl-lora-thumb" style="color:#f472b6;">👤</div>`}
            <div>
              <div class="rsl-lora-head">
                <label class="rsl-check-row" style="gap:5px;">
                  <input type="checkbox" data-ccheck="${cIdx}" checked />
                  <span class="rsl-lora-name">${escapeHtml(titleStr)}</span>
                </label>
                <span class="rsl-pill rsl-pill-ok">本地 · ${Number(ch.confidence || 0)}%</span>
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
            </div>
          `;
          row.querySelector(`[data-ccheck="${cIdx}"]`).addEventListener("change", (ev) => {
            state.editedCharMatches[cIdx].checked = ev.target.checked;
          });
          row.querySelector(`[data-cslider="${cIdx}"]`).addEventListener("input", (ev) => {
            const v = Number(ev.target.value);
            state.editedCharMatches[cIdx].strength_model = v;
            state.editedCharMatches[cIdx].strength_clip = v;
            row.querySelector(`[data-cval="${cIdx}"]`).textContent = v.toFixed(2);
          });
          charList.appendChild(row);
        } else {
          const box = document.createElement("div");
          box.style.cssText = "background:#171324; border:1px solid rgba(168,85,247,0.55); border-radius:8px; padding:8px; display:flex; flex-direction:column; gap:6px;";
          const links = ch.search_links || {};
          let dlHtml = "";
          for (const d of ch.civitai_downloads || []) {
            const tw = (d.trained_words || []).join(", ");
            const prevSrc = String(d.preview_b64 || "").startsWith("data:image/") ? escapeHtml(d.preview_b64) : "";
            const vidKey = `char:${d.version_id || d.model_id || d.name}`;
            state.civitaiInstallItems[vidKey] = { ...d, category: "character" };
            dlHtml += `
              <div class="rsl-lora-item" style="background:#0f131f;">
                ${prevSrc
                  ? `<img class="rsl-lora-thumb" src="${prevSrc}" alt="" />`
                  : `<div class="rsl-lora-thumb" style="color:#c084fc;">⬇</div>`}
                <div>
                  <div class="rsl-lora-name">${escapeHtml(d.name)}</div>
                  <div class="rsl-lora-meta">
                    <b style="color:#fcd34d;">${escapeHtml(d.base_model)}</b> · ${escapeHtml(d.size_mb)}MB · 下载 ${escapeHtml(d.downloads)}
                    ${tw ? `<br/>触发词: <span style="color:#93c5fd;">${escapeHtml(tw)}</span>` : ""}
                  </div>
                  <div class="rsl-btn-row" style="margin-top:4px; gap:6px;">
                    <button type="button" class="rsl-btn rsl-btn-sm rsl-btn-install" data-act="civitai-install" data-vidkey="${escapeHtml(vidKey)}" title="直接下载 .safetensors + 封面 + .civitai.info 到本地角色目录并立即可挂载">⬇️ 一键安装入库</button>
                    <a class="rsl-link" href="${safeHttpUrl(d.civitai_url)}" target="_blank" rel="noopener noreferrer">原页 ↗</a>
                    <a class="rsl-link" style="color:#94a3b8;" href="${safeHttpUrl(d.download_url)}" target="_blank" rel="noopener noreferrer">浏览器下载 ↓</a>
                  </div>
                </div>
              </div>
            `;
          }
          box.innerHTML = `
            <div class="rsl-lora-head">
              <span class="rsl-lora-name" style="color:#f9a8d4;">${escapeHtml(titleStr)}</span>
              <span class="rsl-pill rsl-pill-warn">未安装 · ${Number(ch.confidence || 0)}%</span>
            </div>
            <div class="rsl-lora-meta">
              <b>${escapeHtml(franStr || "未知作品")}</b>${ch.civitai_note ? ` · ${escapeHtml(ch.civitai_note)}` : ""}
            </div>
            ${dlHtml}
            <div class="rsl-btn-row">
              ${links.civitai_search ? `<a class="rsl-btn rsl-btn-sm rsl-link" href="${safeHttpUrl(links.civitai_search)}" target="_blank" rel="noopener noreferrer">🔍 Civitai ↗</a>` : ""}
              ${links.huggingface_search ? `<a class="rsl-btn rsl-btn-sm rsl-link" href="${safeHttpUrl(links.huggingface_search)}" target="_blank" rel="noopener noreferrer">🤗 HuggingFace ↗</a>` : ""}
              ${links.liblib_search ? `<a class="rsl-btn rsl-btn-sm rsl-link" href="${safeHttpUrl(links.liblib_search)}" target="_blank" rel="noopener noreferrer">🔍 Liblib ↗</a>` : ""}
            </div>
          `;
          charList.appendChild(box);
        }
      }
    }
    charCard.classList.remove("rsl-hidden");
  }

  function renderEditableStyleMatchesList(baseLabel = "") {
    const card = $('[data-role="results-card"]');
    const list = $('[data-role="matches-list"]');
    if (!list) return;
    list.innerHTML = "";
    if (!state.editedMatches.length) {
      list.innerHTML = `<div style="color:#94a3b8; font-size:11.5px;">本地暂未检测到匹配的 ${escapeHtml(baseLabel || "")} 画风 LoRA（已自动隔离其他底模防串库；可点下方 C 站卡片「⬇️ 一键安装入库」自动下载并 AI 补档）。</div>`;
    } else {
      state.editedMatches.forEach((m, idx) => {
        const row = document.createElement("div");
        row.className = "rsl-lora-item";
        const thumbUrl = m.preview_path
          ? buildApiUrl(`/refstyle/preview?path=${encodeURIComponent(m.preview_path)}`)
          : "";
        const origModel = Number(m.strength_model || 0);
        const origClip = Number(m.strength_clip || 0);
        const clipRatio = origModel > 1e-4 ? origClip / origModel : 0.6;
        const trigText = (m.triggers || []).join(", ");
        row.innerHTML = `
          ${thumbUrl
            ? `<img class="rsl-lora-thumb" src="${escapeHtml(thumbUrl)}" alt="" />`
            : `<div class="rsl-lora-thumb" title="无封面图（裸文件直连）">🎨</div>`}
          <div>
            <div class="rsl-lora-head">
              <label class="rsl-check-row" style="gap:5px;">
                <input type="checkbox" data-mcheck="${idx}" ${m.checked !== false ? "checked" : ""} />
                <span class="rsl-lora-name">${escapeHtml(m.display_name || m.filename)}</span>
                ${m.recalled_from_civitai ? `<span class="rsl-pill rsl-pill-ok" style="font-size:9.5px; padding:1px 5px;">♻️ 本地自动召回</span>` : ""}
              </label>
              <div style="display:flex; align-items:center; gap:4px;">
                <span class="rsl-pill rsl-pill-slot">${escapeHtml(m.slot_label || m.slot || "画风")}</span>
                <button type="button" class="rsl-pitfall-btn" data-act="flag-pitfall" data-midx="${idx}" title="标记此 LoRA 在当前画风下容易串风/过拟合，记入负向避坑记忆并自动降权/取消勾选">👎 避坑</button>
              </div>
            </div>
            <div class="rsl-lora-meta">
              ${m.vlm_reason ? `${escapeHtml(m.vlm_reason)}` : ""}
              ${m.sweetspot_range ? `<span class="rsl-sweetspot-tag" title="基于你历史成功配方与走廊标尺统计出的实测甜点权重区间">🍬 甜点 ${escapeHtml(m.sweetspot_range)}</span>` : ""}
              ${trigText ? `${m.vlm_reason || m.sweetspot_range ? "<br/>" : ""}触发词: <span style="color:#93c5fd;">${escapeHtml(trigText)}</span>` : ""}
            </div>
            <div class="rsl-slider-row">
              <span style="font-size:11px; color:#94a3b8;">权重</span>
              <input type="range" min="0.05" max="1.50" step="0.05" value="${Number(m.strength_model || 0.5).toFixed(2)}" data-mslider="${idx}" />
              <span class="rsl-slider-val" data-mval="${idx}">${Number(m.strength_model || 0.5).toFixed(2)}</span>
            </div>
          </div>
        `;
        row.querySelector(`[data-mcheck="${idx}"]`).addEventListener("change", (ev) => {
          state.editedMatches[idx].checked = ev.target.checked;
        });
        row.querySelector(`[data-mslider="${idx}"]`).addEventListener("input", (ev) => {
          const v = Number(ev.target.value);
          state.editedMatches[idx].strength_model = v;
          state.editedMatches[idx].strength_clip = Number((v * clipRatio).toFixed(2));
          row.querySelector(`[data-mval="${idx}"]`).textContent = v.toFixed(2);
        });
        list.appendChild(row);
      });
    }
    if (card) card.classList.remove("rsl-hidden");
  }

  function renderCivitaiListItemsInto(containerEl, civ, scopePrefix = "style") {
    if (!containerEl) return;
    containerEl.innerHTML = "";
    const rankMedals = { 1: "🥇 #1", 2: "🥈 #2", 3: "🥉 #3" };
    (civ?.results || []).forEach((item, idx) => {
      const crow = document.createElement("div");
      crow.className = "rsl-lora-item";
      const rankNum = Number(item.rank || idx + 1);
      const rankCls = rankNum <= 3 ? `rsl-rank-${rankNum}` : "rsl-rank-n";
      const rankLabel = rankMedals[rankNum] || `#${rankNum}`;
      const scoreVal = Number(item.vlm_fit_score ?? Math.round(Number(item.visual_similarity || 0) * 100));
      const scoreLabel = civ.vlm_ranked ? `视觉 ${scoreVal}分` : `色调 ${scoreVal}%`;
      const recWeight = Number(item.recommended_weight || 0.6);
      const tw = (item.trained_words || []).join(", ");
      const prevSrc = String(item.preview_b64 || "").startsWith("data:image/") ? escapeHtml(item.preview_b64) : "";
      const vidKey = `${scopePrefix}:${item.version_id || item.model_id || item.name}`;
      state.civitaiInstallItems[vidKey] = { ...item, category: "style" };
      const isInstalled = Boolean(item.already_installed);
      const act = isInstalled ? "installed_local" : String(item.replacement_action || "keep");

      let decisionBoxHtml = "";
      if (isInstalled) {
        decisionBoxHtml = `<div class="rsl-act-box" style="background:rgba(16,185,129,0.12); border:1px solid rgba(52,211,153,0.35); color:#6ee7b7;"><b>✅ 本地已有</b>${item.auto_recalled ? " · 已自动召回挂载进上方配方" : " · 无需重复下载"}${item.fit_reason ? `<br/>${escapeHtml(item.fit_reason)}` : ""}</div>`;
      } else if (act === "replace" && item.replace_target_name) {
        decisionBoxHtml = `<div class="rsl-act-box rsl-act-replace"><b>🔄 建议替换原有《${escapeHtml(item.replace_target_name)}》</b>${item.replace_reason ? `<br/>${escapeHtml(item.replace_reason)}` : ""}</div>`;
      } else if (act === "add") {
        decisionBoxHtml = `<div class="rsl-act-box rsl-act-add"><b>➕ 建议补缺新增（不替换原有）</b>${item.fit_reason ? `<br/>${escapeHtml(item.fit_reason)}` : ""}</div>`;
      } else {
        decisionBoxHtml = `<div class="rsl-act-box rsl-act-keep"><b>⏸️ 暂不建议更换（原有已够用 / 仅备选）</b>${item.fit_reason ? `<br/>${escapeHtml(item.fit_reason)}` : ""}</div>`;
      }

      let actionBtnHtml = "";
      if (isInstalled) {
        actionBtnHtml = `<span class="rsl-pill rsl-pill-ok" title="本地已安装：${escapeHtml(item.local_rel_path || item.local_display_name || "")}">${item.auto_recalled ? "✅ 已自动召回挂载" : "✅ 本地库已安装"}</span>`;
      } else if (act === "replace" && item.replace_target_name) {
        actionBtnHtml = `<button type="button" class="rsl-btn rsl-btn-sm rsl-btn-install" style="border-color:rgba(251,191,36,0.65); color:#fde68a;" data-act="civitai-install" data-vidkey="${escapeHtml(vidKey)}" title="下载入库后自动取消勾选原本地《${escapeHtml(item.replace_target_name)}》并换上此款">🔄 一键安装并替换原 LoRA</button>`;
      } else if (act === "add") {
        actionBtnHtml = `<button type="button" class="rsl-btn rsl-btn-sm rsl-btn-install" data-act="civitai-install" data-vidkey="${escapeHtml(vidKey)}" title="下载 .safetensors + 封面 + .civitai.info，并自动增量扫库 + AI 补档加入配方">⬇️ 一键安装入库</button>`;
      } else {
        actionBtnHtml = `<button type="button" class="rsl-btn rsl-btn-sm" data-act="civitai-install" data-vidkey="${escapeHtml(vidKey)}" title="原有配方已足够，若仍想尝鲜可点击下载作为备选">⬇️ 仍安装作备选</button>`;
      }

      crow.innerHTML = `
        ${prevSrc ? `<img class="rsl-lora-thumb" src="${prevSrc}" alt="" />` : `<div class="rsl-lora-thumb">🌐</div>`}
        <div>
          <div class="rsl-rank-row">
            <span class="rsl-rank-badge ${rankCls}">${rankLabel}</span>
            <span class="rsl-pill ${scoreVal >= 80 ? "rsl-pill-ok" : scoreVal >= 65 ? "rsl-pill-warn" : ""}" style="padding:1px 6px; font-size:10px;">${scoreLabel}</span>
            <span style="font-size:10.5px; color:#94a3b8;">建议权重 ${recWeight.toFixed(2)}</span>
          </div>
          <div class="rsl-lora-name">${escapeHtml(item.name)}</div>
          <div class="rsl-lora-meta">
            <b style="color:#6ee7b7;">${escapeHtml(item.base_model)}</b> · ${escapeHtml(item.size_mb)}MB · 下载 ${escapeHtml(item.downloads)}
            ${isInstalled && item.local_rel_path ? `<br/><span style="color:#6ee7b7;">本地文件: ${escapeHtml(item.local_rel_path)}</span>` : ""}
            ${tw ? `<br/>触发词: <span style="color:#93c5fd;">${escapeHtml(tw)}</span>` : ""}
          </div>
          ${decisionBoxHtml}
          <div class="rsl-btn-row" style="margin-top:5px; gap:6px;">
            ${actionBtnHtml}
            <a class="rsl-link" href="${safeHttpUrl(item.civitai_url)}" target="_blank" rel="noopener noreferrer">原页 ↗</a>
            ${isInstalled ? "" : `<a class="rsl-link" style="color:#94a3b8;" href="${safeHttpUrl(item.download_url)}" target="_blank" rel="noopener noreferrer">浏览器下载 ↓</a>`}
          </div>
        </div>
      `;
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
      if (civTitle) civTitle.textContent = `⏳ 正在后台异步检索 C 站「${civ.base_model || ""}」精选榜单...`;
      if (civVerdict) {
        civVerdict.className = "rsl-civ-verdict tone-add";
        civVerdict.textContent = "⚡ 本地画风、角色与提示词已抢先就绪（你现在就能先写入画布！），C 站补搜与视觉去噪排榜正在后台静默加载...";
      }
      civNote.textContent = civ.keywords?.length ? `后台并发检索关键词：${civ.keywords.join(", ")}` : "";
      civCard.classList.remove("rsl-hidden");
      return;
    }

    if ((civ.results && civ.results.length > 0) || (civ.triggered && hasSearchLinks)) {
      if (civTitle) {
        const rankSuffix = civ.vlm_ranked ? " · 视觉去噪精选" : "";
        civTitle.textContent = civ.base_model
          ? `🏆 在线画风推荐榜单（${civ.base_model}${rankSuffix}）`
          : `🏆 在线画风推荐榜单${rankSuffix}`;
      }
      if (civVerdict) {
        const sumText = String(civ.replacement_summary || "").trim();
        if (sumText) {
          const tone = ["replace", "add", "keep"].includes(civ.verdict_tone) ? civ.verdict_tone : "keep";
          civVerdict.className = `rsl-civ-verdict tone-${tone}`;
          civVerdict.textContent = sumText;
        } else {
          civVerdict.className = "rsl-civ-verdict rsl-hidden";
          civVerdict.textContent = "";
        }
      }
      const noteParts = [];
      if (civ.recall_note) noteParts.push(civ.recall_note);
      if (civ.platform_note) noteParts.push(civ.platform_note);
      if (civ.style_prompt) noteParts.push(`提取画风词：${civ.style_prompt}`);
      else if (civ.keywords?.length) noteParts.push(`检索关键词：${civ.keywords.join(", ")}`);
      if (civ.elapsed_sec) noteParts.push(`检索耗时 ${civ.elapsed_sec}s`);
      civNote.textContent = noteParts.join("\n");

      renderCivitaiListItemsInto(civList, civ, "style");
      if (hasSearchLinks) {
        civLinks.innerHTML = [
          slinks.huggingface_search ? `<a class="rsl-btn rsl-btn-sm rsl-link" href="${safeHttpUrl(slinks.huggingface_search)}" target="_blank" rel="noopener noreferrer">🤗 HuggingFace 搜 LoRA ↗</a>` : "",
          slinks.liblib_search ? `<a class="rsl-btn rsl-btn-sm rsl-link" href="${safeHttpUrl(slinks.liblib_search)}" target="_blank" rel="noopener noreferrer">🔍 LiblibAI 搜中文版 ↗</a>` : "",
          slinks.civitai_search ? `<a class="rsl-btn rsl-btn-sm rsl-link" href="${safeHttpUrl(slinks.civitai_search)}" target="_blank" rel="noopener noreferrer">🔍 Civitai 搜画风 ↗</a>` : "",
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
        profile_name: $('[data-in="profile_name"]')?.value?.trim() || expectedProfileForBase(bm),
        base_model: bm.id,
        custom_base_model: bm.customName,
        style_prompt: civMeta.style_prompt || "",
        cache_key: cacheKey || "",
        max_loras: Number($('[data-in="max_loras"]')?.value || 8),
        max_single_weight: Number($('[data-in="max_single_weight"]')?.value || 1.0),
        max_total_weight: Number($('[data-in="max_total_weight"]')?.value || 3.5),
      });
      if (mySeq !== state.asyncCivSeq) return; // Stale request from an earlier image
      if (res?.ok && res.civitai) {
        if (Array.isArray(res.recalled_local_names) && res.recalled_local_names.length && Array.isArray(res.updated_matches)) {
          state.editedMatches = res.updated_matches.map((m) => ({ ...m, checked: m.checked !== false }));
          renderEditableStyleMatchesList(bm.displayName);
        }
        renderCivitaiCard(res.civitai);
        recordAndFormatTokens(res.token_usage);
      } else {
        renderCivitaiCard({ ...(civMeta || {}), deferred: false, results: [], report: res?.error || "后台 C 站补搜未返回结果" });
      }
    } catch (e) {
      if (mySeq !== state.asyncCivSeq) return;
      renderCivitaiCard({ ...(civMeta || {}), deferred: false, results: [], report: `后台 C 站检索异常：${e}` });
    }
  }

  function renderMatchResults(data) {
    const card = $('[data-role="results-card"]');
    const naiCard = $('[data-role="nai-card"]');
    state.lastResult = data;
    state.lastNaiRecipe = data.nai_recipe || null;
    state.editedMatches = (data.matches || []).map((m) => ({ ...m, checked: true }));
    if (data.character_match !== undefined) {
      renderCharacterMatchCard(data.character_match);
    }

    // 6-Dimension Visual Style Breakdown
    const anaCard = $('[data-role="analysis-card"]');
    const anaBody = $('[data-role="analysis-body"]');
    const ana = data.style_analysis || {};
    const anaDims = [
      ["lighting", "光影"],
      ["color", "色彩"],
      ["brushwork", "笔触"],
      ["style", "画风"],
      ["shadows", "阴影"],
      ["texture", "材质"],
    ].filter(([k]) => ana[k]);
    if (anaDims.length > 0) {
      anaBody.innerHTML = anaDims
        .map(([k, lbl]) => `<div><b style="color:#93c5fd;">${lbl}：</b>${escapeHtml(ana[k])}</div>`)
        .join("");
      anaCard.classList.remove("rsl-hidden");
    } else {
      anaCard.classList.add("rsl-hidden");
    }

    // NAI (NovelAI V4/V4.5) Direct Artist-String Card
    const isNaiMode = data.base_model_mode === "nai_prompt" || Boolean(data.nai_recipe);
    if (isNaiMode && data.nai_recipe) {
      const nr = data.nai_recipe;
      $('[data-role="nai-artist-box"]').textContent = nr.artist_string || "(无)";
      $('[data-role="nai-style-box"]').textContent = nr.style_tags || "(无)";
      $('[data-role="nai-neg-box"]').textContent = nr.negative_tags || "";
      const bdEl = $('[data-role="nai-breakdown"]');
      bdEl.innerHTML = (nr.artist_breakdown || [])
        .map((b) => `<div><code style="color:#e9d5ff;">${escapeHtml(b.syntax || b.artist)}</code>${b.role ? ` — ${escapeHtml(b.role)}` : ""}</div>`)
        .join("");
      naiCard.classList.remove("rsl-hidden");
      card.classList.add("rsl-hidden");
    } else {
      naiCard.classList.add("rsl-hidden");
      const cov = Number(data.local_coverage || Math.round(Number(data.fit_score || 0) * 100));
      const pol = data.coverage_policy || null;
      const effThr = Number(pol?.threshold ?? (state.covMode === "manual" ? state.covThreshold : 65));
      const covPassed = pol ? Boolean(pol.passed) : cov >= effThr;
      if (pol) renderCoveragePolicyUI(pol);
      const badge = $('[data-role="fit-badge"]');
      const baseTag = data.base_model_label ? `${data.base_model_label} · ` : "";
      if (data.metadata_hit) {
        badge.className = "rsl-pill rsl-pill-ok";
        badge.textContent = "⚡ PNG 元数据 100% 还原";
        badge.title = "从原图 ComfyUI PNG 元数据直接还原";
      } else if (state.editedMatches.length) {
        badge.className = `rsl-pill ${covPassed ? "rsl-pill-ok" : "rsl-pill-warn"}`;
        const modeIcon = pol?.mode === "manual" ? "🎛️" : "🤖";
        badge.textContent = `${baseTag}匹配 ${cov}% (${modeIcon}${effThr}%) · ${state.editedMatches.length} 款`;
        badge.title = pol?.reason || `本地覆盖度 ${cov}% vs 门槛 ${effThr}%`;
      } else {
        badge.className = "rsl-pill rsl-pill-warn";
        badge.textContent = `${baseTag}本地暂无匹配`;
        badge.title = pol?.reason || "";
      }
      renderEditableStyleMatchesList(data.base_model_label || "");
    }

    renderCivitaiCard(data.civitai || {});
  }

  function renderRefineResultPanel(res) {
    state.lastRefineResult = res;
    const panel = $('[data-role="refine-result"]');
    const scorePill = $('[data-role="refine-score-pill"]');
    const verdictEl = $('[data-role="refine-verdict"]');
    const diffsEl = $('[data-role="refine-diffs"]');
    const adjsEl = $('[data-role="refine-adjs"]');
    const patchesEl = $('[data-role="refine-patches"]');
    const civBox = $('[data-role="refine-civitai-box"]');
    if (!panel) return;

    const sc = Number(res.similarity_score || 0);
    scorePill.textContent = `当前契合度 ${sc}/100`;
    scorePill.className = `rsl-pill ${sc >= 88 ? "rsl-pill-ok" : sc >= 70 ? "rsl-pill-warn" : "rsl-pill-err"}`;
    verdictEl.textContent = res.verdict_summary || "";

    diffsEl.innerHTML = (res.diffs || [])
      .map((d) => {
        const st = String(d.status || "");
        const cls = st.includes("到位") || st.includes("良好")
          ? "rsl-diff-ok"
          : st.includes("偏移") || st.includes("过强")
            ? "rsl-diff-err"
            : "rsl-diff-warn";
        return `<div class="rsl-diff-row"><span class="rsl-diff-tag ${cls}">${escapeHtml(d.dim)}·${escapeHtml(st)}</span><span>${escapeHtml(d.finding)}</span></div>`;
      })
      .join("");

    const adjRows = (res.lora_adjustments || []).map((a) => {
      let badge = "";
      if (a.action === "add") {
        badge = `<span style="color:#6ee7b7; font-weight:700;">+ 新增 ${Number(a.new_weight).toFixed(2)}</span>`;
      } else if (a.action === "remove") {
        badge = `<span style="color:#fca5a5; font-weight:700;">✕ 移除 (原 ${Number(a.old_weight).toFixed(2)})</span>`;
      } else if (a.action === "adjust") {
        const arrow = a.delta > 0 ? "▲" : "▼";
        const col = a.delta > 0 ? "#fde68a" : "#93c5fd";
        badge = `<span style="color:${col}; font-weight:700;">${Number(a.old_weight).toFixed(2)} → ${Number(a.new_weight).toFixed(2)} ${arrow}</span>`;
      } else {
        badge = `<span style="color:#94a3b8;">保持 ${Number(a.new_weight).toFixed(2)}</span>`;
      }
      return `<div class="rsl-adj-item"><b>${escapeHtml(a.display_name || a.filename)}</b> · ${badge}<div style="color:#94a3b8; margin-top:2px;">${escapeHtml(a.reason || "")}</div></div>`;
    });
    adjsEl.innerHTML = adjRows.length
      ? `<div style="font-size:11px; font-weight:600; color:#a5b4fc;">🎛️ 本地 LoRA 权重精修建议：</div>${adjRows.join("")}`
      : "";

    const pNotes = res.prompt_patch_notes || [];
    const negStr = String(res.negative_prompt_patch_str || "").trim();
    const negHtml = negStr
      ? `<div style="margin-top:4px; color:#fda4af;"><b>🛡️ 负面提示词补丁（应用时自动同步画布负面节点）：</b><code>${escapeHtml(negStr)}</code></div>`
      : "";
    patchesEl.innerHTML =
      (pNotes.length
        ? `<div style="font-weight:600; color:#7dd3fc; margin-bottom:3px;">✍️ 提示词补丁说明：</div>${pNotes.map((x) => `<div>• ${escapeHtml(x)}</div>`).join("")}`
        : "已生成优化后的精修提示词。") +
      negHtml +
      (res.recommended_next_step ? `<div style="color:#a5b4fc; margin-top:4px;">💡 ${escapeHtml(res.recommended_next_step)}</div>` : "");

    // v1.8.1 Visual Diff QA -> Civitai Gap Comparison Leaderboard!
    if (civBox) {
      const cg = res.civitai_gap_recommendations || {};
      const cgResults = Array.isArray(cg.results) ? cg.results : [];
      if (cg.triggered && (cgResults.length > 0 || cg.gap_reason)) {
        const tone = ["replace", "add", "keep"].includes(cg.verdict_tone) ? cg.verdict_tone : "add";
        civBox.innerHTML = `
          <div style="font-size:11.5px; font-weight:700; color:#fde68a;">🏆 质检 C 站补差对比推荐（${escapeHtml(cg.base_model || "")}）</div>
          ${cg.gap_reason ? `<div style="font-size:11px; color:#cbd5e1;">缺口诊断：${escapeHtml(cg.gap_reason)}</div>` : ""}
          ${cg.replacement_summary ? `<div class="rsl-civ-verdict tone-${tone}">${escapeHtml(cg.replacement_summary)}</div>` : ""}
          <div data-role="refine-civ-list" style="display:flex; flex-direction:column; gap:5px;"></div>
        `;
        renderCivitaiListItemsInto(civBox.querySelector('[data-role="refine-civ-list"]'), cg, "qa_gap");
        civBox.classList.remove("rsl-hidden");
      } else {
        civBox.innerHTML = "";
        civBox.classList.add("rsl-hidden");
      }
    }

    panel.classList.remove("rsl-hidden");
  }

  function applyRefinePlanToCanvas(rf, { snapshotLabel = "精修方案应用", lockSeed = true } = {}) {
    if (!rf) return { ok: false, message: "暂无精修方案。" };
    try {
      pushHistorySnapshot(snapshotLabel);
      syncUndoHistoryUI();
    } catch {}

    const msgs = [];
    let allOk = true;
    const bm = getSelectedBaseModelInfo();
    const normRefineItem = (x) => {
      const rp = String(x?.rel_path || x?.rel_posix || x?.filename || "").trim();
      const fn = String(x?.filename || (rp ? rp.replace(/\\/g, "/").split("/").pop() : "")).trim();
      return {
        ...x,
        rel_path: rp || fn,
        filename: fn || rp,
        strength_model: Number.isFinite(Number(x?.strength_model)) ? Number(x.strength_model) : 0.5,
        strength_clip: Number.isFinite(Number(x?.strength_clip)) ? Number(x.strength_clip) : Number((Number(x?.strength_model ?? 0.5) * 0.6).toFixed(2)),
        checked: true,
      };
    };

    try {
      if (Array.isArray(rf.updated_style_loras)) {
        state.editedMatches = rf.updated_style_loras.map(normRefineItem).filter((x) => x.rel_path);
        renderEditableStyleMatchesList(bm.displayName);
      }
      if (Array.isArray(rf.updated_char_loras) && rf.updated_char_loras.length) {
        state.editedCharMatches = rf.updated_char_loras.map(normRefineItem).filter((x) => x.rel_path);
      }
      const combined = [
        ...state.editedCharMatches.filter((m) => m.checked && (m.rel_path || m.filename)),
        ...state.editedMatches.filter((m) => m.checked && (m.rel_path || m.filename)),
      ];
      if (combined.length > 0) {
        const replaceOld = Boolean($('[data-in="replace_style_slots"]')?.checked ?? true);
        const lr = applyLorasToCanvas(combined, replaceOld, state.editedCharMatches.some((m) => m.checked));
        msgs.push(lr.message);
        if (!lr.ok) allOk = false;
      }
    } catch (e) {
      allOk = false;
      msgs.push(`❌ LoRA 写入异常：${e?.message || e}`);
    }

    try {
      const cleanRefinedPrompt = String(rf.refined_prompt || "").trim();
      if (cleanRefinedPrompt) {
        if (pwEditor) {
          pwEditor.value = cleanRefinedPrompt;
          pwEditor.dispatchEvent(new Event("input", { bubbles: true }));
        }
        const pr = writePromptToCanvas(cleanRefinedPrompt);
        msgs.push(pr.message);
        if (!pr.ok) allOk = false;
      }
    } catch (e) {
      allOk = false;
      msgs.push(`❌ 正面词写入异常：${e?.message || e}`);
    }

    // Wire negative prompt patch automatically when the workflow has a real negative node!
    try {
      const negStr = String(rf.negative_prompt_patch_str || "").trim();
      if (negStr) {
        const nr = writeNegativePromptToCanvas(negStr, true);
        if (nr.ok) msgs.push(nr.message);
      }
    } catch {}

    try {
      if (lockSeed) {
        const sr = lockCanvasSeed(state.refineGenSeed);
        if (sr.ok) msgs.push(sr.message);
      }
    } catch {}

    return { ok: allOk, message: msgs.join("\n") || "✅ 精修方案已应用！" };
  }

  function showCompareSlider(beforeB64, afterB64, scoreLabel) {
    const box = $('[data-role="refine-compare-box"]');
    const bImg = $('[data-role="compare-before-img"]');
    const aImg = $('[data-role="compare-after-img"]');
    const div = $('[data-role="compare-divider"]');
    const sl = $('[data-in="compare_slider"]');
    const sp = $('[data-role="refine-compare-score"]');
    if (!box || !bImg || !aImg) return;
    bImg.src = beforeB64;
    aImg.src = afterB64;
    if (sl) sl.value = "50";
    aImg.style.clipPath = "inset(0 0 0 50%)";
    if (div) div.style.left = "50%";
    if (sp) sp.textContent = scoreLabel || "左右拖动对比";
    box.classList.remove("rsl-hidden");
  }

  async function runAutoRefineLoop() {
    if (state.autoRefineRunning) return;
    if (state.backendOutdated) {
      showToast("refine-msg", "⚠️ ComfyUI 后台仍是旧版，请先重启 ComfyUI！", "err");
      return;
    }
    if (!state.imageB64) {
      showToast("refine-msg", "请先在上方放入目标参考图！", "err");
      return;
    }
    if (!(await ensureApiReadyOrPrompt("refine-msg"))) return;

    state.autoRefineRunning = true;
    state.autoRefineStopFlag = false;
    const runBtn = $('[data-role="auto-refine-btn"]');
    const stopBtn = $('[data-role="auto-refine-stop-btn"]');
    if (runBtn) runBtn.disabled = true;
    stopBtn?.classList.remove("rsl-hidden");

    const bm = getSelectedBaseModelInfo();
    const shouldStop = () => state.autoRefineStopFlag;
    try {
      pushHistorySnapshot("全自动闭环初图前");
      syncUndoHistoryUI();

      // Round 0: Generate initial draft (or reuse existing captured draft if user already generated one)
      let currentImgB64 = state.refineGenB64;
      let firstImgB64 = currentImgB64;
      if (!currentImgB64) {
        showToast("refine-msg", "🤖 [步骤 1/4] 正在自动提交 ComfyUI 生成第 1 张初图...", "info");
        const gen0 = await submitGraphAndWaitForOutput(180000, shouldStop);
        if (!gen0.ok) {
          showToast("refine-msg", gen0.stopped ? "⏹ 已停止全自动闭环。" : `❌ 初图生成失败：${gen0.error}`, gen0.stopped ? "info" : "err");
          return;
        }
        currentImgB64 = gen0.imageB64;
        firstImgB64 = currentImgB64;
        state.refineGenSeed = gen0.seed ?? null;
        setMiniSlotImage("refine_gen", currentImgB64);
      }

      const scoreHistory = [];
      let latestImgB64 = currentImgB64;
      const MAX_ROUNDS = 2;

      for (let round = 1; round <= MAX_ROUNDS; round++) {
        if (shouldStop()) break;
        showToast("refine-msg", `🤖 [第 ${round}/${MAX_ROUNDS} 轮] 正在对参考图与成图做 48% 特写视觉找茬 + C 站补差分析...`, "info");
        let curPrompt = pwEditor.value.trim();
        if (!curPrompt) {
          const cr = readPromptFromCanvas();
          if (cr.ok && cr.text) {
            curPrompt = cr.text;
            pwEditor.value = curPrompt;
          }
        }
        let activeLoras = [
          ...state.editedCharMatches.filter((m) => m.checked),
          ...state.editedMatches.filter((m) => m.checked),
        ];
        if (!activeLoras.length) activeLoras = readActiveLorasFromCanvas();

        const rf = await apiPost("/refstyle/refine_diff", {
          ref_image_b64: state.imageB64,
          gen_image_b64: latestImgB64,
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
          showToast("refine-msg", `❌ 第 ${round} 轮质检失败：${rf?.error || "未知错误"}`, "err");
          break;
        }
        renderRefineResultPanel(rf);
        recordAndFormatTokens(rf.token_usage);
        const sc = Number(rf.similarity_score || 0);
        scoreHistory.push(sc);

        if (sc >= 90) {
          showToast("refine-msg", `🎉 契合度已达 ${sc}/100（≥90 分达标），全自动闭环完美收工！`, "ok");
          break;
        }
        if (shouldStop()) break;

        showToast("refine-msg", `🤖 [第 ${round}/${MAX_ROUNDS} 轮] 当前 ${sc} 分 → 正在应用精修权重/正负面词并锁种复跑精修图...`, "info");
        applyRefinePlanToCanvas(rf, { snapshotLabel: `自动闭环第${round}轮`, lockSeed: true });

        const genNext = await submitGraphAndWaitForOutput(180000, shouldStop);
        if (!genNext.ok) {
          showToast("refine-msg", genNext.stopped ? "⏹ 已停止复跑。" : `❌ 第 ${round} 轮复跑失败：${genNext.error}`, genNext.stopped ? "info" : "err");
          break;
        }
        latestImgB64 = genNext.imageB64;
        if (genNext.seed != null) state.refineGenSeed = genNext.seed;
        setMiniSlotImage("refine_gen", latestImgB64);
        showCompareSlider(firstImgB64, latestImgB64, `📈 ${scoreHistory.join("分 → ")}分 · 第 ${round} 轮精修完成`);
      }

      if (firstImgB64 && latestImgB64 && firstImgB64 !== latestImgB64) {
        showCompareSlider(firstImgB64, latestImgB64, `📈 初图(${scoreHistory[0] ?? "--"}分) → 精修图`);
        showToast("refine-msg", `✅ 全自动闭环出图完成！拖动下方滑块即可左右对比【初图 vs 精修图】，满意可点「🧠 记住精修」永久沉淀。`, "ok");
      }
    } catch (e) {
      showToast("refine-msg", `❌ 全自动闭环异常：${e}`, "err");
    } finally {
      state.autoRefineRunning = false;
      state.autoRefineStopFlag = false;
      if (runBtn) runBtn.disabled = false;
      stopBtn?.classList.add("rsl-hidden");
    }
  }

  async function runCivitaiInstall(btn, vidKey) {
    if (state.backendOutdated) {
      showToast("main-msg", "⚠️ 当前 ComfyUI 后台仍是旧版代码，请先彻底重启 ComfyUI 后再使用一键安装入库！", "err");
      return;
    }
    const item = state.civitaiInstallItems[vidKey];
    if (!item) return;
    const bm = getSelectedBaseModelInfo();
    const vid = Number(item.version_id || 0);
    btn.disabled = true;
    btn.textContent = "⬇️ 连接 C 站...";
    showToast("main-msg", `⬇️ 正在安全下载「${item.name}」到本地 models/loras/ 并自动入库补档...`, "info");

    let pollTimer = null;
    if (vid > 0) {
      pollTimer = setInterval(async () => {
        try {
          const st = await apiGet(`/refstyle/download_status?version_id=${encodeURIComponent(String(vid))}`);
          if (st?.ok && st.found) {
            if (st.status === "downloading") {
              btn.textContent = st.total_mb > 0 ? `⬇️ ${st.percent}% (${st.downloaded_mb}M)` : `⬇️ ${st.downloaded_mb}M...`;
            } else if (st.status === "verifying") {
              btn.textContent = "🔍 校验文件...";
            } else if (st.status === "indexing") {
              btn.textContent = "🔄 增量扫库...";
            } else if (st.status === "enriching") {
              btn.textContent = "✨ AI 补档中...";
            }
          }
        } catch {}
      }, 650);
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
        let replacedOldName = "";
        if (inst.category === "character") {
          const existsIdx = state.editedCharMatches.findIndex((x) => x.filename === inst.filename);
          if (existsIdx >= 0) state.editedCharMatches[existsIdx] = inst;
          else state.editedCharMatches.push(inst);
        } else {
          // If this leaderboard recommendation explicitly replaces a specific existing local LoRA, uncheck that target cleanly!
          if (item.replacement_action === "replace" && (item.replace_target_filename || item.replace_target_rel_path)) {
            const normP = (s) => String(s || "").replace(/\\/g, "/").toLowerCase();
            const tRel = normP(item.replace_target_rel_path);
            const tFn = String(item.replace_target_filename || "").toLowerCase();
            const oldItem = state.editedMatches.find(
              (m) =>
                (tRel && normP(m.rel_path) === tRel) ||
                (tFn && String(m.filename || "").toLowerCase() === tFn)
            );
            if (oldItem) {
              oldItem.checked = false;
              replacedOldName = oldItem.display_name || oldItem.filename || item.replace_target_name || "";
              oldItem.vlm_reason = `🔄 已由新装《${inst.display_name || inst.filename}》替换（已自动取消勾选）`;
            }
          }
          const existsIdx = state.editedMatches.findIndex((x) => x.filename === inst.filename);
          if (existsIdx >= 0) state.editedMatches[existsIdx] = inst;
          else state.editedMatches.unshift(inst);
          renderEditableStyleMatchesList(bm.displayName);
          const badge = $('[data-role="fit-badge"]');
          if (badge) {
            const activeCnt = state.editedMatches.filter((m) => m.checked).length;
            badge.className = "rsl-pill rsl-pill-ok";
            badge.textContent = replacedOldName
              ? `${bm.displayName} · 已替换并启用 ${activeCnt} 款`
              : `${bm.displayName} · 已含新装 ${activeCnt} 款`;
          }
        }
        const isQaGap = String(vidKey || "").startsWith("qa_gap:");
        const toastTarget = isQaGap ? "refine-msg" : "main-msg";
        if (isQaGap && state.lastRefineResult && Array.isArray(state.lastRefineResult.updated_style_loras)) {
          if (replacedOldName) {
            const normP = (s) => String(s || "").replace(/\\/g, "/").toLowerCase();
            const tRel = normP(item.replace_target_rel_path);
            const tFn = String(item.replace_target_filename || "").toLowerCase();
            state.lastRefineResult.updated_style_loras = state.lastRefineResult.updated_style_loras.filter(
              (m) => !((tRel && normP(m.rel_path) === tRel) || (tFn && String(m.filename || "").toLowerCase() === tFn))
            );
          }
          const qaIdx = state.lastRefineResult.updated_style_loras.findIndex((x) => x.filename === inst.filename);
          if (qaIdx >= 0) state.lastRefineResult.updated_style_loras[qaIdx] = inst;
          else state.lastRefineResult.updated_style_loras.unshift(inst);
        }
        btn.textContent = replacedOldName ? "✅ 已安装并替换原 LoRA" : "✅ 已入库并加入配方";
        const tokStr = recordAndFormatTokens(res.token_usage);
        const swapMsg = replacedOldName
          ? `\n🔄 已自动取消勾选原本地《${replacedOldName}》并换上新装《${inst.display_name || inst.filename}》（权重 ${inst.strength_model}），点「⚡ 一键应用」立即生效！`
          : `\n已自动勾选加入当前${isQaGap ? "精修与主" : ""}配方，可直接点写入画布！`;
        showToast(toastTarget, `${res.report}${tokStr}${swapMsg}`, "ok");
        await refreshStatus();
      } else {
        btn.disabled = false;
        btn.textContent = "⬇️ 重试安装";
        showToast("main-msg", `❌ 安装失败：${res.error || "未知错误"}`, "err");
      }
    } catch (e) {
      btn.disabled = false;
      btn.textContent = "⬇️ 重试安装";
      showToast("main-msg", `❌ 安装异常：${e}`, "err");
    } finally {
      if (pollTimer) clearInterval(pollTimer);
    }
  }

  async function runDirectorCompose(runStyleMatch, triggerBtn) {
    if (state.backendOutdated) {
      showToast("main-msg", "⚠️ ComfyUI 后台尚未重启（仍是旧版），请先彻底重启 ComfyUI 后再使用多图导演台！", "err");
      return;
    }
    if (!state.imageB64) {
      showToast("main-msg", "请先在上方放入「图 A · 画风参考图」！", "err");
      return;
    }
    if (!(await ensureApiReadyOrPrompt("main-msg"))) return;
    const bm = getSelectedBaseModelInfo();
    if (triggerBtn) triggerBtn.disabled = true;
    showToast(
      "main-msg",
      runStyleMatch
        ? `🎭 导演台正在并发执行：图 A 提取「${bm.displayName}」画风 LoRA + 图 B 解耦构图姿态 + 图 C 锁定角色...`
        : "🎭 导演台正在极速合成多图解耦提示词...",
      "info"
    );
    try {
      const activeBuiltins = getActiveBuiltinCharPrompts().join(", ");
      const res = await apiPost("/refstyle/director_compose", {
        style_image_b64: state.imageB64,
        comp_image_b64: state.dirCompB64,
        char_image_b64: state.dirCharB64,
        keep_char_outfit: Boolean($('[data-in="dir_keep_outfit"]')?.checked ?? true),
        active_character_prompt: activeBuiltins,
        triggers: runStyleMatch ? "" : getCheckedTriggersString(),
        director_note: ($('[data-in="dir_note"]')?.value || "").trim(),
        framing_instruction: buildCombinedPromptInstruction(),
        style_mode: $('[data-pw="style_mode"]')?.value || "natural_en",
        run_style_match: Boolean(runStyleMatch),
        enable_character_match: Boolean($('[data-in="enable_character_match"]')?.checked ?? true),
        profile_name: $('[data-in="profile_name"]')?.value?.trim() || "",
        base_model: bm.id,
        custom_base_model: bm.customName,
        max_loras: Number($('[data-in="max_loras"]')?.value || 8),
        max_single_weight: Number($('[data-in="max_single_weight"]')?.value || 1.0),
        max_total_weight: Number($('[data-in="max_total_weight"]')?.value || 3.5),
        slot_exclusive: Boolean($('[data-in="slot_exclusive"]')?.checked ?? true),
        exclude_loras: $('[data-in="exclude_loras"]')?.value?.trim() || "",
        ar_tier: state.arTier,
      });
      if (res.ok) {
        if (res.match_payload) {
          renderMatchResults(res.match_payload);
        } else if (res.character_match) {
          renderCharacterMatchCard(res.character_match);
        }
        if (res.composed_prompt) {
          pwEditor.value = res.composed_prompt;
        }
        state.lastDirectorAspect = res.recommended_aspect || null;
        const plan = res.decoupled_plan || {};
        const planBox = $('[data-role="director-plan-box"]');
        if (planBox) {
          const asp = res.recommended_aspect;
          const aspBtn = asp && asp.source === "comp_b"
            ? `<div style="margin-top:5px;"><button type="button" class="rsl-btn rsl-btn-sm" data-act="director-apply-ar" style="border-color:rgba(167,139,250,0.6); color:#ddd6fe;">📐 套用图 B 画幅 (${asp.width}×${asp.height})</button></div>`
            : "";
          planBox.innerHTML = `
            <div><b>🎨 图 A 画风：</b>${escapeHtml(plan.style_from_a || "")}</div>
            <div><b>🎬 图 B 构图：</b>${escapeHtml(plan.composition_from_b || "")}</div>
            <div><b>👤 图 C 角色：</b>${escapeHtml(plan.character_from_c || "")}</div>
            ${aspBtn}
          `;
          planBox.classList.remove("rsl-hidden");
        }
        const tokStr = recordAndFormatTokens(res.token_usage);
        showToast("main-msg", `✅ 导演台多图解耦合成完成（${res.elapsed_sec}s${tokStr}）！已自动填入下方提示词工坊，可直接点「🚀 全套一键写入」。`, "ok");
        await refreshStatus();
      } else {
        showToast("main-msg", `❌ 导演台合成失败：${res.error || "未知错误"}`, "err");
      }
    } catch (e) {
      showToast("main-msg", `❌ 导演台异常：${e}`, "err");
    } finally {
      if (triggerBtn) triggerBtn.disabled = false;
    }
  }

  // Dropzone events (Main Ref A + Director B/C + Refine Gen)
  const dz = $('[data-role="dropzone"]');
  const fileIn = $('[data-role="file-input"]');
  dz.addEventListener("mouseenter", () => { state.activePasteTarget = "ref_a"; });
  dz.addEventListener("click", (e) => {
    if (e.target.closest("[data-act]")) return;
    state.activePasteTarget = "ref_a";
    fileIn.click();
  });
  fileIn.addEventListener("change", () => {
    if (fileIn.files?.[0]) setReferenceImageFile(fileIn.files[0]);
    fileIn.value = "";
  });
  dz.addEventListener("dragover", (e) => {
    e.preventDefault();
    e.stopPropagation();
    dz.classList.add("dragover");
  });
  dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
  dz.addEventListener("drop", (e) => {
    e.preventDefault();
    e.stopPropagation();
    dz.classList.remove("dragover");
    if (e.dataTransfer?.files?.[0]) setReferenceImageFile(e.dataTransfer.files[0]);
  });

  function bindMiniDropzone(dropRole, inputRole, slotName) {
    const box = $(`[data-role="${dropRole}"]`);
    const inp = $(`[data-role="${inputRole}"]`);
    if (!box || !inp) return;
    box.addEventListener("mouseenter", () => { state.activePasteTarget = slotName; });
    box.addEventListener("focus", () => { state.activePasteTarget = slotName; });
    box.addEventListener("click", (e) => {
      if (e.target.closest("[data-act]")) return;
      state.activePasteTarget = slotName;
      inp.click();
    });
    inp.addEventListener("change", () => {
      if (inp.files?.[0]) setMiniSlotImage(slotName, inp.files[0]);
      inp.value = "";
    });
    box.addEventListener("dragover", (e) => {
      e.preventDefault();
      e.stopPropagation();
      box.classList.add("dragover");
    });
    box.addEventListener("dragleave", () => box.classList.remove("dragover"));
    box.addEventListener("drop", (e) => {
      e.preventDefault();
      e.stopPropagation();
      box.classList.remove("dragover");
      if (e.dataTransfer?.files?.[0]) setMiniSlotImage(slotName, e.dataTransfer.files[0]);
    });
  }
  bindMiniDropzone("dir-b-drop", "dir-b-input", "dir_b");
  bindMiniDropzone("dir-c-drop", "dir-c-input", "dir_c");
  bindMiniDropzone("refine-gen-drop", "refine-gen-input", "refine_gen");

  root.addEventListener("paste", (e) => {
    const items = e.clipboardData?.items || [];
    for (const it of items) {
      if (it.type && it.type.startsWith("image/")) {
        const f = it.getAsFile();
        if (f) {
          if (state.activePasteTarget === "dir_b") {
            setMiniSlotImage("dir_b", f);
            showToast("main-msg", "🎬 已粘贴到「图 B · 构图/姿态」。", "info");
          } else if (state.activePasteTarget === "dir_c") {
            setMiniSlotImage("dir_c", f);
            showToast("main-msg", "👤 已粘贴到「图 C · 角色参考图」。", "info");
          } else if (state.activePasteTarget === "refine_gen") {
            setMiniSlotImage("refine_gen", f);
            showToast("refine-msg", "🖼️ 已粘贴到「刚生成成图」。", "info");
          } else {
            setReferenceImageFile(f);
            showToast("main-msg", "已从剪贴板粘贴参考图。", "info");
          }
          break;
        }
      }
    }
  });

  const pwEditor = $('[data-pw="editor"]');

  function getActiveBuiltinCharPrompts() {
    return (state.editedBuiltinChars || [])
      .filter((b) => b.checked)
      .map((b) => (b.includeOutfit ? b.promptWithOutfit : b.promptIdentityOnly))
      .filter(Boolean);
  }

  function getCheckedTriggersString() {
    const checked = [
      ...state.editedCharMatches.filter((m) => m.checked),
      ...state.editedMatches.filter((m) => m.checked),
    ];
    const trigs = [];
    for (const bp of getActiveBuiltinCharPrompts()) {
      if (bp && !trigs.includes(bp)) trigs.push(bp);
    }
    for (const nt of state.naiCharTags || []) {
      if (nt && !trigs.includes(nt)) trigs.push(nt);
    }
    if (state.lastNaiRecipe?.artist_string) {
      trigs.push(state.lastNaiRecipe.artist_string);
    }
    for (const m of checked) {
      for (const t of m.triggers || []) {
        if (t && !trigs.includes(t)) trigs.push(t);
      }
    }
    return trigs.join(", ");
  }

  async function runCharacterLookup(queryStr, forceCivitai = false, triggerBtn = null) {
    const q = String(queryStr || "").trim();
    if (!q) {
      showToast("main-msg", "请输入角色或组合名（如：芙宁娜 / 知更鸟 / 妄想天使）。", "err");
      return;
    }
    const bm = getSelectedBaseModelInfo();
    if (triggerBtn) triggerBtn.disabled = true;
    showToast(
      "main-msg",
      forceCivitai
        ? `🌐 正在去 C 站严格搜索「${q}」的 ${bm.displayName} LoRA 直链...`
        : `🔍 正在按「${bm.displayName}」查找「${q}」（本地优先 → 内置强识别 → C 站直链）...`,
      "info"
    );
    try {
      const res = await apiPost("/refstyle/character_lookup", {
        query: q,
        base_model: bm.id,
        custom_base_model: bm.customName,
        force_civitai: Boolean(forceCivitai),
      });
      if (res.ok) {
        renderCharacterMatchCard(res);
        const tokStr = recordAndFormatTokens(res.token_usage);
        showToast("main-msg", `${res.report || "✅ 查找完成。"}${tokStr}`, "ok");
      } else {
        showToast("main-msg", res.error || res.report || "查找失败", "err");
      }
    } catch (e) {
      showToast("main-msg", `查找异常：${e}`, "err");
    } finally {
      if (triggerBtn) triggerBtn.disabled = false;
    }
  }

  $('[data-role="builtin-picker-details"]')?.addEventListener("toggle", (ev) => {
    if (ev.target.open) {
      ensureBuiltinCatalogLoaded();
    }
  });
  $('[data-in="builtin_char_filter"]')?.addEventListener("input", () => {
    renderBuiltinPickerGrid();
  });
  $('[data-in="char_manual_query"]')?.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") {
      ev.preventDefault();
      runCharacterLookup($('[data-in="char_manual_query"]').value, false);
    }
  });

  $('[data-cfg="active_provider"]').addEventListener("change", (ev) => {
    populateProviderForm(ev.target.value);
  });

  $('[data-in="base_model"]').addEventListener("change", () => {
    const bm = getSelectedBaseModelInfo();
    try {
      localStorage.setItem("rsl_base_model", bm.id);
    } catch {}
    // Smartly suggest matching resolution tier for SD1.5 vs 1K/1.5K models
    if (bm.id === "sd15" && state.arTier !== "sd15") {
      state.arTier = "sd15";
      const p = ASPECT_RATIO_PRESETS.find((x) => x.id === state.arId);
      if (p) {
        const [nw, nh] = p.sizes.sd15;
        setAspectDimensions(nw, nh, p.id, state.arAutoSync, true);
      } else {
        renderAspectRatioGrid();
      }
      updateRefImageMetaBar();
    } else if (bm.id !== "sd15" && state.arTier === "sd15") {
      state.arTier = "1k";
      const p = ASPECT_RATIO_PRESETS.find((x) => x.id === state.arId);
      if (p) {
        const [nw, nh] = p.sizes["1k"];
        setAspectDimensions(nw, nh, p.id, state.arAutoSync, true);
      } else {
        renderAspectRatioGrid();
      }
      updateRefImageMetaBar();
    }
    syncBaseModelUI(true);
  });

  $('[data-in="ar_width"]')?.addEventListener("change", () => {
    const w = Number($('[data-in="ar_width"]').value || state.arWidth);
    const h = Number($('[data-in="ar_height"]').value || state.arHeight);
    setAspectDimensions(w, h, "", state.arAutoSync, false);
  });
  $('[data-in="ar_height"]')?.addEventListener("change", () => {
    const w = Number($('[data-in="ar_width"]').value || state.arWidth);
    const h = Number($('[data-in="ar_height"]').value || state.arHeight);
    setAspectDimensions(w, h, "", state.arAutoSync, false);
  });
  $('[data-in="ar_auto_sync"]')?.addEventListener("change", (ev) => {
    state.arAutoSync = Boolean(ev.target.checked);
    saveAspectPrefs();
  });
  $('[data-in="cov_threshold"]')?.addEventListener("input", (ev) => {
    state.covThreshold = Math.max(0, Math.min(100, Math.round(Number(ev.target.value || 65))));
    saveCoveragePolicyPrefs();
    renderCoveragePolicyUI();
  });

  $('[data-in="custom_base_model"]').addEventListener("input", () => {
    const val = ($('[data-in="custom_base_model"]').value || "").trim();
    try {
      localStorage.setItem("rsl_custom_base_model", val);
    } catch {}
    syncBaseModelUI(false);
  });

  root.addEventListener("click", async (ev) => {
    const btn = ev.target.closest("[data-act]");
    if (!btn) return;
    const act = btn.getAttribute("data-act");

    if (act === "settings") {
      await openSettings(false);
    } else if (act === "open-settings-pill") {
      await openSettings(true);
    } else if (act === "close-settings") {
      $('[data-role="settings-drawer"]').classList.add("rsl-hidden");
      syncSettingsToggleBtn();
    } else if (act === "dismiss-update") {
      $('[data-role="update-banner"]').classList.add("rsl-hidden");
    } else if (act === "check-update") {
      showToast("main-msg", "🔄 正在检查 GitHub 最新版本...", "info");
      await checkForUpdates(true);
    } else if (act === "scroll-ar") {
      $('[data-role="aspect-card"]')?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      updateCanvasResolutionBadge();
    } else if (act === "cov-mode") {
      const m = btn.getAttribute("data-cmode") === "manual" ? "manual" : "auto";
      state.covMode = m;
      saveCoveragePolicyPrefs();
      renderCoveragePolicyUI();
    } else if (act === "cov-preset") {
      const v = Math.max(0, Math.min(100, Math.round(Number(btn.getAttribute("data-cval") || 65))));
      state.covMode = "manual";
      state.covThreshold = v;
      saveCoveragePolicyPrefs();
      renderCoveragePolicyUI();
    } else if (act === "ar-tier") {
      const tier = btn.getAttribute("data-tier") || "1k";
      state.arTier = tier;
      const preset = ASPECT_RATIO_PRESETS.find((p) => p.id === state.arId);
      if (preset && preset.sizes[tier]) {
        const [nw, nh] = preset.sizes[tier];
        setAspectDimensions(nw, nh, preset.id, state.arAutoSync, true);
      } else {
        const [nw, nh] = computeAlignedResolution(state.arWidth, state.arHeight, tier);
        setAspectDimensions(nw, nh, "", state.arAutoSync, true);
      }
      updateRefImageMetaBar();
    } else if (act === "ar-pick") {
      const arid = btn.getAttribute("data-arid") || "2:3";
      const preset = ASPECT_RATIO_PRESETS.find((p) => p.id === arid);
      if (preset) {
        const [nw, nh] = preset.sizes[state.arTier] || preset.sizes["1k"];
        setAspectDimensions(nw, nh, preset.id, state.arAutoSync, false);
      }
    } else if (act === "ar-swap") {
      setAspectDimensions(state.arHeight, state.arWidth, "", state.arAutoSync, false);
    } else if (act === "ar-match-ref") {
      ev.stopPropagation();
      if (!state.refNaturalW || !state.refNaturalH) {
        const pImg = $('[data-role="preview-img"]');
        if (pImg && pImg.naturalWidth > 0 && pImg.naturalHeight > 0) {
          state.refNaturalW = pImg.naturalWidth;
          state.refNaturalH = pImg.naturalHeight;
        }
      }
      if (!state.refNaturalW || !state.refNaturalH) {
        showToast("ar-msg", "请先放入参考图。", "info");
        return;
      }
      const [nw, nh] = computeAlignedResolution(state.refNaturalW, state.refNaturalH, state.arTier);
      setAspectDimensions(nw, nh, "", true, false);
      const origLabel = "📐 套用原图画幅";
      btn.textContent = `✅ 已套用 ${nw}×${nh}`;
      clearTimeout(btn._rslResetTimer);
      btn._rslResetTimer = setTimeout(() => { btn.textContent = origLabel; }, 1600);
    } else if (act === "ar-read-canvas") {
      const r = readResolutionFromCanvas();
      if (r.ok) {
        setAspectDimensions(r.width, r.height, "", false, true);
        showToast("ar-msg", `📥 已读取画布「${r.nodeName}」当前尺寸：${r.width}×${r.height}`, "ok");
      } else {
        showToast("ar-msg", r.message, "err");
      }
    } else if (act === "ar-apply-canvas") {
      const w = Number($('[data-in="ar_width"]')?.value || state.arWidth);
      const h = Number($('[data-in="ar_height"]')?.value || state.arHeight);
      setAspectDimensions(w, h, "", true, false);
    } else if (act === "toggle-framing") {
      const fid = btn.getAttribute("data-fid") || "";
      if (!fid) return;
      const shotGroup = ["closeup", "halfbody", "fullbody"];
      const angleGroup = ["highangle", "lowangle"];
      if (state.activeFramingIds.includes(fid)) {
        state.activeFramingIds = state.activeFramingIds.filter((x) => x !== fid);
      } else {
        if (shotGroup.includes(fid)) {
          state.activeFramingIds = state.activeFramingIds.filter((x) => !shotGroup.includes(x));
        } else if (angleGroup.includes(fid)) {
          state.activeFramingIds = state.activeFramingIds.filter((x) => !angleGroup.includes(x));
        }
        state.activeFramingIds.push(fid);
      }
      renderFramingChips();
    } else if (act === "clear-vlm-key") {
      const pid = $('[data-cfg="active_provider"]').value;
      const res = await apiPost("/refstyle/config", { providers: { [pid]: { api_key: "__CLEAR__" } } });
      if (res.ok) {
        state.cachedConfig = res.config;
        populateProviderForm(pid);
        showToast("settings-msg", `已清除 '${pid}' 的本地 API Key。`, "ok");
        await refreshStatus();
      } else {
        showToast("settings-msg", res.error || "清除失败", "err");
      }
    } else if (act === "clear-civ-key") {
      const res = await apiPost("/refstyle/config", { civitai_api_key: "__CLEAR__" });
      if (res.ok) {
        state.cachedConfig = res.config;
        $('[data-cfg="civitai_api_key"]').value = "";
        $('[data-role="civ-key-state"]').textContent = "（可选）";
        showToast("settings-msg", "已清除本地 Civitai Key。", "ok");
      } else {
        showToast("settings-msg", res.error || "清除失败", "err");
      }
    } else if (act === "save-settings") {
      btn.disabled = true;
      try {
        const pid = $('[data-cfg="active_provider"]').value;
        const patch = {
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
        };
        const res = await apiPost("/refstyle/config", patch);
        if (res.ok) {
          state.cachedConfig = res.config;
          populateProviderForm(pid);
          $('[data-cfg="civitai_api_key"]').value = "";
          showToast("settings-msg", "✅ 已安全保存！", "ok");
          await refreshStatus();
        } else {
          showToast("settings-msg", res.error || "保存失败", "err");
        }
      } catch (e) {
        showToast("settings-msg", `保存异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "test-api") {
      btn.disabled = true;
      showToast("settings-msg", "正在测试连通性与识图支持...", "info");
      try {
        const pid = $('[data-cfg="active_provider"]').value;
        const override_config = {
          protocol: $('[data-cfg="protocol"]').value,
          api_base: $('[data-cfg="api_base"]').value.trim(),
          model: $('[data-cfg="model"]').value.trim(),
          api_key: $('[data-cfg="api_key"]').value.trim(),
          http_proxy: $('[data-cfg="http_proxy"]').value.trim(),
        };
        const res = await apiPost("/refstyle/test_api", { provider: pid, override_config });
        showToast("settings-msg", res.message || JSON.stringify(res), res.ok ? "ok" : "err");
      } catch (e) {
        showToast("settings-msg", `测试异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "enrich-notes") {
      if (state.backendOutdated) {
        showToast("main-msg", "⚠️ 当前 ComfyUI 后台仍是旧版代码，请先彻底重启 ComfyUI 后再使用 AI 补档！", "err");
        return;
      }
      const bm = getSelectedBaseModelInfo();
      if (bm.mode === "nai_prompt") {
        showToast("main-msg", "✨ 当前为 NAI 画师串模式，无需为本地 LoRA 生成风格档案。", "info");
        return;
      }
      if (!(await ensureApiReadyOrPrompt("main-msg"))) return;
      btn.disabled = true;
      showToast(
        "main-msg",
        `✨ 正在用极速模式为「${bm.displayName}」缺少中文说明的本地风格 LoRA 批量生成六维风格档案（永久缓存）...`,
        "info"
      );
      try {
        const res = await apiPost("/refstyle/enrich_notes", {
          profile_name: $('[data-in="profile_name"]').value.trim(),
          base_model: bm.id,
          custom_base_model: bm.customName,
          overwrite_existing: false,
        });
        const tokStr = recordAndFormatTokens(res.token_usage);
        if (res.ok) {
          showToast("main-msg", `${res.report}${tokStr}`, "ok");
          await refreshStatus();
        } else {
          showToast("main-msg", res.error || res.report || "AI 补档失败", "err");
        }
      } catch (e) {
        showToast("main-msg", `AI 补档异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "index") {
      if (state.backendOutdated) {
        showToast("main-msg", `⚠️ 当前 ComfyUI 后台仍是旧版代码，请先彻底关闭并重启 ComfyUI 后再按底模扫库！`, "err");
        return;
      }
      const bm = getSelectedBaseModelInfo();
      if (bm.mode === "nai_prompt") {
        showToast("main-msg", "✨ 当前为 NAI (NovelAI) 画师串模式，无需扫描本地 LoRA，直接拖入参考图识别即可。", "info");
        return;
      }
      btn.disabled = true;
      showToast("main-msg", `🔄 正在按「${bm.displayName}」底模增量扫描本地风格 LoRA...`, "info");
      try {
        const res = await apiPost("/refstyle/index", {
          profile_name: $('[data-in="profile_name"]').value.trim(),
          base_model: bm.id,
          custom_base_model: bm.customName,
          force_rebuild: false,
        });
        if (res.ok) {
          showToast("main-msg", res.report, "ok");
          await refreshStatus();
        } else {
          showToast("main-msg", res.error || "扫库失败", "err");
        }
      } catch (e) {
        showToast("main-msg", `扫库异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "match" || act === "match-force") {
      const forceRefresh = act === "match-force";
      if (state.backendOutdated) {
        showToast(
          "main-msg",
          `⚠️ ComfyUI 后台尚未重启（仍是旧版 Python 代码），多底模隔离无法生效！请先彻底关闭 ComfyUI 进程并重新启动，再强刷页面（Ctrl+Shift+R）。`,
          "err"
        );
        return;
      }
      if (!state.imageB64) {
        showToast("main-msg", "请先点击、拖入或 Ctrl+V 粘贴一张参考图！", "err");
        return;
      }
      const bm = getSelectedBaseModelInfo();
      if (bm.id === "custom" && !bm.customName) {
        showToast("main-msg", "请先在下方输入自定义底模名称（如 HiDream / Chroma / Lumina 2）。", "err");
        $('[data-in="custom_base_model"]')?.focus();
        return;
      }
      const matchBtn = $('[data-role="match-btn"]');
      const forceBtn = $('[data-role="match-force-btn"]');
      if (matchBtn) matchBtn.disabled = true;
      if (forceBtn) forceBtn.disabled = true;
      const manualQ = $('[data-in="manual_query"]').value.trim();
      if (!manualQ && !$('[data-in="read_png_metadata"]').checked) {
        if (!(await ensureApiReadyOrPrompt("main-msg"))) {
          if (matchBtn) matchBtn.disabled = false;
          if (forceBtn) forceBtn.disabled = false;
          return;
        }
      }
      const wantConcRev = Boolean($('[data-in="concurrent_reverse"]')?.checked ?? true) && !manualQ && bm.mode !== "nai_prompt";
      const wantAutoWrite = Boolean($('[data-in="auto_write_after_match"]')?.checked);
      const guards = computePromptGuardOptions(bm);
      showToast(
        "main-msg",
        manualQ
          ? `🌐 正在按「${manualQ}」直搜 ${bm.displayName} 风格 LoRA...`
          : bm.mode === "nai_prompt"
            ? "🧠 正在生成 NAI (NovelAI V4/V4.5) 专属画师串、风格标签与角色标签..."
            : forceRefresh
              ? `🔄 正在跳过缓存重新并发解析「${bm.displayName}」画风 · 角色${wantConcRev ? " · 净化提示词" : ""}...`
              : `⚡ 正在三线并发解析「${bm.displayName}」画风 · 角色${wantConcRev ? " · 净化反推词" : ""}（C 站补搜异步不阻塞，同图自动命中 0 Token 缓存）...`,
        "info"
      );
      try {
        const res = await apiPost("/refstyle/match", {
          image_b64: state.imageB64,
          profile_name: $('[data-in="profile_name"]').value.trim(),
          base_model: bm.id,
          custom_base_model: bm.customName,
          max_loras: Number($('[data-in="max_loras"]').value || 8),
          max_single_weight: Number($('[data-in="max_single_weight"]').value || 1.0),
          max_total_weight: Number($('[data-in="max_total_weight"]').value || 3.5),
          slot_exclusive: $('[data-in="slot_exclusive"]').checked,
          read_png_metadata: $('[data-in="read_png_metadata"]').checked,
          enable_character_match: $('[data-in="enable_character_match"]').checked,
          exclude_loras: $('[data-in="exclude_loras"]').value.trim(),
          manual_query: manualQ,
          coverage_threshold_mode: state.covMode,
          coverage_threshold: state.covThreshold,
          force_refresh: forceRefresh,
          hd_precision_mode: Boolean($('[data-in="hd_precision_mode"]')?.checked),
          defer_civitai: !manualQ && bm.mode !== "nai_prompt",
          include_prompt_reverse: wantConcRev,
          style_mode: $('[data-pw="style_mode"]')?.value || bm.default_prompt_mode || "natural_en",
          lora_first_purify: Boolean($('[data-pw="lora_first_purify"]')?.checked ?? true),
          strip_outfit: guards.strip_outfit,
          aspect_id: guards.aspect_id,
          framing_hint: guards.framing_hint,
          extra_instruction: buildCombinedPromptInstruction(),
        });
        if (res.ok) {
          renderMatchResults(res);
          const stripOutfitEl = $('[data-pw="strip_outfit"]');
          if (stripOutfitEl && state.editedCharMatches.some((c) => c.checked && c.rel_path)) {
            stripOutfitEl.checked = true;
          }
          // Fill concurrently reversed purified prompt directly into Prompt Workbench!
          const rpr = res.reversed_prompt_result;
          let revTag = "";
          if (rpr?.ok && rpr.prompt) {
            pwEditor.value = rpr.prompt;
            revTag = rpr.purified_medium ? " · ✍️并发净化反推词已填入" : " · ✍️并发反推词已填入";
          }
          forceBtn?.classList.remove("rsl-hidden");
          const tokStr = recordAndFormatTokens(res.token_usage);
          if (res.vlm_error) {
            showToast("main-msg", `⚠️ ${res.vlm_error}`, "err");
          } else if (res.cache_hit) {
            showToast("main-msg", `⚡ 命中同图本地缓存（0 Token · 秒出结果）${revTag}！如需重跑点右侧「🔄 重算」。`, "ok");
          } else if (res.nai_recipe) {
            showToast("main-msg", `✅ NAI 画师串与标签配方已生成${tokStr}！可直接一键复制或送入提示词工坊。`, "ok");
          } else {
            const rp = res.review_pipeline || {};
            const extraBits = [];
            if (rp.mode === "three_stage_hd_precision") extraBits.push("🔬超清Top3决胜");
            else if (rp.mode === "two_stage_hd") extraBits.push(`两阶段漏斗+${rp.hd_tiles || 0}张大图`);
            else if (rp.used_detail_crop) extraBits.push(`特写+${rp.hd_tiles || 0}张大图`);
            if (rp.fewshot_cases > 0) extraBits.push(`🧠${rp.fewshot_cases}条实战记忆`);
            const modeTag = extraBits.length ? ` · ${extraBits.join(" · ")}` : "";
            const asyncTag = res.civitai?.deferred ? "（C 站补搜已在后台静默加载）" : "";
            showToast("main-msg", `✅ 解析完成${tokStr}${modeTag}${revTag}${asyncTag}！`, "ok");
          }
          // Non-blocking background Civitai fetch (passes cache_key so results merge back into SHA256 cache!)
          if (res.civitai?.deferred) {
            runDeferredCivitaiBackground(res.civitai, bm, res.cache_key || "");
          }
          // Optional auto-write directly onto ComfyUI canvas!
          if (wantAutoWrite && !res.vlm_error) {
            $('[data-act="pw-apply-all"]')?.click();
          }
          await refreshStatus();
        } else {
          showToast("main-msg", res.error || "识别失败", "err");
        }
      } catch (e) {
        showToast("main-msg", `识别异常：${e}`, "err");
      } finally {
        if (matchBtn) matchBtn.disabled = false;
        if (forceBtn) forceBtn.disabled = false;
      }
    } else if (act === "char-lookup") {
      await runCharacterLookup($('[data-in="char_manual_query"]').value, false, btn);
    } else if (act === "pick-builtin-char") {
      const cid = btn.getAttribute("data-cid") || "";
      if (cid) {
        const det = $('[data-role="builtin-picker-details"]');
        if (det) det.open = false;
        await runCharacterLookup(cid, false, btn);
      }
    } else if (act === "builtin-franchise") {
      state.builtinFranchiseFilter = btn.getAttribute("data-franchise") || "全部";
      renderBuiltinPickerGrid();
    } else if (act === "builtin-fidelity") {
      state.builtinFidelityFilter = btn.getAttribute("data-fidelity") || "all";
      renderBuiltinPickerGrid();
    } else if (act === "char-force-civitai") {
      const q = btn.getAttribute("data-query") || "";
      await runCharacterLookup(q, true, btn);
    } else if (act === "builtin-copy" || act === "builtin-to-pw") {
      const bIdx = Number(btn.getAttribute("data-bidx"));
      const item = state.editedBuiltinChars[bIdx];
      if (!item) return;
      const txt = item.includeOutfit ? item.promptWithOutfit : item.promptIdentityOnly;
      if (!txt) return;
      if (act === "builtin-copy") {
        try {
          await navigator.clipboard.writeText(txt);
          showToast("main-msg", `📋 已复制「${item.nameZh}」高还原角色词！`, "ok");
        } catch {
          showToast("main-msg", `请手动复制：${txt}`, "info");
        }
      } else {
        const cur = pwEditor.value.trim();
        pwEditor.value = cur ? `${txt}, ${cur}` : txt;
        showToast("pw-msg", `✅ 已将「${item.nameZh}」原生角色锚点写入工坊！`, "ok");
      }
    } else if (act === "nai-copy-full" || act === "nai-copy-artists" || act === "nai-copy-neg") {
      const nr = state.lastNaiRecipe || {};
      let txt = "";
      if (act === "nai-copy-full") {
        const charPrefix = (state.naiCharTags || []).join(", ");
        txt = [charPrefix, nr.full_positive_recipe || ""].filter(Boolean).join(", ");
      } else if (act === "nai-copy-artists") {
        txt = nr.artist_string || "";
      } else {
        txt = nr.negative_tags || "";
      }
      if (!txt) {
        showToast("main-msg", "当前没有可复制的 NAI 内容。", "info");
        return;
      }
      try {
        await navigator.clipboard.writeText(txt);
        showToast("main-msg", "📋 已复制到剪贴板！", "ok");
      } catch {
        showToast("main-msg", `请手动复制：${txt}`, "info");
      }
    } else if (act === "nai-to-pw") {
      const nr = state.lastNaiRecipe || {};
      const charPrefix = (state.naiCharTags || []).join(", ");
      const fullTxt = [charPrefix, nr.full_positive_recipe || ""].filter(Boolean).join(", ");
      if (fullTxt) {
        pwEditor.value = fullTxt;
        const pwSel = $('[data-pw="style_mode"]');
        if (pwSel) pwSel.value = "nai_artist";
        showToast("pw-msg", "✍️ 已将 NAI 完整画师串与标签配方填入工坊！", "ok");
      }
    } else if (act === "copy-text") {
      const txt = btn.getAttribute("data-copy") || "";
      if (txt) {
        try {
          await navigator.clipboard.writeText(txt);
          showToast("main-msg", `📋 已复制：${txt}`, "ok");
        } catch {
          showToast("main-msg", `请手动复制：${txt}`, "info");
        }
      }
    } else if (act === "append-pw") {
      const txt = (btn.getAttribute("data-copy") || "").trim();
      if (txt) {
        const cur = pwEditor.value.trim();
        pwEditor.value = cur ? `${txt}, ${cur}` : txt;
        showToast("pw-msg", `✅ 已插入角色标签：${txt}`, "ok");
      }
    } else if (act === "apply-canvas") {
      const checkedChars = state.editedCharMatches.filter((m) => m.checked);
      const checkedStyles = state.editedMatches.filter((m) => m.checked);
      const combined = [...checkedChars, ...checkedStyles];
      const replaceOld = $('[data-in="replace_style_slots"]').checked;
      const r = applyLorasToCanvas(combined, replaceOld, checkedChars.length > 0);
      showToast("main-msg", r.message, r.ok ? "ok" : "err");
    } else if (act === "copy-triggers") {
      const txt = getCheckedTriggersString();
      if (!txt) {
        showToast("main-msg", "当前勾选的 LoRA 无需额外触发词。", "info");
        return;
      }
      try {
        await navigator.clipboard.writeText(txt);
        showToast("main-msg", `📋 已复制触发词：${txt}`, "ok");
      } catch {
        showToast("main-msg", `请手动复制：${txt}`, "info");
      }
    } else if (act === "pw-read-canvas") {
      const r = readPromptFromCanvas();
      if (r.ok) {
        pwEditor.value = r.text;
        showToast("pw-msg", `📥 已读取「${r.nodeName}」当前提示词。`, "ok");
      } else {
        showToast("pw-msg", r.message, "err");
      }
    } else if (act === "pw-add-triggers") {
      const trigs = getCheckedTriggersString();
      if (!trigs) {
        showToast("pw-msg", "当前勾选的 LoRA 无强制触发词。", "info");
        return;
      }
      const cur = pwEditor.value.trim();
      const toAdd = trigs
        .split(",")
        .map((s) => s.trim())
        .filter((s) => s && !cur.toLowerCase().includes(s.toLowerCase()));
      if (!toAdd.length) {
        showToast("pw-msg", "触发词已存在。", "info");
        return;
      }
      pwEditor.value = cur ? `${toAdd.join(", ")}, ${cur}` : toAdd.join(", ");
      showToast("pw-msg", `✅ 已插入：${toAdd.join(", ")}`, "ok");
    } else if (act === "pw-reverse-full" || act === "pw-reverse-style") {
      if (!(await ensureApiReadyOrPrompt("pw-msg"))) return;
      if (!state.imageB64) {
        showToast("pw-msg", "请先在上方放入一张参考图！", "err");
        return;
      }
      btn.disabled = true;
      const scope = act === "pw-reverse-style" ? "style_only" : "full";
      showToast("pw-msg", scope === "style_only" ? "🎨 正在反推纯画风/光影提示词..." : "🖼️ 正在反推参考图提示词...", "info");
      try {
        const bm = getSelectedBaseModelInfo();
        const guards = computePromptGuardOptions(bm);
        const res = await apiPost("/refstyle/prompt_reverse", {
          image_b64: state.imageB64,
          style_mode: $('[data-pw="style_mode"]').value,
          reverse_scope: scope,
          triggers: scope === "full" ? getCheckedTriggersString() : "",
          extra_instruction: buildCombinedPromptInstruction(),
          base_model: bm.id,
          custom_base_model: bm.customName,
          ...guards,
        });
        if (res.ok && res.prompt) {
          pwEditor.value = res.prompt;
          const tokStr = recordAndFormatTokens(res.token_usage);
          const tags = [];
          if (res.purified_medium) tags.push(`零媒介词净化${res.stripped_medium_hits > 0 ? `(去${res.stripped_medium_hits}词)` : ""}`);
          if (res.stripped_outfit) tags.push("服装已让位");
          if (res.aligned_aspect) tags.push(`锁${res.aligned_aspect}构图`);
          const gStr = tags.length ? ` · ${tags.join(" · ")}` : "";
          showToast("pw-msg", `✅ 反推完成（${res.elapsed_sec}s${tokStr}${gStr}）！`, "ok");
        } else {
          showToast("pw-msg", res.error || "反推失败，请检查设置中的视觉 API。", "err");
        }
      } catch (e) {
        showToast("pw-msg", `反推异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "pw-enhance" || act === "pw-fuse-ref" || act === "pw-translate" || act === "pw-concise") {
      if (!(await ensureApiReadyOrPrompt("pw-msg"))) return;
      const draft = pwEditor.value.trim();
      if (!draft) {
        showToast("pw-msg", "请先输入想法或点上方反推/读画布。", "err");
        return;
      }
      const actionMap = {
        "pw-enhance": ["enhance", "✨ 正在扩写润色..."],
        "pw-fuse-ref": ["fuse_ref", "🎭 正在融合参考图画风..."],
        "pw-translate": ["translate_en", "🌐 正在精准英译..."],
        "pw-concise": ["concise", "✂️ 正在精简提纯..."],
      };
      const [apiAct, msgTxt] = actionMap[act];
      if (apiAct === "fuse_ref" && !state.imageB64) {
        showToast("pw-msg", "「融合画风」需要先在上方放入参考图！", "err");
        return;
      }
      btn.disabled = true;
      showToast("pw-msg", msgTxt, "info");
      try {
        const bm = getSelectedBaseModelInfo();
        const guards = computePromptGuardOptions(bm);
        const res = await apiPost("/refstyle/prompt_optimize", {
          draft_prompt: draft,
          action: apiAct,
          style_mode: apiAct === "translate_en" ? "natural_en" : $('[data-pw="style_mode"]').value,
          image_b64: apiAct === "fuse_ref" ? state.imageB64 : "",
          triggers: getCheckedTriggersString(),
          user_instruction: buildCombinedPromptInstruction(),
          base_model: bm.id,
          custom_base_model: bm.customName,
          ...guards,
        });
        if (res.ok && res.prompt) {
          pwEditor.value = res.prompt;
          const tokStr = recordAndFormatTokens(res.token_usage);
          const tags = [];
          if (res.purified_medium) tags.push(`零媒介词净化${res.stripped_medium_hits > 0 ? `(去${res.stripped_medium_hits}词)` : ""}`);
          if (res.stripped_outfit) tags.push("服装已让位");
          if (res.aligned_aspect) tags.push(`锁${res.aligned_aspect}构图`);
          const gStr = tags.length ? ` · ${tags.join(" · ")}` : "";
          showToast("pw-msg", `✅ 优化完成（${res.elapsed_sec}s${tokStr}${gStr}）！`, "ok");
        } else {
          showToast("pw-msg", res.error || "优化失败，请检查设置中的 API。", "err");
        }
      } catch (e) {
        showToast("pw-msg", `优化异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "open-gallery" || act === "open-gallery-chars") {
      if (state.backendOutdated) {
        showToast("main-msg", "⚠️ ComfyUI 后台尚未重启（仍是旧版），请先重启 ComfyUI 后再打开大屏风格走廊！", "err");
        return;
      }
      await openStyleGalleryModal({
        app,
        apiGet,
        apiPost,
        apiDelete,
        buildApiUrl,
        applyLorasToCanvas,
        writePromptToCanvas,
        applyResolutionToCanvas,
        findPrimaryPositivePromptWidget,
        findPrimaryResolutionTarget,
        setNodeWidgetVal,
        initialTab: act === "open-gallery-chars" ? "characters" : "gallery",
        onAppliedToSidebar: ({ card, prompt, width, height, arId }) => {
          if (prompt && pwEditor) pwEditor.value = prompt;
          if (width && height) {
            setAspectDimensions(width, height, arId || "", false, false);
            updateCanvasResolutionBadge();
          }
          syncUndoHistoryUI();
          showToast("main-msg", `🏛️ 已从风格走廊写入「${card?.title || ""}」到画布！`, "ok");
        },
        onUndoApplied: ({ prompt, width, height }) => {
          if (typeof prompt === "string" && pwEditor) pwEditor.value = prompt;
          if (width && height) {
            setAspectDimensions(width, height, "", false, false);
            updateCanvasResolutionBadge();
          }
          syncUndoHistoryUI();
        },
        onGalleryCountChanged: (gc) => {
          const gBtn = $('[data-role="gallery-btn"]');
          if (gBtn && gc?.total_count > 0) gBtn.textContent = `🏛️ 走廊(${gc.total_count})`;
        },
      });
    } else if (act === "undo-canvas-write") {
      const ur = restoreHistorySnapshot(null, {
        onPromptRestored: (txt) => {
          if (pwEditor) pwEditor.value = txt;
        },
        onResolutionRestored: (w, h) => {
          setAspectDimensions(w, h, "", false, false);
          updateCanvasResolutionBadge();
        },
      });
      syncUndoHistoryUI();
      showToast("pw-msg", ur.message, ur.ok ? "ok" : "err");
    } else if (act === "toggle-history") {
      const drawer = $('[data-role="history-drawer"]');
      if (drawer) {
        const willOpen = drawer.classList.contains("rsl-hidden");
        drawer.classList.toggle("rsl-hidden", !willOpen);
        if (willOpen) renderHistoryDrawer();
      }
    } else if (act === "restore-history-snap") {
      const sid = btn.getAttribute("data-snapid") || "";
      const ur = restoreHistorySnapshot(sid, {
        onPromptRestored: (txt) => {
          if (pwEditor) pwEditor.value = txt;
        },
        onResolutionRestored: (w, h) => {
          setAspectDimensions(w, h, "", false, false);
          updateCanvasResolutionBadge();
        },
      });
      syncUndoHistoryUI();
      showToast("pw-msg", ur.message, ur.ok ? "ok" : "err");
    } else if (act === "pw-write-canvas") {
      const r = writePromptToCanvas(pwEditor.value);
      showToast("pw-msg", r.message, r.ok ? "ok" : "err");
    } else if (act === "pw-apply-all") {
      pushHistorySnapshot("全套一键写入");
      syncUndoHistoryUI();
      const msgs = [];
      let allOk = true;
      const checkedChars = state.editedCharMatches.filter((m) => m.checked);
      const checkedStyles = state.editedMatches.filter((m) => m.checked);
      const combined = [...checkedChars, ...checkedStyles];
      if (combined.length > 0) {
        const replaceOld = $('[data-in="replace_style_slots"]').checked;
        const lr = applyLorasToCanvas(combined, replaceOld, checkedChars.length > 0);
        msgs.push(lr.message);
        if (!lr.ok) allOk = false;
      }
      let finalPrompt = pwEditor.value.trim();
      const builtinPrompts = getActiveBuiltinCharPrompts();
      if (builtinPrompts.length > 0) {
        const missingBuiltins = builtinPrompts.filter(
          (bp) => !finalPrompt.toLowerCase().includes(bp.slice(0, 32).toLowerCase())
        );
        if (missingBuiltins.length > 0) {
          finalPrompt = finalPrompt ? `${missingBuiltins.join(", ")}, ${finalPrompt}` : missingBuiltins.join(", ");
          pwEditor.value = finalPrompt;
        }
      }
      if (finalPrompt) {
        const pr = writePromptToCanvas(finalPrompt);
        msgs.push(pr.message);
        if (!pr.ok) allOk = false;
      }
      // Also sync the chosen Aspect Ratio / Resolution directly onto the canvas Latent node!
      const arRes = applyResolutionToCanvas(state.arWidth, state.arHeight);
      if (arRes.ok) {
        msgs.push(arRes.message);
        updateCanvasResolutionBadge();
      }
      if (!msgs.length) {
        showToast("pw-msg", "请先识别勾选 LoRA、输入提示词或选择画幅。", "err");
      } else {
        showToast("pw-msg", msgs.join("\n"), allOk ? "ok" : "err");
      }
    } else if (act === "pw-copy") {
      const txt = pwEditor.value.trim();
      if (!txt) {
        showToast("pw-msg", "提示词框为空。", "info");
        return;
      }
      try {
        await navigator.clipboard.writeText(txt);
        showToast("pw-msg", "📋 已复制提示词！", "ok");
      } catch {
        showToast("pw-msg", "请手动选中复制。", "info");
      }
    } else if (act === "civitai-install") {
      const vidKey = btn.getAttribute("data-vidkey") || "";
      if (vidKey) await runCivitaiInstall(btn, vidKey);
    } else if (act === "dir-clear-b") {
      clearMiniSlotImage("dir_b");
    } else if (act === "dir-clear-c") {
      clearMiniSlotImage("dir_c");
    } else if (act === "director-run-all") {
      await runDirectorCompose(true, btn);
    } else if (act === "director-prompt-only") {
      await runDirectorCompose(false, btn);
    } else if (act === "director-apply-ar") {
      const asp = state.lastDirectorAspect;
      if (asp && asp.width && asp.height) {
        setAspectDimensions(asp.width, asp.height, "", true, false);
        showToast("main-msg", `📐 已套用图 B 构图画幅 ${asp.width}×${asp.height} 并同步画布！`, "ok");
      }
    } else if (act === "refine-grab-latest") {
      btn.disabled = true;
      showToast("refine-msg", "📸 正在从 ComfyUI 历史记录抓取最新生成的成图...", "info");
      try {
        const g = await grabLatestComfyOutput();
        if (g.ok && g.imageB64) {
          state.refineGenSeed = g.seed ?? null;
          setMiniSlotImage("refine_gen", g.imageB64);
          showToast("refine-msg", g.message, "ok");
        } else {
          showToast("refine-msg", g.message, "err");
        }
      } catch (e) {
        showToast("refine-msg", `抓取异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "refine-clear-gen") {
      clearMiniSlotImage("refine_gen");
    } else if (act === "refine-run") {
      if (state.backendOutdated) {
        showToast("refine-msg", "⚠️ ComfyUI 后台尚未重启（仍是旧版），请先重启 ComfyUI 后再使用自动精修！", "err");
        return;
      }
      if (!state.imageB64) {
        showToast("refine-msg", "请先在上方放入目标参考图！", "err");
        return;
      }
      if (!state.refineGenB64) {
        showToast("refine-msg", "请先点「📸 一键抓取刚生成的最新成图」或拖入成图！", "err");
        return;
      }
      if (!(await ensureApiReadyOrPrompt("refine-msg"))) return;
      btn.disabled = true;
      showToast("refine-msg", "🔬 正在截取 48% 局部高清特写并对参考图与成图进行深度视觉找茬（约 12–25 秒）...", "info");
      try {
        const bm = getSelectedBaseModelInfo();
        let curPrompt = pwEditor.value.trim();
        if (!curPrompt) {
          const cr = readPromptFromCanvas();
          if (cr.ok && cr.text) {
            curPrompt = cr.text;
            pwEditor.value = curPrompt;
          }
        }
        let activeLoras = [
          ...state.editedCharMatches.filter((m) => m.checked),
          ...state.editedMatches.filter((m) => m.checked),
        ];
        if (!activeLoras.length) {
          activeLoras = readActiveLorasFromCanvas();
        }
        const res = await apiPost("/refstyle/refine_diff", {
          ref_image_b64: state.imageB64,
          gen_image_b64: state.refineGenB64,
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
        if (res.ok) {
          renderRefineResultPanel(res);
          const tokStr = recordAndFormatTokens(res.token_usage);
          const civCnt = (res.civitai_gap_recommendations?.results || []).length;
          const civTag = civCnt > 0 ? ` · 🏆 并从 C 站对比筛出 ${civCnt} 款补差候选` : "";
          showToast("refine-msg", `✅ 视觉质检完成（${res.elapsed_sec}s${tokStr}${civTag}）！查看下方差距与精修方案，点「⚡ 一键应用精修」即可复跑。`, "ok");
        } else {
          showToast("refine-msg", `❌ 质检失败：${res.error || "未知错误"}`, "err");
        }
      } catch (e) {
        showToast("refine-msg", `❌ 质检异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "refine-auto-loop") {
      await runAutoRefineLoop();
    } else if (act === "refine-auto-stop") {
      state.autoRefineStopFlag = true;
      showToast("refine-msg", "⏹ 正在等待当前步骤结束后停止全自动闭环...", "info");
    } else if (act === "refine-apply") {
      const rf = state.lastRefineResult;
      if (!rf) {
        showToast("refine-msg", "请先运行视觉质检生成精修方案。", "info");
        return;
      }
      const ar = applyRefinePlanToCanvas(rf, {
        snapshotLabel: "精修方案应用",
        lockSeed: Boolean($('[data-in="refine_lock_seed"]')?.checked),
      });
      showToast("refine-msg", ar.message, ar.ok ? "ok" : "err");
    } else if (act === "pick-vibe-theme") {
      state.selectedVibeId = btn.getAttribute("data-vid") || "daily";
      renderVibeThemeChips();
    } else if (act === "generate-unlimited-outfit") {
      await runUnlimitedOutfitGacha(btn);
    } else if (act === "apply-gen-outfit-to-pw") {
      const go = state.lastGeneratedOutfit;
      if (!go?.prompt_en) {
        showToast("pw-msg", "请先点「🎲 无限抽卡」生成一套服装设计。", "info");
        return;
      }
      const stripEl = $('[data-pw="strip_outfit"]');
      if (stripEl) stripEl.checked = true;
      for (const bc of state.editedBuiltinChars) bc.includeOutfit = false;
      applyOutfitPromptToEditor(go.prompt_en);
      showToast("pw-msg", `👗 已将「${go.title_zh}」写入提示词工坊（自动替换旧穿搭并开启「服装让位」防串色）！`, "ok");
    } else if (act === "flag-pitfall") {
      const idx = Number(btn.getAttribute("data-midx"));
      const m = state.editedMatches[idx];
      if (!m) return;
      const bm = getSelectedBaseModelInfo();
      const safeCap = Math.max(0, Number((Number(m.strength_model || 0.5) - 0.15).toFixed(2)));
      const res = await apiPost("/refstyle/memory/flag_pitfall", {
        lora_filename: m.filename || m.rel_path,
        display_name: m.display_name || m.filename,
        base_model: bm.id,
        reason: `用户标记在该画风下易串风或偏重（原权重 ${Number(m.strength_model || 0.5).toFixed(2)}）`,
        style_context: state.lastResult?.style_analysis?.style || "",
        max_safe_weight: safeCap,
      });
      if (res?.ok) {
        m.checked = false;
        renderEditableStyleMatchesList(bm.displayName);
        showToast("main-msg", `👎 已将《${m.display_name || m.filename}》记入负向避坑记忆（已自动取消勾选，后续识图将避开或限权 <=${safeCap}）。`, "info");
      } else {
        showToast("main-msg", res?.error || "记录避坑失败", "err");
      }
    } else if (act === "set-ui-mode") {
      const m = btn.getAttribute("data-umode") === "director" ? "director" : "speed";
      state.uiMode = m;
      try { localStorage.setItem("rsl_ui_mode", m); } catch {}
      applyUiModeUI();
    } else if (act === "jump-director-refine" || act === "jump-director-studio") {
      state.uiMode = "director";
      try { localStorage.setItem("rsl_ui_mode", "director"); } catch {}
      applyUiModeUI();
      const targetSel = act === "jump-director-refine" ? '[data-role="refine-card"]' : '[data-role="director-details"]';
      const det = $(targetSel);
      if (det) {
        det.open = true;
        det.scrollIntoView?.({ behavior: "smooth", block: "nearest" });
      }
    } else if (act === "apply-outfit-to-pw") {
      const oid = $('[data-in="outfit_preset_select"]')?.value || "";
      const outfit = (state.outfitCatalog?.items || []).find((o) => o.id === oid);
      if (!outfit) {
        showToast("pw-msg", "请先在下拉框选一套服装预设。", "info");
        return;
      }
      // Automatically turn on outfit-yield and disable original character outfit to avoid conflicts
      const stripEl = $('[data-pw="strip_outfit"]');
      if (stripEl) stripEl.checked = true;
      for (const bc of state.editedBuiltinChars) bc.includeOutfit = false;
      applyOutfitPromptToEditor(outfit.prompt_en);
      showToast("pw-msg", `👗 已套用「${outfit.name_zh}」到提示词工坊（自动替换旧穿搭并开启「服装让位」防串色）！`, "ok");
    } else if (act === "extlib-import-btn") {
      $('[data-role="extlib-file-input"]')?.click();
    } else if (act === "save-recipe-memory" || act === "save-refine-memory") {
      const isRef = act === "save-refine-memory";
      const imgData = isRef ? (state.refineGenB64 || state.imageB64) : state.imageB64;
      const activeLoras = state.editedMatches.filter((m) => m.checked);
      if (!imgData || !activeLoras.length) {
        showToast(isRef ? "refine-msg" : "main-msg", "需要参考图/成图与至少 1 款已勾选的风格 LoRA 才能存入实战记忆。", "info");
        return;
      }
      const bm = getSelectedBaseModelInfo();
      const anaStyle = state.lastResult?.style_analysis?.style || "";
      const res = await apiPost("/refstyle/memory/save", {
        image_b64: imgData,
        loras: activeLoras,
        base_model: bm.id,
        style_summary: anaStyle,
        source: isRef ? "visual_qc" : "manual_match",
      });
      if (res?.ok) {
        showToast(
          isRef ? "refine-msg" : "main-msg",
          `⭐ 已存入实战 Few-Shot 记忆库（用户记忆 ${res.total_user_memories} 条）！以后识别同类画风权重与叠层会越来越准！`,
          "ok"
        );
        await refreshStatus();
      } else {
        showToast(isRef ? "refine-msg" : "main-msg", res?.error || "保存失败", "err");
      }
    } else if (act === "bench-run") {
      await runBenchmarkBatch();
    } else if (act === "bench-stop") {
      state.benchStopFlag = true;
      showToast("bench-msg", "⏹ 正在等待当前一张完成后停止并还原画布...", "info");
    } else if (act === "bench-clear") {
      const bm = getSelectedBaseModelInfo();
      const prof = ($('[data-in="profile_name"]')?.value || "").trim() || expectedProfileForBase(bm);
      const res = await apiPost("/refstyle/benchmark/clear", { profile_name: prof });
      if (res?.ok) {
        showToast("bench-msg", `🗑️ 已清空 ${res.removed || 0} 张基准封面。`, "info");
        await refreshBenchmarkStatus();
      }
    } else if (act === "run-self-check") {
      const drawer = $('[data-role="settings-drawer"]');
      const box = $('[data-role="selfcheck-box"]');
      if (drawer && drawer.classList.contains("rsl-hidden")) {
        await openSettings(true, false);
      }
      if (box) {
        box.classList.remove("rsl-hidden");
        box.innerHTML = `<div style="color:#93c5fd;">🩺 正在全面体检（本地目录 / 视觉 API / C 站代理 / 当前画布目标节点）...</div>`;
        box.scrollIntoView?.({ behavior: "smooth", block: "nearest" });
      }
      btn.disabled = true;
      try {
        // 1. Live ComfyUI canvas target-node diagnostics
        const canvasItem = (() => {
          const graph = app?.graph;
          if (!graph || !Array.isArray(graph._nodes) || !graph._nodes.length) {
            return {
              id: "canvas_nodes",
              title: "当前画布目标节点",
              status: "warn",
              detail: "当前画布为空，尚未打开工作流。",
              hint: "可直接把插件目录 workflows/ 中的极简示例工作流 JSON 拖入 ComfyUI 即可开画！",
            };
          }
          const nodes = graph._nodes.filter((n) => n && n.mode !== 2 && n.mode !== 4);
          const loraNode =
            nodes.find((n) => n.comfyClass === "Krea2MultiLoraLoader" || n.type === "Krea2MultiLoraLoader") ||
            nodes.find((n) => typeof n.type === "string" && n.type.includes("Power Lora Loader")) ||
            nodes.find((n) => n.type === "LoraLoaderModelOnly" || n.type === "LoraLoader");
          const promptHit = findPrimaryPositivePromptWidget();
          const negHit = findPrimaryNegativePromptWidget();
          const resHit = findPrimaryResolutionTarget();
          const seedNode = nodes.find((n) => {
            const nt = String(n.type || "").toLowerCase();
            return (
              (n.type === "Seed (rgthree)" || nt.includes("sampler") || nt.includes("randomnoise") || nt.includes("seed")) &&
              (n.widgets || []).some((w) => w && (w.name === "seed" || w.name === "noise_seed"))
            );
          });
          const parts = [
            loraNode ? `LoRA✅(${loraNode.title || loraNode.type})` : "LoRA❌未命中",
            promptHit.ok ? `正面词✅(${promptHit.node.title || promptHit.node.type})` : "正面词❌未命中",
            negHit.ok ? `负面词✅(${negHit.node.title || negHit.node.type})` : negHit.zeroOut ? "负面词ℹ️Turbo零负向" : "负面词⚠️未命中",
            resHit.ok ? `画幅✅(${resHit.node.title || resHit.node.type})` : "画幅⚠️未命中",
            seedNode ? `种子✅(${seedNode.title || seedNode.type})` : "种子⚠️未命中",
          ];
          const okCore = Boolean(loraNode && promptHit.ok);
          const allOk = Boolean(okCore && resHit.ok && seedNode);
          return {
            id: "canvas_nodes",
            title: "当前画布目标节点",
            status: allOk ? "ok" : okCore ? "warn" : "err",
            detail: parts.join(" ｜ "),
            hint: allOk
              ? ""
              : "若未命中目标节点，可拖入插件自带 workflows/ 极简工作流，或检查正面提示词/LoRA加载器节点是否被静音/绕过。",
          };
        })();

        // 2. Backend environment & network diagnostics
        let backendItems = [];
        let elapsedStr = "";
        try {
          const res = await apiGet("/refstyle/self_check?network=1");
          if (res?.ok && Array.isArray(res.checks)) {
            backendItems = res.checks;
            elapsedStr = res.elapsed_sec != null ? `（耗时 ${res.elapsed_sec}s）` : "";
          } else {
            backendItems = [{
              id: "backend_err",
              title: "后台自检接口",
              status: "err",
              detail: res?.error || "返回异常",
              hint: "若刚升级至 v1.8.0 请重启 ComfyUI 让新路由生效。",
            }];
          }
        } catch (err) {
          backendItems = [{
            id: "backend_err",
            title: "后台自检接口",
            status: "err",
            detail: `接口不可用（${err}）`,
            hint: "请重启 ComfyUI 后再点「🩺 环境自检」。",
          }];
        }

        const allItems = [...backendItems, canvasItem];
        const iconMap = { ok: "✅", warn: "⚠️", err: "❌" };
        const colorMap = { ok: "#6ee7b7", warn: "#fcd34d", err: "#fca5a5" };
        const errCnt = allItems.filter((x) => x.status === "err").length;
        const warnCnt = allItems.filter((x) => x.status === "warn").length;
        const sumTxt = errCnt
          ? `存在 ${errCnt} 项阻塞问题，请按下方指引排查`
          : warnCnt
            ? `核心可用，另有 ${warnCnt} 项可选提醒`
            : "全部体检项畅通无阻！";

        if (box) {
          box.innerHTML = `
            <div style="display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid #1f2d44; padding-bottom:4px; margin-bottom:2px;">
              <b style="color:${errCnt ? "#fca5a5" : warnCnt ? "#fcd34d" : "#6ee7b7"};">🩺 环境自检结果：${escapeHtml(sumTxt)}${escapeHtml(elapsedStr)}</b>
              <button type="button" class="rsl-btn rsl-btn-sm" style="padding:1px 6px;" data-act="close-selfcheck">✕</button>
            </div>
            ${allItems.map((it) => `
              <div style="padding:4px 6px; border-radius:6px; background:#111827; border:1px solid #1e293b; line-height:1.45;">
                <div><b style="color:${colorMap[it.status] || "#cbd5e1"};">${iconMap[it.status] || "•"} ${escapeHtml(it.title)}</b>：<span style="color:#e2e8f0;">${escapeHtml(it.detail)}</span></div>
                ${it.hint ? `<div style="color:#94a3b8; margin-top:2px;">💡 排查指引：${escapeHtml(it.hint)}</div>` : ""}
              </div>
            `).join("")}
          `;
        }
      } finally {
        btn.disabled = false;
      }
    } else if (act === "close-selfcheck") {
      $('[data-role="selfcheck-box"]')?.classList.add("rsl-hidden");
    }
  });

  // Before/After comparison slider live drag
  root.addEventListener("input", (e) => {
    if (e.target.matches('[data-in="compare_slider"]')) {
      const pct = Math.max(0, Math.min(100, Number(e.target.value || 50)));
      const aImg = $('[data-role="compare-after-img"]');
      const div = $('[data-role="compare-divider"]');
      if (aImg) aImg.style.clipPath = `inset(0 0 0 ${pct}%)`;
      if (div) div.style.left = `${pct}%`;
    }
  });

  // External JSON/CSV library file import & HD precision persistence listeners
  root.addEventListener("change", async (e) => {
    const t = e.target;
    if (t.matches('[data-in="hd_precision_mode"]')) {
      state.hdPrecisionMode = Boolean(t.checked);
      try { localStorage.setItem("rsl_hd_precision", state.hdPrecisionMode ? "1" : "0"); } catch {}
      return;
    }
    if (t.matches('[data-role="extlib-file-input"]')) {
      const file = t.files?.[0];
      t.value = "";
      if (!file) return;
      try {
        const text = await file.text();
        const res = await apiPost("/refstyle/external_library/import", {
          filename: file.name,
          content: text,
          lib_type: "auto",
        });
        if (res?.ok) {
          showToast("main-msg", res.message || "✅ 外置词库导入成功！", "ok");
          state.builtinCatalog = null;
          await ensureBuiltinCatalogLoaded();
          await loadOutfitsCatalog(true);
        } else {
          showToast("main-msg", `❌ 导入失败：${res?.error || "未知错误"}`, "err");
        }
      } catch (err) {
        showToast("main-msg", `❌ 读取词库文件失败：${err}`, "err");
      }
    }
  });

  let savedScrollTop = 0;
  root.addEventListener("scroll", () => { savedScrollTop = root.scrollTop; }, { passive: true });
  _persistedSidebarInstance = {
    root,
    onReattach() {
      requestAnimationFrame(() => {
        root.scrollTop = savedScrollTop;
        updateCanvasResolutionBadge();
        syncUndoHistoryUI();
      });
    },
  };

  applyUiModeUI();
  renderAspectRatioGrid();
  renderCoveragePolicyUI();
  renderFramingChips();
  renderVibeThemeChips();
  syncUndoHistoryUI();
  loadOutfitsCatalog();
  refreshStatus();
  checkForUpdates();
  // Sync initial canvas resolution badge cleanly once ComfyUI finishes restoring the workflow graph
  setTimeout(() => {
    const cr = readResolutionFromCanvas();
    if (cr.ok) {
      updateCanvasResolutionBadge();
    }
  }, 900);
}

app.registerExtension({
  name: "RefStyleLoRA.Sidebar",
  setup() {
    if (app.extensionManager?.registerSidebarTab) {
      app.extensionManager.registerSidebarTab({
        id: "refstyle-lora-sidebar",
        icon: "pi pi-palette",
        title: "画风识别",
        tooltip: "RefStyleLoRA · 在线六维画风识别与提示词工坊",
        type: "custom",
        render: (el) => {
          renderRefStylePanel(el);
        },
      });
    }
  },
});
