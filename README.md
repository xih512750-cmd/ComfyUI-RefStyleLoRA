<!--
  ComfyUI-RefStyleLoRA Provenance Signature
  Author: 抖音 · 歳歳念知音
  Notice: 仅供学习交流，转载请注明出处
  Build-ID: e8478709cbd04b662557c67d
  Sig-B64: 5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE
-->

# 🎨 ComfyUI-RefStyleLoRA

> **零权重下载 · 零显存占用 · 多底模自选 ComfyUI 极简参考图工作台**：支持 **Krea 2 / MOSS-Image / NAI (NovelAI V4/V4.5) / Illustrious / NoobAI / Pony / Flux / SDXL / Z-Image / 自定义底模** · 在线六维视觉画风审查 · NAI 画师串直出 · 跨底模防串库 · 全主流角色识别找链 · 一体化提示词工坊 · **全套一键写入当前画布**。

[![ComfyUI](https://img.shields.io/badge/ComfyUI-%3E%3D0.3.0-blue)](https://github.com/comfyanonymous/ComfyUI)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Multi-Base](https://img.shields.io/badge/Base%20Models-Krea2%20%7C%20MOSS%20%7C%20NAI%20%7C%20IL%20%7C%20Flux%20%7C%20SDXL-purple)]()
[![Zero Local Weights](https://img.shields.io/badge/Vision%20Weights-0%20MB%20%2F%200%20VRAM-brightgreen)]()
[![Deps](https://img.shields.io/badge/Extra%20Deps-requests%20only-brightgreen)]()

---

## ✨ 核心特性（v1.2 多底模极简在线版）

### 1. 多底模自选体系 · 跨底模防串库 · NAI 画师串直出
- **11 大主流底模预设 + 自定义底模**：侧边栏参考图下方一行「🎯 目标底模」即可自由切换 **`Krea 2`、`MOSS-Image`、`NAI (NovelAI V4/V4.5)`、`Illustrious`、`NoobAI`、`Pony`、`Flux.1 D`、`SDXL 1.0`、`Z-Image / Qwen`、`SD 1.5`、`All`** 或手填任意自定义底模（如 `HiDream` / `Chroma` / `Lumina 2`）。
- **智能防串库隔离**：结合 `.safetensors` 头部元数据（`ss_base_model_version` / `modelspec.architecture` 等）、sidecar `baseModel` 与路径关键词自动识别底模并分档案缓存，杜绝跨底模错挂；`ComfyUI-Krea2-LoRA-Catalog` 图鉴联动严格仅在 `Krea 2` 下生效。
- **分底模专属输出与提示词工坊自动联动**：
  - **`NAI (NovelAI V4/V4.5)`**：免本地 LoRA，直接输出 **NAI 画师串（`artist:` / `num::...::` / `{}` 语法）+ Danbooru 风格标签 + 自适应负面词 + 角色原生标签**，一键复制或送入工坊；
  - **`MOSS-Image`**：支持本地 MOSS LoRA 匹配 + **MOSS 官方结构标签**（`Quality -> Score -> Meta -> Year -> Character -> Series -> @artist -> General`）+ **HuggingFace / LiblibAI / Civitai** 多平台搜链；
  - **`Krea 2` / `Flux.1 D` / `Z-Image`**：自动切自然英文提示词；**`Illustrious` / `NoobAI` / `Pony` / `SDXL` / `SD 1.5`**：自动切 Danbooru 标签并按对应底模精准过滤 C 站检索。

### 2. 零本地视觉模型 · 0 MB 下载 · 0 显存占用
- **彻底免装本地视觉权重**：不再需要下载 610MB 的 CSD 编码器，不加载任何本地 PyTorch 视觉网络，**扫描与识别全程 0 显存占用**，8G 显存环境零压力。
- **毫秒级增量扫库**：基于文件指纹（大小 + 首尾 64KB SHA256）建立纯 JSON 索引，新增/改名/删除 LoRA 秒级刷新。

### 3. 在线六维视觉画风审查（最高准确度）
- **多视觉模型即插即用**：默认推荐 **DeepSeek 官方（`deepseek-flash`，高度思考模式）**，同时内置 **Google Gemini 官方（`gemini-2.5-flash` / `pro`）**、**DSH / 第三方 OpenAI 兼容中转**、**硅基流动**、**智谱** 与 **本地 Ollama**。
- **六维美术拆解 + 自然配比**：将参考图与本地 16 宫格候选拼图 + 全库 `L01..LN` 清单交由视觉模型统一审查，从 **光影 · 色彩 · 笔触 · 画风 · 阴影 · 材质** 6 个维度拆解后，只挑高匹配项并给出自然实用的权重（默认 `4槽防打架`、上限不凑数不拉满）。
- **低成本高透明**：国内模型默认优先直连绕过代理卡顿，单次高度思考画风 + 角色识别约 **0.02 元人民币左右**，侧边栏实时统计单次与累计 Token 消耗。
- **C 站 / 多平台自动补货兜底**：当本地画风库覆盖不足或本地暂无该底模 LoRA 时，照常输出完整六维画风拆解，并自动检索 Civitai Top 5（MOSS / Z-Image / 自定义底模同步提供 HuggingFace 与 LiblibAI 搜链）。

### 4. 四级自动联动兜底（裸 `.safetensors` 也能认！）
扫描本地 `ComfyUI/models/loras/` 时按以下顺序自动补全封面图与中文画风说明：
1. **同目录原生文件**：自动读取同名 `.preview.png/.jpg/.webp`、`.info`、`.civitai.info`、`.rgthree-info.json`、`.note.txt` 与内嵌缩略图；
2. **自动联动图鉴插件（仅 `Krea 2` 生效 · 零硬依赖）**：若选中 `Krea 2` 且同级安装了 `ComfyUI-Krea2-LoRA-Catalog`，自动借用其 48 张高清封面、中文名称、触发词、分类槽位与画风说明——哪怕只下了裸 `.safetensors` 丢在任意目录也能完整识别（未装图鉴或切换其他底模时静默跳过）；
3. **元数据封面兜底**：支持从 `.rgthree-info.json` / `.civitai.info` 读取封面元信息；
4. **裸文件直接收录**：即使完全没有任何预览图与说明，也会照常收录进全库清单交由在线视觉模型按名称与内部触发词识别，绝不白白跳过。

### 5. 全主流角色识别（多人组合 + 1 秒换人 + NAI 标签 / 缺失找链）
- 覆盖崩铁、鸣潮、原神、绝区零、碧蓝档案、明日方舟、NIKKE、FGO 及主流日漫与国漫，**无需角色预览图**。
- 两阶段无偏盲认（先数清人数与客观外貌，支持多人组合/阵营与节日换装容错）+ 纯文本客观外貌核验（绝不硬凑误判），与画风审查**双线程并发运行**；按当前底模过滤本地角色防串库，NAI 模式直接输出角色 Danbooru 标签，其他底模本地已有直接挂载、缺失直出 **Civitai 预览直链 + HuggingFace / LiblibAI 搜索直达**；底部支持 1 行手动输入角色/组合名秒换。

### 6. 一体化提示词工坊 + 极简侧边栏 + 免限流自动更新提示
- 支持 **反推全图 / 仅反推画风（换人专用）**、**读取画布提示词**、**一键插入触发词/画师串**、**扩写 / 融合参考图画风 / 精准英译 / 精简**，内置 **自然英文 / 中文自然语言 / MOSS 结构标签 / NAI 画师串+标签 / Danbooru 标签** 5 种格式并随底模自动切换。
- 点击 **「🚀 全套一键写入（LoRA + 提示词）」** 即可同步更新 `Power Lora Loader (rgthree)`（自动关闭旧风格、保留角色与工具滑块）或原生 `LoraLoader` 以及画布正面提示词框。
- **新手友好引导 + 自动检查更新**：未配置 API 时顶部自动提示并点击任意 AI 按钮一键弹出设置框；后台采用免限流通道静默检测 GitHub 最新 Release（也可点击标题栏版本号手动检查），有新版本时顶部温和提示并附下载直链。
- 保留 2 个可选双栖节点：`RefStyleLoRAIndexer` 与 `RefStyleLoRAMatcher`（节点 0 密钥输入）。

---

## 📦 安装与 3 步上手

### 安装方式
```bash
cd ComfyUI/custom_nodes
git clone https://github.com/xih512750-cmd/ComfyUI-RefStyleLoRA.git
cd ComfyUI-RefStyleLoRA
pip install -r requirements.txt
```
> 或直接下载 Release ZIP 解压到 `ComfyUI/custom_nodes/ComfyUI-RefStyleLoRA/`，**重启 ComfyUI** 并按 `Ctrl+F5` 刷新浏览器。

### 3 步出图
1. 点左侧栏 **「🎨 画风识别」** → 右上角 **「⚙️ 设置」** 填入你的 DeepSeek / Gemini / Ollama 视觉 API Key → 点 **「🔌 测试识图」** → **「💾 安全保存」**。
2. 点击 / 拖入 / **`Ctrl+V` 粘贴** 任意参考图 → 点 **「✨ 开始识别画风与角色」**（首次会自动秒扫本地 LoRA 库）。
3. 在下方 **「✍️ 提示词工坊」** 反推或优化提示词 → 点 **「🚀 全套一键写入（LoRA + 提示词）」** → 运行生图！

---

## 🔒 6 道 API 密钥安全防护

1. **源码外置隔离**：真实密钥保存在插件仓外的 `ComfyUI/user/default/ComfyUI-RefStyleLoRA/secrets.json`。
2. **环境变量最高优先**：支持 `REFSTYLE_VLM_API_KEY`、`REFSTYLE_VLM_API_BASE`、`REFSTYLE_VLM_MODEL`、`REFSTYLE_CIVITAI_API_KEY`、`REFSTYLE_HTTP_PROXY`。
3. **节点 0 密钥输入**：工作流 JSON 与生成的 PNG 元数据永不携带密钥。
4. **前端零明文**：`GET /refstyle/config` 仅返回脱敏掩码，绝不写入 `localStorage`。
5. **异常日志脱敏**：自动屏蔽 `sk-*`、`AIza*`、`Bearer *` 格式密钥。
6. **本机回环防护 + 白名单预览**：配置读写默认仅允许 `127.0.0.1` / `::1`（远程返回 `403`）；预览图接口严格限定在 `models/loras/` 与图鉴插件预览白名单目录内。

---

## 📋 版本升级列表（完整记录见 [CHANGELOG.md](CHANGELOG.md)）

### `v1.2.0`（2026-12-27）— 多底模自选体系 · NAI 画师串直出 · MOSS 适配 · 跨底模防串库
- **多底模自选**：参考图下方新增一行「🎯 目标底模」下拉框，覆盖 `Krea 2` / `MOSS-Image` / `NAI (NovelAI V4/V4.5)` / `Illustrious` / `NoobAI` / `Pony` / `Flux.1 D` / `SDXL 1.0` / `Z-Image / Qwen` / `SD 1.5` / `All` + 自定义手填底模。
- **跨底模防串库**：结合 `.safetensors` 头部架构、sidecar `baseModel` 与目录关键词分底模独立建库防串库；`ComfyUI-Krea2-LoRA-Catalog` 图鉴联动严格限定仅 `Krea 2` 生效。
- **NAI 专属画师串模式**：免本地 LoRA 直接输出 NAI V4/V4.5 画师串（`artist:` / `::` / `{}` 权重语法）+ Danbooru 风格标签 + 自适应负面词 + 角色原生标签，支持一键复制与送入工坊。
- **MOSS & 多底模提示词工坊联动**：新增 `MOSS 结构标签` 与 `NAI 画师串+标签` 格式并随底模自动切换；MOSS / Z-Image / 自定义底模在线兜底同步提供 HuggingFace + LiblibAI + Civitai 直链。

### `v1.1.0`（2026-12-27）— 极简在线版 · 0 权重 / 0 显存 · 自动联动 · 更新检测
- **架构瘦身**：彻底移除离线 CSD 视觉模型与 610MB 权重下载（0 显存占用、纯 JSON 毫秒级扫库），默认直走最准的在线六维视觉审查。
- **四级自动联动兜底**：本地无封面裸 `.safetensors` 可自动借用同级 `ComfyUI-Krea2-LoRA-Catalog` 图鉴插件的 48 款高清封面与中文说明，未装图鉴的裸文件也照常收录进全库清单。
- **极简 UI + 全入口 API 引导**：精简侧边栏主界面，未接 API 时顶部常驻简洁引导，点任意 AI 按钮自动弹设置框并聚焦密钥输入。
- **自动升级提醒**：内置后台静默 GitHub Release 版本比对（`/refstyle/check_update`），有新版自动在顶部提示升级直链。

### `v1.0.0`（2026-12-26）— 首个正式开源版
- 上线 ComfyUI 原生侧边栏面板 + 双栖工作流节点（`RefStyleLoRAIndexer` / `RefStyleLoRAMatcher`）。
- 支持 DeepSeek / Gemini / Ollama 等多视觉模型六维拆解、4 槽防打架、C 站 Top 5 推荐、全主流游戏/动漫角色（含多人组合）识别与找链、一体化提示词工坊、全套一键写入画布、6 道 API 密钥安全隔离与实时 Token 统计。

---

## 📄 开源协议与署名

- 本项目基于 **MIT License** 开源。
- 原创作者：**抖音 · 歳歳念知音**（仅供学习交流，转载请注明出处）。

<!--
  EOF Provenance: e8478709cbd04b662557c67d | 5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE
-->
