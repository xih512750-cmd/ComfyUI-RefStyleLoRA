/**
 * ComfyUI-RefStyleLoRA — Native ComfyUI Sidebar Panel Extension
 *
 * - Zero modification needed on existing workflows
 * - Drag & drop, click, or Ctrl+V paste any reference image
 * - Offline CSD ViT-L/14 matching + 4-slot anti-fighting toggle
 * - Interactive LoRA cards with checkboxes & live strength sliders
 * - One-click inject into canvas Power Lora Loader (rgthree) (preserving character/pose LoRAs)
 *   or native LoraLoaderModelOnly / LoraLoader
 * - Secure Settings Drawer (API keys written one-way to ComfyUI/user/.../secrets.json,
 *   never returned in plaintext, never saved in localStorage or workflow JSON)
 */

import { app } from "../../../scripts/app.js";
import { api } from "../../../scripts/api.js";

const STYLE_ID = "refstyle-lora-sidebar-styles";
const _RSL_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE";
const _RSL_PROVENANCE_ID = "e8478709cbd04b662557c67d";

function injectStyles() {
  if (document.getElementById(STYLE_ID)) return;
  const st = document.createElement("style");
  st.id = STYLE_ID;
  st.textContent = `
    .rsl-root {
      display: flex;
      flex-direction: column;
      height: 100%;
      box-sizing: border-box;
      padding: 12px;
      gap: 10px;
      overflow-y: auto;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
      color: #e2e8f0;
      background: #141821;
      font-size: 12.5px;
    }
    .rsl-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding-bottom: 8px;
      border-bottom: 1px solid #263042;
    }
    .rsl-title {
      font-size: 14px;
      font-weight: 700;
      color: #f8fafc;
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .rsl-pill {
      font-size: 11px;
      padding: 2px 7px;
      border-radius: 999px;
      font-weight: 600;
    }
    .rsl-pill-ok { background: rgba(16, 185, 129, 0.18); color: #6ee7b7; border: 1px solid rgba(52, 211, 153, 0.35); }
    .rsl-pill-warn { background: rgba(245, 158, 11, 0.18); color: #fcd34d; border: 1px solid rgba(251, 191, 36, 0.35); }
    .rsl-pill-slot { background: rgba(99, 102, 241, 0.22); color: #c7d2fe; border: 1px solid rgba(129, 140, 248, 0.35); }
    .rsl-btn-row { display: flex; gap: 6px; flex-wrap: wrap; }
    .rsl-btn {
      background: #1f2937;
      color: #e2e8f0;
      border: 1px solid #334155;
      border-radius: 6px;
      padding: 5px 9px;
      font-size: 12px;
      cursor: pointer;
      transition: background 0.15s, border-color 0.15s;
    }
    .rsl-btn:hover { background: #2d3b52; border-color: #475569; }
    .rsl-btn:disabled { opacity: 0.5; cursor: not-allowed; }
    .rsl-btn-primary {
      background: linear-gradient(135deg, #4f46e5, #6366f1);
      border-color: #818cf8;
      color: #ffffff;
      font-weight: 600;
      width: 100%;
      padding: 8px 12px;
      font-size: 13px;
    }
    .rsl-btn-primary:hover { background: linear-gradient(135deg, #4338ca, #4f46e5); }
    .rsl-btn-accent {
      background: linear-gradient(135deg, #059669, #10b981);
      border-color: #34d399;
      color: #ffffff;
      font-weight: 600;
    }
    .rsl-btn-accent:hover { background: linear-gradient(135deg, #047857, #059669); }
    .rsl-btn-danger {
      background: #3f1d24;
      border-color: #9f1239;
      color: #fda4af;
    }
    .rsl-card {
      background: #1b2230;
      border: 1px solid #2a3548;
      border-radius: 8px;
      padding: 10px;
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .rsl-dropzone {
      border: 1.5px dashed #475569;
      border-radius: 8px;
      background: #121722;
      min-height: 128px;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      text-align: center;
      padding: 10px;
      cursor: pointer;
      position: relative;
      overflow: hidden;
      transition: border-color 0.15s, background 0.15s;
    }
    .rsl-dropzone.dragover { border-color: #818cf8; background: #1e2440; }
    .rsl-dropzone img {
      max-width: 100%;
      max-height: 210px;
      border-radius: 6px;
      object-fit: contain;
    }
    .rsl-drop-hint { color: #94a3b8; font-size: 12px; line-height: 1.5; }
    .rsl-grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
    .rsl-field { display: flex; flex-direction: column; gap: 3px; }
    .rsl-field label { font-size: 11px; color: #94a3b8; }
    .rsl-input, .rsl-select, .rsl-textarea {
      width: 100%;
      box-sizing: border-box;
      background: #0f141e;
      color: #f1f5f9;
      border: 1px solid #334155;
      border-radius: 5px;
      padding: 5px 7px;
      font-size: 12px;
      font-family: inherit;
    }
    .rsl-textarea {
      resize: vertical;
      min-height: 104px;
      line-height: 1.5;
    }
    .rsl-check-row {
      display: flex;
      align-items: center;
      gap: 6px;
      font-size: 12px;
      color: #cbd5e1;
      cursor: pointer;
      user-select: none;
    }
    .rsl-details summary {
      cursor: pointer;
      color: #94a3b8;
      font-size: 11.5px;
      user-select: none;
    }
    .rsl-lora-item {
      display: grid;
      grid-template-columns: 62px 1fr;
      gap: 9px;
      background: #131926;
      border: 1px solid #2b384e;
      border-radius: 7px;
      padding: 7px;
      align-items: start;
    }
    .rsl-lora-thumb {
      width: 62px;
      height: 82px;
      object-fit: cover;
      border-radius: 5px;
      background: #0b0f17;
      border: 1px solid #334155;
    }
    .rsl-lora-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 4px;
    }
    .rsl-lora-name {
      font-weight: 600;
      color: #f8fafc;
      font-size: 12px;
      line-height: 1.3;
      word-break: break-all;
    }
    .rsl-lora-meta { font-size: 11px; color: #94a3b8; margin-top: 2px; }
    .rsl-slider-row {
      display: flex;
      align-items: center;
      gap: 6px;
      margin-top: 5px;
    }
    .rsl-slider-row input[type="range"] { flex: 1; accent-color: #6366f1; }
    .rsl-slider-val {
      width: 36px;
      text-align: right;
      font-family: Consolas, monospace;
      color: #a5b4fc;
      font-size: 12px;
      font-weight: 700;
    }
    .rsl-toast {
      padding: 7px 9px;
      border-radius: 6px;
      font-size: 11.5px;
      line-height: 1.45;
      white-space: pre-wrap;
      word-break: break-word;
    }
    .rsl-toast-info { background: #1e293b; border: 1px solid #334155; color: #cbd5e1; }
    .rsl-toast-ok { background: rgba(6, 78, 59, 0.55); border: 1px solid #10b981; color: #d1fae5; }
    .rsl-toast-err { background: rgba(127, 29, 29, 0.55); border: 1px solid #ef4444; color: #fecaca; }
    .rsl-sec-note {
      font-size: 11px;
      color: #86efac;
      background: rgba(6, 78, 59, 0.35);
      border: 1px solid rgba(52, 211, 153, 0.3);
      border-radius: 6px;
      padding: 6px 8px;
      line-height: 1.45;
    }
    .rsl-link { color: #60a5fa; text-decoration: none; font-size: 11px; }
    .rsl-link:hover { text-decoration: underline; }
    .rsl-hidden { display: none !important; }
  `;
  document.head.appendChild(st);
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function safeHttpUrl(url) {
  const s = String(url ?? "").trim();
  if (s.startsWith("https://") || s.startsWith("http://")) {
    return escapeHtml(s);
  }
  return "#";
}

function buildApiUrl(path) {
  return typeof api.apiURL === "function" ? api.apiURL(path) : path;
}

async function parseJsonSafe(r) {
  const text = await r.text();
  try {
    return JSON.parse(text);
  } catch {
    return { ok: false, error: `HTTP ${r.status}: ${text.slice(0, 200) || r.statusText}` };
  }
}

async function apiGet(path) {
  const r = await api.fetchApi(path, { method: "GET" });
  return await parseJsonSafe(r);
}

async function apiPost(path, payload) {
  const r = await api.fetchApi(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload || {}),
  });
  return await parseJsonSafe(r);
}

function isCharacterLora(loraName) {
  const low = String(loraName || "").toLowerCase();
  const hints = [
    "01_角色", "\\角色\\", "/角色/", "character", "/char/", "\\char\\",
    "鸣潮", "wuwa", "绝区零", "zzz", "原神", "genshin", "星铁", "崩铁", "hsr",
    "碧蓝档案", "blue_archive", "明日方舟", "arknights", "碧蓝航线", "azur_lane",
    "nikke", "妮姬", "fgo", "fate", "赛马娘", "东方", "touhou", "pokemon",
    "hololive", "vtuber", "动漫角色", "国漫",
  ];
  return hints.some((h) => low.includes(h));
}

function isToolOrControlLora(loraName) {
  const low = String(loraName || "").toLowerCase();
  return (
    low.includes("08_功能与工具") ||
    low.includes("krea2_control") ||
    low.includes("slider") ||
    low.includes("refusal") ||
    low.includes("expression")
  );
}

function isCharacterOrToolLora(loraName) {
  return isCharacterLora(loraName) || isToolOrControlLora(loraName);
}

/**
 * Inject selected style (+ optional matched character) LoRAs into the active ComfyUI graph:
 *  1) Prefer existing `Power Lora Loader (rgthree)` (preserves tool/control LoRAs, and preserves
 *     existing character LoRAs unless a newly matched character LoRA is checked)
 *  2) Fallback to existing `LoraLoaderModelOnly` / `LoraLoader`
 *  3) Or inform user clearly if no LoRA loader exists on canvas
 */
function applyLorasToCanvas(selectedItems, replaceOldStyleLoras = true, hasNewCharacterLora = false) {
  const graph = app?.graph;
  if (!graph || !Array.isArray(graph._nodes)) {
    return { ok: false, message: "未检测到当前画布，请先打开一个工作流。" };
  }
  if (!selectedItems.length) {
    return { ok: false, message: "请至少勾选 1 个 LoRA。" };
  }

  // 1) Look for rgthree Power Lora Loader (prefer active/non-bypassed nodes first)
  const powerLoaders = graph._nodes
    .filter((n) => n && typeof n.type === "string" && n.type.includes("Power Lora Loader"))
    .sort((a, b) => (a.mode === 0 ? 0 : 1) - (b.mode === 0 ? 0 : 1));
  if (powerLoaders.length > 0) {
    const node = powerLoaders[0];
    const existingWidgets = (node.widgets || []).filter(
      (w) => w && typeof w.name === "string" && w.name.startsWith("lora_")
    );

    if (replaceOldStyleLoras) {
      // Turn OFF old style LoRAs (always keep tool/control LoRAs; only replace old character LoRAs if a new character was checked!)
      for (const w of existingWidgets) {
        if (w.value && typeof w.value === "object" && w.value.lora) {
          if (isToolOrControlLora(w.value.lora)) continue;
          if (isCharacterLora(w.value.lora) && !hasNewCharacterLora) continue;
          w.value = { ...w.value, on: false };
        }
      }
    }

    let updatedCount = 0;
    for (const item of selectedItems) {
      // Reuse existing slot if the exact LoRA is already listed in Power Lora Loader
      const normTarget = item.rel_path.replace(/\//g, "\\").toLowerCase();
      let found = (node.widgets || []).find(
        (w) =>
          w &&
          w.value &&
          typeof w.value.lora === "string" &&
          w.value.lora.replace(/\//g, "\\").toLowerCase() === normTarget
      );
      if (found) {
        found.value = {
          ...found.value,
          on: true,
          lora: item.rel_path,
          strength: Number(item.strength_model),
          strengthTwo: Number(item.strength_clip),
        };
      } else if (typeof node.addNewLoraWidget === "function") {
        const w = node.addNewLoraWidget(item.rel_path);
        w.value = {
          ...w.value,
          on: true,
          lora: item.rel_path,
          strength: Number(item.strength_model),
          strengthTwo: Number(item.strength_clip),
        };
      }
      updatedCount++;
    }

    if (typeof node.computeSize === "function") {
      const comp = node.computeSize();
      node.size[1] = Math.max(node.size[1] || 120, comp[1]);
    }
    node.setDirtyCanvas?.(true, true);
    graph.setDirtyCanvas?.(true, true);
    return {
      ok: true,
      message: hasNewCharacterLora
        ? `⚡ 已将 ${updatedCount} 款 LoRA（含识别到的角色 LoRA + 风格 LoRA）写入画布节点「${node.title || node.type}」！（已保留工具/滑块 LoRA）`
        : `⚡ 已将 ${updatedCount} 款风格 LoRA 写入画布节点「${node.title || node.type}」！（已自动保留你原有的角色/功能 LoRA）`,
    };
  }

  // 2) Fallback: native LoraLoaderModelOnly or LoraLoader (prefer active nodes first)
  const nativeLoaders = graph._nodes
    .filter((n) => n && (n.type === "LoraLoaderModelOnly" || n.type === "LoraLoader"))
    .sort((a, b) => (a.mode === 0 ? 0 : 1) - (b.mode === 0 ? 0 : 1));
  if (nativeLoaders.length > 0) {
    const first = selectedItems[0];
    const node = nativeLoaders[0];
    const wName = (node.widgets || []).find((w) => w.name === "lora_name");
    const wModel = (node.widgets || []).find((w) => w.name === "strength_model");
    const wClip = (node.widgets || []).find((w) => w.name === "strength_clip");
    if (wName) wName.value = first.rel_path;
    if (wModel) wModel.value = Number(first.strength_model);
    if (wClip) wClip.value = Number(first.strength_clip);
    if (node.mode === 4) node.mode = 0; // Automatically un-bypass native LoRA node!
    node.setDirtyCanvas?.(true, true);
    graph.setDirtyCanvas?.(true, true);
    const extraHint =
      selectedItems.length > 1
        ? `（原生单槽节点已填入主风格；如需同时挂载全部 ${selectedItems.length} 款，推荐使用 Power Lora Loader (rgthree)）`
        : "";
    return {
      ok: true,
      message: `⚡ 已写入原生节点「${node.title || node.type}」：${first.display_name} (${first.strength_model})${extraHint}`,
    };
  }

  return {
    ok: false,
    message: "当前画布未找到 `Power Lora Loader (rgthree)` 或原生 `LoraLoaderModelOnly` 节点，请先在画布添加一个 LoRA 加载器后再点写入。",
  };
}

function findPrimaryPositivePromptWidget() {
  const graph = app?.graph;
  if (!graph || !Array.isArray(graph._nodes)) {
    return { ok: false, message: "未检测到当前画布，请先打开一个工作流。" };
  }
  const candidates = graph._nodes.filter((n) => {
    if (!n || n.mode === 4 || n.mode === 2) return false;
    const t = String(n.title || "").toLowerCase();
    if (t.includes("负") || t.includes("neg")) return false;
    const nt = String(n.type || "");
    return (
      nt === "PrimitiveStringMultiline" ||
      nt === "CLIPTextEncode" ||
      nt.includes("TextEncode") ||
      nt.includes("StringMultiline")
    );
  });
  candidates.sort((a, b) => {
    const score = (n) => {
      const t = String(n.title || "").toLowerCase();
      if (t.includes("统一正面") || t.includes("正面")) return 4;
      if (t.includes("positive") || t.includes("prompt")) return 3;
      if (n.type === "PrimitiveStringMultiline" || String(n.type || "").includes("StringMultiline")) return 2;
      return 1;
    };
    return score(b) - score(a);
  });
  for (const node of candidates) {
    const w = (node.widgets || []).find(
      (x) => x && (x.name === "text" || x.name === "value" || x.name === "prompt" || typeof x.value === "string")
    );
    if (w && typeof w.value === "string") {
      return { ok: true, graph, node, widget: w };
    }
  }
  return { ok: false, message: "未在画布中找到可读写的正面提示词节点，请改用「📋 复制」。" };
}

function readPromptFromCanvas() {
  const found = findPrimaryPositivePromptWidget();
  if (!found.ok) return found;
  return {
    ok: true,
    text: found.widget.value || "",
    nodeName: found.node.title || found.node.type,
  };
}

function writePromptToCanvas(newPrompt) {
  const clean = (newPrompt || "").trim();
  if (!clean) return { ok: false, message: "提示词框为空，无法写入画布。" };
  const found = findPrimaryPositivePromptWidget();
  if (!found.ok) return found;
  found.widget.value = clean;
  found.node.setDirtyCanvas?.(true, true);
  found.graph.setDirtyCanvas?.(true, true);
  return {
    ok: true,
    message: `✍️ 已将提示词写入画布节点「${found.node.title || found.node.type}」！`,
  };
}

function prependTriggersToCanvasPrompt(triggerPrompt) {
  const clean = (triggerPrompt || "").trim();
  if (!clean) return { ok: false, message: "本次匹配没有需要插入的触发词。" };
  const found = findPrimaryPositivePromptWidget();
  if (!found.ok) return found;
  const existing = found.widget.value.trim();
  const partsToAdd = clean
    .split(",")
    .map((s) => s.trim())
    .filter((s) => s && !existing.toLowerCase().includes(s.toLowerCase()));
  if (!partsToAdd.length) {
    return { ok: true, message: "这些触发词已经在当前正面提示词里了，无需重复添加。" };
  }
  found.widget.value = existing ? `${partsToAdd.join(", ")}, ${existing}` : partsToAdd.join(", ");
  found.node.setDirtyCanvas?.(true, true);
  found.graph.setDirtyCanvas?.(true, true);
  return {
    ok: true,
    message: `📝 已将触发词「${partsToAdd.join(", ")}」插入到「${found.node.title || found.node.type}」开头！`,
  };
}

function renderRefStylePanel(container) {
  injectStyles();
  container.innerHTML = "";

  const root = document.createElement("div");
  root.className = "rsl-root";
  root.dataset.rslSig = _RSL_PROVENANCE_ID;
  root.tabIndex = 0; // allow Ctrl+V paste directly when panel focused

  const state = {
    imageB64: "",
    lastResult: null,
    editedMatches: [],
    editedCharMatches: [],
    statusData: null,
    settingsOpen: false,
    cachedConfig: null,
    sessionTokens: 0,
  };

  root.innerHTML = `
    <div class="rsl-header">
      <div class="rsl-title">🎨 RefStyle 画风识别</div>
      <div class="rsl-btn-row">
        <button class="rsl-btn" data-act="index" title="增量扫描本地新增/改名/删除的风格 LoRA">🔄 扫库</button>
        <button class="rsl-btn" data-act="settings" title="安全配置 VLM API 与 4 槽位规则">⚙️ 设置</button>
      </div>
    </div>

    <div data-role="status-bar" class="rsl-btn-row" style="align-items:center; justify-content:space-between;">
      <span class="rsl-pill rsl-pill-warn" data-role="csd-pill">正在检查 CSD 权重...</span>
      <span style="font-size:11px; color:#94a3b8;" data-role="profile-summary"></span>
    </div>
    <div data-role="token-bar" class="rsl-hidden" style="font-size:11px; color:#93c5fd; background:#111827; border:1px solid #1e3a5f; border-radius:6px; padding:4px 8px;"></div>

    <!-- Settings Drawer (hidden by default) -->
    <div class="rsl-card rsl-hidden" data-role="settings-drawer">
      <div style="display:flex; justify-content:space-between; align-items:center;">
        <b style="color:#f8fafc;">⚙️ API 与槽位安全设置</b>
        <button class="rsl-btn" data-act="close-settings">收起</button>
      </div>
      <div class="rsl-sec-note">
        🔒 <b>6 道安全保护</b>：密钥仅存于插件源码外的 <code>ComfyUI/user/.../secrets.json</code>，绝不进工作流 JSON / PNG 元数据 / 浏览器缓存；回显永久脱敏，非本机默认禁止读写。
      </div>
      <div class="rsl-grid2">
        <div class="rsl-field">
          <label>激活视觉服务商</label>
          <select class="rsl-select" data-cfg="active_provider"></select>
        </div>
        <div class="rsl-field">
          <label>协议类型</label>
          <select class="rsl-select" data-cfg="protocol">
            <option value="openai">OpenAI 兼容 (DeepSeek/DSH/硅基/智谱)</option>
            <option value="ollama">Ollama 原生 (/api/chat)</option>
          </select>
        </div>
      </div>
      <div class="rsl-field">
        <label>API Base URL</label>
        <input class="rsl-input" data-cfg="api_base" placeholder="https://api.deepseek.com/v1" />
      </div>
      <div class="rsl-grid2">
        <div class="rsl-field">
          <label>视觉模型名（须支持图片输入）</label>
          <input class="rsl-input" data-cfg="model" placeholder="deepseek-flash" />
        </div>
        <div class="rsl-field">
          <label>思考强度 (DeepSeek / Gemini)</label>
          <select class="rsl-select" data-cfg="thinking_mode">
            <option value="high">高度思考 · 最高准确度（推荐）</option>
            <option value="low">轻度思考 · 速度与精度均衡</option>
            <option value="disabled">关闭思考 · 极速省 Token</option>
          </select>
        </div>
      </div>
      <div class="rsl-field">
        <label>VLM API Key <span data-role="vlm-key-state" style="color:#6ee7b7;"></span></label>
        <div style="display:flex; gap:6px;">
          <input type="password" class="rsl-input" data-cfg="api_key" placeholder="留空保持原密钥不变；输入新密钥以覆盖" autocomplete="new-password" />
          <button class="rsl-btn rsl-btn-danger" data-act="clear-vlm-key" title="清除已保存的 VLM Key">清除</button>
        </div>
      </div>
      <div class="rsl-grid2">
        <div class="rsl-field">
          <label>HTTP 代理（可选）</label>
          <input class="rsl-input" data-cfg="http_proxy" placeholder="留空走系统代理，如 http://127.0.0.1:7890" />
        </div>
        <div class="rsl-field">
          <label>Civitai Key（可选）<span data-role="civ-key-state" style="color:#6ee7b7;"></span></label>
          <div style="display:flex; gap:6px;">
            <input type="password" class="rsl-input" data-cfg="civitai_api_key" placeholder="留空不变（公开接口无需 Key）" autocomplete="new-password" />
            <button class="rsl-btn rsl-btn-danger" data-act="clear-civ-key" title="清除已保存的 Civitai Key">清除</button>
          </div>
        </div>
      </div>
      <div class="rsl-grid2">
        <div class="rsl-field">
          <label>默认 LoRA 扫描子目录（留空扫整个 loras）</label>
          <input class="rsl-input" data-cfg="default_lora_subfolder" placeholder="留空扫全库，或填如 styles / 3d渲染2d" />
        </div>
        <div class="rsl-field">
          <label>默认排除子目录（逗号分隔）</label>
          <input class="rsl-input" data-cfg="default_exclude_subfolders" placeholder="01_角色, 08_功能与工具" />
        </div>
      </div>
      <div class="rsl-btn-row">
        <button class="rsl-btn rsl-btn-accent" data-act="save-settings">💾 安全保存</button>
        <button class="rsl-btn" data-act="test-api">🔌 测试连接（含识图自检）</button>
      </div>
      <div data-role="settings-msg" class="rsl-toast rsl-toast-info rsl-hidden"></div>
    </div>

    <!-- Reference Image Upload Zone -->
    <div class="rsl-dropzone" data-role="dropzone">
      <input type="file" accept="image/*" data-role="file-input" class="rsl-hidden" />
      <div class="rsl-drop-hint" data-role="drop-hint">
        <b>点击选图 / 拖拽参考图到此处</b><br/>
        或点此区域后按 <b>Ctrl+V</b> 直接粘贴截图
      </div>
      <img data-role="preview-img" class="rsl-hidden" />
    </div>

    <!-- Controls Card -->
    <div class="rsl-card">
      <div class="rsl-grid2">
        <div class="rsl-field">
          <label>本地索引档案 (Profile)</label>
          <input class="rsl-input" data-in="profile_name" value="" placeholder="default_style" />
        </div>
        <div class="rsl-field">
          <label>识别模式</label>
          <select class="rsl-select" data-in="mode_select">
            <option value="offline">纯本地离线（0费用·推荐）</option>
            <option value="fallback_only">在线：未达标时搜 C 站兜底</option>
            <option value="hybrid_rerank">在线：VLM 视觉终审 + C 站兜底</option>
          </select>
        </div>
      </div>

      <label class="rsl-check-row">
        <input type="checkbox" data-in="slot_exclusive" checked />
        <span><b>按目录 4 槽防打架</b>（每槽限 1 款；需双画师/双光影叠法可取消勾选）</span>
      </label>

      <label class="rsl-check-row">
        <input type="checkbox" data-in="read_png_metadata" />
        <span><b>优先读取 PNG 原图元数据</b>（若为 ComfyUI 原图则直接精准还原）</span>
      </label>

      <label class="rsl-check-row">
        <input type="checkbox" data-in="enable_character_match" checked />
        <span><b>同时识别角色 LoRA</b>（全主流游戏/日漫/国漫 · 本地有则挂载，无则给下载链接）</span>
      </label>

      <details class="rsl-details">
        <summary>▸ 展开微调参数（权重上限 / 倍率 / 屏蔽词 / 免VLM搜C站）</summary>
        <div style="display:flex; flex-direction:column; gap:7px; margin-top:7px;">
          <div class="rsl-grid2">
            <div class="rsl-field">
              <label>最多推荐数量（上限·只出高匹配）</label>
              <input type="number" class="rsl-input" data-in="max_loras" value="8" min="1" max="8" />
            </div>
            <div class="rsl-field">
              <label>全局风格倍率 (scale)</label>
              <input type="number" class="rsl-input" data-in="weight_scale" value="1.0" min="0.2" max="2.0" step="0.05" />
            </div>
            <div class="rsl-field">
              <label>单 LoRA 安全上限</label>
              <input type="number" class="rsl-input" data-in="max_single_weight" value="1.00" min="0.2" max="1.5" step="0.05" />
            </div>
            <div class="rsl-field">
              <label>总权重安全上限（不强制拉满）</label>
              <input type="number" class="rsl-input" data-in="max_total_weight" value="3.50" min="0.3" max="5.0" step="0.1" />
            </div>
            <div class="rsl-field">
              <label>在线兜底阈值 (CSD)</label>
              <input type="number" class="rsl-input" data-in="fallback_threshold" value="0.55" min="0.2" max="0.9" step="0.02" />
            </div>
            <div class="rsl-field">
              <label>C 站目标底模</label>
              <select class="rsl-select" data-in="civitai_base_model">
                <option value="Krea 2">Krea 2</option>
                <option value="Flux.1 D">Flux.1 D</option>
                <option value="SDXL 1.0">SDXL 1.0</option>
                <option value="Illustrious">Illustrious</option>
                <option value="NoobAI">NoobAI</option>
                <option value="Pony">Pony</option>
                <option value="SD 1.5">SD 1.5</option>
                <option value="All">All (全底模)</option>
              </select>
            </div>
          </div>
          <div class="rsl-field">
            <label>临时屏蔽指定 LoRA（逗号填文件名关键词）</label>
            <input class="rsl-input" data-in="exclude_loras" placeholder="例如：Dino, wet" />
          </div>
          <div class="rsl-field">
            <label>免 VLM 手输英文画风词直搜 C 站（可选）</label>
            <input class="rsl-input" data-in="manual_query" placeholder="留空按上方模式；填如 watercolor, flat anime" />
          </div>
        </div>
      </details>

      <button class="rsl-btn rsl-btn-primary" data-act="match">🔍 识别画风与 LoRA 配比</button>
    </div>

    <div data-role="main-msg" class="rsl-toast rsl-toast-info rsl-hidden"></div>

    <!-- 6-Dimension Visual Style Breakdown (shown when VLM analysis runs) -->
    <div class="rsl-card rsl-hidden" data-role="analysis-card">
      <b style="color:#a5b4fc;">🔎 六维视觉画风拆解（光影 · 色彩 · 笔触 · 画风 · 阴影 · 材质）</b>
      <div data-role="analysis-body" style="display:flex; flex-direction:column; gap:4px; font-size:11.5px; line-height:1.45; color:#cbd5e1;"></div>
    </div>

    <!-- Character LoRA Match / Download Card -->
    <div class="rsl-card rsl-hidden" data-role="character-card">
      <div style="display:flex; justify-content:space-between; align-items:center;">
        <b style="color:#f472b6;">👤 角色 LoRA 识别（有则挂载 · 无则给下载链接）</b>
        <span class="rsl-pill rsl-pill-slot" data-role="char-badge"></span>
      </div>
      <div data-role="character-list" style="display:flex; flex-direction:column; gap:7px;"></div>
      <div style="display:flex; gap:6px; margin-top:2px;">
        <input class="rsl-input" data-in="char_manual_query" placeholder="识别不准或换人？直接输角色/组合名（如：妄想天使 / 知更鸟 / 芙莉莲 / 守岸人）" />
        <button class="rsl-btn" data-act="char-lookup" style="white-space:nowrap;">🔍 重配/找链</button>
      </div>
    </div>

    <!-- Local Match Results -->
    <div class="rsl-card rsl-hidden" data-role="results-card">
      <div style="display:flex; justify-content:space-between; align-items:center;">
        <b style="color:#f8fafc;">🎯 本地匹配结果（可勾选 & 拖滑块）</b>
        <span class="rsl-pill rsl-pill-ok" data-role="fit-badge"></span>
      </div>
      <div data-role="matches-list" style="display:flex; flex-direction:column; gap:7px;"></div>
      <label class="rsl-check-row" style="font-size:11.5px;">
        <input type="checkbox" data-in="replace_style_slots" checked />
        <span>写入时关闭旧风格 LoRA（自动保留角色/控体/工具 LoRA）</span>
      </label>
      <div class="rsl-btn-row">
        <button class="rsl-btn rsl-btn-accent" style="flex:1;" data-act="apply-canvas">⚡ 一键写入当前画布</button>
        <button class="rsl-btn" data-act="inject-triggers" title="追加触发词到正面提示词框">📝 填触发词</button>
        <button class="rsl-btn" data-act="copy-triggers" title="复制触发词到剪贴板">📋 复制词</button>
      </div>
    </div>

    <!-- Online Civitai Fallback Results -->
    <div class="rsl-card rsl-hidden" data-role="civitai-card">
      <b style="color:#fcd34d;">🌐 C 站在线风格推荐（经本地 CSD 视觉精排）</b>
      <div data-role="civitai-note" style="font-size:11.5px; color:#cbd5e1; white-space:pre-wrap;"></div>
      <div data-role="civitai-list" style="display:flex; flex-direction:column; gap:7px;"></div>
    </div>

    <!-- Unified All-in-One Prompt Workbench Box -->
    <div class="rsl-card" data-role="prompt-workbench">
      <div style="display:flex; justify-content:space-between; align-items:center; gap:6px;">
        <b style="color:#38bdf8;">✍️ 提示词工坊（反推 · 编写 · 优化 · 同步画布）</b>
        <span style="font-size:11px; color:#94a3b8;" data-role="prompt-len">0 字</span>
      </div>

      <div class="rsl-grid2">
        <div class="rsl-field">
          <label>输出格式（按底模选）</label>
          <select class="rsl-select" data-pw="style_mode">
            <option value="natural_en">自然语言英文（Krea 2 / Flux 推荐）</option>
            <option value="natural_zh">中文自然语言（Krea 2 / 易读改词）</option>
            <option value="danbooru_tags">Danbooru 英文标签（SDXL / IL）</option>
          </select>
        </div>
        <div class="rsl-field">
          <label>快捷拉取</label>
          <div class="rsl-btn-row" style="gap:4px;">
            <button class="rsl-btn" style="flex:1; padding:4px 6px;" data-act="pw-read-canvas" title="把画布当前正面提示词读入下方编辑">📥 读画布</button>
            <button class="rsl-btn" style="flex:1; padding:4px 6px;" data-act="pw-add-triggers" title="把上方勾选的角色+风格 LoRA 触发词插入框开头">+ 触发词</button>
          </div>
        </div>
      </div>

      <div class="rsl-btn-row">
        <button class="rsl-btn" style="flex:1;" data-act="pw-reverse-full" title="对上方参考图进行完整画面提示词反推">🖼️ 完整反推参考图</button>
        <button class="rsl-btn" style="flex:1;" data-act="pw-reverse-style" title="只反推画风、光影、构图与氛围，去掉原图角色方便换人">🎨 仅反推画风场景</button>
      </div>

      <textarea class="rsl-textarea" data-pw="editor" placeholder="直接写中文/英文画面想法，或点上方「反推参考图 / 读画布」；再点下方按钮一键扩写、融合参考图画风、翻译或同步到 ComfyUI 画布..."></textarea>

      <input class="rsl-input" data-pw="instruction" placeholder="可选微调指令：如「改成雨夜霓虹天台」「保留构图换守岸人」「增加动感仰拍」" />

      <div class="rsl-btn-row">
        <button class="rsl-btn" style="flex:1;" data-act="pw-enhance" title="将简短中文/英文草稿扩写润色为生图级专业提示词">✨ 扩写优化</button>
        <button class="rsl-btn" style="flex:1;" data-act="pw-fuse-ref" title="保留框里的角色与剧情，移植上方参考图的画风、光影与色彩">🎭 融合参考图画风</button>
        <button class="rsl-btn" data-act="pw-translate" title="忠实译为地道 AI 绘画英文提示词">🌐 精准英译</button>
        <button class="rsl-btn" data-act="pw-concise" title="去除冗余废话，提炼核心视觉词">✂️ 精简</button>
      </div>

      <div data-role="pw-msg" class="rsl-toast rsl-toast-info rsl-hidden"></div>

      <div class="rsl-btn-row">
        <button class="rsl-btn rsl-btn-accent" style="flex:1;" data-act="pw-apply-all" title="一步把上方勾选的 LoRA 写入加载器 + 把此处提示词写入画布正面提示词框">🚀 全套一键写入（LoRA + 提示词）</button>
      </div>
      <div class="rsl-btn-row">
        <button class="rsl-btn" style="flex:1;" data-act="pw-write-canvas" title="仅覆盖写入当前画布的正面提示词节点">⚡ 仅写入画布提示词</button>
        <button class="rsl-btn" data-act="pw-copy" title="复制框内提示词">📋 复制</button>
        <button class="rsl-btn" data-act="pw-clear" title="清空提示词框">清空</button>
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
      tb.textContent = `📊 本次消耗 ${tot.toLocaleString()} Tokens（输入 ${pt.toLocaleString()} / 输出 ${ct.toLocaleString()}${rt ? `，含思考 ${rt.toLocaleString()}` : ""}）｜本会话累计 ${state.sessionTokens.toLocaleString()} Tokens`;
      tb.classList.remove("rsl-hidden");
    }
    return `｜📊 消耗 ${tot.toLocaleString()} Tokens`;
  }

  function setReferenceImageFile(file) {
    if (!file || !file.type.startsWith("image/")) return;
    const reader = new FileReader();
    reader.onload = () => {
      state.imageB64 = String(reader.result || "");
      const img = $('[data-role="preview-img"]');
      img.src = state.imageB64;
      img.classList.remove("rsl-hidden");
      $('[data-role="drop-hint"]').classList.add("rsl-hidden");
    };
    reader.readAsDataURL(file);
  }

  async function refreshStatus() {
    try {
      const data = await apiGet("/refstyle/status");
      if (!data.ok) return;
      state.statusData = data;
      const csdPill = $('[data-role="csd-pill"]');
      if (data.csd?.weight_exists) {
        csdPill.className = "rsl-pill rsl-pill-ok";
        csdPill.textContent = "CSD 编码器已就绪 (离线可用)";
      } else {
        csdPill.className = "rsl-pill rsl-pill-warn";
        csdPill.textContent = "CSD 权重首次运行时自动下载";
      }
      const profiles = data.profiles || [];
      const defaultProf = data.defaults?.profile_name || "default_style";
      const profInput = $('[data-in="profile_name"]');
      const curName = profInput.value.trim() || defaultProf;
      const curProf = profiles.find((p) => p.profile_name === curName) || profiles[0];
      if (curProf) {
        profInput.value = curProf.profile_name;
        $('[data-role="profile-summary"]').textContent = `档案：${curProf.profile_name} (${curProf.count} 款)`;
      } else {
        profInput.value = curName;
        $('[data-role="profile-summary"]').textContent = "尚未建库 · 点右上角「扫库」";
      }
    } catch (e) {
      showToast("main-msg", `状态读取失败：${e}`, "err");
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
    kState.textContent = p.has_key ? `（已安全配置：${p.key_masked} [${p.key_source}]）` : "（未配置）";
  }

  async function openSettings() {
    const drawer = $('[data-role="settings-drawer"]');
    if (!drawer.classList.contains("rsl-hidden")) {
      drawer.classList.add("rsl-hidden");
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
      sel.innerHTML = "";
      for (const [pid, p] of Object.entries(cfg.providers || {})) {
        const opt = document.createElement("option");
        opt.value = pid;
        opt.textContent = p.label || pid;
        sel.appendChild(opt);
      }
      sel.value = cfg.active_provider || "deepseek";
      populateProviderForm(sel.value);

      $('[data-cfg="thinking_mode"]').value = cfg.thinking_mode || "high";
      $('[data-cfg="http_proxy"]').value = cfg.http_proxy || "";
      $('[data-cfg="civitai_api_key"]').value = "";
      $('[data-role="civ-key-state"]').textContent = cfg.civitai_has_key
        ? `（${cfg.civitai_key_masked}）`
        : "（可选）";
      $('[data-cfg="default_lora_subfolder"]').value = cfg.default_lora_subfolder ?? "";
      $('[data-cfg="default_exclude_subfolders"]').value = cfg.default_exclude_subfolders || "";
      $('[data-role="settings-msg"]').classList.add("rsl-hidden");
      drawer.classList.remove("rsl-hidden");
    } catch (e) {
      showToast("main-msg", `打开设置失败：${e}`, "err");
    }
  }

  function renderCharacterMatchCard(cm) {
    state.editedCharMatches = [];
    const charCard = $('[data-role="character-card"]');
    const charList = $('[data-role="character-list"]');
    const charBadge = $('[data-role="char-badge"]');
    charList.innerHTML = "";
    if (!cm) {
      charCard.classList.add("rsl-hidden");
      return;
    }
    if (!cm.ok) {
      charBadge.className = "rsl-pill rsl-pill-warn";
      charBadge.textContent = "未执行";
      charList.innerHTML = `<div style="color:#94a3b8; font-size:11.5px;">${escapeHtml(cm.report || "角色识别需要配置在线 VLM API。")}</div>`;
    } else if (!cm.has_known_character || !(cm.characters || []).length) {
      charBadge.className = "rsl-pill rsl-pill-slot";
      charBadge.textContent = "原创/未识别IP";
      charList.innerHTML = `<div style="color:#94a3b8; font-size:11.5px;">${escapeHtml(cm.report || "未识别到已知 IP 角色，无需挂载角色 LoRA。")}</div>`;
    } else {
      const foundCnt = cm.characters.filter((c) => c.status === "found_local" && c.local_lora).length;
      charBadge.className = `rsl-pill ${foundCnt > 0 ? "rsl-pill-ok" : "rsl-pill-warn"}`;
      charBadge.textContent = foundCnt > 0 ? `命中本地 ${foundCnt} 个` : "本地未安装 · 提供下载";

      for (const ch of cm.characters) {
        const titleStr = [ch.name_zh, ch.name_en].filter(Boolean).join(" / ") || "未知角色";
        const franStr = [ch.franchise_zh, ch.franchise_en].filter(Boolean).join(" · ");
        if (ch.status === "found_local" && ch.local_lora) {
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
          row.style.borderColor = "#ec4899";
          const thumbUrl = loc.preview_path
            ? buildApiUrl(`/refstyle/preview?path=${encodeURIComponent(loc.preview_path)}`)
            : "";
          const trigText = (loc.triggers || []).join(", ");
          row.innerHTML = `
            ${thumbUrl
              ? `<img class="rsl-lora-thumb" src="${escapeHtml(thumbUrl)}" alt="" />`
              : `<div class="rsl-lora-thumb" style="display:flex;align-items:center;justify-content:center;color:#f472b6;font-size:22px;">👤</div>`}
            <div>
              <div class="rsl-lora-head">
                <label class="rsl-check-row" style="gap:5px;">
                  <input type="checkbox" data-ccheck="${cIdx}" checked />
                  <span class="rsl-lora-name">${escapeHtml(titleStr)}</span>
                </label>
                <span class="rsl-pill rsl-pill-ok">本地已有 · ${Number(ch.confidence || 0)}%</span>
              </div>
              <div class="rsl-lora-meta">
                作品: <b style="color:#f9a8d4;">${escapeHtml(franStr || "未知")}</b>｜文件: <code>${escapeHtml(loc.rel_path)}</code>
                ${ch.reason ? `<br/>识别依据: ${escapeHtml(ch.reason)}` : ""}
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
          box.style.cssText = "background:#1a1625; border:1px solid #a855f7; border-radius:7px; padding:8px; display:flex; flex-direction:column; gap:6px;";
          const links = ch.search_links || {};
          let dlHtml = "";
          for (const d of ch.civitai_downloads || []) {
            const tw = (d.trained_words || []).join(", ");
            const prevSrc = String(d.preview_b64 || "").startsWith("data:image/") ? escapeHtml(d.preview_b64) : "";
            dlHtml += `
              <div class="rsl-lora-item" style="background:#111522;">
                ${prevSrc
                  ? `<img class="rsl-lora-thumb" src="${prevSrc}" alt="" />`
                  : `<div class="rsl-lora-thumb" style="display:flex;align-items:center;justify-content:center;color:#c084fc;font-size:20px;">⬇</div>`}
                <div>
                  <div class="rsl-lora-name">${escapeHtml(d.name)}</div>
                  <div class="rsl-lora-meta">
                    底模: <b style="color:#fcd34d;">${escapeHtml(d.base_model)}</b> · ${escapeHtml(d.size_mb)}MB · 下载 ${escapeHtml(d.downloads)}
                    ${tw ? `<br/>触发词: <span style="color:#93c5fd;">${escapeHtml(tw)}</span>` : ""}
                  </div>
                  <div class="rsl-btn-row" style="margin-top:4px;">
                    <a class="rsl-link" href="${safeHttpUrl(d.civitai_url)}" target="_blank" rel="noopener noreferrer">打开 C 站原页 ↗</a>
                    <a class="rsl-link" style="color:#6ee7b7;font-weight:600;" href="${safeHttpUrl(d.download_url)}" target="_blank" rel="noopener noreferrer">直链下载 ↓</a>
                  </div>
                </div>
              </div>
            `;
          }
          box.innerHTML = `
            <div class="rsl-lora-head">
              <span class="rsl-lora-name" style="color:#f9a8d4;">${escapeHtml(titleStr)}</span>
              <span class="rsl-pill rsl-pill-warn">本地未安装 · ${Number(ch.confidence || 0)}%</span>
            </div>
            <div class="rsl-lora-meta">
              作品: <b>${escapeHtml(franStr || "未知")}</b>
              ${ch.reason ? `｜${escapeHtml(ch.reason)}` : ""}
              ${ch.civitai_note ? `<br/>${escapeHtml(ch.civitai_note)}` : ""}
            </div>
            ${dlHtml}
            <div class="rsl-btn-row">
              ${links.civitai_search ? `<a class="rsl-btn rsl-link" href="${safeHttpUrl(links.civitai_search)}" target="_blank" rel="noopener noreferrer">🔍 去 Civitai 搜角色 ↗</a>` : ""}
              ${links.liblib_search ? `<a class="rsl-btn rsl-link" href="${safeHttpUrl(links.liblib_search)}" target="_blank" rel="noopener noreferrer">🔍 去 LiblibAI 搜中文版 ↗</a>` : ""}
            </div>
          `;
          charList.appendChild(box);
        }
      }
    }
    charCard.classList.remove("rsl-hidden");
  }

  function renderMatchResults(data) {
    const card = $('[data-role="results-card"]');
    const list = $('[data-role="matches-list"]');
    list.innerHTML = "";
    state.lastResult = data;
    state.editedMatches = (data.matches || []).map((m) => ({ ...m, checked: true }));
    renderCharacterMatchCard(data.character_match);

    // Render 6-dimension visual breakdown if provided by VLM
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

    const fit = Number(data.fit_score || 0);
    const badge = $('[data-role="fit-badge"]');
    if (data.metadata_hit) {
      badge.className = "rsl-pill rsl-pill-ok";
      badge.textContent = "⚡ PNG 元数据直读 · 100% 还原";
    } else {
      const level = fit >= 0.70 ? "极高匹配" : fit >= 0.58 ? "较强匹配" : "偏低 · 建议兜底";
      badge.className = `rsl-pill ${fit >= 0.58 ? "rsl-pill-ok" : "rsl-pill-warn"}`;
      badge.textContent = `拟合度 ${(fit * 100).toFixed(1)}% · ${level}`;
    }

    if (!state.editedMatches.length) {
      list.innerHTML = `<div style="color:#94a3b8; font-size:12px;">未命中符合条件的本地风格 LoRA。</div>`;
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
          <img class="rsl-lora-thumb" src="${escapeHtml(thumbUrl)}" alt="" />
          <div>
            <div class="rsl-lora-head">
              <label class="rsl-check-row" style="gap:5px;">
                <input type="checkbox" data-mcheck="${idx}" checked />
                <span class="rsl-lora-name">${escapeHtml(m.display_name || m.filename)}</span>
              </label>
              <span class="rsl-pill rsl-pill-slot">${escapeHtml(m.slot_label || m.slot)}</span>
            </div>
            <div class="rsl-lora-meta">
              CSD 相似度 ${(Number(m.raw_similarity || 0) * 100).toFixed(1)}%
              ${trigText ? `｜触发词: <span style="color:#93c5fd;">${escapeHtml(trigText)}</span>` : ""}
              ${m.vlm_reason ? `<br/>VLM 终审: ${escapeHtml(m.vlm_reason)}` : ""}
            </div>
            <div class="rsl-slider-row">
              <span style="font-size:11px; color:#94a3b8;">权重</span>
              <input type="range" min="0.05" max="1.50" step="0.05" value="${Number(m.strength_model).toFixed(2)}" data-mslider="${idx}" />
              <span class="rsl-slider-val" data-mval="${idx}">${Number(m.strength_model).toFixed(2)}</span>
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
    card.classList.remove("rsl-hidden");

    // Render Civitai fallback cards if triggered
    const civCard = $('[data-role="civitai-card"]');
    const civList = $('[data-role="civitai-list"]');
    const civNote = $('[data-role="civitai-note"]');
    const civ = data.civitai || {};
    civList.innerHTML = "";
    if (civ.triggered || (civ.results && civ.results.length > 0) || (civ.report && civ.ok === false)) {
      civNote.textContent = civ.style_prompt
        ? `VLM 拆解纯画风词：${civ.style_prompt}`
        : (civ.results?.length ? `关键词：${(civ.keywords || []).join(", ")}（底模：${civ.base_model || ""}）` : civ.report || "");
      for (const item of civ.results || []) {
        const crow = document.createElement("div");
        crow.className = "rsl-lora-item";
        const tw = (item.trained_words || []).join(", ");
        const prevSrc = String(item.preview_b64 || "").startsWith("data:image/") ? escapeHtml(item.preview_b64) : "";
        crow.innerHTML = `
          <img class="rsl-lora-thumb" src="${prevSrc}" alt="" />
          <div>
            <div class="rsl-lora-name">${escapeHtml(item.name)}</div>
            <div class="rsl-lora-meta">
              底模: ${escapeHtml(item.base_model)} · ${escapeHtml(item.size_mb)}MB ｜ CSD视觉相似度: <b style="color:#6ee7b7;">${(Number(item.visual_similarity || 0) * 100).toFixed(1)}%</b>
              ${tw ? `<br/>触发词: <span style="color:#93c5fd;">${escapeHtml(tw)}</span>` : ""}
            </div>
            <div class="rsl-btn-row" style="margin-top:5px;">
              <a class="rsl-link" href="${safeHttpUrl(item.civitai_url)}" target="_blank" rel="noopener noreferrer">打开 C 站原页 ↗</a>
              <a class="rsl-link" href="${safeHttpUrl(item.download_url)}" target="_blank" rel="noopener noreferrer">直链下载 ↓</a>
            </div>
          </div>
        `;
        civList.appendChild(crow);
      }
      civCard.classList.remove("rsl-hidden");
    } else {
      civCard.classList.add("rsl-hidden");
    }
  }

  // Dropzone events
  const dz = $('[data-role="dropzone"]');
  const fileIn = $('[data-role="file-input"]');
  dz.addEventListener("click", () => fileIn.click());
  fileIn.addEventListener("change", () => {
    if (fileIn.files?.[0]) setReferenceImageFile(fileIn.files[0]);
  });
  dz.addEventListener("dragover", (e) => {
    e.preventDefault();
    dz.classList.add("dragover");
  });
  dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
  dz.addEventListener("drop", (e) => {
    e.preventDefault();
    dz.classList.remove("dragover");
    if (e.dataTransfer?.files?.[0]) setReferenceImageFile(e.dataTransfer.files[0]);
  });
  root.addEventListener("paste", (e) => {
    const items = e.clipboardData?.items || [];
    for (const it of items) {
      if (it.type && it.type.startsWith("image/")) {
        const f = it.getAsFile();
        if (f) {
          setReferenceImageFile(f);
          showToast("main-msg", "已从剪贴板粘贴参考图。", "info");
          break;
        }
      }
    }
  });

  // Prompt workbench live char counter
  const pwEditor = $('[data-pw="editor"]');
  function syncPromptLen() {
    const el = $('[data-role="prompt-len"]');
    if (el && pwEditor) el.textContent = `${pwEditor.value.length} 字`;
  }
  if (pwEditor) pwEditor.addEventListener("input", syncPromptLen);

  function getCheckedTriggersString() {
    const checked = [
      ...state.editedCharMatches.filter((m) => m.checked),
      ...state.editedMatches.filter((m) => m.checked),
    ];
    const trigs = [];
    for (const m of checked) {
      for (const t of m.triggers || []) {
        if (t && !trigs.includes(t)) trigs.push(t);
      }
    }
    return trigs.join(", ");
  }

  // Settings provider switcher
  $('[data-cfg="active_provider"]').addEventListener("change", (ev) => {
    populateProviderForm(ev.target.value);
  });

  // Button actions
  root.addEventListener("click", async (ev) => {
    const btn = ev.target.closest("[data-act]");
    if (!btn) return;
    const act = btn.getAttribute("data-act");

    if (act === "settings") {
      await openSettings();
    } else if (act === "close-settings") {
      $('[data-role="settings-drawer"]').classList.add("rsl-hidden");
    } else if (act === "clear-vlm-key") {
      const pid = $('[data-cfg="active_provider"]').value;
      const res = await apiPost("/refstyle/config", { providers: { [pid]: { api_key: "__CLEAR__" } } });
      if (res.ok) {
        state.cachedConfig = res.config;
        populateProviderForm(pid);
        showToast("settings-msg", `已清除服务商 '${pid}' 的本地 API Key。`, "ok");
      } else {
        showToast("settings-msg", res.error || "清除失败", "err");
      }
    } else if (act === "clear-civ-key") {
      const res = await apiPost("/refstyle/config", { civitai_api_key: "__CLEAR__" });
      if (res.ok) {
        state.cachedConfig = res.config;
        $('[data-cfg="civitai_api_key"]').value = "";
        $('[data-role="civ-key-state"]').textContent = "（可选）";
        showToast("settings-msg", "已清除本地 Civitai API Key。", "ok");
      } else {
        showToast("settings-msg", res.error || "清除失败", "err");
      }
    } else if (act === "save-settings") {
      btn.disabled = true;
      try {
        const pid = $('[data-cfg="active_provider"]').value;
        const patch = {
          active_provider: pid,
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
          showToast("settings-msg", `✅ 已安全保存到 ${res.config.secrets_storage_path}`, "ok");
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
      showToast("settings-msg", "正在发送 64×64 测试图检测连通性与识图支持...", "info");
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
    } else if (act === "index") {
      btn.disabled = true;
      showToast("main-msg", "🔄 正在增量扫描本地风格 LoRA（新文件自动编码，旧文件毫秒复用）...", "info");
      try {
        const res = await apiPost("/refstyle/index", {
          profile_name: $('[data-in="profile_name"]').value.trim() || state.statusData?.defaults?.profile_name || "default_style",
          force_rebuild: false,
          auto_download_csd: true,
        });
        if (res.ok) {
          showToast("main-msg", res.report, "ok");
          await refreshStatus();
        } else {
          showToast("main-msg", res.error || "建库失败", "err");
        }
      } catch (e) {
        showToast("main-msg", `建库异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "match") {
      if (!state.imageB64) {
        showToast("main-msg", "请先拖入、选择或 Ctrl+V 粘贴一张参考图！", "err");
        return;
      }
      btn.disabled = true;
      const modeVal = $('[data-in="mode_select"]').value;
      const isOnline = modeVal !== "offline";
      const tMode = state.statusData?.defaults?.thinking_mode || "high";
      showToast(
        "main-msg",
        isOnline
          ? (tMode === "high"
              ? "🧠 正在执行本地 CSD + 全库高度思考 VLM 深度识图分析（约 15–35 秒，请稍候）..."
              : "🔍 正在执行本地 CSD 识别 + 在线增强/精排...")
          : "🔍 正在纯离线识别画风与计算权重配比...",
        "info"
      );
      try {
        const res = await apiPost("/refstyle/match", {
          image_b64: state.imageB64,
          profile_name: $('[data-in="profile_name"]').value.trim() || state.statusData?.defaults?.profile_name || "default_style",
          max_loras: Number($('[data-in="max_loras"]').value || 8),
          max_single_weight: Number($('[data-in="max_single_weight"]').value || 1.0),
          max_total_weight: Number($('[data-in="max_total_weight"]').value || 3.5),
          weight_scale: Number($('[data-in="weight_scale"]').value || 1.0),
          fallback_threshold: Number($('[data-in="fallback_threshold"]').value || 0.55),
          slot_exclusive: $('[data-in="slot_exclusive"]').checked,
          read_png_metadata: $('[data-in="read_png_metadata"]').checked,
          enable_character_match: $('[data-in="enable_character_match"]').checked,
          enable_online_api: isOnline,
          online_mode: isOnline ? modeVal : "fallback_only",
          civitai_base_model: $('[data-in="civitai_base_model"]').value,
          exclude_loras: $('[data-in="exclude_loras"]').value.trim(),
          manual_query: $('[data-in="manual_query"]').value.trim(),
        });
        if (res.ok) {
          renderMatchResults(res);
          const tokStr = recordAndFormatTokens(res.token_usage);
          const extraNote = res.civitai?.report && !res.civitai?.triggered ? `\n${res.civitai.report}` : "";
          showToast("main-msg", `✅ 识别完成${tokStr}！可在下方微调权重后点「一键写入当前画布」。${extraNote}`, "ok");
          await refreshStatus();
        } else {
          showToast("main-msg", res.error || "识别失败", "err");
        }
      } catch (e) {
        showToast("main-msg", `识别异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "char-lookup") {
      const q = $('[data-in="char_manual_query"]').value.trim();
      if (!q) {
        showToast("main-msg", "请先输入要查找的角色名（例如：知更鸟、守岸人、今汐）。", "err");
        return;
      }
      btn.disabled = true;
      showToast("main-msg", `🔍 正在按「${q}」检索本地角色 LoRA / C 站下载链接...`, "info");
      try {
        const res = await apiPost("/refstyle/character_lookup", {
          query: q,
          civitai_base_model: $('[data-in="civitai_base_model"]').value,
        });
        if (res.ok) {
          renderCharacterMatchCard(res);
          const tokStr = recordAndFormatTokens(res.token_usage);
          showToast("main-msg", `${res.report || "✅ 角色查找完成。"}${tokStr}`, "ok");
        } else {
          showToast("main-msg", res.error || res.report || "查找失败", "err");
        }
      } catch (e) {
        showToast("main-msg", `角色查找异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "apply-canvas") {
      const checkedChars = state.editedCharMatches.filter((m) => m.checked);
      const checkedStyles = state.editedMatches.filter((m) => m.checked);
      const combined = [...checkedChars, ...checkedStyles];
      const replaceOld = $('[data-in="replace_style_slots"]').checked;
      const r = applyLorasToCanvas(combined, replaceOld, checkedChars.length > 0);
      showToast("main-msg", r.message, r.ok ? "ok" : "err");
    } else if (act === "inject-triggers") {
      const checked = [
        ...state.editedCharMatches.filter((m) => m.checked),
        ...state.editedMatches.filter((m) => m.checked),
      ];
      const trigs = [];
      for (const m of checked) {
        for (const t of m.triggers || []) {
          if (t && !trigs.includes(t)) trigs.push(t);
        }
      }
      const r = prependTriggersToCanvasPrompt(trigs.join(", "));
      showToast("main-msg", r.message, r.ok ? "ok" : "err");
    } else if (act === "copy-triggers") {
      const checked = [
        ...state.editedCharMatches.filter((m) => m.checked),
        ...state.editedMatches.filter((m) => m.checked),
      ];
      const trigs = [];
      for (const m of checked) {
        for (const t of m.triggers || []) {
          if (t && !trigs.includes(t)) trigs.push(t);
        }
      }
      const txt = trigs.join(", ");
      if (!txt) {
        showToast("main-msg", "当前勾选的 LoRA 没有需要复制的触发词。", "info");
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
        syncPromptLen();
        showToast("pw-msg", `📥 已从画布节点「${r.nodeName}」读取当前正面提示词。`, "ok");
      } else {
        showToast("pw-msg", r.message, "err");
      }
    } else if (act === "pw-add-triggers") {
      const trigs = getCheckedTriggersString();
      if (!trigs) {
        showToast("pw-msg", "当前勾选的 LoRA 暂无强制触发词。", "info");
        return;
      }
      const cur = pwEditor.value.trim();
      const toAdd = trigs
        .split(",")
        .map((s) => s.trim())
        .filter((s) => s && !cur.toLowerCase().includes(s.toLowerCase()));
      if (!toAdd.length) {
        showToast("pw-msg", "触发词已存在于提示词框中。", "info");
        return;
      }
      pwEditor.value = cur ? `${toAdd.join(", ")}, ${cur}` : toAdd.join(", ");
      syncPromptLen();
      showToast("pw-msg", `✅ 已插入触发词：${toAdd.join(", ")}`, "ok");
    } else if (act === "pw-reverse-full" || act === "pw-reverse-style") {
      if (!state.imageB64) {
        showToast("pw-msg", "请先在上方拖入、选择或粘贴一张参考图！", "err");
        return;
      }
      btn.disabled = true;
      const scope = act === "pw-reverse-style" ? "style_only" : "full";
      showToast(
        "pw-msg",
        scope === "style_only" ? "🎨 正在反推纯画风/光影/场景提示词（去除原图角色）..." : "🖼️ 正在反推参考图完整提示词...",
        "info"
      );
      try {
        const res = await apiPost("/refstyle/prompt_reverse", {
          image_b64: state.imageB64,
          style_mode: $('[data-pw="style_mode"]').value,
          reverse_scope: scope,
          triggers: scope === "full" ? getCheckedTriggersString() : "",
          extra_instruction: $('[data-pw="instruction"]').value.trim(),
        });
        if (res.ok && res.prompt) {
          pwEditor.value = res.prompt;
          syncPromptLen();
          const tokStr = recordAndFormatTokens(res.token_usage);
          showToast("pw-msg", `✅ 反推完成（${res.elapsed_sec}s${tokStr}）！可直接修改或点下方「一键写入画布」。`, "ok");
        } else {
          showToast("pw-msg", res.error || "反推失败，请确认已在「⚙️ 设置」配置视觉 API。", "err");
        }
      } catch (e) {
        showToast("pw-msg", `反推异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "pw-enhance" || act === "pw-fuse-ref" || act === "pw-translate" || act === "pw-concise") {
      const draft = pwEditor.value.trim();
      if (!draft) {
        showToast("pw-msg", "请先在提示词框输入想法（或先点「反推参考图」/「📥 读画布」）。", "err");
        return;
      }
      const actionMap = {
        "pw-enhance": ["enhance", "✨ 正在智能扩写并润色提示词..."],
        "pw-fuse-ref": ["fuse_ref", "🎭 正在结合上方参考图画风重写提示词..."],
        "pw-translate": ["translate_en", "🌐 正在精准翻译为 AI 绘画英文提示词..."],
        "pw-concise": ["concise", "✂️ 正在精简去冗余..."],
      };
      const [apiAct, msgTxt] = actionMap[act];
      if (apiAct === "fuse_ref" && !state.imageB64) {
        showToast("pw-msg", "「融合参考图画风」需要先在上方放入一张参考图！", "err");
        return;
      }
      btn.disabled = true;
      showToast("pw-msg", msgTxt, "info");
      try {
        const res = await apiPost("/refstyle/prompt_optimize", {
          draft_prompt: draft,
          action: apiAct,
          style_mode: apiAct === "translate_en" ? "natural_en" : $('[data-pw="style_mode"]').value,
          image_b64: apiAct === "fuse_ref" ? state.imageB64 : "",
          triggers: getCheckedTriggersString(),
          user_instruction: $('[data-pw="instruction"]').value.trim(),
        });
        if (res.ok && res.prompt) {
          pwEditor.value = res.prompt;
          syncPromptLen();
          const tokStr = recordAndFormatTokens(res.token_usage);
          showToast("pw-msg", `✅ 优化完成（${res.elapsed_sec}s${tokStr}）！`, "ok");
        } else {
          showToast("pw-msg", res.error || "优化失败，请确认已在「⚙️ 设置」配置 API。", "err");
        }
      } catch (e) {
        showToast("pw-msg", `优化异常：${e}`, "err");
      } finally {
        btn.disabled = false;
      }
    } else if (act === "pw-write-canvas") {
      const r = writePromptToCanvas(pwEditor.value);
      showToast("pw-msg", r.message, r.ok ? "ok" : "err");
    } else if (act === "pw-apply-all") {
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
      if (pwEditor.value.trim()) {
        const pr = writePromptToCanvas(pwEditor.value);
        msgs.push(pr.message);
        if (!pr.ok) allOk = false;
      }
      if (!msgs.length) {
        showToast("pw-msg", "请先勾选要写入的 LoRA 或在提示词框输入内容。", "err");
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
        showToast("pw-msg", "📋 已复制提示词到剪贴板！", "ok");
      } catch {
        showToast("pw-msg", "复制失败，请手动选中框内文字 Ctrl+C。", "info");
      }
    } else if (act === "pw-clear") {
      pwEditor.value = "";
      syncPromptLen();
      $('[data-role="pw-msg"]').classList.add("rsl-hidden");
    }
  });

  refreshStatus();
}

app.registerExtension({
  name: "RefStyleLoRA.Sidebar",
  setup() {
    if (app.extensionManager?.registerSidebarTab) {
      app.extensionManager.registerSidebarTab({
        id: "refstyle-lora-sidebar",
        icon: "pi pi-palette",
        title: "画风识别",
        tooltip: "RefStyleLoRA · 参考图画风 LoRA 识别与一键应用",
        type: "custom",
        render: (el) => {
          renderRefStylePanel(el);
        },
      });
    }
  },
});
