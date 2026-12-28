# ComfyUI-RefStyleLoRA 最小示例工作流（拖入即测 · 零额外插件依赖）

本目录提供 2 套**纯 ComfyUI 原生节点**最小可运行框架，方便首次安装插件后立刻拖入画布测试「一键写入 LoRA + 提示词 + 画幅」：

1. **`01_Krea2_Minimal_RefStyle.json`** — **Krea 2 极速版**
   - 拖入 ComfyUI 后，在左侧节点 1/2/3 选择你本机已下载的 Krea 2 UNET、Qwen3-VL CLIP（`type=krea2`）与 VAE；
   - 打开左侧 **「🎨 画风识别」** 侧边栏（零 API 也能直接点 **「🏛️ 走廊」** 选 72 套大片 + 136 位内置角色），点击一键写入即可运行。
2. **`02_Illustrious_SDXL_Minimal_RefStyle.json`** — **Illustrious / NoobAI / SDXL 极速版**
   - 拖入 ComfyUI 后，在节点 1 选择你本机的 Illustrious / NoobAI / SDXL Checkpoint，在侧边栏「🎯 目标底模」切换到对应底模即可开跑。

> 💡 **多款 LoRA 叠加提示**：示例框架使用 ComfyUI 原生单槽 `LoraLoader` 以保证零额外依赖；如需同时叠加 2–8 款画风/角色 LoRA，可将节点替换为 `Power Lora Loader (rgthree)` 或 `Krea2MultiLoraLoader`，侧边栏均已原生自动适配。
