/**
 * ComfyUI-RefStyleLoRA — 4-Step Sidebar HTML Shell Template (v2.2.1)
 * Pure native ES Module (zero side effects on import).
 */

export function buildSidebarTemplateHtml() {
  return `
    <!-- Clean 1-Line Top Header -->
    <div class="rsl-header">
      <div class="rsl-title">🎨 画风识别 <span data-role="version-tag" data-act="check-update" title="点击手动检查 GitHub 最新版本" style="font-size:11px; font-weight:500; color:#64748b; cursor:pointer;">v2.3.0</span></div>
      <div class="rsl-btn-row" style="gap:4px;">
        <span class="rsl-pill rsl-pill-warn" data-role="provider-pill" data-act="open-settings-pill" style="cursor:pointer;">检测 API...</span>
        <button class="rsl-btn rsl-btn-sm" data-act="index" title="按当前所选底模秒速增量扫库">🔄 扫库</button>
        <button class="rsl-btn rsl-btn-sm" data-act="settings" data-role="settings-toggle-btn" title="展开/收起视觉 API、AI 补档与环境自检">⚙️ 设置 ▾</button>
      </div>
    </div>

    <!-- Backend Stale / Restart Required Guard Banner -->
    <div data-role="restart-banner" class="rsl-toast rsl-toast-err rsl-hidden" style="line-height:1.5;">
      ⚠️ <b>请重启 ComfyUI！</b><br/>
      前端界面已更新至 v2.3.0，但当前 ComfyUI 后台进程仍加载着旧版代码。请彻底关闭 ComfyUI 并重新启动，再强刷浏览器。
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

    <!-- MAIN GUIDED 4-STEP ONLINE WORKBENCH -->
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

      <!-- STEP 1: REFERENCE IMAGE + BASE MODEL + 1-CLICK PARSE -->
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

      <!-- STEP 2: REVIEW STYLE LORAS, CIVITAI RANKING & CHARACTERS -->
      <div class="rsl-step-block" data-role="step-card-2">
        <div class="rsl-step-summary" data-act="goto-step" data-step="2">
          <span class="rsl-step-summary-txt" data-role="step2-summary"><b>第 2 步 · 核对画风 LoRA、C 站推荐与角色</b></span>
          <span class="rsl-pill rsl-pill-slot" data-role="step2-badge">待解析</span>
        </div>
        <div data-role="step2-body" class="rsl-hidden" style="display:flex; flex-direction:column; gap:8px;">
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

          <details class="rsl-details rsl-hidden" data-role="analysis-card">
            <summary style="color:#a5b4fc; font-size:11.5px;">🔎 查看六维画风拆解（光影 / 色彩 / 笔触 / 画风 / 阴影 / 材质）</summary>
            <div data-role="analysis-body" style="display:flex; flex-direction:column; gap:4px; font-size:11px; line-height:1.45; color:#cbd5e1; margin-top:6px; padding:4px 2px;"></div>
          </details>

          <div class="rsl-card rsl-hidden" data-role="civitai-card" style="padding:8px; border-color:rgba(251,191,36,0.42);">
            <span class="rsl-card-title" style="color:#fcd34d;" data-role="civitai-title">🏆 在线画风推荐榜单</span>
            <div data-role="civitai-verdict" class="rsl-civ-verdict rsl-hidden"></div>
            <div data-role="civitai-note" style="font-size:11px; color:#94a3b8; white-space:pre-wrap;"></div>
            <div data-role="civitai-list" style="display:flex; flex-direction:column; gap:6px;"></div>
            <div data-role="civitai-links" class="rsl-btn-row" style="gap:5px;"></div>
          </div>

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

      <!-- STEP 3: PROMPT WITH COLORED CHARACTER HIGHLIGHT + WRITE CANVAS -->
      <div class="rsl-step-block" data-role="step-card-3">
        <div class="rsl-step-summary" data-act="goto-step" data-step="3">
          <span class="rsl-step-summary-txt" data-role="step3-summary"><b>第 3 步 · 整理提示词（角色标色一键换）& 写入画布</b></span>
          <span class="rsl-pill rsl-pill-slot" data-role="step3-badge">待整理</span>
        </div>
        <div data-role="step3-body" class="rsl-hidden" style="display:flex; flex-direction:column; gap:7px;">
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

          <div class="rsl-btn-row" style="gap:4px;">
            <button type="button" class="rsl-btn rsl-btn-sm" style="flex:1;" data-act="pw-reverse-full">🖼️ 重推全图</button>
            <button type="button" class="rsl-btn rsl-btn-sm" style="flex:1;" data-act="pw-reverse-style">🎨 只推画风</button>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="pw-enhance">✨ 扩写</button>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="pw-fuse-ref">🎭 融画风</button>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="pw-translate">🌐 英译</button>
            <button type="button" class="rsl-btn rsl-btn-sm" data-act="pw-concise">✂️ 精简</button>
          </div>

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

      <!-- STEP 4: OPTIONAL VISUAL DIFF QA & AUTO-REFINE LOOP -->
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
          <input class="rsl-input" data-in="refine_feedback" style="font-size:11px;" placeholder="可选吐槽（优先修复）：如「逆光不够亮、脸色偏灰、线稿偏粗」" />
          <label class="rsl-check-row" style="font-size:11px; color:#93c5fd;">
            <input type="checkbox" data-in="refine_search_civitai" checked />
            <span>🌐 本机 LoRA 不够补齐差距时，同步搜 C 站对比排榜</span>
          </label>
          <div class="rsl-btn-row" style="gap:5px;">
            <button type="button" class="rsl-btn rsl-btn-primary" style="flex:1;" data-act="refine-run">🔬 开始视觉质检 & 补差对比</button>
          </div>
          <div class="rsl-btn-row" style="gap:5px;">
            <button type="button" class="rsl-btn rsl-btn-accent rsl-btn-sm" style="flex:1; padding:7px 9px;" data-act="refine-auto-loop" data-role="auto-refine-btn">🤖 全自动出图并精修（初图→精修→对比 · 最多2轮）</button>
            <button type="button" class="rsl-btn rsl-btn-sm rsl-btn-danger rsl-hidden" data-act="refine-auto-stop" data-role="auto-refine-stop-btn">⏹ 停止</button>
          </div>
          <div data-role="refine-msg" class="rsl-toast rsl-toast-info rsl-hidden"></div>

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
}
