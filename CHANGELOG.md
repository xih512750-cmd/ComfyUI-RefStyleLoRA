<!--
  ComfyUI-RefStyleLoRA Changelog
  Author: 抖音 · 歳歳念知音 | Build-ID: e8478709cbd04b662557c67d
-->

# 📋 更新日志（Changelog）

本文件记录 **ComfyUI-RefStyleLoRA** 每一个正式版本的核心升级内容。

---

## v1.2.0（2026-12-27）— 多底模自选体系 · NAI 画师串直出 · MOSS 适配 · 跨底模防串库

### 🎯 新增：多底模自选体系（预设全覆盖 + 自定义底模）
- **单行极简底模选择器**：侧边栏参考图下方新增一行「🎯 目标底模」下拉框，覆盖 **`Krea 2`、`MOSS-Image`、`NAI (NovelAI V4/V4.5 · 画师串)`、`Illustrious (IL)`、`NoobAI`、`Pony`、`Flux.1 D`、`SDXL 1.0`、`Z-Image / Qwen`、`SD 1.5`、`All (全部底模)`** 以及 **「自定义底模（展开手填名称，如 HiDream / Chroma / Lumina 2）」**，并自动记忆用户偏好。
- **双栖工作流节点同步支持**：`RefStyleLoRAIndexer` 新增可选 `base_model` / `custom_base_model` 输入，`RefStyleLoRAMatcher` 底模列表同步扩充并 100% 向下兼容已有工作流。

### 🛡️ 本地 LoRA 按底模精准防串库 + 图鉴作用域严格隔离
- **四源底模自动识别**：扫库与角色匹配时综合读取 sidecar（`.rgthree-info.json` / `.civitai.info` / `.info`）的 `baseModel`、`.safetensors` 头部架构字段（`ss_base_model_version` / `modelspec.architecture` / `ss_network_module` / `base_model` 等，且智能排除 `ss_vae_name` 防误判）、路径/文件名关键词与图鉴清单，自动拦截不属于当前所选底模的 LoRA，避免跨底模错挂。
- **独立底模档案隔离**：不同底模自动隔离为独立 JSON 索引缓存（`Krea 2` 保持默认档案无缝升级，其他底模自动归档为 `style_<base_id>`）。
- **图鉴联动严格限定 `Krea 2`**：`ComfyUI-Krea2-LoRA-Catalog` 的 48 款高清封面与中文说明仅在选中 `Krea 2` 时生效，绝不污染 `MOSS-Image`、`Illustrious`、`Flux`、`SDXL` 或自定义底模。

### ✨ 分底模专属输出模式与提示词工坊自动联动
- **`NAI (NovelAI V4/V4.5)` 专属画师串模式**：无需任何本地 LoRA，上传参考图即可直接输出 **NAI V4/V4.5 画师串（`artist:` / `num::...::` / `{}` 权重语法 + 每位画师分工拆解）+ 风格/光影 Danbooru 标签 + 自适应负面词建议（Undesired Content）+ 角色原生 Danbooru 标签**，支持一键复制或一键送入提示词工坊。
- **`MOSS-Image` 专属适配**：提示词工坊新增 **`MOSS 官方结构标签`（`Quality -> Score -> Meta -> Year -> Character -> Series -> @artist -> General`）** 格式；在线兜底除 C 站外自动附带 **HuggingFace / LiblibAI** 多平台直搜按钮；空库时照常输出完整六维视觉拆解。
- **提示词工坊格式随底模智能切换**：切 `Krea 2` / `Flux.1 D` / `Z-Image` 默认自然英文，切 `MOSS-Image` 默认 MOSS 结构标签，切 `NAI` 默认 NAI 画师串+标签，切 `Illustrious` / `NoobAI` / `Pony` / `SDXL` / `SD 1.5` 默认 Danbooru 标签（仍可随时手动切换）。

---

## v1.1.0（2026-12-27）— 极简在线版 · 0 权重 / 0 显存 · 自动联动兜底 · 自动更新检测

### 🚀 架构瘦身与性能升级
- **彻底移除离线 CSD 视觉模型与 610MB 权重下载**：不再依赖 `torchvision` 或本地 PyTorch 视觉编码网络，本地扫库与识别全程 **0 MB 视觉权重下载、0 显存占用**，8G 显存环境零负担。
- **纯 JSON 毫秒级增量扫库**：索引缓存改为轻量 `index_cache/<profile>.json`，新增/改名/删除 LoRA 秒速刷新。
- **默认直走最准的在线六维视觉审查**：统一以全库 `L01..LN` 清单 + 16 宫格候选拼图交由 DeepSeek 官方（`deepseek-flash` 高度思考）/ Gemini / Ollama 等视觉模型完成六维画风拆解与自然权重配比，本地覆盖不足自动走 C 站 Top 5 兜底。

### 🔗 新增：四级自动联动兜底（裸 `.safetensors` 也能认）
- 扫库按优先级自动补全封面图与中文画风说明：
  1. 同目录本地封面与 `.info` / `.civitai.info` / `.rgthree-info.json` / `.note.txt`；
  2. **自动联动同级 `ComfyUI-Krea2-LoRA-Catalog` 图鉴插件**（零硬依赖，未装自动跳过；已装时即使只放了裸 `.safetensors`，也能自动借用 48 款高清封面、中文名、触发词、分类槽位与画风说明）；
  3. sidecar 元数据封面兜底；
  4. **无封面裸文件照常收录进全库清单**，在线视觉模型仍可按文件名与内部触发词直接识别。

### ✨ 界面精简与新手体验升级
- **极简侧边栏重绘**：精简顶部与主控区，去掉离线/在线下拉与冗余参数项；主界面仅保留参考图拖放区、`识别角色` / `4槽防打架` 两个高频开关与「✨ 开始识别画风与角色」主按钮，低频参数全部收纳进 `▸ 高级选项`。
- **全入口未接 API 新手引导**：首次打开未配置 API 时顶部自动显示 `🔑 首次使用请先接入视觉 API` 引导条；点击识别、反推、扩写、融合、英译、精简任意按钮均自动弹出设置面板并聚焦 API Key 输入框。
- **新增自动检查更新提示**：打开侧边栏后台静默检测 GitHub 最新 Release（1 小时内存缓存，断网零报错）；发现新版本时在顶部优雅提示并一键直达 GitHub Release 下载页。

---

## v1.0.0（2026-12-26）— 首个正式开源版

### 🎉 核心首发能力
- **双栖一体架构**：提供零改动工作流的 ComfyUI 原生左侧边栏面板，同时保留 `RefStyleLoRAIndexer` / `RefStyleLoRAMatcher` 两个原生工作流节点。
- **在线六维画风拆解与自然配比**：支持 DeepSeek 官方（`deepseek-flash` 高度思考）、Google Gemini 官方、DSH 中转、硅基流动、智谱、本地 Ollama；从 **光影 · 色彩 · 笔触 · 画风 · 阴影 · 材质** 六维拆解，按 4 槽防打架输出自然权重，并支持 C 站 Top 5 兜底推荐。
- **全主流游戏 / 日漫 / 国漫角色识别**：覆盖星穹铁道、鸣潮、原神、绝区零、碧蓝档案、明日方舟、NIKKE、FGO 及主流日漫国漫；两阶段无偏盲认 + 多人组合/阵营识别（如绝区零「妄想天使」）+ 客观外貌核验 + 1 秒手动换人；本地已有直接挂载，本地缺失直出 Civitai 预览直链与 LiblibAI 搜索。
- **一体化提示词工坊与全套一键写入画布**：支持完整反推、仅反推画风、读画布、插入触发词、扩写、融合参考图画风、英译、精简；一键同步写入 `Power Lora Loader (rgthree)`（自动保留角色与工具滑块）与画布正面提示词节点。
- **6 道 API 密钥安全隔离与 Token 实时统计**：外置 `secrets.json` 存储、环境变量最高优先、节点 0 密钥输入框、前端脱敏掩码、异常日志脱敏、本机回环防护；侧边栏实时统计单次与累计 Token 消耗。
