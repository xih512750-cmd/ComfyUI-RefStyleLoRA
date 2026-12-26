<!--
  ComfyUI-RefStyleLoRA Provenance Signature
  Author: 抖音 · 歳歳念知音
  Notice: 仅供学习交流，转载请注明出处
  Build-ID: e8478709cbd04b662557c67d
  Sig-B64: 5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE
-->

# 🎨 ComfyUI-RefStyleLoRA

> **ComfyUI 原生侧边栏一站式参考图工作台**：纯本地离线画风 LoRA 识别配比 · DeepSeek / Gemini 六维视觉拆解与高度思考终审 · 角色 LoRA 识别与缺失找链 · 提示词反推/优化/融合 · **全套一键写入当前画布**（同时保留双栖自动化工作流节点）。

[![ComfyUI](https://img.shields.io/badge/ComfyUI-%3E%3D0.3.0-blue)](https://github.com/comfyanonymous/ComfyUI)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%2B-yellow)]()
[![Deps](https://img.shields.io/badge/Extra%20Deps-requests%20only-brightgreen)]()

---

## ✨ 核心功能一览

### 1. 纯本地离线画风识别与自然配比（0 API · 0 费用 · 断网可用）
- **自包含 CSD ViT-L/14 风格编码器**：纯 PyTorch + torchvision 实现，**不依赖 `timm` 或 `openai/clip`**，专注线稿、笔触、上色与光影解耦，不被参考图的角色和物体误导。
- **按目录 4 槽防打架 + 自然配比**：通过去均值中心化、色调和谐度防黑白乱入与 **NN-OMP 稀疏求解**，输出互补 LoRA 组合与自然实用权重；默认上限 `最多 8 款 / 总权重 3.50` 仅作宽松封顶，**只推高匹配项、绝不凑数拉满**。无论是否开启 4 槽互斥，均锁定「次元基底最多 1 款 + 同家族不同版本自动去重」。
- **显存友好**：GPU FP16 推理完毕后立即在 `finally` 块卸载回 CPU 并清空显存缓存，不与生图底模抢显存。

### 2. 毫秒级增量建库 & 跨机自适应
- **文件指纹增量更新**：基于「文件大小 + 首尾 64KB SHA256」指纹，新增 LoRA 自动编码、改名/移动零重算复用、删除自动清理（43 款复扫仅 ~0.05s）。
- **多源元数据提取**：自动读取 `.info` / `.civitai.info` / `.rgthree-info.json` / `.json` / `.safetensors` 头部与外置 `lora_notes` 中的自定义名称、触发词与画风说明。
- **分底模档案隔离**：支持为 Krea 2 / Flux / SDXL / Illustrious 等建立独立索引档案互不混用；未配置专属子目录时自动回退扫描整个 `models/loras/` 并智能排除角色/工具目录。

### 3. 在线六维视觉拆解 + C 站视觉精排兜底（可选开启）
- **多视觉模型即插即用**：内置 **DeepSeek 官方（`deepseek-flash`，默认高度思考）**、**Google Gemini 官方（`gemini-2.5-flash` / `pro`）**、**DSH / 第三方 OpenAI 兼容中转**、**硅基流动**、**智谱** 与 **本地 Ollama**；支持 **高度 / 轻度 / 关闭** 思考强度切换。
- **六维画风拆解报告**：自动从 **光影 · 色彩 · 笔触 · 画风 · 阴影 · 材质** 6 个维度拆解参考图，再结合全库 LoRA 档案与 16 宫格预览图给出精准组合与中文理由。
- **Civitai 视觉精排 Top 5**：本地覆盖不足时自动拆解纯英文画风词检索 C 站，并发拉取安全预览图并用本地 CSD 做视觉精排，给出原页、直链下载与触发词；也支持免 VLM 手输英文画风词直搜 C 站。
- **国内网络智能分流 & 实时 Token 计数**：国内模型接口默认优先直连绕过代理卡顿（失败自动回退系统代理），C 站走代理，本机 Ollama / 中转绕过系统代理；**单次高度思考全库画风 + 角色识别约 6,000～10,000 Tokens（折合人民币约 0.02 元/次左右）**，侧边栏实时展示单次与会话累计 Token 消耗（输入 / 输出 / 思考 Token 透明可控）。

### 4. 参考图角色 LoRA 识别（全主流游戏/动漫 · 本地秒挂 · 缺失直出下载链接）
- **免预览图扫角色库**：内置全主流游戏与动漫角色目录识别（星穹铁道 / 鸣潮 / 原神 / 绝区零 / 碧蓝档案 / 明日方舟 / 碧蓝航线 / NIKKE / FGO / 赛马娘 / 东方 / 宝可梦 / 主流日漫与国漫等），无需预览图，新角色放入即刻生效。
- **两阶段无偏盲认 + 多人团体/外貌核验 + 手动秒改**：先纯盲看图数清人数并客观记录每位角色的外貌特征（支持多人偶像团体/阵营组合如「妄想天使」、局部裁切与节日换装容错、不受本地文件夹数量偏见影响），再毫秒级对照本地中/英/日文与拼音文件名，并在遇到 2025/2026 新角色或换装拿不准时启用**纯文本外貌事实严格核验**（绝不硬凑误判）；与画风深度思考**双线程并发运行**，底部还支持 1 行手动输入任意角色或组合名即时重配或找链。
- **本地已有自动挂载，本地缺失直接给下载源**：命中本地直接展示角色卡片与权重滑块；未安装则按目标底模检索 Civitai 可下载角色 LoRA（带预览图与直链），并附带 **Civitai & LiblibAI（哩布）** 一键搜索直达。

### 5. 一体化提示词工坊（反推 · 编写 · 优化 · 同步画布）
- **3 种底模输出格式**：自然语言英文（Krea 2 / Flux 推荐）、中文自然语言、Danbooru 英文标签（SDXL / Illustrious）。
- **反推与双向同步**：支持 **完整反推参考图** / **仅反推画风场景（换人专用）** / **读取画布当前正面提示词** / **一键插入已选 LoRA 触发词**。
- **4 种 AI 一键优化**：**扩写优化**、**融合参考图画风**（保留你的角色剧情，移植参考图画风与光影）、**精准英译**、**精简提纯**，支持附加自定义微调指令。
- **终极一键写入画布**：点 **「🚀 全套一键写入（LoRA + 提示词）」** 即可同时更新画布上的 `Power Lora Loader (rgthree)`（自动保留滑块/控体工具 LoRA）或原生 `LoraLoader` 以及正面提示词节点。

### 6. 可选 PNG 元数据直读 + 双栖工作流节点
- **PNG 元数据还原开关**（默认关闭）：遇到 ComfyUI 原图勾选即可 100% 精准还原风格 LoRA 与原始权重，并自动过滤角色与工具 LoRA。
- **双栖节点**：除零改动工作流的左侧原生侧边栏外，同时提供 `RefStyleLoRAIndexer`（增量建库）与 `RefStyleLoRAMatcher`（识别挂载 + 输出 `MATCH_PREVIEW` 对比卡）2 个原生节点，方便批量自动化工作流。

---

## 📦 安装指南

### 方式一：Git Clone（推荐）
```bash
cd ComfyUI/custom_nodes
git clone https://github.com/xih512750-cmd/ComfyUI-RefStyleLoRA.git
cd ComfyUI-RefStyleLoRA
pip install -r requirements.txt
```

### 方式二：下载 Release ZIP 包
1. 将压缩包解压到 `ComfyUI/custom_nodes/ComfyUI-RefStyleLoRA/`。
2. 安装唯一轻量依赖（ComfyUI 整合包通常已自带 `requests`）：
   ```bash
   # Windows 整合包示例：
   ..\..\python_embeded\python.exe -m pip install -r requirements.txt
   ```
3. **重启 ComfyUI**，浏览器按 `Ctrl+F5` 强刷，左侧导航栏即可看到 **「🎨 画风识别」** 面板。

---

## ⚖️ CSD 风格编码器权重说明（自动下载 / 手动放置）

为保持 GitHub 仓库轻量，**610MB 的 CSD ViT-L/14 权重未打包进源码**：
- **自动下载（推荐）**：首次点击「🔄 扫库」或「🔍 识别」时会自动断点下载到 `ComfyUI/models/style_encoders/csd_clip_model_pytorch.safetensors`（优先 HuggingFace，国内不通自动切换 `hf-mirror.com` 镜像）。
- **手动下载放置**：也可手动下载放入：
  ```text
  ComfyUI/models/style_encoders/csd_clip_model_pytorch.safetensors
  ```
  - 官方源：`https://huggingface.co/yuxi-liu-wired/CSD/resolve/main/csd_clip_model_pytorch.safetensors`
  - 国内镜像：`https://hf-mirror.com/yuxi-liu-wired/CSD/resolve/main/csd_clip_model_pytorch.safetensors`

---

## 🚀 快速上手（3 步出图）

1. **打开侧边栏**：点击 ComfyUI 左侧栏 **「🎨 画风识别」**（调色盘图标）。
2. **首次建库**：点击右上角 **「🔄 扫库」**（如需只扫特定风格目录，可先在「⚙️ 设置」填写 `默认 LoRA 扫描子目录`）。
3. **放图识别并写入画布**：
   - 点击、拖拽或 **`Ctrl+V` 直接粘贴** 任意参考图；
   - 选择 **纯本地离线** 或 **在线：VLM 视觉终审 + C 站兜底**（可同时勾选角色识别）；
   - 点击 **「🔍 识别画风与 LoRA 配比」**，按需拖动滑块微调权重；
   - 在下方 **「✍️ 提示词工坊」** 反推或优化你的提示词 → 点击 **「🚀 全套一键写入（LoRA + 提示词）」** → 直接按 ComfyUI **▶ 运行**！

---

## 🔌 在线视觉 API 配置参考（可选）

点击侧边栏右上角 **「⚙️ 设置」** 即可配置，支持 **先点「🔌 测试连接（含识图自检）」再点「💾 安全保存」**：

| 预设服务商 | API Base URL | 推荐视觉模型 | 说明 |
| :--- | :--- | :--- | :--- |
| **DeepSeek 官方** | `https://api.deepseek.com/v1` | `deepseek-flash` | 原生支持识图与高度思考模式（国内优先直连） |
| **Google Gemini 官方** | `https://generativelanguage.googleapis.com/v1beta/openai` | `gemini-2.5-flash` / `gemini-2.5-pro` | OpenAI 兼容接口直连，支持思考强度调节 |
| **DSH / 第三方中转** | 填你的中转地址（通常以 `/v1` 结尾） | 按中转支持填写 | 兼容 OneAPI / NewAPI / 各类视觉中转 |
| **本地 Ollama** | `http://127.0.0.1:11434` | `qwen3-vl:latest` 等 | 无需 Key，完全本地免费，自动绕过系统代理 |
| **硅基流动 / 智谱** | 已预填官方地址 | `Qwen/Qwen2.5-VL-72B-Instruct` / `glm-4v-flash` | 国内优先直连 |

---

## 🔒 6 道 API 密钥安全防护（放心开源与分享工作流）

1. **源码外置隔离存储**：真实密钥绝不写入插件目录，而是保存在插件仓外的 `ComfyUI/user/default/ComfyUI-RefStyleLoRA/secrets.json`（打包插件或 `git push` 永不泄露）。
2. **环境变量最高优先**：支持通过 `REFSTYLE_VLM_API_KEY`、`REFSTYLE_VLM_API_BASE`、`REFSTYLE_VLM_MODEL`、`REFSTYLE_CIVITAI_API_KEY`、`REFSTYLE_HTTP_PROXY` 注入。
3. **节点 0 密钥输入**：工作流节点上没有任何 API Key 输入框，导出的工作流 JSON 与生成的 PNG 元数据永不携带凭证。
4. **前端零明文**：`GET /refstyle/config` 仅返回脱敏掩码（如 `sk-a****9f2c`），永不回传明文、绝不写入 `localStorage`。
5. **日志与报错脱敏**：所有异常响应自动屏蔽 `sk-*`、`AIza*`、`Bearer *` 格式密钥。
6. **本机回环防护 + 路径穿越拦截**：配置读写与测试接口默认仅允许本机（`127.0.0.1` / `::1`）访问，远程 IP 返回 `HTTP 403`（如需远程配置需显式设置环境变量 `REFSTYLE_ALLOW_REMOTE_CONFIG=1`）；预览图接口严格限制在 `models/loras/` 目录内。

---

## 📁 目录结构

```text
ComfyUI-RefStyleLoRA/
├── __init__.py              # 插件入口（节点映射 + WEB_DIRECTORY + 路由注册）
├── config.example.json      # 公开无密钥默认配置模板
├── config_manager.py        # 6 道安全外置密钥与配置管理
├── style_engine.py          # 自包含 CSD ViT-L/14 + 增量指纹建库 + 4 槽 NN-OMP + PNG 元数据解析
├── civitai_fallback.py      # 多服务商 VLM 六维拆解 / 高度思考 + Civitai 视觉精排
├── character_engine.py      # 角色 LoRA 扫描 + VLM 角色识别 + C 站 / Liblib 下载检索
├── prompt_engine.py         # 提示词工坊引擎（反推 / 扩写 / 融合参考图画风 / 翻译 / 精简）
├── server_routes.py         # ComfyUI PromptServer 异步安全 HTTP 接口（10 路由）
├── nodes.py                 # 可选双栖工作流节点（RefStyleLoRAIndexer / RefStyleLoRAMatcher）
├── web/js/refstyle_sidebar.js # ComfyUI 原生左侧边栏完整前端界面
├── requirements.txt         # 仅 requests>=2.31.0
├── pyproject.toml           # ComfyUI Registry / 插件元信息
├── LICENSE                  # MIT License
└── README.md                # 本文档
```

> **进阶技巧（自定义画风说明）**：可在插件外置用户目录 `ComfyUI/user/default/ComfyUI-RefStyleLoRA/lora_notes/<档案名>.json`（或 LoRA 同目录放 `<文件名>.note.txt`）为每款 LoRA 补充简短中文画风说明，在线 VLM 会自动结合说明进行更精准的六维推理。

---

## 📄 开源协议与署名

- 本项目基于 **MIT License** 开源。
- 原创作者：**抖音 · 歳歳念知音**（仅供学习交流，转载请注明出处）。

<!--
  EOF Provenance: e8478709cbd04b662557c67d | 5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE
-->
