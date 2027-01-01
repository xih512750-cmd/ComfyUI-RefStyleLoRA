/**
 * ComfyUI-RefStyleLoRA — Pure Online Guided 4-Step Style & LoRA Workbench Sidebar (v2.2.1)
 *
 * Pure Online High-Ceiling Architecture (NO offline mode):
 *   Step 1: Drop/paste reference image -> select base model -> 1-click HD 3-way parse (Style LoRAs + Character + Reversed Prompt)
 *   Step 2: Review Style LoRAs (or NAI Artist String) + async Civitai ranked comparison + Character LoRAs/links
 *   Step 3: Reversed Prompt with COLORED character-span highlight (1-click character swap / copy non-char / copy char) +
 *           auto-follow active workflow aspect ratio (+ 1-click match reference ratio) + 1-click write to canvas
 *   Step 4: Optional Visual Diff QA & 2-round Auto-Refine Loop (90% -> 98%+)
 */

import { app } from "../../../scripts/app.js";
import { injectStyles } from "./rsl_styles.js";
import {
  escapeHtml,
  safeHttpUrl,
  buildApiUrl,
  apiGet,
  apiPost,
  compressImageDataUrl,
} from "./rsl_api.js";
import {
  readActiveLorasFromCanvas,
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

const _RSL_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE";
const _RSL_PROVENANCE_ID = "e8478709cbd04b662557c67d";

// Persist live sidebar root & state across ComfyUI Vue ExtensionSlot inline-ref re-renders
let _persistedSidebarInstance = null;

// Client-side fallback character-span detector (used when user manually edits text or clicks "重新标色")
const _CLIENT_CHAR_EN_RE = /\b(?:1girl|2girls|3girls|1boy|2boys|solo|young\s+(?:woman|girl|man|boy)|anime\s+(?:girl|boy)|girl|woman|boy|man|female|male|character|maiden|heroine|(?:long|short|medium|wavy|curly|straight|messy|flowing|silky|braided|twin|silver|white|black|blonde|golden|pink|blue|red|purple|violet|green|brown|teal|cyan|ash|lavender|crimson)\s+hair|hair|twintails|twin\s+tails|pigtails|ponytail|bangs|braids?|ahoge|bob\s+cut|hairpin|hairclip|hair\s+ribbon|(?:blue|red|green|violet|purple|amber|golden|yellow|pink|aqua|teal|crimson|emerald|ruby|heterochromatic|glowing|bright|sharp|gentle)\s+eyes?|eyes?|pupils?|fox\s+ears?|cat\s+ears?|bunny\s+ears?|wolf\s+ears?|elf\s+ears?|pointed\s+ears?|horns?|halo|wings?|tail|wearing|dressed\s+in|clad\s+in|outfit|uniform|dress|gown|skirt|blouse|shirt|sweater|cardigan|hoodie|jacket|coat|cape|kimono|cheongsam|maid|bodysuit|shorts|thigh[- ]highs?|stockings|socks|gloves|boots|shoes|heels|hat|beret|top\s+hat|veil|choker|necktie|scarf|ribbon|glasses|mask)\b/i;
const _CLIENT_CHAR_ZH_RE = /(?:少女|女孩|男孩|青年|女性|角色|主角|头发|长发|短发|卷发|直发|双马尾|马尾|刘海|麻花辫|呆毛|发色|发饰|发卡|发带|蝴蝶结|眼瞳|瞳色|双眼|眼睛|异色瞳|猫耳|狐耳|兔耳|狼耳|精灵耳|兽耳|恶魔角|龙角|光环|翅膀|尾巴|身穿|穿着|身着|连衣裙|长裙|短裙|礼服|校服|制服|水手服|女仆装|汉服|旗袍|和服|衬衫|毛衣|卫衣|外套|风衣|大衣|披风|斗篷|西装|丝袜|过膝袜|长筒袜|手套|靴子|高跟鞋|帽子|贝雷帽|面纱|眼镜|颈饰|领结|领带)/;

function mergeAdjacentSegments(segs) {
  const out = [];
  for (const s of segs || []) {
    const t = String(s?.text || "");
    if (!t) continue;
    const isChar = Boolean(s?.is_char);
    const replaced = Boolean(s?.replaced);
    const prev = out[out.length - 1];
    if (prev && prev.is_char === isChar && prev.replaced === replaced) {
      prev.text += t;
    } else {
      out.push({ text: t, is_char: isChar, replaced });
    }
  }
  return out;
}

function detectClientCharacterSegments(text, triggersStr = "") {
  const s = String(text || "");
  if (!s.trim()) return [];
  const trigSet = new Set(
    String(triggersStr || "")
      .split(/[,;\n]+/)
      .map((x) => x.trim().toLowerCase())
      .filter(Boolean)
  );
  const parts = s.split(/([,，;；.。]\s*)/);
  const raw = [];
  for (let i = 0; i < parts.length; i += 2) {
    const chunk = parts[i] || "";
    const delim = parts[i + 1] || "";
    const trimmed = chunk.trim();
    let isChar = false;
    if (trimmed && !trigSet.has(trimmed.toLowerCase()) && !/^(\{?artist:|1\.|0\.)/i.test(trimmed)) {
      if (_CLIENT_CHAR_EN_RE.test(trimmed) || _CLIENT_CHAR_ZH_RE.test(trimmed)) {
        isChar = true;
      }
    }
    if (chunk) raw.push({ text: chunk, is_char: isChar, replaced: false });
    if (delim) raw.push({ text: delim, is_char: false, replaced: false });
  }
  return mergeAdjacentSegments(raw);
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
  root.tabIndex = 0;

  const FRONTEND_VERSION = "2.2.1";
  const state = {
    // Guided 4-Step Wizard State
    activeStep: 1,
    stepDone: { 1: false, 2: false, 3: false },
    // Reference image & QA gen image
    imageB64: "",
    refNaturalW: 0,
    refNaturalH: 0,
    refineGenB64: "",
    refineGenSeed: null,
    refineGenLoras: null,     // [{name, strength_model, strength_clip}] read from the placed image's metadata
    refineGenLorasFor: "",
    refineGenLorasPromise: null,
    lastRefineResult: null,
    refineRunning: false,
    autoRefineRunning: false,
    autoRefineStopFlag: false,
    autoRejects: [],   // in-memory only: rejected (baseline -> plan) attempts; cleared on page reload, max 30
    civitaiInstallItems: {},
    activePasteTarget: "ref_a",
    // Auto-detected workflow aspect ratio (NO bulky 8-tile card!)
    arTier: "1k",
    workflowW: 832,
    workflowH: 1248,
    workflowArId: "2:3",
    workflowNodeName: "",
    arModifiedByUser: false,
    // Recognition & prompt results
    lastResult: null,
    editedMatches: [],
    editedCharMatches: [],
    naiCharTags: [],
    lastNaiRecipe: null,
    lastLoraAudit: null,
    // Colored character-span highlight segments
    promptSegments: [], // [{ text, is_char, replaced }]
    charSpanSource: "none",
    // Config & runtime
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
    <!-- Clean 1-Line Top Header -->
    <div class="rsl-header">
      <div class="rsl-title">🎨 画风识别 <span data-role="version-tag" data-act="check-update" title="点击手动检查 GitHub 最新版本" style="font-size:11px; font-weight:500; color:#64748b; cursor:pointer;">v2.2.1</span></div>
      <div class="rsl-btn-row" style="gap:4px;">
        <span class="rsl-pill rsl-pill-warn" data-role="provider-pill" data-act="open-settings-pill" style="cursor:pointer;">检测 API...</span>
        <button class="rsl-btn rsl-btn-sm" data-act="index" title="按当前所选底模秒速增量扫库">🔄 扫库</button>
        <button class="rsl-btn rsl-btn-sm" data-act="settings" data-role="settings-toggle-btn" title="展开/收起视觉 API、AI 补档与环境自检">⚙️ 设置 ▾</button>
      </div>
    </div>

    <!-- Backend Stale / Restart Required Guard Banner -->
    <div data-role="restart-banner" class="rsl-toast rsl-toast-err rsl-hidden" style="line-height:1.5;">
      ⚠️ <b>请重启 ComfyUI！</b><br/>
      前端界面已更新至 v2.2.1，但当前 ComfyUI 后台进程仍加载着旧版代码。请彻底关闭 ComfyUI 并重新启动，再强刷浏览器。
    </div>

    <!-- Auto Update Notice & 1-Click Self-Update Banner -->
    <div data-role="update-banner" class="rsl-toast rsl-toast-info rsl-hidden" style="display:flex; align-items:center; justify-content:space-between; gap:6px; flex-wrap:wrap; border-color:rgba(99,102,241,0.55); background:rgba(79,70,229,0.16); color:#e0e7ff;">
      <span data-role="update-text" style="flex:1; min-width:140px;">🆕 发现新版本</span>
      <div class="rsl-btn-row" style="gap:4px; flex-wrap:nowrap;">
        <button type="button" class="rsl-btn rsl-btn-sm rsl-btn-accent" data-act="apply-update" data-role="apply-update-btn" style="padding:2px 8px; white-space:nowrap;">⬇️ 一键更新</button>
        <a data-role="update-link" class="rsl-btn rsl-btn-sm rsl-link" style="color:#a5b4fc; white-space:nowrap;" href="#" target="_blank" rel="noopener noreferrer">日志 ↗</a>
        <button type="button" class="rsl-btn rsl-btn-sm" data-act="dismiss-update" title="本次隐藏" style="padding:2px 6px;">✕</button>
      </div>
    </div>

    <!-- Pure-Online First-Time API Guide Bar -->
    <div data-role="api-guide-banner" class="rsl-toast rsl-toast-info rsl-hidden" style="display:flex; align-items:center; justify-content:space-between; gap:8px; border-color:rgba(251,191,36,0.48); background:rgba(120,53,15,0.22); color:#fde68a;">
      <span>🔑 本插件为纯在线高上限版，请先接入视觉 API（DeepSeek / Gemini / 本机 Ollama）</span>
      <button class="rsl-btn rsl-btn-sm" data-act="open-settings-pill" style="white-space:nowrap; border-color:rgba(251,191,36,0.55); color:#fef08a;">立即配置</button>
    </div>

    <!-- Settings & Maintenance Drawer (Hidden by default) -->
    <div class="rsl-card rsl-hidden" data-role="settings-drawer">
      <div class="rsl-card-head">
        <span class="rsl-card-title">⚙️ 在线视觉 API 与维护工具</span>
        <button class="rsl-btn rsl-btn-sm" data-act="close-settings">收起</button>
      </div>
      <div class="rsl-sec-note">
        🔒 密钥保存在插件仓外 <code>ComfyUI/user/.../secrets.json</code>，绝不进工作流与 PNG；回显永久脱敏，仅本机可读写。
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
            <option value="gemini">Gemini 原生 REST</option>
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
      <div class="rsl-btn-row" style="gap:5px;">
        <button class="rsl-btn rsl-btn-accent" style="flex:1;" data-act="save-settings">💾 安全保存</button>
        <button class="rsl-btn" data-act="test-api">🔌 测试识图</button>
      </div>
      <div class="rsl-btn-row" style="gap:5px; border-top:1px solid #1f2b42; padding-top:6px;">
        <button class="rsl-btn rsl-btn-sm" style="flex:1;" data-act="enrich-notes" data-role="enrich-btn" title="为缺少中文风格档案的本地 LoRA 批量生成六维说明">✨ AI 批量补档</button>
        <button class="rsl-btn rsl-btn-sm" style="flex:1;" data-act="run-self-check" title="排查本地目录、API、C 站代理与画布目标节点">🩺 一键环境自检</button>
      </div>
      <div data-role="settings-msg" class="rsl-toast rsl-toast-info rsl-hidden"></div>
      <div data-role="selfcheck-box" class="rsl-hidden" style="display:flex; flex-direction:column; gap:5px; background:#0b101b; border:1px solid #26354d; border-radius:8px; padding:8px; font-size:11px;"></div>
    </div>

    <!-- ============================================================ -->
    <!-- MAIN GUIDED 4-STEP ONLINE WORKBENCH (PURE ONLINE)          -->
    <!-- ============================================================ -->
    <div class="rsl-workbench" data-role="main-workbench">
      <div style="display:flex; align-items:center; justify-content:space-between; gap:6px;">
        <div>
          <div style="font-size:13px; font-weight:700; color:#f8fafc;">✨ 在线超清画风识别工作台</div>
          <div style="font-size:10.5px; color:#94a3b8; margin-top:1px;" data-role="workbench-subline">永久超清精审 · 100% 异步 C 站对比 · 角色词彩色标记一键替换</div>
        </div>
      </div>

      <!-- 4-Step Progress Bar -->
      <div class="rsl-stepper" data-role="stepper">
        <button type="button" class="rsl-step-pill active" data-act="goto-step" data-step="1">① 放参考图</button>
        <button type="button" class="rsl-step-pill" data-act="goto-step" data-step="2">② 核对LoRA</button>
        <button type="button" class="rsl-step-pill" data-act="goto-step" data-step="3">③ 提示词写画布</button>
        <button type="button" class="rsl-step-pill" data-act="goto-step" data-step="4">④ 质检精修</button>
      </div>

      <!-- ================= STEP 1: REFERENCE IMAGE + BASE MODEL + 1-CLICK PARSE ================= -->
      <div class="rsl-step-block active" data-role="step-card-1">
        <div class="rsl-step-summary" data-act="goto-step" data-step="1">
          <span class="rsl-step-summary-txt" data-role="step1-summary"><b>第 1 步 · 放参考图，一键解析画风与提示词</b></span>
          <span class="rsl-pill rsl-pill-slot" data-role="step1-badge">进行中</span>
        </div>
        <div data-role="step1-body" style="display:flex; flex-direction:column; gap:7px;">
          <div class="rsl-dropzone" data-role="dropzone">
            <input type="file" accept="image/*" data-role="file-input" class="rsl-hidden" />
            <div class="rsl-drop-hint" data-role="drop-hint">
              <b>点击 / 拖入参考图</b>，或按 <b>Ctrl+V</b> 粘贴截图<br/>
              <span style="font-size:11px; color:#64748b;">永久超清精审 · 11+ 底模隔离 · 自动标色反推提示词</span>
            </div>
            <img data-role="preview-img" class="rsl-hidden" />
          </div>
          <div class="rsl-ref-meta-bar rsl-hidden" data-role="ref-meta-bar">
            <span data-role="ref-meta-text">原图尺寸</span>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="ar-match-ref" style="padding:2px 7px; font-size:10.5px; border-color:rgba(129,140,248,0.5); color:#c7d2fe;">📐 套用原图比例</button>
          </div>

          <div style="display:flex; align-items:center; gap:6px;">
            <label style="font-size:11.5px; color:#cbd5e1; white-space:nowrap;">🎯 出图底模</label>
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

          <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap;">
            <label class="rsl-check-row" style="font-size:11.5px;">
              <input type="checkbox" data-in="enable_character_match" checked />
              <span data-role="char-toggle-label">顺便识别图里的角色</span>
            </label>
            <span style="font-size:10.5px; color:#94a3b8;" data-role="profile-summary"></span>
          </div>

          <details class="rsl-details">
            <summary>高级选项（权重上限 / 档案 / PNG直读 / 屏蔽词 / 仅查本机）</summary>
            <div style="display:flex; flex-direction:column; gap:7px; margin-top:7px;">
              <div style="font-size:10.5px; color:#7dd3fc; background:#0b1120; border:1px solid #1e324d; border-radius:6px; padding:5px 7px; line-height:1.4;">
                🔬 默认 <b>永久超清精审（1536px + 48% 特写 + Top3 1v1 决胜）+ 永久 100% 后台异步 C 站对比</b>，并同步反推角色标色提示词。
              </div>
              <div class="rsl-toggles">
                <label class="rsl-check-row" style="font-size:11.5px;">
                  <input type="checkbox" data-in="auto_write_after_match" />
                  <span>解析完自动写画布</span>
                </label>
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
                    <input type="number" class="rsl-input" data-in="max_total_weight" value="3.50" min="0.3" max="5.0" step="0.1" />
                    <input type="number" class="rsl-input" data-in="max_single_weight" value="1.00" min="0.2" max="1.5" step="0.05" />
                  </div>
                </div>
              </div>
              <label class="rsl-check-row" style="font-size:11.5px;">
                <input type="checkbox" data-in="read_png_metadata" />
                <span>优先读取 ComfyUI PNG 原图元数据</span>
              </label>
              <label class="rsl-check-row" style="font-size:11.5px;">
                <input type="checkbox" data-in="skip_civitai" />
                <span>本次仅查本机 LoRA，不联网对比 C 站</span>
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

          <div class="rsl-btn-row" style="gap:5px;">
            <button type="button" class="rsl-btn rsl-btn-primary" style="flex:1;" data-act="match" data-role="match-btn">✨ 超清解析（画风 LoRA + 角色 + 提示词）</button>
            <button type="button" class="rsl-btn rsl-btn-sm rsl-hidden" data-act="match-force" data-role="match-force-btn" title="跳过同图本地缓存，重新联网计算" style="white-space:nowrap; padding:8px 9px;">🔄 重算</button>
          </div>
        </div>
      </div>

      <!-- ================= STEP 2: REVIEW STYLE LORAS, CIVITAI RANKING & CHARACTERS ================= -->
      <div class="rsl-step-block" data-role="step-card-2">
        <div class="rsl-step-summary" data-act="goto-step" data-step="2">
          <span class="rsl-step-summary-txt" data-role="step2-summary"><b>第 2 步 · 核对画风 LoRA、C 站推荐与角色</b></span>
          <span class="rsl-pill rsl-pill-slot" data-role="step2-badge">待解析</span>
        </div>
        <div data-role="step2-body" class="rsl-hidden" style="display:flex; flex-direction:column; gap:8px;">
          <!-- NAI Artist String Card (Shown only when base_model == nai) -->
          <div class="rsl-card rsl-hidden" data-role="nai-card" style="border-color:rgba(168,85,247,0.55); padding:8px;">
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
              <button type="button" class="rsl-btn rsl-btn-accent rsl-btn-sm" style="flex:1;" data-act="nai-copy-full">📋 复制完整 NAI 正面串</button>
              <button type="button" class="rsl-btn rsl-btn-sm" data-act="nai-to-pw">✍️ 送入第 3 步</button>
            </div>
            <div class="rsl-btn-row" style="gap:5px;">
              <button type="button" class="rsl-btn rsl-btn-sm" style="flex:1;" data-act="nai-copy-artists">复制画师串</button>
              <button type="button" class="rsl-btn rsl-btn-sm" style="flex:1;" data-act="nai-copy-neg">复制负面词</button>
            </div>
          </div>

          <!-- Local Matched Style LoRAs -->
          <div data-role="results-card" style="display:flex; flex-direction:column; gap:6px;">
            <div class="rsl-card-head">
              <span class="rsl-card-title">🎨 推荐画风 LoRA</span>
              <span class="rsl-pill rsl-pill-slot" data-role="fit-badge">待解析</span>
            </div>
            <div data-role="matches-list" style="display:flex; flex-direction:column; gap:6px;">
              <div style="color:#64748b; font-size:11px;">先在第 1 步放入参考图并点「超清解析」，推荐的本地画风 LoRA 会显示在这里。</div>
            </div>
            <div data-role="lora-audit-bar" class="rsl-audit-bar rsl-hidden"></div>
            <label class="rsl-check-row" style="font-size:11px; color:#94a3b8;">
              <input type="checkbox" data-in="replace_style_slots" checked />
              <span>写入画布时自动关掉旧风格 LoRA（保留角色与工具）</span>
            </label>
          </div>

          <!-- Collapsed 6-Dimension Visual Breakdown (Clean by default!) -->
          <details class="rsl-details rsl-hidden" data-role="analysis-card">
            <summary style="color:#a5b4fc; font-size:11.5px;">🔎 查看六维画风拆解（光影 / 色彩 / 笔触 / 画风 / 阴影 / 材质）</summary>
            <div data-role="analysis-body" style="display:flex; flex-direction:column; gap:4px; font-size:11px; line-height:1.45; color:#cbd5e1; margin-top:6px; padding:4px 2px;"></div>
          </details>

          <!-- Async Civitai Ranked Comparison Leaderboard -->
          <div class="rsl-card rsl-hidden" data-role="civitai-card" style="padding:8px; border-color:rgba(251,191,36,0.42);">
            <span class="rsl-card-title" style="color:#fcd34d;" data-role="civitai-title">🏆 在线画风推荐榜单</span>
            <div data-role="civitai-verdict" class="rsl-civ-verdict rsl-hidden"></div>
            <div data-role="civitai-note" style="font-size:11px; color:#94a3b8; white-space:pre-wrap;"></div>
            <div data-role="civitai-list" style="display:flex; flex-direction:column; gap:6px;"></div>
            <div data-role="civitai-links" class="rsl-btn-row" style="gap:5px;"></div>
          </div>

          <!-- Character Check & Manual Lookup (Local First -> Civitai Direct Links) -->
          <div style="background:#111726; border:1px solid #24314a; border-radius:8px; padding:8px; display:flex; flex-direction:column; gap:6px;" data-role="character-card">
            <div class="rsl-card-head">
              <span class="rsl-card-title" style="color:#f472b6; font-size:12px;">👤 角色核对（本地 LoRA 优先 · 无则给 C 站下载）</span>
              <span class="rsl-pill rsl-pill-slot" data-role="char-badge">待识别</span>
            </div>
            <div data-role="character-list" style="display:flex; flex-direction:column; gap:6px;"></div>
            <div style="display:flex; gap:5px;">
              <input class="rsl-input" data-in="char_manual_query" style="font-size:11px;" placeholder="没认准或想换角色？输入角色名搜本机 / C 站" />
              <button type="button" class="rsl-btn rsl-btn-sm" data-act="char-lookup" style="white-space:nowrap;">🔍 查找</button>
            </div>
          </div>

          <div class="rsl-btn-row" style="gap:5px;">
            <button type="button" class="rsl-btn rsl-btn-primary rsl-btn-sm" style="flex:1.4; padding:7px 10px;" data-act="confirm-step-2">✅ 确认配比，去第 3 步整理提示词 →</button>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="apply-canvas" title="只把上面勾好的 LoRA 写进画布，不动提示词">⚡ 仅写 LoRA</button>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="save-recipe-memory" title="记住这套好配方，越用越准">⭐ 记住</button>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="copy-triggers" title="复制已勾 LoRA 触发词">📋 词</button>
          </div>
        </div>
      </div>

      <!-- ================= STEP 3: PROMPT WITH COLORED CHARACTER HIGHLIGHT + WRITE CANVAS ================= -->
      <div class="rsl-step-block" data-role="step-card-3">
        <div class="rsl-step-summary" data-act="goto-step" data-step="3">
          <span class="rsl-step-summary-txt" data-role="step3-summary"><b>第 3 步 · 整理提示词（角色标色一键换）& 写入画布</b></span>
          <span class="rsl-pill rsl-pill-slot" data-role="step3-badge">待整理</span>
        </div>
        <div data-role="step3-body" class="rsl-hidden" style="display:flex; flex-direction:column; gap:7px;">
          <!-- Format & Quick Read Row -->
          <div style="display:flex; align-items:center; justify-content:space-between; gap:5px; flex-wrap:wrap;">
            <select class="rsl-select" data-pw="style_mode" style="width:auto; padding:2px 6px; font-size:11px;">
              <option value="natural_en">自然英文</option>
              <option value="natural_zh">中文自然语言</option>
              <option value="moss_tags">MOSS 结构标签</option>
              <option value="nai_artist">NAI 画师串+标签</option>
              <option value="danbooru_tags">Danbooru标签</option>
            </select>
            <div class="rsl-btn-row" style="gap:4px;">
              <button type="button" class="rsl-btn rsl-btn-sm" data-act="pw-read-canvas" title="读取当前画布正面提示词">📥 读画布</button>
              <button type="button" class="rsl-btn rsl-btn-sm" data-act="pw-add-triggers" title="把第 2 步勾选的触发词插入开头">+ 插触发词</button>
              <button type="button" class="rsl-btn rsl-btn-sm" data-act="retag-char-hl" title="对当前提示词框里的角色词重新标粉红高亮">🖍️ 标角色色</button>
            </div>
          </div>

          <!-- 2 Plain-Language Anti-Conflict Toggles -->
          <div style="display:flex; flex-wrap:wrap; gap:10px; padding:4px 7px; background:#0b1120; border:1px solid #1e2c44; border-radius:6px; font-size:11px; color:#cbd5e1;">
            <label class="rsl-check-row" style="font-size:11px;" title="挂载画风 LoRA 时自动去掉容易打架的画风媒介词，把画风交给 LoRA 发挥（自动保护触发词）">
              <input type="checkbox" data-pw="lora_first_purify" checked />
              <span>去掉冲突画风词</span>
            </label>
            <label class="rsl-check-row" style="font-size:11px;" title="挂载角色 LoRA 或换角色时，自动去掉参考图里的原衣服描写，防止串色">
              <input type="checkbox" data-pw="strip_outfit" />
              <span>去掉参考图原衣服</span>
            </label>
          </div>

          <!-- COLORED CHARACTER-SPAN HIGHLIGHT & 1-CLICK SWAP / COPY STUDIO -->
          <div class="rsl-char-hl-panel rsl-hidden" data-role="char-hl-panel">
            <div style="display:flex; align-items:center; justify-content:space-between; gap:6px; flex-wrap:wrap;">
              <span style="font-size:11px; font-weight:700; color:#f9a8d4;">🖍️ 角色相关词已标色（点击粉色词可直接复制）</span>
              <span class="rsl-char-hl-legend"><i class="rsl-char-hl-dot"></i>粉色=角色外貌/服装</span>
            </div>
            <div class="rsl-char-hl-preview" data-role="char-hl-preview"></div>
            <div style="display:flex; gap:5px;">
              <input class="rsl-input" data-in="char_swap_input" style="font-size:11px; flex:1;" placeholder="输入新角色词替换粉色部分（留空点替换=清空原角色）" />
              <button type="button" class="rsl-btn rsl-btn-sm rsl-hidden" data-act="char-swap-from-step2" data-role="char-swap-step2-btn" style="border-color:rgba(244,114,182,0.55); color:#fbcfe8; white-space:nowrap;" title="一键填入第 2 步已选角色的触发词">👤 填已选角</button>
            </div>
            <div class="rsl-btn-row" style="gap:4px;">
              <button type="button" class="rsl-btn rsl-btn-sm" style="flex:1; border-color:rgba(244,114,182,0.58); color:#fbcfe8; font-weight:600;" data-act="char-swap-apply">🔄 一键替换角色词</button>
              <button type="button" class="rsl-btn rsl-btn-sm" data-act="copy-non-char" title="去掉全部粉色角色词，只复制纯画风/构图/光影/场景词">📋 复制纯场景画风</button>
              <button type="button" class="rsl-btn rsl-btn-sm" data-act="copy-char-only" title="只复制粉色标记的角色描述部分">📋 复制角色词</button>
            </div>
          </div>

          <textarea class="rsl-textarea" data-pw="editor" placeholder="第 1 步解析完成后，这里会自动填好反推提示词（上方会用粉色标出角色相关部分，方便一键替换或复制）..."></textarea>

          <!-- Compact Rewrite / Reverse Actions -->
          <div class="rsl-btn-row" style="gap:4px;">
            <button type="button" class="rsl-btn rsl-btn-sm" style="flex:1;" data-act="pw-reverse-full">🖼️ 重推全图</button>
            <button type="button" class="rsl-btn rsl-btn-sm" style="flex:1;" data-act="pw-reverse-style">🎨 只推画风</button>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="pw-enhance">✨ 扩写</button>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="pw-fuse-ref">🎭 融画风</button>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="pw-translate">🌐 英译</button>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="pw-concise">✂️ 精简</button>
          </div>

          <!-- Compact 1-Line Auto-Follow Workflow Aspect Bar (Replaces bulky 8-tile card!) -->
          <div style="display:flex; flex-direction:column; gap:5px; background:#0b1220; border:1px solid #1e2d48; border-radius:7px; padding:6px 8px;">
            <div style="display:flex; align-items:center; justify-content:space-between; gap:5px; flex-wrap:wrap;">
              <span data-role="workflow-ar-badge" style="font-size:11px; color:#a5b4fc;">📐 正在读取当前工作流画面比例...</span>
              <div class="rsl-btn-row" style="gap:4px;">
                <button type="button" class="rsl-btn rsl-btn-sm" style="padding:1px 7px; font-size:10.5px; border-color:rgba(129,140,248,0.5); color:#c7d2fe;" data-act="ar-match-ref">📐 改用参考图比例</button>
                <button type="button" class="rsl-btn rsl-btn-sm" style="padding:1px 6px; font-size:10.5px;" data-act="ar-read-canvas" title="重新读取当前工作流宽高">🔄</button>
                <button type="button" class="rsl-btn rsl-btn-sm" style="padding:1px 6px; font-size:10.5px;" data-act="toggle-ar-custom" data-role="ar-custom-toggle">改尺寸 ▾</button>
              </div>
            </div>
            <div data-role="ar-custom-drawer" class="rsl-hidden" style="display:flex; flex-direction:column; gap:5px; border-top:1px solid #1d2b44; padding-top:5px;">
              <div style="display:flex; align-items:center; justify-content:space-between; gap:6px;">
                <span style="font-size:10.5px; color:#94a3b8;">参考图比例换算档位：</span>
                <div class="rsl-tier-group">
                  <button type="button" class="rsl-tier-btn active" data-act="ar-tier" data-tier="1k">1K标准</button>
                  <button type="button" class="rsl-tier-btn" data-act="ar-tier" data-tier="1.5k">1.5K精绘</button>
                  <button type="button" class="rsl-tier-btn" data-act="ar-tier" data-tier="sd15">SD1.5</button>
                </div>
              </div>
              <div class="rsl-ar-dimbar">
                <span style="font-size:11px; color:#94a3b8;">宽</span>
                <input type="number" class="rsl-input" data-in="ar_width" value="832" min="256" max="4096" step="16" />
                <button type="button" class="rsl-btn rsl-btn-sm" data-act="ar-swap" title="横竖互换" style="padding:2px 6px;">⇄</button>
                <span style="font-size:11px; color:#94a3b8;">高</span>
                <input type="number" class="rsl-input" data-in="ar_height" value="1248" min="256" max="4096" step="16" />
                <button type="button" class="rsl-btn rsl-btn-sm" data-act="ar-apply-canvas" style="margin-left:auto; border-color:rgba(52,211,153,0.45); color:#6ee7b7;">⚡ 写入画幅</button>
              </div>
            </div>
          </div>

          <div data-role="pw-audit-bar" class="rsl-audit-bar rsl-hidden"></div>

          <!-- Primary Write & History Row -->
          <div class="rsl-btn-row" style="gap:5px;">
            <button type="button" class="rsl-btn rsl-btn-accent" style="flex:1;" data-act="pw-apply-all">🚀 一键写入画布（LoRA + 提示词）</button>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="undo-canvas-write" data-role="sidebar-undo-btn" disabled>↩ 撤销</button>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="toggle-history" data-role="sidebar-history-btn">📜 历史</button>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="pw-write-canvas" title="只把提示词写入画布">写词</button>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="pw-copy" title="复制完整提示词">复制</button>
          </div>
          <div data-role="history-drawer" class="rsl-history-drawer rsl-hidden"></div>
        </div>
      </div>

      <!-- ================= STEP 4: OPTIONAL VISUAL DIFF QA & AUTO-REFINE LOOP (90% -> 98%+) ================= -->
      <div class="rsl-step-block" data-role="step-card-4">
        <div class="rsl-step-summary" data-act="goto-step" data-step="4">
          <span class="rsl-step-summary-txt" data-role="step4-summary"><b>第 4 步 · 成图质检精修（可选 · 90% → 98%+）</b></span>
          <span class="rsl-pill rsl-pill-slot" data-role="step4-badge">可选</span>
        </div>
        <div data-role="step4-body" class="rsl-hidden" style="display:flex; flex-direction:column; gap:7px;">
          <div style="font-size:11px; color:#94a3b8; line-height:1.4;">
            出完初图后若觉得还差一点感觉：点 <b>「📸 抓最新成图」</b> 手动找茬，或直接点 <b>「🤖 全自动出图并精修」</b>（自动出图 → 找茬调权补词 → 锁种复跑 → 左右滑动对比）。
          </div>
          <div class="rsl-btn-row" style="gap:5px;">
            <button type="button" class="rsl-btn rsl-btn-sm" style="flex:1; border-color:rgba(52,211,153,0.5); color:#6ee7b7;" data-act="refine-grab-latest">📸 一键抓取刚生成的最新成图</button>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="refine-clear-gen">清空</button>
          </div>
          <div class="rsl-mini-drop-grid">
            <div class="rsl-mini-drop" style="cursor:default; border-style:solid; border-color:#243249;">
              <div data-role="refine-ref-hint" style="font-size:10.5px; color:#64748b;">目标参考图<br/>（自动同步第 1 步）</div>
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
          <div data-role="refine-gen-lora-note" style="font-size:10.5px; color:#93c5fd; margin:2px 0 4px;"></div>
          <input class="rsl-input" data-in="refine_feedback" style="font-size:11px;" placeholder="可选吐槽（优先修复）：如「逆光不够亮、脸色偏灰、线稿偏粗」" />
          <label class="rsl-check-row" style="font-size:11px; color:#93c5fd;">
            <input type="checkbox" data-in="refine_search_civitai" checked />
            <span>🌐 本机 LoRA 不够补齐差距时，同步搜 C 站对比排榜</span>
          </label>
          <div class="rsl-btn-row" style="gap:5px;">
            <button type="button" class="rsl-btn rsl-btn-primary" style="flex:1;" data-act="refine-run">🔬 开始视觉质检 & 补差对比</button>
          </div>
          <div class="rsl-btn-row" style="gap:5px;">
            <button type="button" class="rsl-btn rsl-btn-accent rsl-btn-sm" style="flex:1; padding:7px 9px;" data-act="refine-auto-loop" data-role="auto-refine-btn">🤖 全自动出图并精修（最高分保留 · 掉分回滚 · 最多2轮）</button>
            <button type="button" class="rsl-btn rsl-btn-sm rsl-btn-danger rsl-hidden" data-act="refine-auto-stop" data-role="auto-refine-stop-btn">⏹ 停止</button>
          </div>
          <div data-role="auto-reject-bar" class="rsl-hidden" style="display:flex; align-items:center; justify-content:space-between; gap:6px; font-size:10.5px; color:#fca5a5; padding:2px 2px 0;">
            <span data-role="auto-reject-count"></span>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="auto-reject-clear" style="padding:2px 6px; font-size:10px;">清空否决记录</button>
          </div>
          <div data-role="refine-msg" class="rsl-toast rsl-toast-info rsl-hidden"></div>

          <!-- Before / After Comparison Slider -->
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
              <span class="rsl-pill rsl-pill-warn" data-role="refine-score-pill">契合度 --</span>
            </div>
            <div data-role="refine-verdict" style="font-size:11.5px; color:#e2e8f0; line-height:1.45;"></div>
            <div data-role="refine-diffs" style="display:flex; flex-direction:column; gap:4px;"></div>
            <div data-role="refine-adjs" style="display:flex; flex-direction:column; gap:4px;"></div>
            <div data-role="refine-patches" style="font-size:11px; color:#93c5fd; line-height:1.45; background:#0d1423; border:1px solid #1e3354; border-radius:6px; padding:6px 8px;"></div>
            <div data-role="refine-civitai-box" class="rsl-hidden" style="display:flex; flex-direction:column; gap:5px; background:#141322; border:1px solid rgba(251,191,36,0.42); border-radius:8px; padding:7px;"></div>
            <label class="rsl-check-row" style="font-size:11px; color:#cbd5e1;">
              <input type="checkbox" data-in="refine_lock_seed" checked />
              <span>🔒 应用精修时锁定画布随机种子（构图不变，专注提画风）</span>
            </label>
            <div class="rsl-btn-row" style="gap:5px;">
              <button type="button" class="rsl-btn rsl-btn-accent" style="flex:1;" data-act="refine-apply">⚡ 一键应用精修方案（权重 + 正负词 + 写画布）</button>
              <button type="button" class="rsl-btn rsl-btn-sm" data-act="save-refine-memory" title="记住精修后的好配方，越用越准">🧠 记住精修</button>
            </div>
          </div>
        </div>
      </div>

      <!-- Always-Visible Global Status Toast & Token Bar -->
      <div data-role="main-msg" class="rsl-toast rsl-toast-info rsl-hidden"></div>
      <div data-role="token-bar" class="rsl-token-bar rsl-hidden"></div>
    </div>
  `;

  container.appendChild(root);
  const $ = (sel) => root.querySelector(sel);
  const pwEditor = $('[data-pw="editor"]');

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

  // ===== Auto-Follow Active Workflow Aspect Ratio (NO 8-tile card bloat!) =====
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

  // ===== Colored Character-Span Highlight & 1-Click Swap / Copy Studio =====
  function getStep2CharacterReplacementHint() {
    const ch = state.editedCharMatches.find((c) => c.checked);
    if (ch) {
      const trigs = (ch.triggers || []).filter(Boolean).join(", ");
      return trigs || ch.nameEn || ch.nameZh || "";
    }
    if (state.naiCharTags.length) return state.naiCharTags.join(", ");
    return "";
  }

  function setPromptWithSegments(promptText, segments = null, source = "none") {
    const clean = String(promptText || "");
    pwEditor.value = clean;
    if (Array.isArray(segments) && segments.length && segments.map((s) => s.text || "").join("") === clean) {
      state.promptSegments = mergeAdjacentSegments(segments);
      state.charSpanSource = source || (state.promptSegments.some((s) => s.is_char) ? "vlm" : "none");
    } else if (clean.trim()) {
      state.promptSegments = detectClientCharacterSegments(clean, getCheckedTriggersString());
      state.charSpanSource = state.promptSegments.some((s) => s.is_char) ? "heuristic" : "none";
    } else {
      state.promptSegments = [];
      state.charSpanSource = "none";
    }
    renderCharacterHighlightPanel();
    updateStepSummaries();
  }

  function renderCharacterHighlightPanel() {
    const panel = $('[data-role="char-hl-panel"]');
    const preview = $('[data-role="char-hl-preview"]');
    const s2Btn = $('[data-role="char-swap-step2-btn"]');
    if (!panel || !preview) return;

    const hasCharSpans = state.promptSegments.some((s) => s.is_char && String(s.text || "").trim());
    if (!hasCharSpans) {
      panel.classList.add("rsl-hidden");
      preview.innerHTML = "";
      return;
    }

    const s2Hint = getStep2CharacterReplacementHint();
    if (s2Btn) {
      s2Btn.classList.toggle("rsl-hidden", !s2Hint);
      if (s2Hint) s2Btn.title = `一键填入第 2 步角色词：${s2Hint}`;
    }

    let charIdx = 0;
    preview.innerHTML = state.promptSegments
      .map((seg) => {
        if (seg.is_char && String(seg.text || "").trim()) {
          const ci = charIdx++;
          const cls = seg.replaced ? "rsl-char-hl-span replaced" : "rsl-char-hl-span";
          return `<span class="${cls}" data-act="click-char-span" data-cspan="${ci}" title="点击复制这段角色词（并在下方文本框中选中）">${escapeHtml(seg.text)}</span>`;
        }
        return `<span>${escapeHtml(seg.text)}</span>`;
      })
      .join("");
    panel.classList.remove("rsl-hidden");
  }

  function replaceAllCharacterSpansInPrompt(replacementText) {
    const rep = String(replacementText || "").trim();
    if (!state.promptSegments.some((s) => s.is_char)) {
      showToast("main-msg", "当前提示词里暂未检测到粉色角色词，可先点「🖍️ 标角色色」或「🖼️ 重推全图」。", "info");
      return;
    }
    let inserted = false;
    const nextSegs = [];
    for (const seg of state.promptSegments) {
      if (seg.is_char) {
        if (rep && !inserted) {
          nextSegs.push({ text: rep, is_char: true, replaced: true });
          inserted = true;
        }
      } else {
        nextSegs.push({ text: seg.text, is_char: false, replaced: false });
      }
    }
    // Clean dangling duplicated commas when clearing or merging multiple character spans
    const cleaned = [];
    for (const seg of nextSegs) {
      let t = seg.text;
      if (!seg.is_char) {
        t = t.replace(/,\s*(?:,\s*)+/g, ", ").replace(/，\s*(?:，\s*)+/g, "，");
      }
      if (t) cleaned.push({ ...seg, text: t });
    }
    let full = cleaned.map((s) => s.text).join("");
    const leadTrim = full.match(/^[\s,，;；]+/);
    if (leadTrim && cleaned.length && !cleaned[0].is_char) {
      cleaned[0].text = cleaned[0].text.slice(leadTrim[0].length);
    }
    const trailTrim = full.match(/[\s,，;；]+$/);
    if (trailTrim && cleaned.length && !cleaned[cleaned.length - 1].is_char) {
      cleaned[cleaned.length - 1].text = cleaned[cleaned.length - 1].text.slice(0, Math.max(0, cleaned[cleaned.length - 1].text.length - trailTrim[0].length));
    }
    state.promptSegments = mergeAdjacentSegments(cleaned.filter((s) => s.text));
    pwEditor.value = state.promptSegments.map((s) => s.text).join("");
    renderCharacterHighlightPanel();
    updateStepSummaries();
    showToast(
      "main-msg",
      rep
        ? `✅ 已将粉色角色词一键替换为「${rep}」（其余画风/场景/光影词 100% 保留）！`
        : "✅ 已一键清空原图粉色角色词，保留纯画风与场景描述！",
      "ok"
    );
  }

  function extractPromptByCharRole(wantCharOnly) {
    const raw = state.promptSegments
      .filter((s) => (wantCharOnly ? s.is_char : !s.is_char))
      .map((s) => s.text)
      .join(wantCharOnly ? ", " : "");
    return raw
      .replace(/\s*,\s*(?:,\s*)+/g, ", ")
      .replace(/\s*，\s*(?:，\s*)+/g, "，")
      .replace(/\s{2,}/g, " ")
      .replace(/^[\s,，;；]+|[\s,，;；]+$/g, "")
      .trim();
  }

  // ===== Guided 4-Step Wizard Navigation & 1-Line Summaries =====
  function updateStepSummaries() {
    const bm = getSelectedBaseModelInfo();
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
      renderCharacterHighlightPanel();
      renderLoraAuditBars();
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

  function refreshRefineGenLoras(dataUrl) {
    // Read the LoRA recipe baked into the generated image (same source LoRA Manager reads).
    state.refineGenLoras = null;
    state.refineGenLorasFor = dataUrl;
    const note = $('[data-role="refine-gen-lora-note"]');
    if (note) { note.textContent = "🏷️ 正在读取成图里的 LoRA 元数据…"; note.style.color = "#93c5fd"; }
    const p = (async () => {
      try {
        const res = await apiPost("/refstyle/image_lora_meta", { image_b64: dataUrl });
        if (state.refineGenB64 !== dataUrl) return;
        const list = res?.ok && Array.isArray(res.loras) ? res.loras : [];
        state.refineGenLoras = list;
        if (note) {
          note.textContent = list.length
            ? `🏷️ 成图 LoRA（${list.length}）· ` + list.map((l) => `${l.name} ${Number(l.strength_model).toFixed(2)}`).join(" · ")
            : "";
        }
        if (list.length) {
          showToast("main-msg", `🏷️ 已从成图元数据读到 ${list.length} 款 LoRA（权重以图片里为准）——精修建议会按它们来。`, "ok");
        }
      } catch (e) {
        if (state.refineGenB64 === dataUrl) {
          state.refineGenLoras = [];
          if (note) note.textContent = "";
        }
      }
    })();
    state.refineGenLorasPromise = p;
    return p;
  }

  async function ensureRefineGenLoras() {
    if (state.refineGenLorasPromise) { try { await state.refineGenLorasPromise; } catch {} }
  }

  function imageMetaLorasToCurrent() {
    const list = Array.isArray(state.refineGenLoras) ? state.refineGenLoras : [];
    return list.map((l) => {
      const stem = String(l.name || "").replace(/\\/g, "/").replace(/\.safetensors$/i, "");
      const base = stem.split("/").pop() || stem;
      const w = Number(l.strength_model);
      const cw = Number(l.strength_clip);
      return {
        rel_path: stem,
        rel_posix: stem,
        filename: base + ".safetensors",
        display_name: base,
        slot: "general",
        slot_label: "图片元数据",
        strength_model: Number.isFinite(w) ? w : 0.5,
        strength_clip: Number.isFinite(cw) ? cw : (Number.isFinite(w) ? w : 0.5),
        checked: true,
        from_image_metadata: true,
      };
    });
  }

  function getRefineCurrentLoras() {
    // Prefer the LoRA recipe read from the generated image's own metadata.
    if (Array.isArray(state.refineGenLoras) && state.refineGenLoras.length) return imageMetaLorasToCurrent();
    let activeLoras = [...state.editedCharMatches.filter((m) => m.checked), ...state.editedMatches.filter((m) => m.checked)];
    if (!activeLoras.length) activeLoras = readActiveLorasFromCanvas();
    return activeLoras;
  }

  // ---- In-memory "rejected plans" memory (page-session only, never persisted) ----
  function rslHash32(s) {
    let h = 2166136261;
    const str = String(s || "");
    for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); }
    return (h >>> 0).toString(16);
  }
  function autoBaselineKey(prompt, loras) {
    const L = (loras || []).map((l) => [
      String(l.rel_path || l.filename || l.name || ""),
      Number(l.strength_model ?? 0).toFixed(2),
      Number(l.strength_clip ?? 0).toFixed(2),
    ]).sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
    return rslHash32(String(prompt || "") + "\u0001" + JSON.stringify(L) + "\u0001" + String(state.refineGenSeed ?? ""));
  }
  function autoPlanKey(rf) {
    const adjs = (rf?.lora_adjustments || []).map((a) => [
      String(a.action || ""), String(a.filename || a.display_name || ""),
      Number(a.old_weight || 0).toFixed(2), Number(a.new_weight || 0).toFixed(2),
    ]).sort();
    return rslHash32(JSON.stringify(adjs) + "\u0001" + rslHash32(String(rf?.refined_prompt || "")) + "\u0001" + rslHash32(String(rf?.negative_prompt_patch_str || "")));
  }
  function findAutoReject(bk, pk) {
    return (state.autoRejects || []).find((x) => x.baseKey === bk && x.planKey === pk) || null;
  }
  function autoPlanSummary(rf) {
    const bits = (rf?.lora_adjustments || []).map((a) => `${a.display_name || a.filename || ""}: ${Number(a.old_weight || 0).toFixed(2)}→${Number(a.new_weight || 0).toFixed(2)} (${a.action || ""})`);
    return (bits.join("; ") || "无 LoRA 改动") + ((rf?.refined_prompt || "").trim() ? " + 改写提示词" : "");
  }
  function autoAvoidFeedback(bk) {
    const list = (state.autoRejects || []).filter((x) => x.baseKey === bk).slice(-3);
    const lines = list.map((x, i) => `- 方案${i + 1}：${x.summary || "(同一套权重/提示词改动)"} → 实际只得到 ${x.to} 分（基线 ${x.from} 分）`).join("\n");
    return `【被否决的方案——禁止重复】在完全相同的基线（同一提示词 + 同一 LoRA 权重 + 同 seed）上，下面这套建议已经实际跑过并且掉分：\n${lines}\n请给一条明显不同的调整：不要重复上面的 LoRA 权重改动或提示词改法，换其他 LoRA 或换方向。`;
  }
  function rememberAutoReject(bk, pk, from, to, summary) {
    state.autoRejects.push({ baseKey: bk, planKey: pk, from: Number(from || 0), to: Number(to || 0), summary: String(summary || ""), ts: Date.now() });
    while (state.autoRejects.length > 30) state.autoRejects.shift();
    renderAutoRejectBar();
  }
  function renderAutoRejectBar() {
    const bar = $('[data-role="auto-reject-bar"]');
    if (!bar) return;
    const n = (state.autoRejects || []).length;
    bar.classList.toggle("rsl-hidden", n === 0);
    const cnt = $('[data-role="auto-reject-count"]');
    if (cnt) cnt.textContent = `🚫 已否决 ${n} 条（本页有效，刷新即清空）`;
  }

  function setMiniSlotImage(slot, fileOrDataUrl) {
    if (slot !== "refine_gen") return;
    const applyDataUrl = (dataUrl) => {
      state.refineGenB64 = dataUrl;
      const img = $('[data-role="refine-gen-img"]');
      const hint = $('[data-role="refine-gen-hint"]');
      if (img) { img.src = dataUrl; img.classList.remove("rsl-hidden"); }
      if (hint) hint.classList.add("rsl-hidden");
      refreshRefineGenLoras(dataUrl);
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
    state.refineGenLoras = null;
    state.refineGenLorasFor = "";
    state.refineGenLorasPromise = null;
    const note = $('[data-role="refine-gen-lora-note"]');
    if (note) note.textContent = "";
    $('[data-role="refine-gen-img"]')?.classList.add("rsl-hidden");
    $('[data-role="refine-gen-hint"]')?.classList.remove("rsl-hidden");
  }

  function syncBaseModelUI(autoSwitchPromptMode = false) {
    const bm = getSelectedBaseModelInfo();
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
        const targetProf = manualProf || expectedProfileForBase(bm);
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

  // ===== Zero-Token Live LoRA Conflict Auditor =====
  const _DARK_LORA_RE = /(?:chiaroscuro|drkm4ge|dark[_ -]?mood|dark[_ -]?style|noir|gothic|gloomy|abyss|shadow[_ -]?light|high[_ -]?contrast|暗调|明暗对照|暗黑|深渊|黑金暗调)/i;
  const _EXPR_LORA_RE = /(?:better[-_ ]?expression|expression|facial[-_ ]?expr|emotion[-_ ]?slider|表情)/i;
  const _CHAR_PATH_RE = /(?:^|[/\\])(?:01_角色|characters?|char)(?:[/\\]|$)|(?:_char_|character[-_ ]?lora)/i;

  function classifyLoraRoleClient(item) {
    const exp = String(item?.role || item?.category || "").toLowerCase();
    if (exp === "character" || exp === "char") return "character";
    const blob = [item?.rel_path, item?.filename, item?.display_name, item?.style_note, item?.vlm_reason].filter(Boolean).join(" ");
    if (_CHAR_PATH_RE.test(blob)) return "character";
    if (_EXPR_LORA_RE.test(blob)) return "expression";
    if (_DARK_LORA_RE.test(blob)) return "dark_contrast";
    return "style";
  }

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
    if (changedStyle) renderEditableStyleMatchesList(getSelectedBaseModelInfo().displayName);
    renderLoraAuditBars();
    showToast("main-msg", "✅ 已按冲突体检建议自动调到安全权重！", "ok");
  }

  // ===== 15-Step Recipe History Stack =====
  function syncUndoHistoryUI() {
    const ub = $('[data-role="sidebar-undo-btn"]');
    const hb = $('[data-role="sidebar-history-btn"]');
    const snaps = listHistorySnapshots();
    if (ub) ub.disabled = !hasHistoryUndo();
    if (hb) hb.textContent = snaps.length ? `📜 历史(${snaps.length})` : "📜 历史";
    const drawer = $('[data-role="history-drawer"]');
    if (drawer && !drawer.classList.contains("rsl-hidden")) renderHistoryDrawer();
  }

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

  // ===== Status, Settings & Update Checker =====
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
    showToast("main-msg", "⬇️ 正在从 GitHub 官方 Release 拉取新版并安全覆盖（仓外密钥与记忆完好保留）...", "info");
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
        showToast("main-msg", res.message || `✅ 已自动更新至 v${res.to_version}，请重启 ComfyUI 生效！`, "ok");
      } else if (res?.ok && res.already_latest) {
        banner?.classList.add("rsl-hidden");
        showToast("main-msg", res.message || "✅ 当前已是最新版本。", "ok");
      } else {
        if (applyBtn) {
          applyBtn.disabled = false;
          applyBtn.textContent = "⬇️ 重试更新";
        }
        showToast("main-msg", res?.error || "自动更新失败，可点右侧「日志 ↗」手动下载覆盖。", "err");
      }
    } catch (e) {
      if (applyBtn) {
        applyBtn.disabled = false;
        applyBtn.textContent = "⬇️ 重试更新";
      }
      showToast("main-msg", `自动更新异常：${e}`, "err");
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
      syncSettingsToggleBtn();
      return;
    }
    try {
      const res = await apiGet("/refstyle/config");
      if (!res.ok) { showToast("main-msg", res.error || "无法读取配置", "err"); return; }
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
      syncSettingsToggleBtn();
      if (forceOpen && focusKey) {
        root.scrollTo({ top: 0, behavior: "smooth" });
        setTimeout(() => $('[data-cfg="api_key"]')?.focus(), 120);
      }
    } catch (e) {
      showToast("main-msg", `读取设置失败：${e}`, "err");
    }
  }

  async function ensureApiReadyOrPrompt(extraToastRole = "") {
    if (!state.statusData) await refreshStatus();
    if (state.statusData?.provider_status?.ready) return true;
    const msg = "🔑 请先在「⚙️ 设置」中接入并点击「💾 安全保存」视觉 API（支持 DeepSeek / Gemini / 本机 Ollama / LM Studio），已为你展开设置。";
    if (extraToastRole) showToast(extraToastRole, msg, "err");
    showToast("main-msg", msg, "info");
    await openSettings(true);
    return false;
  }

  // ===== Render Step 2 Cards: Characters, Local Style LoRAs, Async Civitai =====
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
      if (naiTagCnt > 0) { charBadge.className = "rsl-pill rsl-pill-ok"; charBadge.textContent = `NAI 标签 ${naiTagCnt} 个`; }
      else if (foundCnt > 0) { charBadge.className = "rsl-pill rsl-pill-ok"; charBadge.textContent = `本机角色 LoRA ${foundCnt} 个`; }
      else { charBadge.className = "rsl-pill rsl-pill-warn"; charBadge.textContent = "未安装 · 已查 C 站"; }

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
            renderLoraAuditBars();
            renderCharacterHighlightPanel();
            updateStepSummaries();
          });
          row.querySelector(`[data-cslider="${cIdx}"]`).addEventListener("input", (ev) => {
            const v = Number(ev.target.value);
            state.editedCharMatches[cIdx].strength_model = v;
            state.editedCharMatches[cIdx].strength_clip = v;
            row.querySelector(`[data-cval="${cIdx}"]`).textContent = v.toFixed(2);
            renderLoraAuditBars();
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
    renderLoraAuditBars();
    renderCharacterHighlightPanel();
    updateStepSummaries();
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
          renderLoraAuditBars();
          updateStepSummaries();
        });
        row.querySelector(`[data-mslider="${idx}"]`).addEventListener("input", (ev) => {
          const v = Number(ev.target.value);
          state.editedMatches[idx].strength_model = v;
          state.editedMatches[idx].strength_clip = Number((v * clipRatio).toFixed(2));
          row.querySelector(`[data-mval="${idx}"]`).textContent = v.toFixed(2);
          renderLoraAuditBars();
        });
        list.appendChild(row);
      });
    }
    card?.classList.remove("rsl-hidden");
    renderLoraAuditBars();
    updateStepSummaries();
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
        profile_name: $('[data-in="profile_name"]')?.value?.trim() || expectedProfileForBase(bm),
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
          renderEditableStyleMatchesList(bm.displayName);
        }
        renderCivitaiCard(res.civitai);
        recordAndFormatTokens(res.token_usage);
      } else {
        renderCivitaiCard({ ...(civMeta || {}), deferred: false, results: [] });
      }
    } catch {
      if (mySeq === state.asyncCivSeq) renderCivitaiCard({ ...(civMeta || {}), deferred: false, results: [] });
    }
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
    renderCivitaiCard(data.civitai || {});
  }

  // ===== Step 4: QA Refine & Auto-Refine Loop =====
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
      const badge = a.action === "add"
        ? `<span style="color:#6ee7b7; font-weight:700;">+ 新增 ${Number(a.new_weight).toFixed(2)}</span>`
        : a.action === "remove"
          ? `<span style="color:#fca5a5; font-weight:700;">✕ 移除 (原 ${Number(a.old_weight).toFixed(2)})</span>`
          : a.action === "adjust"
            ? `<span style="color:${a.delta > 0 ? "#fde68a" : "#93c5fd"}; font-weight:700;">${Number(a.old_weight).toFixed(2)} → ${Number(a.new_weight).toFixed(2)} ${a.delta > 0 ? "▲" : "▼"}</span>`
            : `<span style="color:#94a3b8;">保持 ${Number(a.new_weight).toFixed(2)}</span>`;
      return `<div class="rsl-adj-item"><b>${escapeHtml(a.display_name || a.filename)}</b> · ${badge}<div style="color:#94a3b8; margin-top:2px;">${escapeHtml(a.reason || "")}</div></div>`;
    });
    $('[data-role="refine-adjs"]').innerHTML = adjRows.length ? `<div style="font-size:11px; font-weight:600; color:#a5b4fc;">🎛️ LoRA 权重精修建议：</div>${adjRows.join("")}` : "";
    const pNotes = res.prompt_patch_notes || [];
    const negStr = String(res.negative_prompt_patch_str || "").trim();
    $('[data-role="refine-patches"]').innerHTML =
      (pNotes.length ? `<div style="font-weight:600; color:#7dd3fc; margin-bottom:3px;">✍️ 提示词补丁：</div>${pNotes.map((x) => `<div>• ${escapeHtml(x)}</div>`).join("")}` : "已生成优化后的精修提示词。") +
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
      renderCivitaiListItemsInto(civBox.querySelector('[data-role="refine-civ-list"]'), cg, "qa_gap");
      civBox.classList.remove("rsl-hidden");
    } else if (civBox) {
      civBox.innerHTML = "";
      civBox.classList.add("rsl-hidden");
    }
    panel.classList.remove("rsl-hidden");
    updateStepSummaries();
  }

  function applyRefinePlanToCanvas(rf, { snapshotLabel = "精修方案应用", lockSeed = true } = {}) {
    if (!rf) return { ok: false, message: "暂无精修方案。" };
    try { pushHistorySnapshot(snapshotLabel); syncUndoHistoryUI(); } catch {}
    const msgs = [];
    let allOk = true;
    const bm = getSelectedBaseModelInfo();
    const normItem = (x) => {
      const rp = String(x?.rel_path || x?.rel_posix || x?.filename || "").trim();
      const fn = String(x?.filename || (rp ? rp.replace(/\\/g, "/").split("/").pop() : "")).trim();
      const sm = Number.isFinite(Number(x?.strength_model)) ? Number(x.strength_model) : 0.5;
      return { ...x, rel_path: rp || fn, filename: fn || rp, strength_model: sm, strength_clip: Number.isFinite(Number(x?.strength_clip)) ? Number(x.strength_clip) : Number((sm * 0.6).toFixed(2)), checked: true };
    };
    if (Array.isArray(rf.updated_style_loras)) {
      state.editedMatches = rf.updated_style_loras.map(normItem).filter((x) => x.rel_path);
      renderEditableStyleMatchesList(bm.displayName);
    }
    if (Array.isArray(rf.updated_char_loras) && rf.updated_char_loras.length) {
      state.editedCharMatches = rf.updated_char_loras.map(normItem).filter((x) => x.rel_path);
    }
    const combined = [...state.editedCharMatches.filter((m) => m.checked), ...state.editedMatches.filter((m) => m.checked)];
    if (combined.length) {
      const lr = applyLorasToCanvas(combined, Boolean($('[data-in="replace_style_slots"]')?.checked ?? true), state.editedCharMatches.some((m) => m.checked));
      msgs.push(lr.message);
      if (!lr.ok) allOk = false;
    }
    const cleanRefined = String(rf.refined_prompt || "").trim();
    if (cleanRefined) {
      setPromptWithSegments(cleanRefined);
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

  async function runAutoRefineLoop() {
    if (state.autoRefineRunning) return;
    if (!state.imageB64) { showRefineStatus("请先在第 1 步放入目标参考图！", "err"); return; }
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
      let currentImgB64 = state.refineGenB64;
      let firstImgB64 = currentImgB64;
      if (!currentImgB64) {
        showRefineStatus("🤖 正在提交 ComfyUI 生成初图...", "info");
        const gen0 = await submitGraphAndWaitForOutput(180000, shouldStop);
        if (!gen0.ok) { showRefineStatus(gen0.stopped ? "⏹ 已停止全自动闭环。" : `❌ 初图生成失败：${gen0.error}`, gen0.stopped ? "info" : "err"); return; }
        currentImgB64 = gen0.imageB64;
        firstImgB64 = currentImgB64;
        state.refineGenSeed = gen0.seed ?? null;
        setMiniSlotImage("refine_gen", currentImgB64);
      }
      const scores = [];
      const MAX_ATTEMPTS = 2;   // 最多 2 次「应用 + 重跑」；每次重跑后都再评一次分
      let attempts = 0;
      let round = 0;
      let latestImgB64 = currentImgB64;
      const refCompressed = await compressImageDataUrl(state.imageB64, 1536, 0.90);
      let bestScore = -1;
      let bestImgB64 = latestImgB64;
      let bestSnapId = null;
      let bestSeed = state.refineGenSeed;
      let bestRf = null;
      let bestMatches = null;
      let bestCharMatches = null;
      let lastApplied = null;
      let pendingFeedback = "";
      let reEvaluatingBest = false;
      let avoidUsed = 0;
      const MAX_AVOID_RETRY = 2;
      while (true) {
        round += 1;
        if (shouldStop()) break;
        showRefineStatus(`🤖 [第 ${round} 次质检] 正在视觉找茬并对比 C 站...`, "info");
        let curPrompt = pwEditor.value.trim();
        if (!curPrompt) { const cr = readPromptFromCanvas(); if (cr.ok && cr.text) { curPrompt = cr.text; pwEditor.value = curPrompt; } }
        await ensureRefineGenLoras();
        const activeLoras = getRefineCurrentLoras();
        const genCompressed = await compressImageDataUrl(latestImgB64, 1536, 0.90);
        const evalBaselineKey = autoBaselineKey(curPrompt, activeLoras);
        const uiFeedback = ($('[data-in="refine_feedback"]')?.value || "").trim();
        const feedbackForCall = [uiFeedback, pendingFeedback].filter(Boolean).join("\n");
        let rf = await apiPost("/refstyle/refine_diff", {
          ref_image_b64: refCompressed, gen_image_b64: genCompressed,
          current_loras: activeLoras, current_prompt: curPrompt,
          profile_name: $('[data-in="profile_name"]')?.value?.trim() || "",
          base_model: bm.id, custom_base_model: bm.customName,
          style_mode: $('[data-pw="style_mode"]')?.value || "natural_en",
          user_feedback: feedbackForCall,
          max_single_weight: Number($('[data-in="max_single_weight"]')?.value || 1.0),
          max_total_weight: Number($('[data-in="max_total_weight"]')?.value || 3.5),
          search_civitai_on_gap: Boolean($('[data-in="refine_search_civitai"]')?.checked ?? true),
        });
        if (!rf?.ok) { showRefineStatus(`❌ 第 ${round} 轮质检失败：${rf?.error || "未知错误"}`, "err"); break; }
        renderRefineResultPanel(rf);
        recordAndFormatTokens(rf.token_usage);
        const evalPlanKey = autoPlanKey(rf);
        const rejectedBefore = findAutoReject(evalBaselineKey, evalPlanKey);
        if (rejectedBefore) {
          if (avoidUsed < MAX_AVOID_RETRY) {
            avoidUsed += 1;
            pendingFeedback = autoAvoidFeedback(evalBaselineKey);
            showRefineStatus(`⛔ 这条方案已被否决（${rejectedBefore.from}→${rejectedBefore.to}）→ 自动让 AI 换一条（${avoidUsed}/${MAX_AVOID_RETRY}）…`, "info");
            continue;
          }
          showRefineStatus(`⛔ 这条方案已被否决；自动换方案 ${MAX_AVOID_RETRY} 次仍没换出新方案，停止。请手动改一下提示词或 LoRA 权重。`, "info");
          break;
        }
        pendingFeedback = "";
        const sc = Number(rf.similarity_score || 0);
        const prevBest = bestScore;
        if (reEvaluatingBest) {
          // 回滚后对“最高分那一版”的再次评估：只为换一条新方案，不按掉分处理
          reEvaluatingBest = false;
          if (sc >= 90) { showRefineStatus(`🎉 契合度达 ${sc}/100，全自动精修完成！`, "ok"); break; }
        } else {
          scores.push(sc);
          if (sc > bestScore) {
            // 新的最高分：把“刚产出这张图的整套状态”存快照（之后掉分时回滚到这里）
            bestScore = sc;
            bestImgB64 = latestImgB64;
            bestSeed = state.refineGenSeed;
            bestRf = rf;
            try {
              bestMatches = JSON.parse(JSON.stringify(state.editedMatches || []));
              bestCharMatches = JSON.parse(JSON.stringify(state.editedCharMatches || []));
              const snap = pushHistorySnapshot(`自动闭环 · 最高分 ${sc}`);
              bestSnapId = snap?.id || null;
              syncUndoHistoryUI();
            } catch {}
          }
          if (sc >= 90) { showRefineStatus(`🎉 契合度达 ${sc}/100，全自动精修完成！`, "ok"); break; }
          // 本轮分数没有高过之前的最高分 → 不接受这次改法，回滚到最高分那一版
          if (round > 1 && sc <= prevBest) {
            // 这是一次被否决的尝试：从进度串里去掉，别让下一次“换方案完成”的横幅还引用它
            if (scores[scores.length - 1] === sc) scores.pop();
            let rolled = false;
            if (bestSnapId) {
              try {
                const ur = restoreHistorySnapshot(bestSnapId, {
                  onPromptRestored: (t) => setPromptWithSegments(t),
                  onResolutionRestored: (w, h) => { state.workflowW = w; state.workflowH = h; syncActiveWorkflowAspect(true); },
                });
                rolled = Boolean(ur?.ok);
              } catch {}
            }
            if (rolled) {
              try {
                if (bestMatches) state.editedMatches = bestMatches;
                if (bestCharMatches) state.editedCharMatches = bestCharMatches;
              } catch {}
              state.refineGenSeed = bestSeed;
              try { lockCanvasSeed(bestSeed); } catch {}
              if (bestRf) { state.lastRefineResult = bestRf; renderRefineResultPanel(bestRf); }
              latestImgB64 = bestImgB64;
              setMiniSlotImage("refine_gen", bestImgB64);
              try { renderEditableStyleMatchesList(bm.displayName); } catch {}
              showCompareSlider(firstImgB64, bestImgB64, `🏆 最高 ${bestScore} 分（试到 ${sc} 分更低 → 已回滚）`);
              showRefineStatus(`⚠️ 本轮 ${sc} 分，低于最高 ${bestScore} 分 → 已回滚到 ${bestScore} 分那版。`, "info");
            } else {
              showRefineStatus(`⚠️ 本轮 ${sc} 分，低于最高 ${bestScore} 分（没有可用的回滚快照，未回滚）。`, "info");
            }
            try { if (lastApplied) rememberAutoReject(lastApplied.baseKey, lastApplied.planKey, lastApplied.from, sc, lastApplied.summary); } catch {}
            if (attempts < MAX_ATTEMPTS && avoidUsed < MAX_AVOID_RETRY) {
              avoidUsed += 1;
              pendingFeedback = autoAvoidFeedback(evalBaselineKey);
              reEvaluatingBest = true;
              showRefineStatus(`↩️ 已回滚到 ${bestScore} 分 → 自动让 AI 换一条不同的方案（${avoidUsed}/${MAX_AVOID_RETRY}）…`, "info");
              continue;
            }
            break;
          }
        }
        if (shouldStop()) break;
        if (attempts >= MAX_ATTEMPTS) {
          showRefineStatus(`🏁 已完成最多 ${MAX_ATTEMPTS} 轮调整，停在最高分 ${bestScore} 分这一版。`, "ok");
          break;
        }
        showRefineStatus(`🤖 当前 ${sc} 分 → 应用精修并锁种复跑第 ${round} 轮...`, "info");
        lastApplied = { baseKey: evalBaselineKey, planKey: evalPlanKey, from: sc, summary: autoPlanSummary(rf) };
        applyRefinePlanToCanvas(rf, { snapshotLabel: `自动闭环第${round}轮`, lockSeed: true });
        const genNext = await submitGraphAndWaitForOutput(180000, shouldStop);
        if (!genNext.ok) { showRefineStatus(genNext.stopped ? "⏹ 已停止。" : `❌ 复跑失败：${genNext.error}`, genNext.stopped ? "info" : "err"); break; }
        latestImgB64 = genNext.imageB64;
        if (genNext.seed != null) state.refineGenSeed = genNext.seed;
        setMiniSlotImage("refine_gen", latestImgB64);
        showCompareSlider(firstImgB64, latestImgB64, `📈 ${scores.join("分 → ")}分 · 第 ${round} 轮完成`);
        attempts += 1;
      }
    } catch (err) {
      console.error("[RefStyleLoRA] runAutoRefineLoop error:", err);
      showRefineStatus(`❌ 全自动精修异常：${err?.message || err}`, "err");
    } finally {
      state.autoRefineRunning = false;
      state.autoRefineStopFlag = false;
      if (runBtn) runBtn.disabled = false;
      stopBtn?.classList.add("rsl-hidden");
    }
  }

  async function runCivitaiInstall(btn, vidKey) {
    const item = state.civitaiInstallItems[vidKey];
    if (!item) return;
    const bm = getSelectedBaseModelInfo();
    const vid = Number(item.version_id || 0);
    btn.disabled = true;
    btn.textContent = "⬇️ 下载中...";
    showToast("main-msg", `⬇️ 正在下载「${item.name}」并自动入库补档...`, "info");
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
        download_url: item.download_url || "", version_id: vid, model_id: Number(item.model_id || 0),
        name: item.name || "", filename: item.filename || "", civitai_base_model: item.base_model || "",
        trained_words: item.trained_words || [], preview_b64: item.preview_b64 || "",
        preview_url: item.best_preview_url || (item.preview_urls || [])[0] || "",
        civitai_url: item.civitai_url || "", category: item.category || "style",
        profile_name: $('[data-in="profile_name"]')?.value?.trim() || "",
        base_model: bm.id, custom_base_model: bm.customName, auto_enrich_note: true,
      });
      if (res.ok && res.installed_lora) {
        const recW = Number(item.recommended_weight);
        const inst = {
          ...res.installed_lora, checked: true,
          ...(Number.isFinite(recW) && recW >= 0.15 && recW <= 1.0 ? { strength_model: Number(recW.toFixed(2)), strength_clip: Number((recW * 0.6).toFixed(2)) } : {}),
        };
        let replacedOld = "";
        if (inst.category === "character") {
          const ei = state.editedCharMatches.findIndex((x) => x.filename === inst.filename);
          if (ei >= 0) state.editedCharMatches[ei] = inst; else state.editedCharMatches.push(inst);
        } else {
          if (item.replacement_action === "replace" && (item.replace_target_filename || item.replace_target_rel_path)) {
            const normP = (s) => String(s || "").replace(/\\/g, "/").toLowerCase();
            const oldIt = state.editedMatches.find((m) => (item.replace_target_rel_path && normP(m.rel_path) === normP(item.replace_target_rel_path)) || (item.replace_target_filename && String(m.filename || "").toLowerCase() === String(item.replace_target_filename).toLowerCase()));
            if (oldIt) { oldIt.checked = false; replacedOld = oldIt.display_name || oldIt.filename; }
          }
          const ei = state.editedMatches.findIndex((x) => x.filename === inst.filename);
          if (ei >= 0) state.editedMatches[ei] = inst; else state.editedMatches.unshift(inst);
          renderEditableStyleMatchesList(bm.displayName);
        }
        btn.textContent = replacedOld ? "✅ 已安装并替换" : "✅ 已入库";
        showToast("main-msg", `${res.report}${replacedOld ? `\n🔄 已自动取消原《${replacedOld}》并换上新装 LoRA！` : ""}`, "ok");
        await refreshStatus();
      } else {
        btn.disabled = false; btn.textContent = "⬇️ 重试";
        showToast("main-msg", `❌ 安装失败：${res.error || "未知错误"}`, "err");
      }
    } finally { if (pollTimer) clearInterval(pollTimer); }
  }

  function getCheckedTriggersString() {
    const trigs = [];
    for (const nt of state.naiCharTags || []) if (nt && !trigs.includes(nt)) trigs.push(nt);
    if (state.lastNaiRecipe?.artist_string) trigs.push(state.lastNaiRecipe.artist_string);
    for (const m of [...state.editedCharMatches.filter((x) => x.checked), ...state.editedMatches.filter((x) => x.checked)]) {
      for (const t of m.triggers || []) if (t && !trigs.includes(t)) trigs.push(t);
    }
    return trigs.join(", ");
  }

  function computePromptGuardOptions(bmInfo) {
    const hasActiveStyleLoras = state.editedMatches.some((m) => m.checked);
    const hasActiveCharLora = state.editedCharMatches.some((c) => c.checked && c.rel_path);
    return {
      lora_first_purify: Boolean($('[data-pw="lora_first_purify"]')?.checked ?? true) && (hasActiveStyleLoras || bmInfo?.mode !== "nai_prompt"),
      strip_outfit: Boolean($('[data-pw="strip_outfit"]')?.checked) || hasActiveCharLora,
      aspect_id: state.workflowArId && state.workflowArId !== "custom" ? state.workflowArId : "",
      framing_hint: "",
    };
  }

  async function runCharacterLookup(queryStr, triggerBtn = null) {
    const q = String(queryStr || "").trim();
    if (!q) { showToast("main-msg", "请输入角色名（如：芙宁娜 / 知更鸟 / 守岸人）。", "err"); return; }
    const bm = getSelectedBaseModelInfo();
    if (triggerBtn) triggerBtn.disabled = true;
    showToast("main-msg", `🔍 正在按「${bm.displayName}」查找「${q}」（本机优先 → 无则查 C 站）...`, "info");
    try {
      const res = await apiPost("/refstyle/character_lookup", { query: q, base_model: bm.id, custom_base_model: bm.customName });
      if (res.ok) {
        renderCharacterMatchCard(res);
        showToast("main-msg", `${res.report || "✅ 查找完成。"}${recordAndFormatTokens(res.token_usage)}`, "ok");
      } else showToast("main-msg", res.error || "查找失败", "err");
    } finally { if (triggerBtn) triggerBtn.disabled = false; }
  }

  // ===== Dropzones, Paste & Live Input Listeners =====
  const dz = $('[data-role="dropzone"]');
  const fileIn = $('[data-role="file-input"]');
  dz.addEventListener("mouseenter", () => { state.activePasteTarget = "ref_a"; });
  dz.addEventListener("click", (e) => { if (!e.target.closest("[data-act]")) { state.activePasteTarget = "ref_a"; fileIn.click(); } });
  fileIn.addEventListener("change", () => { if (fileIn.files?.[0]) setReferenceImageFile(fileIn.files[0]); fileIn.value = ""; });
  dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("dragover"); });
  dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
  dz.addEventListener("drop", (e) => { e.preventDefault(); dz.classList.remove("dragover"); if (e.dataTransfer?.files?.[0]) setReferenceImageFile(e.dataTransfer.files[0]); });

  const genDrop = $('[data-role="refine-gen-drop"]');
  const genIn = $('[data-role="refine-gen-input"]');
  if (genDrop && genIn) {
    genDrop.addEventListener("mouseenter", () => { state.activePasteTarget = "refine_gen"; });
    genDrop.addEventListener("click", () => { state.activePasteTarget = "refine_gen"; genIn.click(); });
    genIn.addEventListener("change", () => { if (genIn.files?.[0]) setMiniSlotImage("refine_gen", genIn.files[0]); genIn.value = ""; });
    genDrop.addEventListener("dragover", (e) => { e.preventDefault(); genDrop.classList.add("dragover"); });
    genDrop.addEventListener("dragleave", () => genDrop.classList.remove("dragover"));
    genDrop.addEventListener("drop", (e) => { e.preventDefault(); genDrop.classList.remove("dragover"); if (e.dataTransfer?.files?.[0]) setMiniSlotImage("refine_gen", e.dataTransfer.files[0]); });
  }

  root.addEventListener("paste", (e) => {
    for (const it of e.clipboardData?.items || []) {
      if (it.type && it.type.startsWith("image/")) {
        const f = it.getAsFile();
        if (f) {
          if (state.activePasteTarget === "refine_gen") { setMiniSlotImage("refine_gen", f); showToast("main-msg", "🖼️ 已粘贴到「刚生成成图」。", "info"); }
          else { setReferenceImageFile(f); showToast("main-msg", "🖼️ 已从剪贴板粘贴参考图。", "info"); }
          break;
        }
      }
    }
  });

  // Keep colored character highlights cleanly synced when user manually edits textarea
  pwEditor.addEventListener("input", () => {
    const val = pwEditor.value;
    if (!val.trim()) { state.promptSegments = []; renderCharacterHighlightPanel(); updateStepSummaries(); return; }
    // Keep existing pink spans that still appear verbatim, otherwise fall back smoothly
    const prevChars = state.promptSegments.filter((s) => s.is_char && s.text.trim()).map((s) => ({ text: s.text, replaced: s.replaced }));
    if (prevChars.length) {
      let remaining = val;
      const rebuilt = [];
      let matchedAny = false;
      for (const pc of prevChars) {
        const idx = remaining.indexOf(pc.text);
        if (idx >= 0) {
          matchedAny = true;
          if (idx > 0) rebuilt.push({ text: remaining.slice(0, idx), is_char: false, replaced: false });
          rebuilt.push({ text: pc.text, is_char: true, replaced: pc.replaced });
          remaining = remaining.slice(idx + pc.text.length);
        }
      }
      if (matchedAny) {
        if (remaining) rebuilt.push({ text: remaining, is_char: false, replaced: false });
        state.promptSegments = mergeAdjacentSegments(rebuilt);
        renderCharacterHighlightPanel();
      }
    }
    updateStepSummaries();
  });

  $('[data-pw="strip_outfit"]')?.addEventListener("change", () => renderLoraAuditBars());
  $('[data-in="char_manual_query"]')?.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") { ev.preventDefault(); runCharacterLookup($('[data-in="char_manual_query"]').value); }
  });
  $('[data-in="char_swap_input"]')?.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") { ev.preventDefault(); replaceAllCharacterSpansInPrompt($('[data-in="char_swap_input"]').value); }
  });
  $('[data-cfg="active_provider"]')?.addEventListener("change", (ev) => populateProviderForm(ev.target.value));
  $('[data-in="base_model"]')?.addEventListener("change", () => {
    const bm = getSelectedBaseModelInfo();
    try { localStorage.setItem("rsl_base_model", bm.id); } catch {}
    if (bm.id === "sd15") state.arTier = "sd15";
    else if (state.arTier === "sd15") state.arTier = "1k";
    updateRefImageMetaBar();
    syncBaseModelUI(true);
  });
  $('[data-in="custom_base_model"]')?.addEventListener("input", () => {
    try { localStorage.setItem("rsl_custom_base_model", ($('[data-in="custom_base_model"]').value || "").trim()); } catch {}
    syncBaseModelUI(false);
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

  // ===== Unified Click Dispatcher =====
  root.addEventListener("click", async (ev) => {
    const btn = ev.target.closest("[data-act]");
    if (!btn) return;
    const act = btn.getAttribute("data-act");
    try {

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
    } else if (act === "apply-update") {
      await applyOneClickUpdate();
    } else if (act === "goto-step") {
      setActiveStep(Number(btn.getAttribute("data-step") || 1));
    } else if (act === "confirm-step-2") {
      state.stepDone[2] = true;
      setActiveStep(3);
    } else if (act === "clear-vlm-key") {
      const pid = $('[data-cfg="active_provider"]').value;
      const res = await apiPost("/refstyle/config", { providers: { [pid]: { api_key: "__CLEAR__" } } });
      if (res.ok) { state.cachedConfig = res.config; populateProviderForm(pid); await refreshStatus(); showToast("settings-msg", "已清除该服务商密钥。", "ok"); }
    } else if (act === "clear-civ-key") {
      const res = await apiPost("/refstyle/config", { civitai_api_key: "__CLEAR__" });
      if (res.ok) { state.cachedConfig = res.config; $('[data-cfg="civitai_api_key"]').value = ""; $('[data-role="civ-key-state"]').textContent = "（可选）"; showToast("settings-msg", "已清除 Civitai Key。", "ok"); }
    } else if (act === "save-settings") {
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
        if (res.ok) { state.cachedConfig = res.config; populateProviderForm(pid); showToast("settings-msg", "✅ 已安全保存！", "ok"); await refreshStatus(); }
        else showToast("settings-msg", res.error || "保存失败", "err");
      } finally { btn.disabled = false; }
    } else if (act === "test-api") {
      btn.disabled = true;
      showToast("settings-msg", "🔌 正在测试识图连通性...", "info");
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
        showToast("settings-msg", res.message || "完成", res.ok ? "ok" : "err");
      } finally { btn.disabled = false; }
    } else if (act === "enrich-notes") {
      const bm = getSelectedBaseModelInfo();
      if (bm.mode === "nai_prompt") { showToast("settings-msg", "NAI 模式无需补档。", "info"); return; }
      if (!(await ensureApiReadyOrPrompt())) return;
      btn.disabled = true;
      showToast("settings-msg", `✨ 正在为「${bm.displayName}」缺少说明的本地 LoRA 批量生成风格档案...`, "info");
      try {
        const res = await apiPost("/refstyle/enrich_notes", { profile_name: $('[data-in="profile_name"]').value.trim(), base_model: bm.id, custom_base_model: bm.customName, overwrite_existing: false });
        showToast("settings-msg", `${res.report || res.error || "完成"}${recordAndFormatTokens(res.token_usage)}`, res.ok ? "ok" : "err");
        if (res.ok) await refreshStatus();
      } finally { btn.disabled = false; }
    } else if (act === "index") {
      const bm = getSelectedBaseModelInfo();
      if (bm.mode === "nai_prompt") { showToast("main-msg", "NAI 模式无需扫描本地 LoRA。", "info"); return; }
      btn.disabled = true;
      showToast("main-msg", `🔄 正在按「${bm.displayName}」增量扫描本地画风 LoRA...`, "info");
      try {
        const res = await apiPost("/refstyle/index", { profile_name: $('[data-in="profile_name"]').value.trim(), base_model: bm.id, custom_base_model: bm.customName, force_rebuild: false });
        showToast("main-msg", res.ok ? res.report : res.error || "扫库失败", res.ok ? "ok" : "err");
        if (res.ok) await refreshStatus();
      } finally { btn.disabled = false; }
    } else if (act === "match" || act === "match-force") {
      const forceRefresh = act === "match-force";
      if (!state.imageB64) { showToast("main-msg", "请先拖入或粘贴一张参考图！", "err"); return; }
      const bm = getSelectedBaseModelInfo();
      if (bm.id === "custom" && !bm.customName) { showToast("main-msg", "请输入自定义底模名称。", "err"); $('[data-in="custom_base_model"]')?.focus(); return; }
      const manualQ = $('[data-in="manual_query"]').value.trim();
      if (!manualQ && !$('[data-in="read_png_metadata"]').checked && !(await ensureApiReadyOrPrompt())) return;
      const matchBtn = $('[data-role="match-btn"]');
      const forceBtn = $('[data-role="match-force-btn"]');
      if (matchBtn) matchBtn.disabled = true;
      if (forceBtn) forceBtn.disabled = true;
      const skipCiv = Boolean($('[data-in="skip_civitai"]')?.checked);
      const wantRev = !manualQ && bm.mode !== "nai_prompt";
      const guards = computePromptGuardOptions(bm);
      showToast("main-msg", `⚡ 正在三线超清解析「${bm.displayName}」（画风 LoRA + 角色 + 角色标色提示词）...`, "info");
      try {
        const res = await apiPost("/refstyle/match", {
          image_b64: state.imageB64,
          profile_name: $('[data-in="profile_name"]').value.trim(),
          base_model: bm.id, custom_base_model: bm.customName,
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
            setPromptWithSegments(rpr.prompt, rpr.prompt_segments, rpr.char_span_source);
          }
          forceBtn?.classList.remove("rsl-hidden");
          state.stepDone[1] = true;
          setActiveStep(2);
          const tokStr = recordAndFormatTokens(res.token_usage);
          showToast(
            "main-msg",
            res.vlm_error
              ? `⚠️ ${res.vlm_error}`
              : res.cache_hit
                ? "⚡ 命中同图本地缓存（0 Token 秒出）！请在第 2 步核对 LoRA，第 3 步已自动用粉色标出角色词。"
                : `✅ 超清解析完成${tokStr}！请在第 2 步核对 LoRA 与角色（C 站对比在后台加载，第 3 步已自动标好角色色）。`,
            res.vlm_error ? "err" : "ok"
          );
          if (res.civitai?.deferred) runDeferredCivitaiBackground(res.civitai, bm, res.cache_key || "");
          if ($('[data-in="auto_write_after_match"]')?.checked && !res.vlm_error) $('[data-act="pw-apply-all"]')?.click();
          await refreshStatus();
        } else showToast("main-msg", res.error || "解析失败", "err");
      } catch (e) {
        showToast("main-msg", `解析异常：${e}`, "err");
      } finally {
        if (matchBtn) matchBtn.disabled = false;
        if (forceBtn) forceBtn.disabled = false;
      }
    } else if (act === "char-lookup") {
      await runCharacterLookup($('[data-in="char_manual_query"]').value, btn);
    } else if (act === "nai-copy-full" || act === "nai-copy-artists" || act === "nai-copy-neg" || act === "nai-to-pw") {
      const nr = state.lastNaiRecipe;
      if (!nr) return;
      if (act === "nai-to-pw") {
        const combined = [nr.artist_string, state.naiCharTags.join(", "), nr.style_tags].filter(Boolean).join(", ") || nr.full_positive_recipe || "";
        setPromptWithSegments(combined);
        state.stepDone[2] = true;
        setActiveStep(3);
        showToast("main-msg", "✅ 已将 NAI 画师串与标签送入第 3 步提示词框！", "ok");
      } else {
        const val = act === "nai-copy-artists" ? nr.artist_string : act === "nai-copy-neg" ? nr.negative_tags : (nr.full_positive_recipe || [nr.artist_string, nr.style_tags].filter(Boolean).join(", "));
        if (val) try { await navigator.clipboard.writeText(val); showToast("main-msg", "📋 已复制到剪贴板！", "ok"); } catch {}
      }
    } else if (act === "copy-text") {
      const txt = btn.getAttribute("data-copy") || "";
      if (txt) try { await navigator.clipboard.writeText(txt); showToast("main-msg", `📋 已复制：${txt}`, "ok"); } catch {}
    } else if (act === "append-pw") {
      const txt = (btn.getAttribute("data-copy") || "").trim();
      if (txt) {
        const cur = pwEditor.value.trim();
        setPromptWithSegments(cur ? `${txt}, ${cur}` : txt);
        showToast("main-msg", `✅ 已插入：${txt}`, "ok");
      }
    } else if (act === "apply-canvas") {
      const checkedChars = state.editedCharMatches.filter((m) => m.checked);
      const combined = [...checkedChars, ...state.editedMatches.filter((m) => m.checked)];
      const r = applyLorasToCanvas(combined, $('[data-in="replace_style_slots"]').checked, checkedChars.length > 0);
      showToast("main-msg", r.message, r.ok ? "ok" : "err");
    } else if (act === "copy-triggers") {
      const txt = getCheckedTriggersString();
      if (!txt) { showToast("main-msg", "当前勾选的 LoRA 无强制触发词。", "info"); return; }
      try { await navigator.clipboard.writeText(txt); showToast("main-msg", `📋 已复制触发词：${txt}`, "ok"); } catch {}
    } else if (act === "apply-lora-audit-fixes") {
      applyLoraAuditFixes();
    } else if (act === "retag-char-hl") {
      const txt = pwEditor.value.trim();
      if (!txt) { showToast("main-msg", "提示词框为空。", "info"); return; }
      state.promptSegments = detectClientCharacterSegments(txt, getCheckedTriggersString());
      renderCharacterHighlightPanel();
      const cnt = state.promptSegments.filter((s) => s.is_char).length;
      showToast("main-msg", cnt ? `🖍️ 已用粉色标出 ${cnt} 处角色相关词，点击可复制或在下方一键替换！` : "未在当前文本中检测到明显角色词。", "info");
    } else if (act === "click-char-span") {
      const ci = Number(btn.getAttribute("data-cspan"));
      let seen = 0;
      let hitText = "";
      for (const s of state.promptSegments) {
        if (s.is_char && s.text.trim()) {
          if (seen === ci) { hitText = s.text.trim(); break; }
          seen++;
        }
      }
      if (hitText) {
        try { await navigator.clipboard.writeText(hitText); } catch {}
        const pos = pwEditor.value.indexOf(hitText);
        if (pos >= 0) {
          pwEditor.focus();
          pwEditor.setSelectionRange(pos, pos + hitText.length);
        }
        showToast("main-msg", `📋 已复制并选中这段角色词：「${hitText.slice(0, 60)}${hitText.length > 60 ? "..." : ""}」`, "ok");
      }
    } else if (act === "char-swap-from-step2") {
      const hint = getStep2CharacterReplacementHint();
      const inp = $('[data-in="char_swap_input"]');
      if (inp && hint) { inp.value = hint; inp.focus(); }
    } else if (act === "char-swap-apply") {
      replaceAllCharacterSpansInPrompt($('[data-in="char_swap_input"]')?.value || "");
    } else if (act === "copy-non-char") {
      const txt = extractPromptByCharRole(false);
      if (!txt) { showToast("main-msg", "没有可复制的非角色词。", "info"); return; }
      try { await navigator.clipboard.writeText(txt); showToast("main-msg", "📋 已复制【纯画风/场景词（已去除粉色角色部分）】！", "ok"); } catch {}
    } else if (act === "copy-char-only") {
      const txt = extractPromptByCharRole(true);
      if (!txt) { showToast("main-msg", "没有粉色标记的角色词。", "info"); return; }
      try { await navigator.clipboard.writeText(txt); showToast("main-msg", `📋 已只复制粉色角色词：${txt.slice(0, 60)}${txt.length > 60 ? "..." : ""}`, "ok"); } catch {}
    } else if (act === "pw-read-canvas") {
      const r = readPromptFromCanvas();
      if (r.ok) { setPromptWithSegments(r.text); showToast("main-msg", `📥 已读取「${r.nodeName}」当前提示词并标出角色词。`, "ok"); }
      else showToast("main-msg", r.message, "err");
    } else if (act === "pw-add-triggers") {
      const trigs = getCheckedTriggersString();
      if (!trigs) { showToast("main-msg", "当前勾选的 LoRA 无强制触发词。", "info"); return; }
      const cur = pwEditor.value.trim();
      const toAdd = trigs.split(",").map((s) => s.trim()).filter((s) => s && !cur.toLowerCase().includes(s.toLowerCase()));
      if (!toAdd.length) { showToast("main-msg", "触发词已在提示词里了。", "info"); return; }
      const prefix = `${toAdd.join(", ")}, `;
      const newSegs = state.promptSegments.length ? mergeAdjacentSegments([{ text: prefix, is_char: false, replaced: false }, ...state.promptSegments]) : null;
      setPromptWithSegments(cur ? `${prefix}${cur}` : toAdd.join(", "), newSegs);
      showToast("main-msg", `✅ 已插入触发词：${toAdd.join(", ")}`, "ok");
    } else if (act === "pw-reverse-full" || act === "pw-reverse-style") {
      if (!(await ensureApiReadyOrPrompt())) return;
      if (!state.imageB64) { showToast("main-msg", "请先在第 1 步放入参考图！", "err"); return; }
      btn.disabled = true;
      const scope = act === "pw-reverse-style" ? "style_only" : "full";
      showToast("main-msg", scope === "style_only" ? "🎨 正在反推纯画风/光影词（不含角色）..." : "🖼️ 正在反推全图提示词并标记角色色...", "info");
      try {
        const bm = getSelectedBaseModelInfo();
        const guards = computePromptGuardOptions(bm);
        const res = await apiPost("/refstyle/prompt_reverse", {
          image_b64: state.imageB64,
          style_mode: $('[data-pw="style_mode"]').value,
          reverse_scope: scope,
          triggers: scope === "full" ? getCheckedTriggersString() : "",
          base_model: bm.id, custom_base_model: bm.customName,
          mark_character_spans: scope === "full",
          ...guards,
        });
        if (res.ok && res.prompt) {
          setPromptWithSegments(res.prompt, res.prompt_segments, res.char_span_source);
          const tokStr = recordAndFormatTokens(res.token_usage);
          const hlCnt = (res.character_spans || []).length;
          showToast("main-msg", `✅ 反推完成（${res.elapsed_sec}s${tokStr}${hlCnt ? ` · 🖍️已用粉色标出 ${hlCnt} 处角色词` : ""}）！`, "ok");
        } else showToast("main-msg", res.error || "反推失败", "err");
      } finally { btn.disabled = false; }
    } else if (act === "pw-enhance" || act === "pw-fuse-ref" || act === "pw-translate" || act === "pw-concise") {
      if (!(await ensureApiReadyOrPrompt())) return;
      const draft = pwEditor.value.trim();
      if (!draft) { showToast("main-msg", "提示词框为空。", "err"); return; }
      const map = { "pw-enhance": ["enhance", "✨ 正在扩写润色..."], "pw-fuse-ref": ["fuse_ref", "🎭 正在融合参考图画风..."], "pw-translate": ["translate_en", "🌐 正在英译..."], "pw-concise": ["concise", "✂️ 正在精简..."] };
      const [apiAct, msgTxt] = map[act];
      if (apiAct === "fuse_ref" && !state.imageB64) { showToast("main-msg", "「融画风」需要先在第 1 步放入参考图！", "err"); return; }
      btn.disabled = true;
      showToast("main-msg", msgTxt, "info");
      try {
        const bm = getSelectedBaseModelInfo();
        const guards = computePromptGuardOptions(bm);
        const res = await apiPost("/refstyle/prompt_optimize", {
          draft_prompt: draft, action: apiAct,
          style_mode: apiAct === "translate_en" ? "natural_en" : $('[data-pw="style_mode"]').value,
          image_b64: apiAct === "fuse_ref" ? state.imageB64 : "",
          triggers: getCheckedTriggersString(),
          base_model: bm.id, custom_base_model: bm.customName,
          ...guards,
        });
        if (res.ok && res.prompt) {
          setPromptWithSegments(res.prompt);
          showToast("main-msg", `✅ 优化完成（${res.elapsed_sec}s${recordAndFormatTokens(res.token_usage)}）！`, "ok");
        } else showToast("main-msg", res.error || "优化失败", "err");
      } finally { btn.disabled = false; }
    } else if (act === "ar-match-ref") {
      ev.stopPropagation();
      if (!state.refNaturalW || !state.refNaturalH) { showToast("main-msg", "请先在第 1 步放入参考图。", "info"); return; }
      const [nw, nh] = computeAlignedResolution(state.refNaturalW, state.refNaturalH, state.arTier);
      applyUserResolution(nw, nh, true);
    } else if (act === "ar-read-canvas") {
      state.arModifiedByUser = false;
      syncActiveWorkflowAspect(false);
    } else if (act === "toggle-ar-custom") {
      const dr = $('[data-role="ar-custom-drawer"]');
      const tg = $('[data-role="ar-custom-toggle"]');
      if (dr) {
        const open = dr.classList.toggle("rsl-hidden");
        if (tg) tg.textContent = open ? "改尺寸 ▾" : "收起 ▴";
      }
    } else if (act === "ar-tier") {
      state.arTier = btn.getAttribute("data-tier") || "1k";
      try { localStorage.setItem("rsl_ar_tier", state.arTier); } catch {}
      root.querySelectorAll('[data-act="ar-tier"]').forEach((b) => b.classList.toggle("active", b.getAttribute("data-tier") === state.arTier));
      updateRefImageMetaBar();
      if (state.refNaturalW && state.refNaturalH) {
        const [nw, nh] = computeAlignedResolution(state.refNaturalW, state.refNaturalH, state.arTier);
        applyUserResolution(nw, nh, true);
      }
    } else if (act === "ar-swap") {
      applyUserResolution(state.workflowH, state.workflowW, true);
    } else if (act === "ar-apply-canvas") {
      applyUserResolution(Number($('[data-in="ar_width"]')?.value || state.workflowW), Number($('[data-in="ar_height"]')?.value || state.workflowH), true);
    } else if (act === "undo-canvas-write") {
      const ur = restoreHistorySnapshot(null, { onPromptRestored: (t) => setPromptWithSegments(t), onResolutionRestored: (w, h) => { state.workflowW = w; state.workflowH = h; syncActiveWorkflowAspect(true); } });
      syncUndoHistoryUI();
      showToast("main-msg", ur.message, ur.ok ? "ok" : "err");
    } else if (act === "toggle-history") {
      const drawer = $('[data-role="history-drawer"]');
      if (drawer) { const willOpen = drawer.classList.contains("rsl-hidden"); drawer.classList.toggle("rsl-hidden", !willOpen); if (willOpen) renderHistoryDrawer(); }
    } else if (act === "restore-history-snap") {
      const ur = restoreHistorySnapshot(btn.getAttribute("data-snapid") || "", { onPromptRestored: (t) => setPromptWithSegments(t), onResolutionRestored: (w, h) => { state.workflowW = w; state.workflowH = h; syncActiveWorkflowAspect(true); } });
      syncUndoHistoryUI();
      showToast("main-msg", ur.message, ur.ok ? "ok" : "err");
    } else if (act === "pw-write-canvas") {
      const r = writePromptToCanvas(pwEditor.value);
      if (r.ok) { const back = readPromptFromCanvas(); if (back.ok) setPromptWithSegments(back.text); }
      showToast("main-msg", r.message, r.ok ? "ok" : "err");
    } else if (act === "pw-apply-all") {
      pushHistorySnapshot("一键写入画布");
      syncUndoHistoryUI();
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
        else { const back = readPromptFromCanvas(); if (back.ok) setPromptWithSegments(back.text); }
      }
      if (state.arModifiedByUser) {
        const arRes = applyResolutionToCanvas(state.workflowW, state.workflowH);
        if (arRes.ok) msgs.push(arRes.message);
      }
      state.stepDone[3] = allOk && msgs.length > 0;
      updateStepSummaries();
      showToast("main-msg", msgs.length ? `${msgs.join("\n")}\n💡 出完初图后如想继续拉高相似度，可点下方「④ 质检精修」。` : "请先解析出 LoRA 或输入提示词。", allOk ? "ok" : "err");
    } else if (act === "pw-copy") {
      if (pwEditor.value.trim()) try { await navigator.clipboard.writeText(pwEditor.value.trim()); showToast("main-msg", "📋 已复制完整提示词！", "ok"); } catch {}
    } else if (act === "civitai-install") {
      const vidKey = btn.getAttribute("data-vidkey") || "";
      if (vidKey) await runCivitaiInstall(btn, vidKey);
    } else if (act === "refine-grab-latest") {
      btn.disabled = true;
      showRefineStatus("📸 正在抓取 ComfyUI 最新成图...", "info");
      try {
        const g = await grabLatestComfyOutput();
        if (g.ok && g.imageB64) { state.refineGenSeed = g.seed ?? null; setMiniSlotImage("refine_gen", g.imageB64); showRefineStatus(g.message, "ok"); }
        else showRefineStatus(g.message, "err");
      } catch (err) {
        showRefineStatus(`❌ 抓取最新成图失败：${err?.message || err}`, "err");
      } finally { btn.disabled = false; }
    } else if (act === "refine-clear-gen") {
      clearMiniSlotImage("refine_gen");
    } else if (act === "refine-run") {
      if (state.refineRunning) return;
      if (!state.imageB64) { showRefineStatus("请先在第 1 步放入目标参考图！", "err"); return; }
      if (!state.refineGenB64) { showRefineStatus("请先点「📸 一键抓取刚生成的最新成图」或拖入成图！", "err"); return; }
      if (!(await ensureApiReadyOrPrompt("refine-msg"))) return;
      state.refineRunning = true;
      btn.disabled = true;
      const origLabel = btn.textContent || "🔬 开始视觉质检 & 补差对比";
      const startedAt = Date.now();
      btn.textContent = "⏳ 视觉质检中 (0s)...";
      const tickTimer = setInterval(() => {
        const sec = Math.max(1, Math.floor((Date.now() - startedAt) / 1000));
        btn.textContent = `⏳ 视觉质检与补差中 (${sec}s)...`;
      }, 1000);
      showRefineStatus("🔬 正在截取 48% 特写对参考图与成图进行深度视觉找茬（若勾选 C 站补差将同步联网对比）...", "info");
      try {
        const bm = getSelectedBaseModelInfo();
        let curPrompt = pwEditor.value.trim();
        if (!curPrompt) { const cr = readPromptFromCanvas(); if (cr.ok && cr.text) { curPrompt = cr.text; pwEditor.value = curPrompt; } }
        await ensureRefineGenLoras();
        const activeLoras = getRefineCurrentLoras();
        const [refCompressed, genCompressed] = await Promise.all([
          compressImageDataUrl(state.imageB64, 1536, 0.90),
          compressImageDataUrl(state.refineGenB64, 1536, 0.90),
        ]);
        const res = await apiPost("/refstyle/refine_diff", {
          ref_image_b64: refCompressed, gen_image_b64: genCompressed,
          current_loras: activeLoras, current_prompt: curPrompt,
          profile_name: $('[data-in="profile_name"]')?.value?.trim() || "",
          base_model: bm.id, custom_base_model: bm.customName,
          style_mode: $('[data-pw="style_mode"]')?.value || "natural_en",
          user_feedback: ($('[data-in="refine_feedback"]')?.value || "").trim(),
          max_single_weight: Number($('[data-in="max_single_weight"]')?.value || 1.0),
          max_total_weight: Number($('[data-in="max_total_weight"]')?.value || 3.5),
          search_civitai_on_gap: Boolean($('[data-in="refine_search_civitai"]')?.checked ?? true),
        });
        if (res && res.ok) {
          renderRefineResultPanel(res);
          showRefineStatus(`✅ 视觉质检完成（${res.elapsed_sec}s${recordAndFormatTokens(res.token_usage)}）！点下方「⚡ 一键应用精修方案」即可复跑。`, "ok");
          $('[data-role="refine-result"]')?.scrollIntoView({ behavior: "smooth", block: "nearest" });
        } else {
          showRefineStatus(`❌ 质检失败：${res?.error || "后台未返回有效结果，请检查 API 设置与 ComfyUI 控制台日志"}`, "err");
        }
      } catch (err) {
        console.error("[RefStyleLoRA] refine-run error:", err);
        showRefineStatus(`❌ 质检请求异常：${err?.message || err}`, "err");
      } finally {
        clearInterval(tickTimer);
        state.refineRunning = false;
        btn.disabled = false;
        btn.textContent = origLabel;
      }
    } else if (act === "refine-auto-loop") {
      await runAutoRefineLoop();
    } else if (act === "refine-auto-stop") {
      state.autoRefineStopFlag = true;
      showRefineStatus("⏹ 正在等待当前步骤结束后停止...", "info");
    } else if (act === "auto-reject-clear") {
      state.autoRejects = [];
      renderAutoRejectBar();
      showRefineStatus("🧹 已清空本页的否决记录。", "info");
    } else if (act === "refine-apply") {
      const ar = applyRefinePlanToCanvas(state.lastRefineResult, { lockSeed: Boolean($('[data-in="refine_lock_seed"]')?.checked) });
      showRefineStatus(ar.message, ar.ok ? "ok" : "err");
    } else if (act === "flag-pitfall") {
      const idx = Number(btn.getAttribute("data-midx"));
      const m = state.editedMatches[idx];
      if (!m) return;
      const bm = getSelectedBaseModelInfo();
      const safeCap = Math.max(0, Number((Number(m.strength_model || 0.5) - 0.15).toFixed(2)));
      const res = await apiPost("/refstyle/memory/flag_pitfall", {
        lora_filename: m.filename || m.rel_path, display_name: m.display_name || m.filename,
        base_model: bm.id, reason: `用户标记易串风（原权重 ${Number(m.strength_model || 0.5).toFixed(2)}）`,
        style_context: state.lastResult?.style_analysis?.style || "", max_safe_weight: safeCap,
      });
      if (res?.ok) { m.checked = false; renderEditableStyleMatchesList(bm.displayName); showToast("main-msg", `👎 已将《${m.display_name || m.filename}》记入避坑记忆。`, "info"); }
    } else if (act === "save-recipe-memory" || act === "save-refine-memory") {
      const isRef = act === "save-refine-memory";
      const imgData = isRef ? (state.refineGenB64 || state.imageB64) : state.imageB64;
      const activeLoras = state.editedMatches.filter((m) => m.checked);
      if (!imgData || !activeLoras.length) { showToast("main-msg", "需要参考图与至少 1 款勾选的画风 LoRA。", "info"); return; }
      const res = await apiPost("/refstyle/memory/save", { image_b64: imgData, loras: activeLoras, base_model: getSelectedBaseModelInfo().id, style_summary: state.lastResult?.style_analysis?.style || "", source: isRef ? "visual_qc" : "manual_match" });
      showToast("main-msg", res?.ok ? `⭐ 已记住这套好配方（用户记忆 ${res.total_user_memories} 条），越用越准！` : res?.error || "保存失败", res?.ok ? "ok" : "err");
      if (res?.ok) await refreshStatus();
    } else if (act === "run-self-check") {
      const box = $('[data-role="selfcheck-box"]');
      if ($('[data-role="settings-drawer"]').classList.contains("rsl-hidden")) await openSettings(true, false);
      if (box) { box.classList.remove("rsl-hidden"); box.innerHTML = `<div style="color:#93c5fd;">🩺 正在全面体检...</div>`; }
      btn.disabled = true;
      try {
        const graph = app?.graph;
        const nodes = (graph?._nodes || []).filter((n) => n && n.mode !== 2 && n.mode !== 4);
        const loraNode = nodes.find((n) => n.comfyClass === "Krea2MultiLoraLoader" || n.type === "Krea2MultiLoraLoader" || (typeof n.type === "string" && n.type.includes("Power Lora Loader")) || n.type === "LoraLoaderModelOnly" || n.type === "LoraLoader");
        const pHit = findPrimaryPositivePromptWidget();
        const nHit = findPrimaryNegativePromptWidget();
        const rHit = findPrimaryResolutionTarget();
        const canvasItem = {
          title: "当前画布目标节点",
          status: loraNode && pHit.ok ? (rHit.ok ? "ok" : "warn") : "err",
          detail: [loraNode ? "LoRA✅" : "LoRA❌", pHit.ok ? "正面词✅" : "正面词❌", nHit.ok ? "负面词✅" : nHit.zeroOut ? "Turbo零负向" : "负面词⚠️", rHit.ok ? "画幅✅" : "画幅⚠️"].join(" ｜ "),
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
            ${allItems.map((it) => `<div style="padding:4px 6px; border-radius:6px; background:#111827; border:1px solid #1e293b;"><div><b style="color:${colorMap[it.status] || "#cbd5e1"};">${iconMap[it.status] || "•"} ${escapeHtml(it.title)}</b>：${escapeHtml(it.detail)}</div>${it.hint ? `<div style="color:#94a3b8; margin-top:2px;">💡 ${escapeHtml(it.hint)}</div>` : ""}</div>`).join("")}`;
        }
      } finally { btn.disabled = false; }
    } else if (act === "close-selfcheck") {
      $('[data-role="selfcheck-box"]')?.classList.add("rsl-hidden");
    }
    } catch (err) {
      console.error(`[RefStyleLoRA] action "${act}" failed:`, err);
      const errMsg = `❌ 操作失败（${act}）：${err?.message || err}`;
      showToast("main-msg", errMsg, "err");
      if (String(act || "").startsWith("refine")) showToast("refine-msg", errMsg, "err");
    }
  });

  let savedScrollTop = 0;
  root.addEventListener("scroll", () => { savedScrollTop = root.scrollTop; }, { passive: true });
  _persistedSidebarInstance = {
    root,
    onReattach() {
      requestAnimationFrame(() => {
        root.scrollTop = savedScrollTop;
        if (!state.arModifiedByUser) syncActiveWorkflowAspect(true);
        syncUndoHistoryUI();
      });
    },
  };

  syncUndoHistoryUI();
  refreshStatus();
  checkForUpdates();
  syncActiveWorkflowAspect(true);
  setTimeout(() => { if (!state.arModifiedByUser) syncActiveWorkflowAspect(true); }, 900);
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
