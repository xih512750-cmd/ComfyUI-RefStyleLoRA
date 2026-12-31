"""
Online Visual Style Review (6-Dimension Breakdown), Multi-Provider VLM Client
& Civitai Fallback Search for ComfyUI-RefStyleLoRA.

Features:
1. Pure `requests` multimodal VLM client supporting:
   - OpenAI-compatible Chat Completions (DeepSeek `deepseek-flash`, Google Gemini Official,
     DSH / third-party relays, SiliconFlow, Zhipu, custom)
   - Native Ollama `/api/chat` (local Qwen3-VL / LLaVA without API key)
   - Direct-first routing for domestic CN APIs; proxy bypass for localhost/Ollama;
     never logs or leaks plaintext API keys.
2. Online-First Visual Review (`hybrid_rerank_local_with_vlm`):
   - Sends Reference Image + Stratified Local Top-16 Contact Sheet (when previews exist)
     + Full Local Catalog (`L01..LN`, including catalog-linked & bare LoRAs) to VLM for
     6-dimension breakdown (光影 · 色彩 · 笔触 · 画风 · 阴影 · 材质) & natural weight calibration.
   - Automatically searches Civitai REST API (strictly omitting `page` when `query` is used)
     when local coverage is insufficient or local library is empty, ranking candidates by
     pure-PIL palette harmony + popularity (0 local vision model weights, 0 VRAM).
"""

from __future__ import annotations

import base64
import contextvars
import io
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
import urllib.parse

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageOps

try:
    from . import config_manager, style_engine
except ImportError:
    import config_manager  # type: ignore
    import style_engine  # type: ignore

CIVITAI_MODELS_API = "https://civitai.com/api/v1/models"
_BUILD_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
_BUILD_PROVENANCE_ID = "e8478709cbd04b662557c67d"
CIVITAI_BASE_MODELS = list(config_manager.BASE_MODEL_NODE_CHOICES)

_HTTP_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ComfyUI-RefStyleLoRA/1.2"

_EXTRACT_STYLE_PROMPT = """你是顶级 AI 绘画美术总监与 Civitai 风格 LoRA 检索专家。
请深度分析这张参考图的画面渲染风格（严格忽略人物身份、性别、发色、服装、道具和具体内容，只看画风、光影、色彩、笔触、阴影、媒介与镜头质感），输出六维中文拆解以及用于 Civitai / HuggingFace / LiblibAI 检索该画风 LoRA 的精准英文关键词。

关键词提取铁律（避免搜出 3D/CGI/欧美游戏噪点）：
1. 切忌单独输出过于宽泛的词（如裸写 `cinematic`、`digital painting`、`art` 会拉出大量无关 3D CGI / 守望先锋风格）；
2. 请优先给出在 Civitai 真正对应画风 LoRA 的高区分度短语：
   - 若画面是「2D 动漫角色自然融入真实实拍照片/35mm 实景背景」，**必须包含** `"anime in real"` 或 `"real background"`；
   - 若画面有明显广角/鱼眼透视畸变，包含 `"fisheye"`；
   - 若偏日系胶片晕染/柔光/逆光，包含 `"film bloom"`、`"anime lighting"`、`"chiaroscuro"`；
   - 若偏铅笔草图/厚涂/水彩/赛璐璐平涂，包含 `"anime sketch"`、`"impasto"`、`"watercolor"`、`"flat cel"`、`"anime lineart"` 等具体技法词；
   - 若高度神似某位知名二次元画师气质（如米山舞 / Rella / ask / loundraw 等），可在 `specific_terms` 里写画师名或精准流派词。

请只返回合法 JSON（不要输出多余解释）：
{
  "analysis": {
    "lighting": "一句话精准总结光影特征",
    "color": "一句话精准总结色彩与饱和度特征",
    "brushwork": "一句话精准总结线稿与笔触技法",
    "style": "一句话精准总结核心画风与画师气质",
    "shadows": "一句话精准总结阴影软硬与明暗对比",
    "texture": "一句话精准总结材质反光与画质质感"
  },
  "broad_tags": ["high-signal 1-3 word Civitai style tag", "high-signal 1-3 word Civitai style tag"],
  "specific_terms": ["specific style/medium/artist keyword", "specific lighting/rendering keyword"],
  "style_prompt": "concise comma-separated English style tags describing ONLY rendering style, brushwork, and lighting (max 28 words)"
}"""

_CIVITAI_VISUAL_RANK_PROMPT = """你是顶级 AI 绘画美术总监与 ComfyUI 风格 LoRA 精选评委。
请对照【图1：目标参考图】与【图2：C 站候选风格 LoRA 预览拼图（每格左上角标注 C1..C{cand_count}）】，结合下方候选信息与用户当前本地已匹配的 LoRA 清单，完成「视觉去噪 + Top {top_k} 排名榜单 + 是否替换原有 LoRA 终审」。

【用户当前本地已匹配的风格 LoRA】：
{local_section}

【C 站候选风格 LoRA 清单（C1..C{cand_count}）】：
{cand_list}

请严格遵守以下 4 条评审铁律：
1. **严格视觉去噪（淘汰不搭噪点）**：
   - 若【图1 参考图】是 2D 日系动漫/二次元插画（含 2D 角色融入实景破壁），**直接淘汰**明显偏 3D CGI、欧美写实游戏（如 Overwatch / Blizzard CGI / 3D render）、纯写实真人摄影、或与参考图画风/媒介完全不符的候选（写入 `dropped`，绝不放进 `ranking`）！
   - 若【图1 参考图】是 2D 动漫融入真实实拍照片（Anime in Real），优先高分保留同类实拍破壁/日系线稿/自然光影类。
2. **输出真实排名榜单（`ranking`，按 `fit_score` 从高到低，最多 {top_k} 款）**：
   - `id`：候选编号 `"C1"`..`"C{cand_count}"`；
   - `fit_score`：`0–100` 真实视觉画风契合分（结合画风、线稿、笔触、光影与媒介，而非只看色温）；
   - `recommended_weight`：`0.25–0.85` 实用建议权重；
   - `fit_reason`：26 字以内精准中文说明为何排名在此。
3. **明确决定「替换哪款原有本地 LoRA｜补缺新增｜暂不更换」（宁缺毋滥，没更好的就坚决不换！）**：
   - `replacement_action` 必须为 `"replace"` / `"add"` / `"keep"` 之一：
     - `"replace"`：**仅当**上方存在本地已匹配 LoRA（`L1..LM`），且这款 C 站候选在同槽位/同职责上**肉眼明显胜过**其中某一款时才允许使用！必须填准确的 `replace_local_id`（如 `"L2"`）和 `replace_reason`（说明替换哪款及胜在哪里）；
     - `"add"`：当本地库为空（0 款），或这款 C 站候选补齐了当前本地配方缺失的关键维度（如缺破壁媒介、缺光影氛围），**不需要撤掉原有本地 LoRA** 时使用；
     - `"keep"`：**没有明显更好的就坚决不换！** 若现有本地配方已经够贴合，或该候选仅勉强沾边、不值得替换原有 LoRA，必须填 `"keep"` 并说明「暂不建议更换 / 仅作备选」。
   - **特别注意**：若上方显示本地 0 款，则 `replacement_action` **绝不可填 `"replace"`**，只能填 `"add"` 或 `"keep"`。
4. 输出 `overall_verdict`（一句话明确给出最终决策结论，例如：“建议用 #1《xxx》替换原本地《yyy》” 或 “当前本地配方已足够契合，本次 C 站榜单暂无更优替代项，建议保持不换” 或 “本地暂无风格 LoRA，建议优先安装榜单 #1–#2 补缺”）。

请只返回合法 JSON（不要输出多余解释）：
{{
  "overall_verdict": "一句话总览决策结论",
  "dropped": [
    {{"id": "C3", "reason": "3D CGI 风格，与 2D 动漫参考图媒介不符"}}
  ],
  "ranking": [
    {{
      "id": "C1",
      "fit_score": 88,
      "recommended_weight": 0.65,
      "fit_reason": "笔触与逆光氛围高度贴合参考图",
      "replacement_action": "replace",
      "replace_local_id": "L2",
      "replace_reason": "比原 L2 更贴近参考图的通透胶片逆光质感"
    }}
  ]
}}"""

_NAI_STYLE_RECIPE_PROMPT = """你是顶级 NovelAI V4 / V4.5（NAI）画师串调教大师与 Danbooru 视觉风格分析师。
用户选择了「NAI (NovelAI V4/V4.5) 专属模式」（无需本地 LoRA，直接通过 NAI 画师串与 Danbooru 标签还原画风）。

请深度观察这张参考图的渲染画风（严格忽略角色身份、发色、服装与具体剧情，只看线稿、笔触、上色、光影、阴影、色彩与材质），完成以下两步：
第一步：输出 **六维中文画风拆解**（`lighting` / `color` / `brushwork` / `style` / `shadows` / `texture`）。
第二步：给出可直接粘贴进 NovelAI V4 / V4.5 的 **专属画师串与标签配方**：
  - `artist_string`：挑选 2～5 位在 Danbooru / NovelAI V4/V4.5 中真正知名且画风最贴近的画师，使用标准 NAI V4/V4.5 语法混合配比：
    - 标准格式：`artist:<danbooru画师名>`，可配合权重语法如 `1.2::artist:rella::`、`0.8::artist:ask (askzy)::`、`{artist:loundraw}`、`[artist:xxx]`；
    - 切勿瞎编不存在的画师名，也不要堆超过 5 位画师导致画面冲突。
  - `artist_breakdown`：列出每位入选画师的 `artist`、`syntax`（含权重）、`role`（简短中文说明负责哪个维度，如“主画风·通透光影”）。
  - `style_tags`：逗号分隔的 NAI V4/V4.5 画风/画质/光影/色调/阴影 Danbooru 英文标签（如 `very aesthetic, masterpiece, no text, anime coloring, backlighting, soft lighting, chromatic aberration, ...`，严禁包含具体人物发色、性别或服装）。
  - `negative_tags`：适配该图的 NAI V4/V4.5 负面词（Undesired Content，默认含 `nsfw, lowres, artistic error, worst quality, bad quality, jpeg artifacts, very displeasing, scan artifacts`，若参考图本身需要胶片颗粒或色散则不要把 `film grain` / `chromatic aberration` 放进负面词）。
  - `full_positive_recipe`：合并后的「画师串 + 画风标签」完整可直接粘贴正面风格串。

请只返回合法 JSON（不要输出其他解释文字）：
{
  "analysis": {
    "lighting": "一句话精准总结光影特征",
    "color": "一句话精准总结色彩与饱和度特征",
    "brushwork": "一句话精准总结线稿与笔触技法",
    "style": "一句话精准总结核心画风与画师气质",
    "shadows": "一句话精准总结阴影软硬与明暗对比",
    "texture": "一句话精准总结材质反光与画质质感"
  },
  "artist_string": "1.15::artist:rella::, 0.85::artist:ask (askzy)::, {artist:loundraw}",
  "artist_breakdown": [
    {"artist": "rella", "syntax": "1.15::artist:rella::", "role": "主画风·神圣星光与宝石琉璃质感"}
  ],
  "style_tags": "very aesthetic, masterpiece, no text, backlighting, soft lighting, luminous, delicate lineart",
  "negative_tags": "nsfw, lowres, artistic error, worst quality, bad quality, jpeg artifacts, very displeasing, scan artifacts",
  "full_positive_recipe": "1.15::artist:rella::, 0.85::artist:ask (askzy)::, {artist:loundraw}, very aesthetic, masterpiece, no text, backlighting, soft lighting, luminous, delicate lineart"
}"""

_STAGE1_SHORTLIST_PROMPT = """你是顶级 AI 绘画美术总监与风格 LoRA 语义初筛专家。
请观察【图1：目标参考图全图】和【图2：目标参考图局部高清笔触/线稿特写】（严格忽略角色身份、发色与服装，只看线稿粗细、笔触质感、上色技法、光影类型、阴影对比与画风气质），再通读下方完整的【本地风格 LoRA 全库清单（共 {num_catalog} 款，编号 L01..L{num_catalog:02d}）】。

你的任务是「宽进严选的语义海选」：
- 从全库 `L01..L{num_catalog:02d}` 中，仅凭「笔触、线稿、画风、光影、阴影、材质、跨次元实景融合、特殊镜头」的语义匹配度，挑出**最值得进入下一步高清大图复核的最多 {shortlist_max} 款候选**（优先覆盖：特种跨次元/实拍融合或主画风/画师 3–5 款 + 光影胶片 2–3 款 + 次元基底/画质增强 1–2 款）。
- **核心特种特征绝不漏选**：若参考图呈现「二次元角色融入真实实拍摄影环境（Anime in Real / 破壁实景）」、「广角鱼眼镜头」、「黑白/淡彩铅笔草图」、「水彩墨线」、「暗黑哥特/明暗对照」等鲜明核心特征，**必须第一时间将本地库中对应的特种 LoRA（例如 `Anime in Real` / `in_real` / `Fisheye` 等）选入候选清单首位**！
- **切勿被颜色主调局限**：只要某款 LoRA 的线稿、笔触、画师气质或光影机制高度契合，就必须入选，不要因为猜测它封面色调不同而漏掉！
- 同一 LoRA 的不同版本只选 1 个。

【本地风格 LoRA 全库清单】：
{cand_list}

请只返回合法 JSON（不要输出解释文字）：
{{
  "style_cue": "用 30 字内高度浓缩参考图的核心线稿、笔触、光影与画风特征",
  "shortlist": ["L01", "L05", "L12"]
}}"""

_HYBRID_RERANK_PROMPT = """你是顶级 AI 绘画美术总监与 ComfyUI 风格 LoRA 配方专家。
请像专业画师拆解参考图一样，深度观察【图1：目标参考图全图】、【图2：参考图局部高清笔触/线稿特写】{sheet_clause}以及下方完整的【本地风格 LoRA 全库清单（共 {num_catalog} 款，编号 L01..L{num_catalog:02d}）】完成分析与 LoRA 终审匹配。

{extra_grounding_block}

请严格按以下两步完成：
第一步：**六维画风拆解 + 冲突流派排斥**（完全忽略角色身份、性别、服装与道具，结合【图1 全图】、【图2 特写】与上方客观物理指纹只看画面渲染本身）：
  1. `lighting`（光影）：主光源、逆光/轮廓光、高光溢散/胶片晕染(halation)、极光虹彩色散、丁达尔/霓虹光效等；
  2. `color`（色彩）：色相主调、饱和度、冷暖撞色、明暗通透度与整体色调氛围；
  3. `brushwork`（笔触）：对照【图2 特写】与物理指纹看清线稿粗细锐度、平涂赛璐璐/轻厚涂/刮刀油画/水彩晕染等绘画技法；
  4. `style`（风格与画风）：二次元/2.5D/复古漫画/商业插画流派，以及最接近的知名画师审美特征；
  5. `shadows`（阴影）：硬边赛璐璐阴影/柔和过渡/强明暗对照(chiaroscuro)、暗部冷暖与层次深度；
  6. `texture`（材质与质感）：对照【图2 特写】观察湿润水光、金属玻璃折射、复古胶片颗粒、画质精修完成度；
  7. `anti_styles`（绝对冲突、必须排斥的画风标签数组，从 `["heavy_impasto","flat_cel","sketch_pencil","3d_cgi","watercolor","dark_gothic","vintage_grain","chibi","pixel_art"]` 中只挑真正与参考图互相抵消的项，避免平涂混入重厚涂或彩色混入素描）。

第二步：**高清复核 + 全库逐项终审（推荐适合就行，不凑数、不拉满）**：
  - **高清大图核验与防封面偏见并重**：标有 `[高清图x·基准]` 的候选是同构图同种子标准样图，可直接横向对比笔触/光影；标有 `[高清图x·多图]` 的是多示例对比条；普通封面则请结合「LoRA 名称、效果说明、训练词与高清预览图」综合对照 6 个维度判断！若上方给出相似历史实战标准答案，可参考其真实权重与叠层思路，但仍以当前参考图视觉为准。
  - 从全库 `L01`～`L{num_catalog:02d}` 中**只选出真正高匹配度、契合上述 6 个维度**的 LoRA（上限 {max_loras} 款，**通常选 2～5 款最精准的即可，绝不要硬凑满 {max_loras} 款**；未标 `[高清图x]` 但名称/说明极契合的也可入选）。
  - **自由按需搭配（不做人为槽位互斥）**：完全按参考图真实的 6 维视觉渲染特征自由组合互补 LoRA，可按需叠搭多款互补画师、多款互补光影/胶片或跨次元媒介，权重均衡分配（如 `0.20–0.55`），绝不因分类标签相同而漏选真正契合的 LoRA。
  - **核心特种特征绝不漏选**：若参考图呈现「2D 动漫角色置身真实实拍背景/35mm摄影实景（如 `Anime in Real` / `in_real`）」或「广角鱼眼畸变/强前景透视（如 `Fisheye`）」，只要本地库有对应特种 LoRA，务必首要入选并可与平涂线稿、画师与光影 LoRA 自由叠加。
  - 避免无意义堆砌泛用画质增强器而忽略真正对应的画师与光影/胶片层。
  - 同一 LoRA 的不同版本（如 v1.1 与 v1.3）只选 1 个。
  - 给出**自然实用的权重**：主画风约 `0.40–0.80`，辅助画师/光影/阴影/胶片约 `0.20–0.55`，画质增强约 `0.35–0.95`；单款 `<= {max_single}`，总和 `<= {max_total}`（**这两个数值只是宽松安全封顶，推荐适合就行，绝不要刻意把权重拉满到 {max_total}！**）。
  - 评估本地覆盖度 `local_coverage`（0–100，若本地缺失核心画风则设 `need_civitai: true` 并在 `missing_aspects` 中用 25 字内简述缺失的画风/笔触/光影要素，完整覆盖则留空字符串 `""`），并输出纯英文画风检索词。

【本地风格 LoRA 全库清单（JSON 中的 id 必须使用最左侧的 Lxx）】：
{cand_list}

请只返回合法 JSON（不要输出其他解释文字）：
{{
  "analysis": {{
    "lighting": "一句话精准总结光影特征",
    "color": "一句话精准总结色彩与饱和度特征",
    "brushwork": "一句话精准总结线稿与笔触技法",
    "style": "一句话精准总结核心画风与画师气质",
    "shadows": "一句话精准总结阴影软硬与明暗对比",
    "texture": "一句话精准总结材质反光与画质质感"
  }},
  "anti_styles": ["heavy_impasto"],
  "local_coverage": 85,
  "need_civitai": false,
  "missing_aspects": "",
  "selected": [
    {{"id": "L07", "weight": 0.55, "reason": "简短中文理由（对应哪个维度）"}}
  ],
  "broad_tags": ["term1", "term2"],
  "specific_terms": ["term3", "term4"],
  "style_prompt": "concise English pure style tags"
}}"""

_STAGE3_HD_TIEBREAK_PROMPT = """你是顶级 AI 绘画美术总监，现在进入【超清精审 · Top {top_n} 1v1 极高清决胜复核】。
【图1】为目标参考图全图，【图2】为目标参考图 48% 高清笔触特写，随后【图3..图{last_img_idx}】依次为初审选出的 {top_n} 款核心候选 LoRA 的独立 512px 极高清样图（编号分别为 T1..T{top_n}）。

请逐张放大切片对比笔触、线稿粗细、阴影硬度和光影质感，做最终精准微调：
- 若某款候选在极高清下明显比想象中更契合，可微调权重（0.25–0.85）；
- 若某款候选在极高清下暴露出线稿粗细或渲染媒介不搭，请果断将其 `keep` 设为 `false` 剔除；
- 不要凭空捏造列表外的新编号。

【当前待决胜候选清单】：
{top_list}

请只返回合法 JSON：
{{
  "verdict": "一句话说明极高清决胜的微调结论",
  "adjustments": [
    {{"id": "T1", "keep": true, "weight": 0.60, "reason": "极高清核验笔触与线稿完全契合"}}
  ]
}}"""

_ANTI_STYLE_CONFLICT_MAP: Dict[str, Tuple[str, ...]] = {
    "heavy_impasto": ("impasto", "厚涂", "刮刀", "oil painting", "油画"),
    "flat_cel": ("flat cel", "纯平涂", "极简平涂", "cel-shaded"),
    "sketch_pencil": ("sketch", "素描", "铅笔", "manga_sketch", "黑白草图", "charcoal"),
    "3d_cgi": ("3d render", "cgi", "unreal", "blender 3d"),
    "watercolor": ("watercolor", "水彩", "水墨晕染"),
    "dark_gothic": ("dark gothic", "暗黑哥特", "horror"),
    "vintage_grain": ("vhs", "crt", "retro 80s", "复古噪点"),
    "chibi": ("chibi", "q版", "super-deformed"),
    "pixel_art": ("pixel art", "像素"),
}


def _matches_anti_style(cand: Dict[str, Any], anti_styles: Sequence[str]) -> Optional[str]:
    """Return conflicting anti_style tag if candidate clearly belongs to a rejected conflicting style."""
    if not anti_styles:
        return None
    slot = str(cand.get("slot") or "")
    # Never block subtle enhancer_fx or special hybrid/lens mediums like in_real / fisheye
    hay = f"{cand.get('filename', '')} {cand.get('display_name', '')} {cand.get('style_note', '')}".lower()
    if slot == "enhancer_fx" or any(k in hay for k in ("in_real", "in real", "融入真实", "fisheye", "鱼眼")):
        return None
    for tag in anti_styles:
        t = str(tag or "").strip().lower()
        kws = _ANTI_STYLE_CONFLICT_MAP.get(t)
        if not kws:
            continue
        if any(kw in hay for kw in kws):
            return t
    return None

_AUTO_NOTE_VISUAL_PROMPT = """你是专业 AI 绘画 LoRA 风格档案整理师。
请仔细观察这张高清 LoRA 预览拼图（每格左上角标有 `[N1]..[N{count}]`）以及下方对应的名称/槽位/触发词/训练词清单，为每一款 LoRA 写一句**极其凝练精准的中文画风效果档案（30–65字）**。

铁律：
- **严格剥离画面内容**（不要写图中女孩穿什么衣服、什么发色、站在哪），**只写画风本身**：
  ① 线稿与笔触（细锐线/粗线/无边厚涂/水彩/油画刮刀/赛璐璐平涂）；
  ② 光影与阴影（柔光晕染/强烈明暗对比/逆光星芒/霓虹/复古胶片颗粒）；
  ③ 色调与质感（低饱和莫兰迪/高饱和通透/暗调冷蓝/暖金复古）及适用方向。

【本批待建档 LoRA 清单】：
{batch_list}

请只返回合法 JSON（key 必须严格为 N1..N{count}）：
{{
  "notes": {{
    "N1": "一句话精准画风档案（30-65字，只写画风/线稿/光影/色调/质感）"
  }}
}}"""

_AUTO_NOTE_TEXT_PROMPT = """你是专业 AI 绘画 LoRA 风格档案整理师。
以下是一批没有预览图的本地风格 LoRA（包含文件名、目录槽位、触发词与 `.safetensors` 内部提取的训练高频词）。
请结合你对常见二次元画师/画风术语的理解，为每一款写出简明准确的中文画风效果档案（20–55字，说明画风流派/笔触/光影倾向；不确定时保守提炼文件名与训练词含义，切勿胡编）。

【无封面 LoRA 清单】：
{batch_list}

请只返回合法 JSON（key 必须严格为 T1..T{count}）：
{{
  "notes": {{
    "T1": "一句话精准中文画风档案"
  }}
}}"""


# ---------------------------------------------------------------------------
# Image Encoding & JSON Extraction Helpers
# ---------------------------------------------------------------------------

def _pil_to_jpeg_b64(img: Image.Image, max_side: int = 768, quality: int = 85) -> str:
    rgb = img.convert("RGB")
    w, h = rgb.size
    if max(w, h) > max_side:
        scale = max_side / max(w, h)
        rgb = rgb.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=quality, optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _extract_json_from_text(text: str) -> Dict[str, Any]:
    s = (text or "").strip()
    if not s:
        raise ValueError("VLM 返回内容为空（模型可能因思考配额耗尽或安全策略未输出正文）")

    # 1. Try fenced ```json ... ``` blocks first (prefer the last valid JSON object block)
    candidates: List[str] = []
    for m in re.finditer(r"```(?:json)?\s*([\s\S]*?)\s*```", s, flags=re.I):
        block = m.group(1).strip()
        if block.startswith("{"):
            candidates.append(block)
    if candidates:
        candidates.reverse()

    # 2. Add outermost {...} slice and full string
    start = s.find("{")
    end = s.rfind("}")
    if start >= 0 and end > start:
        candidates.append(s[start:end + 1])
    candidates.append(s)

    def _try_parse_dict(raw_str: str) -> Optional[Dict[str, Any]]:
        txt = raw_str.strip()
        if not txt:
            return None
        try:
            obj = json.loads(txt)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
        # Repair trailing commas before } or ] (common in Gemini/LLM JSON)
        cleaned = re.sub(r",\s*([}\]])", r"\1", txt)
        if cleaned != txt:
            try:
                obj = json.loads(cleaned)
                if isinstance(obj, dict):
                    return obj
            except Exception:
                pass
        return None

    for cand in candidates:
        parsed = _try_parse_dict(cand)
        if parsed is not None:
            return parsed

    # 3. Balanced raw_decode scan from every `{` occurrence (handles prose with stray braces)
    decoder = json.JSONDecoder()
    best_obj: Optional[Dict[str, Any]] = None
    best_len = -1
    pos = 0
    while True:
        idx = s.find("{", pos)
        if idx < 0:
            break
        try:
            obj, end_idx = decoder.raw_decode(s, idx)
            if isinstance(obj, dict) and (end_idx - idx) > best_len:
                best_obj = obj
                best_len = end_idx - idx
        except Exception:
            pass
        pos = idx + 1
    if best_obj is not None:
        return best_obj

    snippet = _sanitize_error_msg(s[:160].replace("\n", " "))
    raise ValueError(f"VLM 返回内容无法解析为 JSON（片段：{snippet}）")


def _sanitize_error_msg(msg: str) -> str:
    """Defensive guard: strip anything resembling sk-..., AIza..., or Bearer tokens from error messages."""
    return re.sub(r"(sk-|AIza|Bearer\s+)[A-Za-z0-9_\-]{8,}", r"\1***REDACTED***", str(msg))


class TokenUsageTracker:
    """Thread-safe per-request token usage accumulator (supports concurrent style + character VLM calls)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.reasoning_tokens = 0
        self.total_tokens = 0
        self.calls = 0

    def record(self, prompt_tokens: int = 0, completion_tokens: int = 0, reasoning_tokens: int = 0, total_tokens: int = 0) -> None:
        pt = max(0, int(prompt_tokens or 0))
        ct = max(0, int(completion_tokens or 0))
        rt = max(0, int(reasoning_tokens or 0))
        tt = max(0, int(total_tokens or 0)) or (pt + ct)
        with self._lock:
            self.prompt_tokens += pt
            self.completion_tokens += ct
            self.reasoning_tokens += rt
            self.total_tokens += tt
            self.calls += 1

    def snapshot(self) -> Dict[str, int]:
        with self._lock:
            return {
                "prompt_tokens": self.prompt_tokens,
                "completion_tokens": self.completion_tokens,
                "reasoning_tokens": self.reasoning_tokens,
                "total_tokens": self.total_tokens,
                "calls": self.calls,
            }


_CURRENT_TOKEN_TRACKER: contextvars.ContextVar[Optional[TokenUsageTracker]] = contextvars.ContextVar(
    "refstyle_token_tracker", default=None
)


def set_current_token_tracker(tracker: Optional[TokenUsageTracker]) -> contextvars.Token:
    return _CURRENT_TOKEN_TRACKER.set(tracker)


def reset_current_token_tracker(token: contextvars.Token) -> None:
    _CURRENT_TOKEN_TRACKER.reset(token)


def _record_usage_from_openai(data: Dict[str, Any]) -> None:
    tracker = _CURRENT_TOKEN_TRACKER.get()
    if tracker is None or not isinstance(data, dict):
        return
    u = data.get("usage")
    if not isinstance(u, dict):
        return
    ct_det = u.get("completion_tokens_details") or {}
    rt = int(ct_det.get("reasoning_tokens") or 0) if isinstance(ct_det, dict) else 0
    tracker.record(
        prompt_tokens=int(u.get("prompt_tokens") or 0),
        completion_tokens=int(u.get("completion_tokens") or 0),
        reasoning_tokens=rt,
        total_tokens=int(u.get("total_tokens") or 0),
    )


def _record_usage_from_ollama(data: Dict[str, Any]) -> None:
    tracker = _CURRENT_TOKEN_TRACKER.get()
    if tracker is None or not isinstance(data, dict):
        return
    pt = int(data.get("prompt_eval_count") or 0)
    ct = int(data.get("eval_count") or 0)
    if pt or ct:
        tracker.record(prompt_tokens=pt, completion_tokens=ct, total_tokens=pt + ct)


def _record_usage_from_gemini(data: Dict[str, Any]) -> None:
    tracker = _CURRENT_TOKEN_TRACKER.get()
    if tracker is None or not isinstance(data, dict):
        return
    u = data.get("usageMetadata")
    if not isinstance(u, dict):
        return
    pt = int(u.get("promptTokenCount") or 0)
    ct = int(u.get("candidatesTokenCount") or 0)
    rt = int(u.get("thoughtsTokenCount") or 0)
    tt = int(u.get("totalTokenCount") or (pt + ct + rt))
    if pt or ct or rt or tt:
        tracker.record(prompt_tokens=pt, completion_tokens=ct, reasoning_tokens=rt, total_tokens=tt)


def _extract_text_from_gemini_response(data: Dict[str, Any]) -> Tuple[str, str]:
    """Return (text_output, finish_reason) from a native Google Gemini generateContent response."""
    if not isinstance(data, dict):
        return "", ""
    err = data.get("error")
    if err:
        msg = err.get("message") if isinstance(err, dict) else str(err)
        raise RuntimeError(f"Gemini 接口返回错误：{_sanitize_error_msg(str(msg))}")
    cands = data.get("candidates") or []
    if not cands:
        pf = data.get("promptFeedback") or {}
        block = pf.get("blockReason") or ""
        if block:
            raise RuntimeError(f"Gemini 安全策略拦截了本次图片分析（blockReason={block}），可换用其他参考图或切换服务商。")
        raise RuntimeError("Gemini 响应中缺少 candidates 字段")
    cand0 = cands[0] if isinstance(cands[0], dict) else {}
    finish = str(cand0.get("finishReason") or "").upper()
    parts = ((cand0.get("content") or {}).get("parts")) or []
    non_thought: List[str] = []
    all_texts: List[str] = []
    for p in parts:
        if not isinstance(p, dict):
            continue
        t = str(p.get("text") or "")
        if not t:
            continue
        all_texts.append(t)
        if not p.get("thought"):
            non_thought.append(t)
    text_out = "".join(non_thought).strip() or "".join(all_texts).strip()
    if not text_out and finish in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"):
        raise RuntimeError(f"Gemini 安全策略拦截了输出（finishReason={finish}），建议切换服务商或微调参考图。")
    return text_out, finish


# ---------------------------------------------------------------------------
# Unified Multimodal VLM Client (OpenAI-compat + Native Gemini + Ollama, pure requests)
# ---------------------------------------------------------------------------

def call_vlm_with_images(
    prompt: str,
    images: Sequence[Image.Image],
    provider_override: Optional[str] = None,
    max_tokens: int = 1024,
    timeout: int = 120,
    override_config: Optional[Dict[str, Any]] = None,
    thinking_mode: Optional[str] = None,
    image_max_side: Optional[int] = None,
    image_quality: int = 86,
    expect_json: bool = False,
) -> str:
    pid, pcfg, full_cfg = config_manager.get_active_provider_config(provider_override)
    if override_config and isinstance(override_config, dict):
        for k in ("protocol", "api_base", "model"):
            if override_config.get(k) is not None and str(override_config.get(k)).strip():
                pcfg[k] = str(override_config[k]).strip()
        if str(override_config.get("api_key") or "").strip():
            pcfg["api_key"] = str(override_config["api_key"]).strip()
        if override_config.get("http_proxy") is not None:
            full_cfg["http_proxy"] = str(override_config.get("http_proxy") or "").strip()

    effective_thinking = str(
        thinking_mode if thinking_mode is not None else full_cfg.get("thinking_mode", "high")
    ).strip().lower()
    if effective_thinking not in ("high", "low", "disabled"):
        effective_thinking = "high"

    protocol = str(pcfg.get("protocol") or "openai").strip().lower()
    api_base = str(pcfg.get("api_base") or "").strip().rstrip("/")
    model = str(pcfg.get("model") or "").strip()
    api_key = str(pcfg.get("api_key") or "").strip()

    if not api_base:
        raise ValueError(f"服务商 '{pid}' 未配置 API 地址 (api_base)，请先在侧边栏「⚙️ 设置」中填写。")
    if not config_manager.is_valid_http_url(api_base):
        raise ValueError(f"服务商 '{pid}' 的 API 地址无效（必须是 http:// 或 https://）。")
    if not model:
        raise ValueError(f"服务商 '{pid}' 未配置视觉模型名 (model)。")

    low_base = api_base.lower()
    low_model = model.lower()
    is_local_url = any(h in low_base for h in ("127.0.0.1", "localhost", "0.0.0.0", "[::1]"))
    if protocol != "ollama" and not is_local_url and not api_key:
        raise ValueError(f"服务商 '{pid}' 尚未配置 API Key，请先在侧边栏「⚙️ 设置」或环境变量 REFSTYLE_VLM_API_KEY 中配置。")

    # Auto-detect native Google Gemini REST when user enters Google's native base URL without `/openai`
    use_native_gemini = (
        protocol in ("gemini", "google", "gemini_native")
        or (
            "generativelanguage.googleapis.com" in low_base
            and "/openai" not in low_base
            and "/chat/completions" not in low_base
        )
    )

    # Local loopback endpoints MUST bypass system proxies (trust_env=False)
    is_cn_domestic = any(
        h in low_base
        for h in ("api.deepseek.com", "api.siliconflow.cn", "open.bigmodel.cn", "dashscope.aliyuncs.com")
    )
    explicit_proxy = config_manager.get_requests_proxies(full_cfg)
    req_timeout = (15, max(25, int(timeout)))

    def _post_with_retry(url: str, payload: Dict[str, Any], headers: Dict[str, str]) -> requests.Response:
        last_exc: Optional[Exception] = None
        for attempt in range(3):
            sess = requests.Session()
            try:
                if is_local_url:
                    sess.trust_env = False
                    proxies = None
                elif is_cn_domestic and explicit_proxy is None:
                    # Domestic China APIs (DeepSeek/SiliconFlow/Zhipu/DashScope): go DIRECT first to
                    # avoid Clash/VPN stalls on CN hosts, and only fall back to system proxy on retry.
                    sess.trust_env = (attempt >= 1)
                    proxies = None
                else:
                    proxies = explicit_proxy
                resp = sess.post(url, json=payload, headers=headers, proxies=proxies, timeout=req_timeout)
                if resp.status_code in (429, 502, 503, 504) and attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                return resp
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
                last_exc = exc
                if attempt < 1:
                    time.sleep(1.0)
                    continue
                if isinstance(exc, requests.exceptions.Timeout):
                    raise RuntimeError(
                        f"接口响应超时（>{req_timeout[1]}s，服务商当前高峰排队较慢，请稍后重试或切换其他中转/模型）。"
                    ) from exc
                raise
            finally:
                sess.close()
        assert last_exc is not None
        raise last_exc

    def _raise_http_error(resp: requests.Response, label: str = "VLM") -> None:
        err_body = _sanitize_error_msg(resp.text[:380])
        low_err = err_body.lower()
        if any(k in low_err for k in ("does not support image", "not support image", "vision", "image_url", "multimodal")):
            raise RuntimeError(
                f"当前模型 '{model}' 不支持图片视觉输入（HTTP {resp.status_code}）。"
                f"请切换为支持识图的视觉模型（如 DeepSeek 的 deepseek-flash、Gemini 2.5 Flash、Ollama 的 qwen3-vl 等）。"
            )
        if resp.status_code in (401, 403):
            raise RuntimeError(f"鉴权失败 (HTTP {resp.status_code})，请检查 API Key 是否正确或额度/地区限制：{err_body}")
        if resp.status_code == 404:
            raise RuntimeError(f"接口路径或模型名不存在 (HTTP 404)，请检查 API Base URL 与模型名 '{model}'：{err_body}")
        if resp.status_code == 429:
            raise RuntimeError(f"服务商触发限流或配额不足 (HTTP 429)，请稍等片刻后重试：{err_body}")
        raise RuntimeError(f"{label} 接口调用失败 (HTTP {resp.status_code}): {err_body}")

    eff_max_side = int(image_max_side) if image_max_side else (1280 if len(images) > 1 else 960)
    b64_images = [_pil_to_jpeg_b64(im, max_side=eff_max_side, quality=image_quality) for im in images]

    # --- 1) Native Ollama `/api/chat` ---
    if protocol == "ollama":
        url = api_base if api_base.endswith("/api/chat") else f"{api_base}/api/chat"
        user_msg: Dict[str, Any] = {"role": "user", "content": prompt}
        if b64_images:
            user_msg["images"] = b64_images
        payload: Dict[str, Any] = {
            "model": model,
            "stream": False,
            "messages": [user_msg],
            "options": {"temperature": 0.2},
        }
        if expect_json:
            payload["format"] = "json"
        headers = {"Content-Type": "application/json", "User-Agent": _HTTP_UA}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        resp = _post_with_retry(url, payload, headers)
        if resp.status_code == 400 and "format" in payload:
            payload.pop("format", None)
            resp = _post_with_retry(url, payload, headers)
        if resp.status_code >= 400:
            _raise_http_error(resp, "Ollama")
        data = resp.json()
        _record_usage_from_ollama(data)
        return str(((data.get("message") or {}).get("content")) or "").strip()

    # --- 2) Native Google Gemini REST (`:generateContent`) ---
    if use_native_gemini:
        clean_base = re.sub(r"/(?:openai(?:/chat/completions)?|chat/completions|models)$", "", api_base, flags=re.I).rstrip("/")
        if ":generatecontent" in clean_base.lower():
            url = clean_base
        else:
            if not re.search(r"/v1(?:beta|alpha)?$", clean_base, flags=re.I):
                clean_base = f"{clean_base}/v1beta"
            model_clean = model[7:] if low_model.startswith("models/") else model
            url = f"{clean_base}/models/{model_clean}:generateContent"

        parts: List[Dict[str, Any]] = [{"text": prompt}]
        for b64 in b64_images:
            parts.append({"inlineData": {"mimeType": "image/jpeg", "data": b64}})

        def _build_gemini_payload(think_level: str, out_tokens: int, use_json_mime: bool) -> Dict[str, Any]:
            gcfg: Dict[str, Any] = {
                "temperature": 0.2,
                "maxOutputTokens": out_tokens,
            }
            if use_json_mime:
                gcfg["responseMimeType"] = "application/json"
            if any(k in low_model for k in ("2.5", "gemini-3", "thinking")):
                if think_level == "disabled":
                    gcfg["thinkingConfig"] = {"thinkingBudget": 0}
                elif think_level == "low":
                    gcfg["thinkingConfig"] = {"thinkingBudget": 2048}
                elif think_level == "high":
                    gcfg["thinkingConfig"] = {"thinkingBudget": 8192}
            return {"contents": [{"role": "user", "parts": parts}], "generationConfig": gcfg}

        init_tokens = max(int(max_tokens), 16384 if effective_thinking == "high" else 8192)
        g_payload = _build_gemini_payload(effective_thinking, init_tokens, expect_json)
        headers = {"Content-Type": "application/json", "User-Agent": _HTTP_UA}
        if api_key:
            headers["x-goog-api-key"] = api_key

        def _send_gemini_with_400_fallback(pl: Dict[str, Any]) -> requests.Response:
            r = _post_with_retry(url, pl, headers)
            if r.status_code == 400 and "thinkingConfig" in pl.get("generationConfig", {}):
                pl["generationConfig"].pop("thinkingConfig", None)
                r = _post_with_retry(url, pl, headers)
            if r.status_code == 400 and "responseMimeType" in pl.get("generationConfig", {}):
                pl["generationConfig"].pop("responseMimeType", None)
                r = _post_with_retry(url, pl, headers)
            return r

        resp = _send_gemini_with_400_fallback(g_payload)
        if resp.status_code >= 400:
            _raise_http_error(resp, "Gemini")
        data = resp.json()
        _record_usage_from_gemini(data)
        text_out, finish_reason = _extract_text_from_gemini_response(data)

        # Auto-recover if Gemini spent its whole output budget on thinking tokens
        if (not text_out or (expect_json and finish_reason == "MAX_TOKENS")) and effective_thinking != "disabled":
            retry_think = "low" if effective_thinking == "high" else "disabled"
            retry_pl = _build_gemini_payload(retry_think, max(init_tokens, 16384), expect_json)
            resp2 = _send_gemini_with_400_fallback(retry_pl)
            if resp2.status_code < 400:
                data2 = resp2.json()
                _record_usage_from_gemini(data2)
                text_out2, _ = _extract_text_from_gemini_response(data2)
                if text_out2:
                    text_out = text_out2
        return text_out

    # --- 3) Default: OpenAI-compatible `/chat/completions` (DeepSeek, Gemini OpenAI-compat, OneAPI/NewAPI, OpenRouter, OpenAI, SiliconFlow, Zhipu, LM Studio, Custom) ---
    url = api_base if api_base.endswith("/chat/completions") else f"{api_base}/chat/completions"
    if b64_images:
        content_parts: List[Dict[str, Any]] = [{"type": "text", "text": prompt}]
        for b64 in b64_images:
            content_parts.append({
                "type": "image_url",
                "image_url": {
                    "url": f"data:image/jpeg;base64,{b64}",
                },
            })
        msg_content: Any = content_parts
    else:
        msg_content = prompt

    is_deepseek_thinking = ("deepseek" in low_model) or ("deepseek.com" in low_base)
    is_gemini_thinking = ("gemini" in low_model) or ("generativelanguage.googleapis.com" in low_base)
    is_openai_reasoning = bool(re.search(r"(?:^|/)(?:o1|o3|o4|gpt-5)", low_model))

    def _build_openai_payload(think_level: str, out_tokens: int, use_json_fmt: bool) -> Dict[str, Any]:
        pl: Dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": msg_content}],
            "max_tokens": out_tokens,
        }
        if is_deepseek_thinking:
            if think_level == "disabled":
                pl["thinking"] = {"type": "disabled"}
                pl["temperature"] = 0.2
            else:
                pl["thinking"] = {"type": "enabled"}
                pl["reasoning_effort"] = think_level
                pl["max_tokens"] = max(out_tokens, 8192 if think_level == "high" else 4096)
        elif is_gemini_thinking:
            pl["temperature"] = 0.2
            if think_level == "disabled":
                pl["reasoning_effort"] = "none"
                pl["max_tokens"] = max(out_tokens, 8192)
            else:
                pl["reasoning_effort"] = think_level
                # Gemini thinking tokens share max_tokens — allocate ample headroom to prevent empty/truncated JSON
                pl["max_tokens"] = max(out_tokens, 16384 if think_level == "high" else 8192)
        elif is_openai_reasoning:
            pl["max_completion_tokens"] = max(out_tokens, 8192)
            pl.pop("max_tokens", None)
        else:
            pl["temperature"] = 0.2

        if use_json_fmt:
            pl["response_format"] = {"type": "json_object"}
        return pl

    headers = {"Content-Type": "application/json", "User-Agent": _HTTP_UA}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    def _send_openai_with_400_fallback(pl: Dict[str, Any]) -> requests.Response:
        r = _post_with_retry(url, pl, headers)
        # Stepwise 400 recovery: handles Gemini 2.5 Pro ("Budget 0 is invalid"), Gemini 2.0/1.5,
        # third-party relays (OneAPI/NewAPI/OpenRouter), and OpenAI o-series (`max_completion_tokens` / `temperature`).
        for _ in range(5):
            if r.status_code != 400:
                break
            low_400 = (r.text or "").lower()
            changed = False
            if "thinking" in pl or "reasoning_effort" in pl:
                pl.pop("thinking", None)
                pl.pop("reasoning_effort", None)
                if "max_tokens" in pl:
                    pl["max_tokens"] = max(int(pl["max_tokens"]), 8192)
                changed = True
            elif "max_completion_tokens" in low_400 and "max_tokens" in pl:
                pl["max_completion_tokens"] = pl.pop("max_tokens")
                changed = True
            elif "max_tokens" in low_400 and isinstance(pl.get("max_tokens"), int) and pl["max_tokens"] > 2048:
                pl["max_tokens"] = 4096 if pl["max_tokens"] > 4096 else 2048
                changed = True
            elif "temperature" in low_400 and "temperature" in pl:
                pl.pop("temperature", None)
                changed = True
            elif "response_format" in pl:
                pl.pop("response_format", None)
                changed = True
            if not changed:
                break
            r = _post_with_retry(url, pl, headers)
        return r

    def _parse_openai_body(data: Dict[str, Any]) -> Tuple[str, str]:
        if not isinstance(data, dict):
            raise RuntimeError("VLM 返回了非对象格式的 JSON 响应")
        err = data.get("error")
        if err:
            msg = err.get("message") if isinstance(err, dict) else str(err)
            raise RuntimeError(f"VLM 接口返回错误：{_sanitize_error_msg(str(msg))}")
        # Some relays proxy native Gemini format even on an OpenAI-style URL
        if "candidates" in data and not data.get("choices"):
            _record_usage_from_gemini(data)
            return _extract_text_from_gemini_response(data)
        _record_usage_from_openai(data)
        choices = data.get("choices") or []
        if not choices:
            snippet = _sanitize_error_msg(json.dumps(data, ensure_ascii=False)[:220])
            raise RuntimeError(f"VLM 响应中缺少 choices 字段（返回：{snippet}）")
        c0 = choices[0] if isinstance(choices[0], dict) else {}
        finish = str(c0.get("finish_reason") or "").lower()
        msg = c0.get("message") or {}
        content = msg.get("content")
        if isinstance(content, list):
            parts_txt = []
            for p in content:
                if isinstance(p, dict):
                    if p.get("type") in ("thought", "thinking", "reasoning"):
                        continue
                    if p.get("text"):
                        parts_txt.append(str(p.get("text")))
                elif isinstance(p, str):
                    parts_txt.append(p)
            content = "".join(parts_txt)
        text_out = str(content or "").strip()
        if not text_out and msg.get("reasoning_content"):
            text_out = str(msg.get("reasoning_content") or "").strip()
        return text_out, finish

    payload = _build_openai_payload(effective_thinking, int(max_tokens), expect_json)
    resp = _send_openai_with_400_fallback(payload)
    if resp.status_code >= 400:
        _raise_http_error(resp, "VLM")

    try:
        data = resp.json()
    except Exception as e:
        raise RuntimeError(f"VLM 返回了无法解析的响应内容：{_sanitize_error_msg(resp.text[:220])}") from e
    text_out, finish_reason = _parse_openai_body(data)

    # Auto-recover once if thinking tokens starved the output (common on Gemini 2.5/3 & DeepSeek with heavy multi-image prompts)
    if (not text_out or (expect_json and finish_reason in ("length", "max_tokens"))) and (
        effective_thinking != "disabled" or is_gemini_thinking or is_deepseek_thinking
    ):
        retry_think = "low" if effective_thinking == "high" else "disabled"
        retry_pl = _build_openai_payload(retry_think, max(int(max_tokens), 16384), expect_json)
        if not is_deepseek_thinking and not is_gemini_thinking:
            retry_pl.pop("thinking", None)
            retry_pl.pop("reasoning_effort", None)
        resp2 = _send_openai_with_400_fallback(retry_pl)
        if resp2.status_code < 400:
            try:
                data2 = resp2.json()
                text_out2, _ = _parse_openai_body(data2)
                if text_out2:
                    text_out = text_out2
            except Exception:
                pass
    return text_out


def test_vlm_connection(
    provider_override: Optional[str] = None,
    override_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Send a tiny 64x64 test image to verify connectivity + vision capability (never leaks keys)."""
    pid, pcfg, _ = config_manager.get_active_provider_config(provider_override)
    model_used = str((override_config or {}).get("model") or pcfg.get("model") or "").strip()
    proto_used = str((override_config or {}).get("protocol") or pcfg.get("protocol") or "openai").strip()
    # 64x64 gradient image satisfies >=28px ViT patch constraints (Qwen2.5-VL / Qwen3-VL / GLM-4V / DeepSeek)
    arr = np.zeros((64, 64, 3), dtype=np.uint8)
    arr[:, :, 0] = np.linspace(40, 210, 64, dtype=np.uint8)[None, :]
    arr[:, :, 1] = np.linspace(80, 180, 64, dtype=np.uint8)[:, None]
    arr[:, :, 2] = 200
    tiny = Image.fromarray(arr, mode="RGB")
    t0 = time.perf_counter()
    try:
        reply = call_vlm_with_images(
            "This is a connectivity test image. Reply with only the word OK.",
            [tiny],
            provider_override=pid,
            max_tokens=64,
            timeout=45,
            override_config=override_config,
            thinking_mode="disabled",
        )
        ms = int((time.perf_counter() - t0) * 1000)
        unsaved_hint = (
            "（当前测试了输入框中的临时配置，别忘了点「💾 安全保存」持久化）"
            if (override_config and str(override_config.get("api_key") or "").strip())
            else ""
        )
        return {
            "ok": True,
            "provider": pid,
            "model": model_used,
            "protocol": proto_used,
            "latency_ms": ms,
            "message": f"✅ 连接成功且支持视觉识图（{ms}ms，模型：{model_used}，返回：{reply[:24]}）{unsaved_hint}",
        }
    except Exception as e:
        ms = int((time.perf_counter() - t0) * 1000)
        return {
            "ok": False,
            "provider": pid,
            "model": model_used,
            "protocol": proto_used,
            "latency_ms": ms,
            "message": f"❌ 测试失败：{_sanitize_error_msg(str(e))}",
        }


# ---------------------------------------------------------------------------
# VLM Style Extraction & Hybrid Visual Reranking
# ---------------------------------------------------------------------------

def extract_style_keywords_vlm(
    reference_image: Image.Image,
    provider_override: Optional[str] = None,
) -> Dict[str, Any]:
    raw = call_vlm_with_images(
        _EXTRACT_STYLE_PROMPT,
        [reference_image],
        provider_override=provider_override,
        max_tokens=4096,
        timeout=90,
        expect_json=True,
    )
    parsed = _extract_json_from_text(raw)
    broad = [str(x).strip() for x in (parsed.get("broad_tags") or []) if str(x).strip()][:3]
    specific = [str(x).strip() for x in (parsed.get("specific_terms") or []) if str(x).strip()][:3]
    style_prompt = str(parsed.get("style_prompt") or "").strip()
    raw_analysis = parsed.get("analysis") if isinstance(parsed.get("analysis"), dict) else {}
    style_analysis = {
        k: str(raw_analysis.get(k) or "").strip()
        for k in ("lighting", "color", "brushwork", "style", "shadows", "texture")
        if str(raw_analysis.get(k) or "").strip()
    }
    keywords: List[str] = []
    for kw in broad + specific:
        if kw and kw.lower() not in [k.lower() for k in keywords]:
            keywords.append(kw)
    return {
        "style_analysis": style_analysis,
        "broad_tags": broad,
        "specific_terms": specific,
        "keywords": keywords[:4],
        "style_prompt": style_prompt,
    }


def analyze_style_for_nai_vlm(
    reference_image: Image.Image,
    local_result: Dict[str, Any],
    provider_override: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Direct NovelAI V4 / V4.5 style mode:
    Produces 6-dimension visual breakdown + NAI artist string (`artist:` / `num::...::` / `{}`)
    + Danbooru style tags + tailored Undesired Content without needing any local LoRA.
    """
    raw = call_vlm_with_images(
        _NAI_STYLE_RECIPE_PROMPT,
        [reference_image],
        provider_override=provider_override,
        max_tokens=6144,
        timeout=120,
        expect_json=True,
    )
    parsed = _extract_json_from_text(raw)
    raw_analysis = parsed.get("analysis") if isinstance(parsed.get("analysis"), dict) else {}
    style_analysis = {
        k: str(raw_analysis.get(k) or "").strip()
        for k in ("lighting", "color", "brushwork", "style", "shadows", "texture")
        if str(raw_analysis.get(k) or "").strip()
    }

    artist_string = str(parsed.get("artist_string") or "").strip()
    style_tags = str(parsed.get("style_tags") or "").strip()
    negative_tags = str(parsed.get("negative_tags") or "").strip() or (
        "nsfw, lowres, artistic error, worst quality, bad quality, jpeg artifacts, very displeasing, scan artifacts"
    )
    full_pos = str(parsed.get("full_positive_recipe") or "").strip()
    if not full_pos:
        full_pos = ", ".join(x for x in (artist_string, style_tags) if x)

    raw_bd = parsed.get("artist_breakdown") or []
    breakdown: List[Dict[str, str]] = []
    if isinstance(raw_bd, list):
        for b in raw_bd[:6]:
            if not isinstance(b, dict):
                continue
            art = str(b.get("artist") or "").strip()
            syn = str(b.get("syntax") or "").strip() or (f"artist:{art}" if art else "")
            role = str(b.get("role") or "").strip()
            if syn:
                breakdown.append({"artist": art or syn, "syntax": syn, "role": role})

    nai_recipe = {
        "artist_string": artist_string,
        "artist_breakdown": breakdown,
        "style_tags": style_tags,
        "negative_tags": negative_tags,
        "full_positive_recipe": full_pos,
    }

    updated = dict(local_result)
    updated["base_model"] = "nai"
    updated["base_model_label"] = "NAI (NovelAI V4/V4.5)"
    updated["base_model_mode"] = "nai_prompt"
    updated["local_coverage"] = 100
    updated["fit_score"] = 1.0
    updated["needs_fallback"] = False
    updated["matches"] = []
    updated["style_analysis"] = style_analysis
    updated["nai_recipe"] = nai_recipe
    updated["trigger_prompt"] = full_pos

    lines = [
        "【RefStyle · NAI (NovelAI V4/V4.5) 专属画师串配方】免本地 LoRA · 一键复制即用",
        "-" * 42,
        f"画师串：{artist_string}",
        f"风格标签：{style_tags}",
        f"负面词建议：{negative_tags}",
    ]
    if breakdown:
        lines.append("-" * 42)
        for b in breakdown:
            lines.append(f"• {b['syntax']}  —  {b['role']}")
    updated["report"] = "\n".join(lines)
    return updated


def build_platform_search_links(
    keywords: Sequence[str],
    base_spec: Dict[str, Any],
) -> Dict[str, str]:
    """Build multi-platform style LoRA search URLs (Civitai + HuggingFace + LiblibAI)."""
    kw_list = [str(k).strip() for k in keywords if str(k).strip()]
    base_disp = str(base_spec.get("display_name") or "").strip()
    bid = str(base_spec.get("id") or "all").lower()
    core_q = " ".join(kw_list[:2]) if kw_list else "anime style"

    civ_q = core_q
    hf_q = f"{base_disp} lora {kw_list[0] if kw_list else ''}".strip() if bid not in ("all", "nai") else f"lora {core_q}"
    lib_q = f"{base_disp} {kw_list[0] if kw_list else '画风'}".strip() if bid not in ("all", "nai") else core_q

    links = {
        "civitai_search": f"https://civitai.com/search/models?query={urllib.parse.quote(civ_q)}",
        "liblib_search": f"https://www.liblib.art/search?keyword={urllib.parse.quote(lib_q)}",
    }
    if base_spec.get("extra_search_platforms") or bid in ("moss", "zimage", "custom"):
        links["huggingface_search"] = f"https://huggingface.co/models?search={urllib.parse.quote(hf_q)}"
    return links


def _format_catalog_lines(
    catalog: Sequence[Dict[str, Any]],
    tile_by_idx: Optional[Dict[int, int]] = None,
    tile_prefix: str = "高清图",
) -> List[str]:
    lines: List[str] = []
    tmap = tile_by_idx or {}
    for cid, c in enumerate(catalog, 1):
        code = f"L{cid:02d}"
        tile_tag = f" [{tile_prefix}{tmap[c['index']]}]" if c["index"] in tmap else ""
        disp = str(c.get("display_name") or "")
        fn_stem = Path(str(c.get("filename") or "")).stem
        fn_part = ""
        if fn_stem and len(fn_stem) >= 3 and fn_stem.lower() not in disp.lower():
            fn_part = f" (文件:{fn_stem[:44]})"
        trigs = ", ".join((c.get("triggers") or [])[:3])
        trig_part = f" | 触发词:{trigs}" if trigs else ""
        note = str(c.get("style_note") or "").strip()
        note_part = f" | 效果:{note}" if note else ""
        train_tags = [t for t in (c.get("training_tags") or [])[:5] if t and t.lower() not in note.lower()]
        train_part = f" | 训练词:{', '.join(train_tags)}" if (train_tags and not note) else ""
        lines.append(
            f"{code} [{c['slot']}/{c['slot_label']}]{tile_tag} {disp}{fn_part}{trig_part}{note_part}{train_part}"
        )
    return lines


def auto_generate_style_notes_vlm(
    profile_name: str = "default_style",
    base_model: str = "krea2",
    custom_base_model: str = "",
    overwrite_existing: bool = False,
    provider_override: Optional[str] = None,
    only_rel_posix: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Batch-generate concise Chinese 6-dim style descriptions for local style LoRAs lacking notes:
      - Previewed LoRAs: 9 per HD 3x3 contact sheet, thinking_mode="disabled" (ultra-fast & cheap!)
      - Bare LoRAs without previews: 20 per text-only call using filename + triggers + `ss_tag_frequency`
    Persists permanently to `ComfyUI/user/.../lora_notes/<profile>.json` and patches `index_cache/<profile>.json`.
    """
    t0 = time.perf_counter()
    cfg = config_manager.load_raw_config()
    base_spec = config_manager.resolve_base_model_spec(base_model, custom_base_model)
    if base_spec.get("mode") == "nai_prompt":
        return {
            "ok": True,
            "profile_name": profile_name,
            "generated": 0,
            "skipped": 0,
            "total": 0,
            "elapsed_sec": 0.0,
            "report": "✨ 当前为 NAI (NovelAI) 画师串模式，无需为本地 LoRA 生成风格档案。",
        }

    # Ensure index exists & up-to-date
    idx_p = style_engine.get_profile_cache_path(profile_name)
    if not idx_p.is_file():
        style_engine.build_or_update_index(
            profile_name=profile_name,
            lora_subfolder=str(cfg.get("default_lora_subfolder") or ""),
            exclude_subfolders=str(cfg.get("default_exclude_subfolders") or ""),
            force_rebuild=False,
            base_model=base_model,
            custom_base_model=custom_base_model,
        )

    meta = style_engine.load_index(profile_name)
    items: List[Dict[str, Any]] = meta.get("items") or []
    if not items:
        return {
            "ok": True,
            "profile_name": profile_name,
            "generated": 0,
            "skipped": 0,
            "total": 0,
            "elapsed_sec": round(time.perf_counter() - t0, 2),
            "report": f"当前底模「{base_spec['display_name']}」档案（{profile_name}）暂无本地风格 LoRA，无需补档。",
        }

    targets_vis: List[Dict[str, Any]] = []
    targets_txt: List[Dict[str, Any]] = []
    skipped = 0

    only_key = str(only_rel_posix or "").replace("\\", "/").strip().lower()
    for it in items:
        rel_k = str(it.get("rel_posix") or it.get("filename") or "").replace("\\", "/").strip().lower()
        if only_key and rel_k != only_key and str(it.get("filename") or "").strip().lower() != only_key:
            skipped += 1
            continue
        note = str(it.get("style_note") or "").strip()
        is_rich = bool(note) and not note.startswith("训练词:") and len(note) >= 10
        if is_rich and not overwrite_existing:
            skipped += 1
            continue
        if it.get("has_preview") and any(
            p and not str(p).startswith("<") and style_engine.Path(p).is_file()
            for p in (it.get("preview_paths") or [])
        ):
            targets_vis.append(it)
        else:
            targets_txt.append(it)

    if not targets_vis and not targets_txt:
        return {
            "ok": True,
            "profile_name": profile_name,
            "generated": 0,
            "skipped": skipped,
            "total": len(items),
            "elapsed_sec": round(time.perf_counter() - t0, 2),
            "report": f"✅ 档案「{profile_name}」全部 {len(items)} 款风格 LoRA 均已有完整中文画风档案，无需重复生成！",
        }

    notes_patch: Dict[str, str] = {}
    errors: List[str] = []

    # 1) Visual batches (9 per HD 3x3 sheet, disabled thinking -> ~2-4s/batch)
    for start in range(0, len(targets_vis), 9):
        batch = targets_vis[start:start + 9]
        sheet = style_engine.render_hd_candidate_sheet(batch, max_items=9, tile_size=360, tile_prefix="N")
        blines: List[str] = []
        for idx, it in enumerate(batch, 1):
            trigs = ", ".join((it.get("triggers") or [])[:3])
            ttags = ", ".join((it.get("training_tags") or [])[:5])
            extra = " | ".join(x for x in (f"触发词:{trigs}" if trigs else "", f"训练词:{ttags}" if ttags else "") if x)
            blines.append(
                f"N{idx} [{config_manager.SLOT_LABELS_ZH.get(it.get('slot', 'general'), it.get('slot', ''))}] "
                f"{it.get('display_name') or it.get('filename')}" + (f" | {extra}" if extra else "")
            )
        prompt = _AUTO_NOTE_VISUAL_PROMPT.format(count=len(batch), batch_list="\n".join(blines))
        try:
            raw = call_vlm_with_images(
                prompt,
                [sheet],
                provider_override=provider_override,
                max_tokens=2048,
                timeout=90,
                thinking_mode="disabled",
                image_max_side=1280,
                image_quality=86,
                expect_json=True,
            )
            parsed = _extract_json_from_text(raw)
            nmap = parsed.get("notes") if isinstance(parsed.get("notes"), dict) else parsed
            if isinstance(nmap, dict):
                for idx, it in enumerate(batch, 1):
                    val = str(nmap.get(f"N{idx}") or nmap.get(str(idx)) or "").strip()
                    if val:
                        notes_patch[str(it.get("rel_posix") or it.get("filename")).lower()] = val
        except Exception as e:
            errors.append(_sanitize_error_msg(str(e)))

    # 2) Bare text-only batches (up to 20 per call)
    for start in range(0, len(targets_txt), 20):
        batch = targets_txt[start:start + 20]
        blines = []
        for idx, it in enumerate(batch, 1):
            trigs = ", ".join((it.get("triggers") or [])[:4])
            ttags = ", ".join((it.get("training_tags") or [])[:6])
            extra = " | ".join(x for x in (f"触发词:{trigs}" if trigs else "", f"训练词:{ttags}" if ttags else "") if x)
            blines.append(
                f"T{idx} [{config_manager.SLOT_LABELS_ZH.get(it.get('slot', 'general'), it.get('slot', ''))}] "
                f"{it.get('display_name') or it.get('filename')} ({it.get('filename')})" + (f" | {extra}" if extra else "")
            )
        prompt = _AUTO_NOTE_TEXT_PROMPT.format(count=len(batch), batch_list="\n".join(blines))
        try:
            raw = call_vlm_with_images(
                prompt,
                [],
                provider_override=provider_override,
                max_tokens=2048,
                timeout=90,
                thinking_mode="disabled",
                expect_json=True,
            )
            parsed = _extract_json_from_text(raw)
            nmap = parsed.get("notes") if isinstance(parsed.get("notes"), dict) else parsed
            if isinstance(nmap, dict):
                for idx, it in enumerate(batch, 1):
                    val = str(nmap.get(f"T{idx}") or nmap.get(str(idx)) or "").strip()
                    if val:
                        notes_patch[str(it.get("rel_posix") or it.get("filename")).lower()] = val
        except Exception as e:
            errors.append(_sanitize_error_msg(str(e)))

    saved_cnt = style_engine.save_profile_style_notes(profile_name, notes_patch)
    elapsed = round(time.perf_counter() - t0, 2)
    if saved_cnt == 0 and errors:
        return {
            "ok": False,
            "profile_name": profile_name,
            "generated": 0,
            "skipped": skipped,
            "total": len(items),
            "elapsed_sec": elapsed,
            "error": errors[0],
            "report": f"❌ AI 自动补档失败：{errors[0]}",
        }

    rep = (
        f"✨ 【AI 风格档案补全完成】档案：{profile_name}（耗时 {elapsed}s）\n"
        f"本次新生成并永久缓存：{saved_cnt} 款｜已有跳过：{skipped} 款｜档案总计：{len(items)} 款"
    )
    if errors:
        rep += f"\n⚠️ 部分批次异常：{errors[0]}"
    return {
        "ok": True,
        "profile_name": profile_name,
        "generated": saved_cnt,
        "skipped": skipped,
        "total": len(items),
        "elapsed_sec": elapsed,
        "report": rep,
    }


def compute_adaptive_coverage_decision(
    coverage: int,
    selected_matches: List[Dict[str, Any]],
    catalog_size: int,
    vlm_need_civitai: bool = False,
    missing_aspects: str = "",
    base_model_id: str = "krea2",
    coverage_threshold_mode: str = "auto",
    coverage_threshold: int = 65,
) -> Tuple[bool, Dict[str, Any]]:
    """
    Decide whether local LoRA coverage is sufficient or should trigger Civitai fallback.

    Modes:
      - "auto" (default): Dynamically computes threshold (50%-85%) from local catalog richness,
        matched recipe depth/slot synergy, VLM core-gap signal, and target base-model ecosystem.
      - "manual": Strictly follows user's custom 0-100 threshold (0 = local-only, 100 = always search Civitai).
    """
    cov = int(np.clip(int(coverage), 0, 100))
    mode = "manual" if str(coverage_threshold_mode or "auto").strip().lower() == "manual" else "auto"
    manual_thr = int(np.clip(int(coverage_threshold if coverage_threshold is not None else 65), 0, 100))
    clean_missing = str(missing_aspects or "").strip()

    if mode == "manual":
        if manual_thr <= 0:
            need = False
            reason = f"手动纯本地模式（0%）：跳过 C 站补搜（当前本地覆盖度 {cov}%）"
        elif manual_thr >= 100:
            need = True
            reason = f"手动必搜对比模式（100%）：同步检索 C 站补充对比（当前本地覆盖度 {cov}%）"
        else:
            no_hit = len(selected_matches) == 0
            need = no_hit or (cov < manual_thr)
            if no_hit:
                reason = f"手动识别度门槛 {manual_thr}%：本地未命中适配 LoRA，自动补搜 C 站"
            elif need:
                reason = f"手动识别度门槛 {manual_thr}%：本地覆盖度 {cov}% < {manual_thr}%，自动补搜 C 站"
            else:
                reason = f"手动识别度门槛 {manual_thr}%：本地覆盖度 {cov}% ≥ {manual_thr}%，已达标"
        return need, {
            "mode": "manual",
            "threshold": manual_thr,
            "coverage": cov,
            "passed": not need,
            "missing_aspects": clean_missing,
            "reason": reason,
        }

    # --- Auto Adaptive Mode ---
    if catalog_size <= 0 or len(selected_matches) == 0:
        reason = "智能自动调节：本地未命中适配风格 LoRA → 自动触发 C 站补搜"
        return True, {
            "mode": "auto",
            "threshold": 100,
            "coverage": cov,
            "passed": False,
            "missing_aspects": clean_missing,
            "reason": reason,
        }

    factors: List[str] = []
    if catalog_size <= 6:
        thr = 75
        factors.append(f"小库({catalog_size}款)基线75%")
    elif catalog_size <= 19:
        thr = 68
        factors.append(f"中库({catalog_size}款)基线68%")
    elif catalog_size <= 49:
        thr = 65
        factors.append(f"精库({catalog_size}款)基线65%")
    else:
        thr = 62
        factors.append(f"大库({catalog_size}款)基线62%")

    slots = {str(m.get("slot") or "general") for m in selected_matches}
    tot_w = sum(float(m.get("strength_model") or 0.0) for m in selected_matches)
    has_primary = bool(slots & {"artist_style", "base_medium"})
    has_lighting = "lighting_film" in slots

    if len(selected_matches) == 1:
        top_w = float(selected_matches[0].get("strength_model") or 0.0)
        if top_w < 0.45 or (not has_primary and not has_lighting):
            thr += 10
            factors.append("单款弱命中/缺主画风+10%")
    elif len(selected_matches) >= 2 and has_primary and (has_lighting or tot_w >= 0.90):
        thr -= 5
        factors.append("多层协同命中-5%")

    if vlm_need_civitai or clean_missing:
        thr += 8
        factors.append("检测到核心画风缺口+8%")

    if str(base_model_id or "").lower() in ("moss", "zimage", "custom"):
        thr -= 5
        factors.append("新生态底模-5%")

    eff_thr = int(np.clip(thr, 50, 85))
    need = (cov < eff_thr) or (vlm_need_civitai and cov < min(85, eff_thr + 5))
    cmp_sym = "<" if cov < eff_thr else "≥"
    verdict = "触发 C 站补搜" if need else "本地已达标"
    reason = f"智能动态门槛 {eff_thr}%（{' · '.join(factors)}）｜本地 {cov}% {cmp_sym} {eff_thr}% → {verdict}"
    if clean_missing:
        reason += f"｜缺口：{clean_missing}"

    return need, {
        "mode": "auto",
        "threshold": eff_thr,
        "coverage": cov,
        "passed": not need,
        "missing_aspects": clean_missing,
        "reason": reason,
    }


def hybrid_rerank_local_with_vlm(
    reference_image: Image.Image,
    local_result: Dict[str, Any],
    max_loras: int = 8,
    max_single_weight: float = 1.00,
    max_total_weight: float = 3.50,
    min_weight: float = 0.15,
    clip_weight_ratio: float = 0.6,
    slot_exclusive: bool = False,
    weight_scale: float = 1.0,
    provider_override: Optional[str] = None,
    coverage_threshold_mode: str = "auto",
    coverage_threshold: int = 65,
    base_model_id: str = "krea2",
    hd_precision_mode: bool = False,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    High-Accuracy Online Visual Style Review (v1.5.0):
      - Always extracts a 48% high-frequency texture/lineart detail crop from `reference_image`.
      - Two-Stage Semantic Funnel (when previewed catalog > 9):
          * Stage 1 (Fast Semantic Shortlist, thinking_mode="disabled"):
            Sends [Reference Full, Reference Detail Crop] + complete `L01..LN` catalog
            (including Chinese notes & mined `ss_tag_frequency` training tags) to shortlist
            Top 9 candidates purely by brushwork/lineart/lighting/style semantics (immune to cover color bias!).
          * Stage 2 (HD 3x3 Final Review, user's configured thinking_mode):
            Renders ONLY those <=9 finalists at razor-sharp 360x360 per tile (`max_side=1280`),
            sending [Reference Full, Reference Detail Crop, HD 3x3 Sheet] + full `L01..LN` catalog
            for crystal-clear verification & natural weight calibration!
      - Single-Stage HD Review (when previewed catalog <= 9):
          All previewed LoRAs already fit in 1 crisp HD 3x3 sheet -> direct 1-pass review!
    """
    catalog = list(local_result.get("catalog_items") or local_result.get("top_candidates") or [])
    if not catalog:
        kw_info = extract_style_keywords_vlm(reference_image, provider_override=provider_override)
        kw_info["local_coverage"] = 0
        need_empty, pol_empty = compute_adaptive_coverage_decision(
            coverage=0,
            selected_matches=[],
            catalog_size=0,
            vlm_need_civitai=True,
            missing_aspects="当前底模本地风格 LoRA 库为空",
            base_model_id=base_model_id,
            coverage_threshold_mode=coverage_threshold_mode,
            coverage_threshold=coverage_threshold,
        )
        kw_info["need_civitai"] = need_empty
        kw_info["coverage_policy"] = pol_empty
        updated_empty = dict(local_result)
        updated_empty["coverage_policy"] = pol_empty
        updated_empty["needs_fallback"] = need_empty
        if kw_info.get("style_analysis"):
            updated_empty["style_analysis"] = kw_info["style_analysis"]
        if kw_info.get("style_prompt"):
            updated_empty["trigger_prompt"] = kw_info["style_prompt"]
        return updated_empty, kw_info

    ref_physics = style_engine.compute_visual_physics_metrics(reference_image)
    fewshot_cases: List[Dict[str, Any]] = []
    fewshot_block = ""
    constraints_block = ""
    sweetspots_map: Dict[str, Dict[str, Any]] = {}
    cand_fns = [str(c.get("filename") or "") for c in catalog]
    try:
        from . import memory_engine as _me
        fewshot_cases = _me.retrieve_fewshot_cases(reference_image, base_model=base_model_id, top_k=3)
        fewshot_block = _me.format_fewshot_prompt_block(fewshot_cases)
        constraints_block = _me.format_constraints_prompt_block(base_model=base_model_id, candidate_filenames=cand_fns)
        sweetspots_map = _me.compute_sweetspot_weights(base_model_id)
    except Exception:
        try:
            import memory_engine as _me  # type: ignore
            fewshot_cases = _me.retrieve_fewshot_cases(reference_image, base_model=base_model_id, top_k=3)
            fewshot_block = _me.format_fewshot_prompt_block(fewshot_cases)
            constraints_block = _me.format_constraints_prompt_block(base_model=base_model_id, candidate_filenames=cand_fns)
            sweetspots_map = _me.compute_sweetspot_weights(base_model_id)
        except Exception:
            fewshot_cases = []
            fewshot_block = ""
            constraints_block = ""
            sweetspots_map = {}

    extra_grounding_parts = [ref_physics["summary_zh"]]
    if fewshot_block:
        extra_grounding_parts.append(fewshot_block)
    if constraints_block:
        extra_grounding_parts.append(constraints_block)
    extra_grounding_block = "\n\n".join(extra_grounding_parts)

    ref_detail = style_engine.extract_reference_detail_crop(
        reference_image, crop_frac=0.48, target_max=896 if hd_precision_mode else 768
    )
    previewed_all = [c for c in catalog if c.get("has_preview")]
    fallback_top9 = [c for c in (local_result.get("top_candidates") or previewed_all) if c.get("has_preview")][:9]

    hd_candidates: List[Dict[str, Any]] = []
    stage1_cue = ""
    pipeline_mode = "single_stage_hd"

    # --- Stage 1: Fast Full-Catalog Semantic Shortlist (breaks 16-tile tone-sorting blind spot!) ---
    if len(previewed_all) > 9:
        try:
            s1_lines = _format_catalog_lines(catalog)
            s1_prompt = (
                _STAGE1_SHORTLIST_PROMPT.format(
                    num_catalog=len(catalog),
                    shortlist_max=9,
                    cand_list="\n".join(s1_lines),
                )
                + "\n\n"
                + extra_grounding_block
            )
            s1_raw = call_vlm_with_images(
                s1_prompt,
                [reference_image, ref_detail],
                provider_override=provider_override,
                max_tokens=1024,
                timeout=60,
                thinking_mode="disabled",
                image_max_side=1152 if hd_precision_mode else 960,
                image_quality=88 if hd_precision_mode else 85,
                expect_json=True,
            )
            s1_parsed = _extract_json_from_text(s1_raw)
            stage1_cue = str(s1_parsed.get("style_cue") or "").strip()
            raw_ids = s1_parsed.get("shortlist") or []
            picked_indices = set()
            for rid in raw_ids:
                m_num = re.search(r"\d+", str(rid))
                if not m_num:
                    continue
                one_based = int(m_num.group(0))
                if 1 <= one_based <= len(catalog):
                    c_item = catalog[one_based - 1]
                    if c_item.get("has_preview") and c_item["index"] not in picked_indices:
                        picked_indices.add(c_item["index"])
                        hd_candidates.append(c_item)
                        if len(hd_candidates) >= 9:
                            break
            # Top up to 9 with diverse backups if semantic shortlist had bare/fewer than 6 previewed items
            if len(hd_candidates) < 6:
                for b_item in fallback_top9:
                    if b_item["index"] not in picked_indices:
                        picked_indices.add(b_item["index"])
                        hd_candidates.append(b_item)
                        if len(hd_candidates) >= 9:
                            break
            if hd_candidates:
                pipeline_mode = "two_stage_hd"
        except Exception:
            hd_candidates = []

    if not hd_candidates:
        hd_candidates = previewed_all[:9] if len(previewed_all) <= 9 else fallback_top9

    # --- Stage 2: HD 3x3 Visual Final Review (360x360 multi-sample/benchmark tiles + detail crop + full catalog) ---
    images_to_send: List[Image.Image] = [reference_image, ref_detail]
    tile_by_idx: Dict[int, int] = {}
    prof_name_eff = str(local_result.get("profile_name") or "")
    if hd_candidates:
        hd_sheet = style_engine.render_hd_candidate_sheet(
            hd_candidates,
            max_items=9,
            tile_size=400 if hd_precision_mode else 360,
            tile_prefix="高清图",
            profile_name=prof_name_eff,
        )
        images_to_send.append(hd_sheet)
        tile_by_idx = {c["index"]: ti for ti, c in enumerate(hd_candidates, 1)}

    cand_lines = _format_catalog_lines(catalog, tile_by_idx=tile_by_idx, tile_prefix="高清图")

    if hd_candidates:
        sheet_clause = f"、【图3：语义初筛 Top {len(hd_candidates)} 候选 LoRA 高清大图拼图（标注 [高清图1]..[高清图{len(hd_candidates)}]）】"
        if stage1_cue:
            sheet_clause += f"（初筛画风线索：{stage1_cue}）"
    else:
        sheet_clause = "（当前本地均为无封面裸文件，请结合清单中的文件名、触发词、效果说明与训练词综合判断）"

    prompt = _HYBRID_RERANK_PROMPT.format(
        max_loras=max_loras,
        sheet_clause=sheet_clause,
        extra_grounding_block=extra_grounding_block,
        num_catalog=len(catalog),
        max_single=round(max_single_weight, 2),
        max_total=round(max_total_weight, 2),
        cand_list="\n".join(cand_lines),
    )

    raw = call_vlm_with_images(
        prompt,
        images_to_send,
        provider_override=provider_override,
        max_tokens=8192,
        timeout=120,
        image_max_side=1536 if hd_precision_mode else 1280,
        image_quality=92 if hd_precision_mode else 88,
        expect_json=True,
    )
    parsed = _extract_json_from_text(raw)

    anti_styles = [str(x).strip().lower() for x in (parsed.get("anti_styles") or []) if str(x).strip()]

    broad = [str(x).strip() for x in (parsed.get("broad_tags") or []) if str(x).strip()][:3]
    specific = [str(x).strip() for x in (parsed.get("specific_terms") or []) if str(x).strip()][:3]
    keywords: List[str] = []
    for kw in broad + specific:
        if kw and kw.lower() not in [k.lower() for k in keywords]:
            keywords.append(kw)
    style_prompt = str(parsed.get("style_prompt") or "").strip()
    coverage = int(np.clip(int(parsed.get("local_coverage") or 70), 0, 100))
    vlm_need_civitai = bool(parsed.get("need_civitai", False))
    missing_aspects = str(parsed.get("missing_aspects") or "").strip()

    raw_analysis = parsed.get("analysis") if isinstance(parsed.get("analysis"), dict) else {}
    style_analysis = {
        k: str(raw_analysis.get(k) or "").strip()
        for k in ("lighting", "color", "brushwork", "style", "shadows", "texture")
        if str(raw_analysis.get(k) or "").strip()
    }

    # Apply validated VLM selections (free-mix: only deduplicate same-family versions & hard anti-style conflicts)
    vlm_picks = parsed.get("selected") or []
    new_matches: List[Dict[str, Any]] = []
    used_families = set()
    used_indices = set()

    for pick in vlm_picks:
        if not isinstance(pick, dict):
            continue
        try:
            raw_id = pick.get("id")
            if raw_id is not None:
                m_num = re.search(r"\d+", str(raw_id))
                one_based = int(m_num.group(0)) if m_num else 0
            else:
                one_based = int(pick.get("index", 0))
            w_raw = float(pick.get("weight", 0.55))
        except Exception:
            continue
        if one_based < 1 or one_based > len(catalog) or one_based in used_indices:
            continue
        c = catalog[one_based - 1]
        slot = c.get("slot", "general")
        fam = c.get("family") or style_engine.extract_family_key(c.get("filename", ""))
        if fam and fam in used_families:
            continue
        # Hard anti-style conflict guard (prevents e.g. heavy_impasto clashing with flat_cel)
        conflict_tag = _matches_anti_style(c, anti_styles)
        if conflict_tag is not None and len(vlm_picks) > 1:
            continue
        w = min(max(w_raw * float(weight_scale), 0.0), float(max_single_weight))
        if len(new_matches) > 0 and w < float(min_weight):
            continue
        used_indices.add(one_based)
        if fam:
            used_families.add(fam)
        ss_info = sweetspots_map.get(str(c.get("filename") or "").lower())
        new_matches.append({
            "index": c["index"],
            "rel_path": c["rel_path"],
            "filename": c["filename"],
            "display_name": c["display_name"],
            "slot": slot,
            "slot_label": c["slot_label"],
            "strength_model": round(max(w, float(min_weight)), 2),
            "strength_clip": 0.0,
            "sweetspot_range": ss_info["range_str"] if ss_info else "",
            "sweetspot_avg": ss_info["avg"] if ss_info else None,
            "tone_similarity": c.get("tone_similarity", 0.5),
            "triggers": c.get("triggers") or [],
            "civitai_url": c.get("civitai_url"),
            "preview_paths": c.get("preview_paths") or [],
            "preview_source": c.get("preview_source", "none"),
            "vlm_reason": str(pick.get("reason") or "").strip(),
        })
        if len(new_matches) >= max_loras:
            break

    # --- Optional Stage 3 (HD Precision Mode): Top-3 1v1 High-Res Tie-Breaker ---
    hd_tiebreak_used = False
    if hd_precision_mode and len(new_matches) >= 2:
        try:
            top_previewed = [m for m in new_matches if m.get("preview_paths")][:3]
            if len(top_previewed) >= 2:
                tb_imgs: List[Image.Image] = [reference_image, ref_detail]
                tb_lines: List[str] = []
                for ti, m in enumerate(top_previewed, 1):
                    tile_im, _ = style_engine._load_multi_sample_tile_pil(m.get("preview_paths") or [], (512, 512))
                    tb_imgs.append(tile_im)
                    tb_lines.append(
                        f"T{ti} | {m['display_name']} ({m['filename']}) | 槽位:{m['slot_label']} | 初审权重:{m['strength_model']:.2f} | 理由:{m.get('vlm_reason', '')}"
                    )
                tb_prompt = _STAGE3_HD_TIEBREAK_PROMPT.format(
                    top_n=len(top_previewed),
                    last_img_idx=2 + len(top_previewed),
                    top_list="\n".join(tb_lines),
                )
                tb_raw = call_vlm_with_images(
                    tb_prompt,
                    tb_imgs,
                    provider_override=provider_override,
                    max_tokens=1024,
                    timeout=60,
                    thinking_mode="disabled",
                    image_max_side=1280,
                    image_quality=90,
                    expect_json=True,
                )
                tb_parsed = _extract_json_from_text(tb_raw)
                adjs = tb_parsed.get("adjustments") or []
                if isinstance(adjs, list) and adjs:
                    drop_fns = set()
                    for adj in adjs:
                        if not isinstance(adj, dict):
                            continue
                        m_tid = re.search(r"\d+", str(adj.get("id") or ""))
                        if not m_tid:
                            continue
                        t1 = int(m_tid.group(0))
                        if not (1 <= t1 <= len(top_previewed)):
                            continue
                        target_m = top_previewed[t1 - 1]
                        if adj.get("keep") is False and len(new_matches) - len(drop_fns) > 1:
                            drop_fns.add(target_m["filename"])
                        else:
                            try:
                                nw = round(min(max(float(adj.get("weight", target_m["strength_model"])), float(min_weight)), float(max_single_weight)), 2)
                                target_m["strength_model"] = nw
                            except Exception:
                                pass
                            if adj.get("reason"):
                                target_m["vlm_reason"] = f"🔬超清决胜：{str(adj['reason']).strip()}"
                    if drop_fns:
                        new_matches = [m for m in new_matches if m["filename"] not in drop_fns]
                    hd_tiebreak_used = True
                    pipeline_mode = "three_stage_hd_precision"
        except Exception:
            pass

    need_civitai, coverage_policy = compute_adaptive_coverage_decision(
        coverage=coverage,
        selected_matches=new_matches,
        catalog_size=len(catalog),
        vlm_need_civitai=vlm_need_civitai,
        missing_aspects=missing_aspects,
        base_model_id=base_model_id or str(local_result.get("base_model") or "krea2"),
        coverage_threshold_mode=coverage_threshold_mode,
        coverage_threshold=coverage_threshold,
    )

    updated = dict(local_result)
    updated["local_coverage"] = coverage
    updated["fit_score"] = round(coverage / 100.0, 3)
    updated["coverage_policy"] = coverage_policy
    updated["needs_fallback"] = need_civitai
    updated["physics_metrics"] = {k: v for k, v in ref_physics.items() if k != "summary_zh"}
    updated["anti_styles"] = anti_styles
    updated["fewshot_count"] = len(fewshot_cases)
    updated["review_pipeline"] = {
        "mode": pipeline_mode,
        "hd_tiles": len(hd_candidates),
        "catalog_total": len(catalog),
        "used_detail_crop": True,
        "used_physics": True,
        "fewshot_cases": len(fewshot_cases),
        "hd_precision_mode": bool(hd_precision_mode),
        "hd_tiebreak_used": hd_tiebreak_used,
    }
    if style_analysis:
        updated["style_analysis"] = style_analysis
    if new_matches:
        tot = sum(m["strength_model"] for m in new_matches)
        if tot > float(max_total_weight) and tot > 1e-6:
            ratio = float(max_total_weight) / tot
            for m in new_matches:
                m["strength_model"] = round(m["strength_model"] * ratio, 2)
        for m in new_matches:
            m["strength_clip"] = round(m["strength_model"] * float(clip_weight_ratio), 2)

        updated["matches"] = new_matches
        merged_triggers: List[str] = []
        for m in new_matches:
            for t in m["triggers"]:
                if t not in merged_triggers:
                    merged_triggers.append(t)
        updated["trigger_prompt"] = ", ".join(merged_triggers)
        updated["needs_fallback"] = need_civitai

        thr_label = f"🤖 智能门槛 {coverage_policy['threshold']}%" if coverage_policy["mode"] == "auto" else f"🎛️ 手动门槛 {coverage_policy['threshold']}%"
        lines = [
            f"【RefStyle 在线视觉六维终审报告】档案：{updated['profile_name']}｜匹配覆盖度：{coverage}%（{thr_label}）",
            f"决策：{coverage_policy['reason']}",
        ]
        if style_analysis:
            lbl_map = {
                "lighting": "光影",
                "color": "色彩",
                "brushwork": "笔触",
                "style": "画风",
                "shadows": "阴影",
                "texture": "材质",
            }
            lines.append("-" * 42)
            for ak, azh in lbl_map.items():
                if style_analysis.get(ak):
                    lines.append(f"• {azh}：{style_analysis[ak]}")
        lines.append("-" * 42)
        for k, m in enumerate(new_matches, 1):
            rsn = f"\n   理由: {m['vlm_reason']}" if m.get("vlm_reason") else ""
            lines.append(
                f"{k}. [{m['slot_label']}] {m['display_name']}\n"
                f"   文件: {m['rel_path']}\n"
                f"   权重: Model={m['strength_model']:.2f} / CLIP={m['strength_clip']:.2f}{rsn}"
            )
        if updated["trigger_prompt"]:
            lines.append("-" * 42)
            lines.append(f"建议触发词：{updated['trigger_prompt']}")
        updated["report"] = "\n".join(lines)

    vlm_meta = {
        "local_coverage": coverage,
        "need_civitai": need_civitai,
        "coverage_policy": coverage_policy,
        "style_analysis": style_analysis,
        "broad_tags": broad,
        "specific_terms": specific,
        "keywords": keywords[:4],
        "style_prompt": style_prompt,
    }
    return updated, vlm_meta


# ---------------------------------------------------------------------------
# Civitai REST API Retrieval + Concurrent Preview Fetch + Pure-PIL Tone Rerank
# ---------------------------------------------------------------------------

def _resize_civitai_url(url: str, width: int = 384) -> str:
    if "image.civitai.com" in url:
        if "/original=true/" in url:
            return url.replace("/original=true/", f"/width={width}/")
        if re.search(r"/width=\d+/", url):
            return re.sub(r"/width=\d+/", f"/width={width}/", url)
    return url


def _pick_sfw_preview_urls(images: Sequence[Dict[str, Any]], max_imgs: int = 2) -> List[str]:
    urls: List[str] = []
    for im in images or []:
        u = str(im.get("url") or "").strip()
        if not u:
            continue
        t = str(im.get("type") or "image").lower()
        if t == "video" or u.lower().endswith((".mp4", ".webm", ".mov")):
            continue
        nsfw = im.get("nsfwLevel", 1)
        if isinstance(nsfw, str):
            nsfw = {"None": 1, "Soft": 2, "Mature": 4, "X": 8}.get(nsfw, 1)
        if int(nsfw) <= 2:
            urls.append(u)
            if len(urls) >= max_imgs:
                break
    return urls


def _fetch_civitai_candidates(
    keywords: Sequence[str],
    base_model: str = "Krea 2",
    limit_per_kw: int = 10,
    max_total_candidates: int = 18,
    base_models_list: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """Concurrent Civitai REST fetcher (~5x faster than serial queries), strictly locking base models."""
    cfg = config_manager.load_raw_config()
    proxies = config_manager.get_requests_proxies(cfg)
    civ_key = str(cfg.get("civitai_api_key") or "").strip()
    allow_soft = bool(cfg.get("allow_soft_nsfw_search", True))

    headers = {"User-Agent": _HTTP_UA, "Accept": "application/json"}
    if civ_key:
        headers["Authorization"] = f"Bearer {civ_key}"

    if base_models_list is not None:
        query_bases = [str(b).strip() for b in base_models_list if str(b).strip() and str(b).strip().lower() != "all"]
    else:
        bm_s = (base_model or "").strip()
        query_bases = [bm_s] if (bm_s and bm_s.lower() != "all") else []
    allowed_low = {b.lower() for b in query_bases}
    strict_base = len(allowed_low) > 0
    bases_to_call: List[Optional[str]] = list(query_bases) if strict_base else [None]

    tasks: List[Tuple[int, str, Optional[str]]] = []
    prio = 0
    for kw in keywords:
        q = str(kw or "").strip()
        if not q:
            continue
        for req_bm in bases_to_call:
            tasks.append((prio, q, req_bm))
            prio += 1

    if not tasks:
        return []

    def _query_one(task: Tuple[int, str, Optional[str]]) -> Tuple[int, str, List[Dict[str, Any]]]:
        p_idx, q, req_bm = task
        # IMPORTANT Civitai API constraint: NEVER pass `page` when `query` is present!
        params: Dict[str, Any] = {
            "types": "LORA",
            "query": q,
            "sort": "Most Downloaded",
            "limit": min(max(int(limit_per_kw), 1), 20),
            "primaryFileOnly": "true",
        }
        if not allow_soft:
            params["nsfw"] = "false"
        if req_bm:
            params["baseModels"] = req_bm
        try:
            r = requests.get(CIVITAI_MODELS_API, params=params, headers=headers, proxies=proxies, timeout=12)
            if r.status_code != 200:
                return p_idx, q, []
            return p_idx, q, list((r.json() or {}).get("items") or [])
        except Exception:
            return p_idx, q, []

    batch_results: List[Tuple[int, str, List[Dict[str, Any]]]] = []
    with ThreadPoolExecutor(max_workers=min(6, len(tasks))) as pool:
        futs = [pool.submit(_query_one, t) for t in tasks]
        for fut in as_completed(futs):
            try:
                batch_results.append(fut.result())
            except Exception:
                continue

    # Merge in deterministic keyword-priority order
    batch_results.sort(key=lambda x: x[0])
    dedup: Dict[int, Dict[str, Any]] = {}

    for _, q, items in batch_results:
        for m in items:
            if not isinstance(m, dict):
                continue
            # Filter out obvious character/celebrity models when tags explicitly mark character-only
            tags_low = {str(t).lower() for t in (m.get("tags") or [])}
            if "character" in tags_low and "style" not in tags_low and "concept" not in tags_low:
                continue

            versions = m.get("modelVersions") or []
            if not versions:
                continue
            # STRICT base-model version match: NEVER pick an incompatible baseModel version!
            chosen_ver = None
            if strict_base:
                for v in versions:
                    vbm = str(v.get("baseModel") or "").strip().lower()
                    if vbm in allowed_low:
                        chosen_ver = v
                        break
                if chosen_ver is None:
                    continue
            else:
                chosen_ver = versions[0]

            vid = int(chosen_ver.get("id") or 0)
            if not vid or vid in dedup:
                continue

            preview_urls = _pick_sfw_preview_urls(chosen_ver.get("images") or [], max_imgs=2)
            if not preview_urls:
                continue

            files = chosen_ver.get("files") or []
            dl_url = ""
            file_name = ""
            file_size_mb = 0.0
            for f in files:
                if f.get("primary") or f.get("type") == "Model":
                    dl_url = str(f.get("downloadUrl") or "")
                    file_name = str(f.get("name") or "").strip()
                    file_size_mb = round(float(f.get("sizeKB") or 0.0) / 1024.0, 1)
                    break
            if not dl_url:
                dl_url = f"https://civitai.com/api/download/models/{vid}"

            mid = int(m.get("id") or 0)
            tw = [str(w).strip() for w in (chosen_ver.get("trainedWords") or []) if str(w).strip()][:5]
            dedup[vid] = {
                "model_id": mid,
                "version_id": vid,
                "name": str(m.get("name") or f"Model {mid}"),
                "version_name": str(chosen_ver.get("name") or ""),
                "filename": file_name,
                "base_model": str(chosen_ver.get("baseModel") or ""),
                "trained_words": tw,
                "downloads": int(((m.get("stats") or {}).get("downloadCount")) or 0),
                "size_mb": file_size_mb,
                "civitai_url": f"https://civitai.com/models/{mid}?modelVersionId={vid}",
                "download_url": dl_url,
                "preview_urls": preview_urls,
                "matched_query": q,
            }
            if len(dedup) >= max_total_candidates:
                break
        if len(dedup) >= max_total_candidates:
            break

    return list(dedup.values())


def _download_preview_pil(url: str, proxies: Optional[Dict[str, str]]) -> Optional[Image.Image]:
    resized = _resize_civitai_url(url, width=384)
    for target in ([resized, url] if resized != url else [url]):
        try:
            r = requests.get(target, headers={"User-Agent": _HTTP_UA}, proxies=proxies, timeout=10)
            if r.status_code == 200 and len(r.content) > 500:
                return Image.open(io.BytesIO(r.content)).convert("RGB")
        except Exception:
            continue
    return None


def _render_civitai_pil_sheet(
    images: Sequence[Image.Image],
    tile_size: int = 300,
    prefix: str = "C",
) -> Image.Image:
    """Render up to 9 in-memory PIL candidate thumbnails into a crisp labeled 3x3 contact sheet."""
    ims = list(images)[:9]
    n = max(1, len(ims))
    cols = min(3, n)
    rows = (n + cols - 1) // cols
    canvas = Image.new("RGB", (cols * tile_size, rows * tile_size), (15, 19, 28))
    draw = ImageDraw.Draw(canvas)
    for idx, im in enumerate(ims):
        r, c = divmod(idx, cols)
        x0, y0 = c * tile_size, r * tile_size
        tile = ImageOps.fit(im.convert("RGB"), (tile_size, tile_size), method=Image.Resampling.LANCZOS)
        canvas.paste(tile, (x0, y0))
        lbl = f" {prefix}{idx + 1} "
        draw.rectangle([x0 + 4, y0 + 4, x0 + 54, y0 + 26], fill=(10, 14, 24))
        draw.rectangle([x0 + 4, y0 + 4, x0 + 54, y0 + 26], outline=(251, 191, 36), width=2)
        draw.text((x0 + 10, y0 + 9), lbl, fill=(254, 243, 199))
    return canvas


def _summarize_civitai_verdict(
    ranked: List[Dict[str, Any]],
    existing_local_matches: Sequence[Dict[str, Any]],
    vlm_overall_verdict: str = "",
    dropped_count: int = 0,
) -> Tuple[str, str, bool, bool]:
    """Build deterministic top-level replacement summary & tone ('replace' | 'add' | 'keep')."""
    replaces = [x for x in ranked if x.get("replacement_action") == "replace" and not x.get("already_installed")]
    adds = [x for x in ranked if x.get("replacement_action") == "add" and not x.get("already_installed")]
    recalled = [x for x in ranked if x.get("auto_recalled")]
    drop_hint = f"（已视觉剔除 {dropped_count} 款媒介不符噪点）" if dropped_count > 0 else ""

    if replaces:
        top_r = replaces[0]
        parts = [f"🏆 榜单推荐替换：建议用 #{top_r.get('rank', 1)}《{top_r['name']}》替换原本地《{top_r.get('replace_target_name') or top_r.get('replace_target_filename')}》"]
        if len(replaces) > 1:
            parts.append(f"（另有 {len(replaces) - 1} 项可选替换）")
        elif adds:
            parts.append(f"（另可补缺 #{adds[0].get('rank', 2)}《{adds[0]['name']}》）")
        return "".join(parts) + drop_hint, "replace", True, bool(adds)

    if adds:
        if not existing_local_matches:
            top_ids = "、".join(f"#{x.get('rank', i + 1)}《{x['name']}》" for i, x in enumerate(adds[:2]))
            return (
                f"🏆 本地暂无风格 LoRA · 视觉精选榜单 Top {len(ranked)}：建议优先安装 {top_ids} 补缺起手{drop_hint}",
                "add",
                False,
                True,
            )
        top_a = adds[0]
        return (
            f"➕ 无需替换原有本地 LoRA · 建议安装 #{top_a.get('rank', 1)}《{top_a['name']}》补齐缺失画风维度{drop_hint}",
            "add",
            False,
            True,
        )

    if recalled:
        names = "、".join(x.get("local_display_name") or x["name"] for x in recalled)
        return (
            f"♻️ 榜单最佳项本地已安装（{names}），已自动召回挂载进上方本地配方，无需重复下载！{drop_hint}",
            "keep",
            False,
            False,
        )

    if vlm_overall_verdict and existing_local_matches:
        return f"✅ {vlm_overall_verdict}{drop_hint}", "keep", False, False
    if existing_local_matches:
        return f"✅ 经 C 站实图比对，当前本地配方已足够契合，本次榜单暂无更优替代项（建议保持原有不换）{drop_hint}", "keep", False, False
    return f"ℹ️ 已检索到 C 站候选榜单 Top {len(ranked)}，可按需选择安装参考{drop_hint}", "keep", False, False


def _visual_rank_and_plan_civitai(
    reference_image: Image.Image,
    prelim_entries: List[Tuple[float, float, Image.Image, str, Dict[str, Any]]],
    existing_local_matches: Sequence[Dict[str, Any]],
    *,
    top_k: int = 5,
    provider_override: Optional[str] = None,
    use_vlm_rerank: bool = True,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Fast VLM visual denoising + Top-K leaderboard ranking + explicit replacement verdict
    ('replace' existing local LoRA | 'add' missing dimension | 'keep' existing local untouched).
    Gracefully falls back to pure-PIL tone ranking when VLM is disabled or unavailable.
    """
    pool = prelim_entries[:9]
    local_list = [dict(m) for m in (existing_local_matches or [])]

    def _build_fallback_ranked() -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        default_act = "add" if len(local_list) == 0 else "keep"
        for rank_i, (comb, tone_sc, best_im, best_url, raw_c) in enumerate(pool[:top_k], 1):
            c = dict(raw_c)
            c["rank"] = rank_i
            c["visual_similarity"] = round(comb, 4)
            c["tone_similarity"] = round(tone_sc, 4)
            c["vlm_fit_score"] = int(round(comb * 100))
            c["recommended_weight"] = 0.60
            c["fit_reason"] = "按色调契合度与热度综合排序"
            c["replacement_action"] = default_act
            c["replace_target_filename"] = ""
            c["replace_target_rel_path"] = ""
            c["replace_target_name"] = ""
            c["replace_reason"] = ""
            c["best_preview_url"] = _resize_civitai_url(best_url, width=384)
            c["preview_b64"] = "data:image/jpeg;base64," + _pil_to_jpeg_b64(best_im, max_side=320, quality=80)
            out.append(c)
        summary, tone, has_rep, has_add = _summarize_civitai_verdict(out, local_list, "", 0)
        return out, {
            "vlm_ranked": False,
            "dropped_count": 0,
            "replacement_summary": summary,
            "verdict_tone": tone,
            "has_recommended_replacement": has_rep,
            "has_recommended_add": has_add,
        }

    if not use_vlm_rerank or not pool:
        return _build_fallback_ranked()

    try:
        cand_sheet = _render_civitai_pil_sheet([x[2] for x in pool], tile_size=300, prefix="C")
        if local_list:
            loc_lines = []
            for idx, m in enumerate(local_list, 1):
                slot_l = m.get("slot_label") or m.get("slot") or "画风"
                disp = m.get("display_name") or m.get("filename") or f"L{idx}"
                fn = m.get("filename") or ""
                w = float(m.get("strength_model") or 0.5)
                reason = str(m.get("vlm_reason") or "").strip()[:48]
                loc_lines.append(f"L{idx} | {disp} ({fn}) | 槽位:{slot_l} | 当前权重:{w:.2f}" + (f" | 说明:{reason}" if reason else ""))
            local_section = "\n".join(loc_lines)
        else:
            local_section = "（当前本地 0 款已匹配风格 LoRA — 属于空库补缺场景，replacement_action 禁止填 replace，只允许 add 或 keep）"

        cand_lines = []
        for idx, (comb, tone_sc, _, _, c) in enumerate(pool, 1):
            tw = ", ".join((c.get("trained_words") or [])[:3])
            cand_lines.append(
                f"C{idx} | {c.get('name')} | 底模:{c.get('base_model')} | {c.get('size_mb')}MB | 下载:{c.get('downloads')} | 初分:{int(round(comb * 100))}"
                + (f" | 触发词:{tw}" if tw else "")
            )

        prompt = _CIVITAI_VISUAL_RANK_PROMPT.format(
            cand_count=len(pool),
            top_k=min(top_k, len(pool)),
            local_section=local_section,
            cand_list="\n".join(cand_lines),
        )
        raw = call_vlm_with_images(
            prompt,
            [reference_image, cand_sheet],
            provider_override=provider_override,
            max_tokens=2048,
            timeout=55,
            thinking_mode="disabled",
            image_max_side=1024,
            image_quality=85,
            expect_json=True,
        )
        parsed = _extract_json_from_text(raw)
        ranking_raw = parsed.get("ranking") or []
        dropped_raw = parsed.get("dropped") or []
        overall_verdict = str(parsed.get("overall_verdict") or "").strip()

        if not isinstance(ranking_raw, list) or not ranking_raw:
            return _build_fallback_ranked()

        seen_ci = set()
        ranked_scored: List[Tuple[int, float, Dict[str, Any]]] = []
        for entry in ranking_raw:
            if not isinstance(entry, dict):
                continue
            m_cid = re.search(r"\d+", str(entry.get("id") or ""))
            if not m_cid:
                continue
            one_based = int(m_cid.group(0))
            if one_based < 1 or one_based > len(pool) or one_based in seen_ci:
                continue
            seen_ci.add(one_based)

            comb, tone_sc, best_im, best_url, raw_c = pool[one_based - 1]
            try:
                fit_score = int(np.clip(int(round(float(entry.get("fit_score", round(comb * 100))))), 0, 100))
            except Exception:
                fit_score = int(round(comb * 100))
            try:
                rec_w = round(float(np.clip(float(entry.get("recommended_weight", 0.60)), 0.20, 0.90)), 2)
            except Exception:
                rec_w = 0.60

            fit_reason = str(entry.get("fit_reason") or "").strip()
            act = str(entry.get("replacement_action") or "keep").strip().lower()
            if act not in ("replace", "add", "keep"):
                act = "add" if not local_list else "keep"

            rep_target_fn = ""
            rep_target_rel = ""
            rep_target_name = ""
            rep_reason = str(entry.get("replace_reason") or "").strip()

            if act == "replace":
                m_lid = re.search(r"\d+", str(entry.get("replace_local_id") or ""))
                l_idx = int(m_lid.group(0)) if m_lid else 0
                if local_list and 1 <= l_idx <= len(local_list) and fit_score >= 65:
                    target_m = local_list[l_idx - 1]
                    rep_target_fn = str(target_m.get("filename") or "")
                    rep_target_rel = str(target_m.get("rel_path") or rep_target_fn)
                    rep_target_name = str(target_m.get("display_name") or rep_target_fn)
                    if not rep_reason:
                        rep_reason = fit_reason or f"视觉契合度高于原本地《{rep_target_name}》"
                else:
                    # Strict guardrail: never emit fake replacement without valid local target & high score
                    act = "add" if (not local_list and fit_score >= 58) else "keep"
                    rep_reason = ""
            elif act == "add" and fit_score < 55:
                act = "keep"

            c = dict(raw_c)
            c["visual_similarity"] = round(comb, 4)
            c["tone_similarity"] = round(tone_sc, 4)
            c["vlm_fit_score"] = fit_score
            c["recommended_weight"] = rec_w
            c["fit_reason"] = fit_reason
            c["replacement_action"] = act
            c["replace_target_filename"] = rep_target_fn
            c["replace_target_rel_path"] = rep_target_rel
            c["replace_target_name"] = rep_target_name
            c["replace_reason"] = rep_reason
            c["best_preview_url"] = _resize_civitai_url(best_url, width=384)
            c["preview_b64"] = "data:image/jpeg;base64," + _pil_to_jpeg_b64(best_im, max_side=320, quality=80)
            ranked_scored.append((fit_score, comb, c))

        if not ranked_scored:
            return _build_fallback_ranked()

        ranked_scored.sort(key=lambda t: (-t[0], -t[1]))
        final_ranked: List[Dict[str, Any]] = []
        for rank_i, (_, _, c) in enumerate(ranked_scored[:top_k], 1):
            c["rank"] = rank_i
            final_ranked.append(c)

        dropped_cnt = max(len(dropped_raw) if isinstance(dropped_raw, list) else 0, len(pool) - len(seen_ci))
        summary, tone, has_rep, has_add = _summarize_civitai_verdict(
            final_ranked, local_list, overall_verdict, dropped_cnt
        )
        return final_ranked, {
            "vlm_ranked": True,
            "dropped_count": dropped_cnt,
            "replacement_summary": summary,
            "verdict_tone": tone,
            "has_recommended_replacement": has_rep,
            "has_recommended_add": has_add,
        }
    except Exception:
        return _build_fallback_ranked()


def search_and_rerank_civitai(
    reference_image: Image.Image,
    keywords: Sequence[str],
    base_model: str = "Krea 2",
    top_k: int = 5,
    style_prompt: str = "",
    base_models_list: Optional[Sequence[str]] = None,
    existing_local_matches: Optional[Sequence[Dict[str, Any]]] = None,
    provider_override: Optional[str] = None,
    use_vlm_rerank: bool = True,
) -> Dict[str, Any]:
    """
    Concurrently search Civitai for candidate style LoRAs STRICTLY matching `base_models_list` / `base_model`,
    download previews concurrently, pre-score with pure-PIL tone harmony, then run fast VLM visual denoising
    + Top-K leaderboard ranking + explicit replacement decision ('replace' | 'add' | 'keep').
    """
    t0 = time.perf_counter()
    cands = _fetch_civitai_candidates(
        keywords,
        base_model=base_model,
        limit_per_kw=10,
        max_total_candidates=18,
        base_models_list=base_models_list,
    )

    # If specific multi-word keywords returned few strict matches on a newer base model (e.g. MOSS Image),
    # broaden the STYLE keywords while STAYING STRICTLY LOCKED to the chosen base model!
    broad_note = ""
    strict_active = (
        bool(base_models_list)
        if base_models_list is not None
        else bool(base_model and base_model.lower() != "all")
    )
    if len(cands) < 3 and strict_active:
        broader_kws: List[str] = []
        for kw in keywords:
            for w in re.split(r"[\s/_-]+", str(kw or "")):
                wl = w.strip().lower()
                if len(wl) >= 4 and wl not in broader_kws and wl not in ("style", "lora", "art"):
                    broader_kws.append(wl)
        for fallback_kw in ("anime", "illustration", "style", "lighting"):
            if fallback_kw not in broader_kws:
                broader_kws.append(fallback_kw)
        more = _fetch_civitai_candidates(
            broader_kws[:4],
            base_model=base_model,
            limit_per_kw=10,
            max_total_candidates=18,
            base_models_list=base_models_list,
        )
        seen_vids = {c["version_id"] for c in cands}
        for item in more:
            if item["version_id"] not in seen_vids:
                cands.append(item)
                seen_vids.add(item["version_id"])
        if more:
            broad_note = f"（已严格锁定底模「{base_model}」并放宽画风词检索）"

    if not cands:
        strict_msg = (
            f"C 站暂未检索到严格适配「{base_model}」底模的画风 LoRA（已严格拦截不兼容的其他底模，避免下载后报错无法加载；请点下方平台直链检索）。"
            if strict_active
            else f"【C 站在线推荐】关键词 {list(keywords)} 未检索到可用风格 LoRA。"
        )
        return {
            "ok": True,
            "keywords": list(keywords),
            "base_model": base_model,
            "style_prompt": style_prompt,
            "results": [],
            "vlm_ranked": False,
            "dropped_count": 0,
            "replacement_summary": "",
            "verdict_tone": "keep",
            "elapsed_sec": round(time.perf_counter() - t0, 2),
            "report": strict_msg + (f"\n备用纯画风提示词：{style_prompt}" if style_prompt else ""),
        }

    cfg = config_manager.load_raw_config()
    proxies = config_manager.get_requests_proxies(cfg)

    # Fetch 1 primary preview per candidate (plus backup if 1st fails) concurrently for speed
    fetch_jobs: List[Tuple[int, int, str]] = []
    for ci, c in enumerate(cands):
        for pi, u in enumerate(c["preview_urls"][:2]):
            fetch_jobs.append((ci, pi, u))

    fetched_map: Dict[Tuple[int, int], Image.Image] = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {pool.submit(_download_preview_pil, u, proxies): (ci, pi) for ci, pi, u in fetch_jobs}
        for fut in as_completed(futs):
            key = futs[fut]
            im = fut.result()
            if im is not None:
                fetched_map[key] = im

    ref_tone = style_engine.compute_tone_descriptor(reference_image)
    max_dl = max((float(c.get("downloads") or 1) for c in cands), default=1.0)

    best_by_cand: Dict[int, Tuple[float, float, Image.Image, str]] = {}
    for (ci, pi), im in fetched_map.items():
        tone_sc = style_engine.compute_tone_harmony(ref_tone, style_engine.compute_tone_descriptor(im))
        dl_bonus = float(np.log1p(float(cands[ci].get("downloads") or 0)) / max(np.log1p(max_dl), 1.0))
        combined = 0.72 * tone_sc + 0.28 * dl_bonus
        if ci not in best_by_cand or combined > best_by_cand[ci][0]:
            best_by_cand[ci] = (combined, tone_sc, im, cands[ci]["preview_urls"][pi])

    prelim_sorted: List[Tuple[float, float, Image.Image, str, Dict[str, Any]]] = [
        (comb, tone_sc, best_im, best_url, cands[ci])
        for ci, (comb, tone_sc, best_im, best_url) in sorted(best_by_cand.items(), key=lambda kv: -kv[1][0])
    ]

    ranked, rank_meta = _visual_rank_and_plan_civitai(
        reference_image,
        prelim_sorted,
        existing_local_matches or [],
        top_k=top_k,
        provider_override=provider_override,
        use_vlm_rerank=use_vlm_rerank,
    )

    elapsed = round(time.perf_counter() - t0, 2)
    rank_tag = "视觉去噪精选榜单" if rank_meta.get("vlm_ranked") else "色调热度榜单"
    lines = [
        f"【C 站在线风格推荐 · {rank_tag} Top {len(ranked)}】严格锁定底模：{base_model}{broad_note}｜关键词：{', '.join(keywords)}｜耗时 {elapsed}s",
    ]
    if rank_meta.get("replacement_summary"):
        lines.append(rank_meta["replacement_summary"])
    if style_prompt:
        lines.append(f"VLM 拆解纯画风词：{style_prompt}")
    lines.append("-" * 42)
    for item in ranked:
        rk = item.get("rank", 1)
        act = item.get("replacement_action", "keep")
        if act == "replace":
            act_str = f"🔄 建议替换原《{item.get('replace_target_name')}》({item.get('replace_reason')})"
        elif act == "add":
            act_str = f"➕ 建议补缺新增（不换原有）"
        else:
            act_str = "⏸️ 暂不建议更换（原有已够用/仅备选）"
        tw_s = f" | 触发词: {', '.join(item['trained_words'])}" if item["trained_words"] else ""
        lines.append(
            f"#{rk} {item['name']} ({item['base_model']} · {item['size_mb']}MB · 视觉 {item.get('vlm_fit_score', 0)}分)\n"
            f"   决策: {act_str}\n"
            f"   评价: {item.get('fit_reason') or '契合参考图画风'} | 下载量: {item['downloads']}{tw_s}\n"
            f"   页面: {item['civitai_url']}"
        )

    return {
        "ok": True,
        "keywords": list(keywords),
        "base_model": base_model,
        "style_prompt": style_prompt,
        "results": ranked,
        "vlm_ranked": bool(rank_meta.get("vlm_ranked")),
        "dropped_count": int(rank_meta.get("dropped_count") or 0),
        "replacement_summary": str(rank_meta.get("replacement_summary") or ""),
        "verdict_tone": str(rank_meta.get("verdict_tone") or "keep"),
        "has_recommended_replacement": bool(rank_meta.get("has_recommended_replacement")),
        "has_recommended_add": bool(rank_meta.get("has_recommended_add")),
        "elapsed_sec": elapsed,
        "report": "\n".join(lines),
    }


_GENERIC_TRIGGER_STOPWORDS = {
    "masterpiece", "very aesthetic", "best quality", "anime", "anime style", "illustration",
    "lighting", "dramatic", "contrast", "(chiaroscuro)", "chiaroscuro", "style", "wet",
    "white", "yellow", "blue", "orange", "red", "black", "cinematic", "art nouveau",
    "cyberpunk anime", "translucent", "luminescent", "psychedelic", "surreal", "neon",
    "kaleidoscopic", "cel-shaded animation style", "manga_sketch",
}


def _extract_civitai_ids_from_url(url: str) -> Tuple[Optional[int], Optional[int]]:
    s = str(url or "")
    m_mid = re.search(r"/models/(\d+)", s)
    m_vid = re.search(r"modelVersionId=(\d+)", s)
    return (int(m_mid.group(1)) if m_mid else None), (int(m_vid.group(1)) if m_vid else None)


def _compact_alnum(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(s or "").lower())


def _normalize_lora_stem_key(filename: str) -> str:
    stem = Path(str(filename or "")).stem.lower()
    stem = re.sub(r"\s*\(\d+\)$", "", stem)
    stem = re.sub(r"(?:[-_.\s]+(?:epoch[-_]?\d+|step[-_]?\d+|ep\d+|st\d+|r\d+|v\d+(?:\.\d+)?|fp8|bf16|raw|krea2?))+$", "", stem)
    return _compact_alnum(stem)


def reconcile_civitai_with_local_library(
    updated_local: Dict[str, Any],
    civitai_res: Dict[str, Any],
    *,
    max_loras: int = 8,
    max_single_weight: float = 1.00,
    max_total_weight: float = 3.50,
    clip_weight_ratio: float = 0.6,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Cross-check EVERY Civitai recommendation against ALL locally installed LoRAs (active catalog
    + full disk scan across models/loras/) via 5-layer identity matching:
      1) Civitai `version_id`  2) Civitai `model_id`  3) exact/normalized `.safetensors` filename
      4) unique trigger word   5) compact model name containment
    Any Civitai hit that ALREADY exists on disk is:
      - Marked `already_installed=True` with `local_rel_path` (never telling user to re-download!)
      - Automatically recalled & mounted into `updated_local["matches"]` if VLM missed it!
    """
    results = list(civitai_res.get("results") or [])
    if not results:
        return updated_local, civitai_res

    catalog_items = list(updated_local.get("catalog_items") or [])
    installed_all = style_engine.collect_all_installed_loras_for_dedup(catalog_items)

    by_vid: Dict[int, Dict[str, Any]] = {}
    by_mid: Dict[int, Dict[str, Any]] = {}
    by_fn: Dict[str, Dict[str, Any]] = {}
    by_stem: Dict[str, Dict[str, Any]] = {}
    by_trig: Dict[str, Dict[str, Any]] = {}
    compact_pool: List[Tuple[str, str, Dict[str, Any]]] = []

    for loc in installed_all:
        if loc.get("is_character_path"):
            continue
        mid, vid = _extract_civitai_ids_from_url(str(loc.get("civitai_url") or ""))
        if vid and vid not in by_vid:
            by_vid[vid] = loc
        if mid and mid not in by_mid:
            by_mid[mid] = loc
        fn = str(loc.get("filename") or "").strip()
        if fn:
            by_fn.setdefault(fn.lower(), loc)
            sk = _normalize_lora_stem_key(fn)
            if len(sk) >= 6:
                by_stem.setdefault(sk, loc)
        for tr in loc.get("triggers") or []:
            tl = str(tr or "").strip().lower()
            if len(tl) >= 6 and tl not in _GENERIC_TRIGGER_STOPWORDS:
                by_trig.setdefault(tl, loc)
        fn_comp = _compact_alnum(Path(fn).stem)
        disp_comp = _compact_alnum(str(loc.get("display_name") or ""))
        if fn_comp or disp_comp:
            compact_pool.append((fn_comp, disp_comp, loc))

    existing_matches = [dict(m) for m in (updated_local.get("matches") or [])]
    matched_rel_low = {str(m.get("rel_path") or "").replace("\\", "/").lower() for m in existing_matches}
    matched_fn_low = {str(m.get("filename") or "").lower() for m in existing_matches}
    recalled_names: List[str] = []
    updated_results: List[Dict[str, Any]] = []

    for item in results:
        it = dict(item)
        hit_loc: Optional[Dict[str, Any]] = None
        hit_how = ""

        vid = int(it.get("version_id") or 0)
        mid = int(it.get("model_id") or 0)
        cfn = str(it.get("filename") or "").strip()
        cname = str(it.get("name") or "").strip()
        ctws = [str(w or "").strip().lower() for w in (it.get("trained_words") or []) if str(w or "").strip()]

        if vid and vid in by_vid:
            hit_loc, hit_how = by_vid[vid], "version_id"
        elif mid and mid in by_mid:
            hit_loc, hit_how = by_mid[mid], "model_id"
        elif cfn and cfn.lower() in by_fn:
            hit_loc, hit_how = by_fn[cfn.lower()], "filename"
        elif cfn:
            sk = _normalize_lora_stem_key(cfn)
            if len(sk) >= 6 and sk in by_stem:
                hit_loc, hit_how = by_stem[sk], "stem"
        if hit_loc is None:
            for tw in ctws:
                if len(tw) >= 6 and tw not in _GENERIC_TRIGGER_STOPWORDS and tw in by_trig:
                    hit_loc, hit_how = by_trig[tw], "trigger"
                    break
        if hit_loc is None:
            c_comp = _compact_alnum(cname)
            if len(c_comp) >= 8:
                for fn_c, disp_c, loc in compact_pool:
                    if (fn_c and (c_comp in fn_c or (len(fn_c) >= 8 and fn_c in c_comp))) or (
                        disp_c and len(disp_c) >= 8 and (c_comp in disp_c or disp_c in c_comp)
                    ):
                        hit_loc, hit_how = loc, "name"
                        break

        if hit_loc is not None:
            loc_rel = str(hit_loc.get("rel_path") or hit_loc.get("rel_posix") or hit_loc.get("filename") or "")
            loc_fn = str(hit_loc.get("filename") or Path(loc_rel).name)
            loc_disp = str(hit_loc.get("display_name") or Path(loc_fn).stem)
            it["already_installed"] = True
            it["local_rel_path"] = loc_rel
            it["local_display_name"] = loc_disp
            it["local_match_how"] = hit_how
            it["replacement_action"] = "installed_local"
            it["replace_target_filename"] = ""
            it["replace_target_rel_path"] = ""
            it["replace_target_name"] = ""
            it["replace_reason"] = ""

            rel_norm = loc_rel.replace("\\", "/").lower()
            already_in_recipe = (rel_norm in matched_rel_low) or (loc_fn.lower() in matched_fn_low)
            if not already_in_recipe and len(existing_matches) < max_loras:
                recall_w = round(min(float(max_single_weight), 0.65), 2)
                recalled_entry = {
                    "index": int(hit_loc.get("index", -1)),
                    "rel_path": loc_rel,
                    "filename": loc_fn,
                    "display_name": loc_disp,
                    "slot": str(hit_loc.get("slot") or "general"),
                    "slot_label": str(hit_loc.get("slot_label") or "本地召回"),
                    "strength_model": recall_w,
                    "strength_clip": round(recall_w * float(clip_weight_ratio), 2),
                    "tone_similarity": float(it.get("tone_similarity") or 0.7),
                    "triggers": list(hit_loc.get("triggers") or it.get("trained_words") or [])[:4],
                    "civitai_url": str(hit_loc.get("civitai_url") or it.get("civitai_url") or ""),
                    "preview_paths": list(hit_loc.get("preview_paths") or []),
                    "preview_source": str(hit_loc.get("preview_source") or "local"),
                    "vlm_reason": f"♻️ 本地库已安装（经 C 站检索核验自动召回挂载，匹配方式：{hit_how}）",
                    "recalled_from_civitai": True,
                }
                existing_matches.insert(0, recalled_entry)
                matched_rel_low.add(rel_norm)
                matched_fn_low.add(loc_fn.lower())
                recalled_names.append(loc_disp)
                it["auto_recalled"] = True
            else:
                it["auto_recalled"] = False
        else:
            it["already_installed"] = False
            it["auto_recalled"] = False

        updated_results.append(it)

    new_local = dict(updated_local)
    new_civ = dict(civitai_res)
    new_civ["results"] = updated_results
    new_civ["recalled_local_names"] = recalled_names

    if recalled_names:
        # Respect max_total_weight cap cleanly after recall
        tot = sum(float(m.get("strength_model") or 0.0) for m in existing_matches)
        if tot > float(max_total_weight) and tot > 1e-6:
            ratio = float(max_total_weight) / tot
            for m in existing_matches:
                m["strength_model"] = round(float(m["strength_model"]) * ratio, 2)
                m["strength_clip"] = round(float(m["strength_model"]) * float(clip_weight_ratio), 2)
        new_local["matches"] = existing_matches
        merged_trigs: List[str] = []
        for m in existing_matches:
            for t in m.get("triggers") or []:
                if t and t not in merged_trigs:
                    merged_trigs.append(t)
        new_local["trigger_prompt"] = ", ".join(merged_trigs)
        recall_note = f"♻️ 已自动核验并从本地库召回 {len(recalled_names)} 款已安装 LoRA：{'、'.join(recalled_names)}（已加入上方本地配方，无需重复下载）"
        new_civ["recall_note"] = recall_note
        if new_local.get("report"):
            new_local["report"] = recall_note + "\n" + str(new_local["report"])

    # Refresh top-level replacement summary after local dedup so installed items never claim to need replacement
    if any(x.get("already_installed") for x in updated_results):
        summary, tone, has_rep, has_add = _summarize_civitai_verdict(
            updated_results,
            new_local.get("matches") or [],
            "",
            int(new_civ.get("dropped_count") or 0),
        )
        new_civ["replacement_summary"] = summary
        new_civ["verdict_tone"] = tone
        new_civ["has_recommended_replacement"] = has_rep
        new_civ["has_recommended_add"] = has_add

    return new_local, new_civ


def run_deferred_civitai_search(
    reference_image: Image.Image,
    *,
    keywords: Sequence[str],
    existing_local_matches: Sequence[Dict[str, Any]],
    profile_name: str = "default_style",
    base_model: str = "krea2",
    custom_base_model: str = "",
    style_prompt: str = "",
    max_loras: int = 8,
    max_single_weight: float = 1.00,
    max_total_weight: float = 3.50,
    clip_weight_ratio: float = 0.6,
    provider_override: Optional[str] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Run Civitai concurrent search + 3x3 VLM ranking + local 5-way recall asynchronously without blocking main match."""
    base_spec = config_manager.resolve_base_model_spec(base_model, custom_base_model)
    civ_base = str(base_spec.get("civitai_base") or "All")
    civ_bases = list(base_spec.get("civitai_bases") or ([] if civ_base.lower() == "all" else [civ_base]))
    base_disp = str(base_spec.get("display_name") or civ_base)
    kws = [str(k).strip() for k in (keywords or []) if str(k).strip()][:4]
    extra_links = build_platform_search_links(kws, base_spec)
    temp_local: Dict[str, Any] = {
        "profile_name": profile_name,
        "base_model": base_spec["id"],
        "matches": list(existing_local_matches or []),
        "trigger_prompt": "",
        "report": "",
    }
    if not kws:
        return temp_local, {
            "ok": True,
            "triggered": True,
            "base_model": base_disp,
            "style_prompt": style_prompt,
            "results": [],
            "search_links": extra_links,
            "report": f"本地暂无足够的 {base_disp} 风格 LoRA，可通过下方平台直链检索补充。",
        }
    try:
        civitai_res = search_and_rerank_civitai(
            reference_image,
            keywords=kws,
            base_model=civ_base,
            top_k=5,
            style_prompt=style_prompt,
            base_models_list=civ_bases,
            existing_local_matches=list(existing_local_matches or []),
            provider_override=provider_override,
            use_vlm_rerank=True,
        )
        civitai_res["triggered"] = True
        civitai_res["deferred"] = False
        civitai_res["base_model"] = base_disp
        civitai_res["search_links"] = extra_links
        if base_spec.get("extra_search_platforms"):
            civitai_res["platform_note"] = (
                f"已严格锁定「{base_disp}」底模检索（绝不混入 Krea 2 / SDXL / Illustrious 不兼容模型）；也可点下方 HuggingFace / LiblibAI 补充搜索。"
            )
        reconciled_local, civitai_res = reconcile_civitai_with_local_library(
            temp_local,
            civitai_res,
            max_loras=max_loras,
            max_single_weight=max_single_weight,
            max_total_weight=max_total_weight,
            clip_weight_ratio=clip_weight_ratio,
        )
        return reconciled_local, civitai_res
    except Exception as e:
        return temp_local, {
            "ok": False,
            "triggered": True,
            "deferred": False,
            "base_model": base_disp,
            "style_prompt": style_prompt,
            "results": [],
            "search_links": extra_links,
            "report": f"【C 站检索异常】{_sanitize_error_msg(str(e))}（仍可点下方 HuggingFace / LiblibAI / Civitai 链接直接搜索）",
        }


def run_online_pipeline(
    reference_image: Image.Image,
    local_result: Dict[str, Any],
    civitai_base_model: str = "Krea 2",
    max_loras: int = 8,
    max_single_weight: float = 1.00,
    max_total_weight: float = 3.50,
    min_weight: float = 0.15,
    clip_weight_ratio: float = 0.6,
    slot_exclusive: bool = False,
    weight_scale: float = 1.0,
    provider_override: Optional[str] = None,
    manual_query: str = "",
    base_model: str = "",
    custom_base_model: str = "",
    coverage_threshold_mode: str = "manual",
    coverage_threshold: int = 100,
    hd_precision_mode: bool = True,
    defer_civitai: bool = False,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Primary Online-First Visual Review + Multi-Base-Model Output Pipeline:
      1) If user passed manual English style keywords -> directly search Civitai (no VLM key needed).
      2) If target base model is NAI (`nai_prompt` mode) -> directly generate NAI V4/V4.5 artist string
         + Danbooru style tags + tailored negative tags (no local LoRA required).
      3) Otherwise run full-catalog + contact-sheet 6-dimension VLM visual review (`hybrid_rerank_local_with_vlm`).
      4) Automatically query Civitai Top-5 (+ HuggingFace / LiblibAI links for MOSS / Z-Image / Custom)
         when local coverage is insufficient or local library has no LoRAs for the chosen base model.
    """
    updated_local = local_result
    vlm_meta: Dict[str, Any] = {}
    base_spec = config_manager.resolve_base_model_spec(base_model or civitai_base_model, custom_base_model)
    civ_base = str(base_spec.get("civitai_base") or "All")
    civ_bases = list(base_spec.get("civitai_bases") or ([] if civ_base.lower() == "all" else [civ_base]))
    base_disp = str(base_spec.get("display_name") or civ_base)

    # 1) Optional manual keyword override (works even without VLM API key!)
    manual_kws = [x.strip() for x in re.split(r"[,;\n]+", manual_query or "") if x.strip()]
    if manual_kws:
        civitai_res = search_and_rerank_civitai(
            reference_image,
            keywords=manual_kws[:4],
            base_model=civ_base,
            top_k=5,
            base_models_list=civ_bases,
            existing_local_matches=updated_local.get("matches") or [],
            provider_override=provider_override,
            use_vlm_rerank=False,
        )
        civitai_res["triggered"] = True
        civitai_res["base_model"] = base_disp
        civitai_res["search_links"] = build_platform_search_links(manual_kws[:4], base_spec)
        return updated_local, civitai_res

    # 2) NAI (NovelAI V4/V4.5) Direct Artist-String Mode (No Local LoRA Required)
    if base_spec.get("mode") == "nai_prompt":
        try:
            updated_local = analyze_style_for_nai_vlm(
                reference_image,
                local_result,
                provider_override=provider_override,
            )
            return updated_local, {
                "ok": True,
                "triggered": False,
                "results": [],
                "report": "✨ 已生成 NAI (NovelAI V4/V4.5) 专属画师串与标签配方，无需挂载本地 LoRA。",
            }
        except Exception as e:
            vlm_warning = _sanitize_error_msg(str(e))
            updated_local = dict(updated_local)
            updated_local["vlm_error"] = vlm_warning
            updated_local["report"] = (
                f"NAI 画师串生成失败：{vlm_warning}\n"
                f"请点右上角「⚙️ 设置」配置 DeepSeek / Gemini / Ollama 视觉模型 API。"
            )
            return updated_local, {
                "ok": False,
                "triggered": False,
                "results": [],
                "report": f"NAI 画师串生成失败：{vlm_warning}",
            }

    # 3) Standard LoRA Base Models: 6-dimension online visual review against filtered local catalog
    try:
        updated_local, vlm_meta = hybrid_rerank_local_with_vlm(
            reference_image,
            local_result,
            max_loras=max_loras,
            max_single_weight=max_single_weight,
            max_total_weight=max_total_weight,
            min_weight=min_weight,
            clip_weight_ratio=clip_weight_ratio,
            slot_exclusive=slot_exclusive,
            weight_scale=weight_scale,
            provider_override=provider_override,
            coverage_threshold_mode=coverage_threshold_mode,
            coverage_threshold=coverage_threshold,
            base_model_id=str(base_spec.get("id") or "krea2"),
            hd_precision_mode=hd_precision_mode,
        )
    except Exception as e:
        vlm_warning = _sanitize_error_msg(str(e))
        updated_local = dict(updated_local)
        updated_local["vlm_error"] = vlm_warning
        updated_local["report"] = (
            f"在线视觉审查未完成：{vlm_warning}\n"
            f"请点右上角「⚙️ 设置」配置 DeepSeek / Gemini / Ollama 视觉模型 API（或使用下方免 VLM 关键词直搜 C 站）。"
        )
        return updated_local, {
            "ok": False,
            "triggered": True,
            "results": [],
            "report": f"在线视觉审查失败：{vlm_warning}",
        }

    if not vlm_meta.get("need_civitai", False):
        pol = vlm_meta.get("coverage_policy") or {}
        pol_hint = f"（{pol['reason']}）" if pol.get("reason") else ""
        return updated_local, {
            "ok": True,
            "triggered": False,
            "style_prompt": vlm_meta.get("style_prompt", ""),
            "results": [],
            "report": f"【在线视觉审查通过 · {base_disp}】本地匹配覆盖度 {vlm_meta.get('local_coverage', 0)}%{pol_hint}，无需额外在线补货。"
                      + (f"\n辅助画风词：{vlm_meta['style_prompt']}" if vlm_meta.get("style_prompt") else ""),
        }

    # 4) Local coverage low or empty -> search Civitai Top 5 + multi-platform search links
    keywords = vlm_meta.get("keywords") or []
    style_prompt = vlm_meta.get("style_prompt") or ""
    extra_links = build_platform_search_links(keywords, base_spec)
    if not keywords:
        return updated_local, {
            "ok": True,
            "triggered": True,
            "base_model": base_disp,
            "style_prompt": style_prompt,
            "results": [],
            "search_links": extra_links,
            "report": f"本地暂无足够的 {base_disp} 风格 LoRA，可通过下方平台直链检索补充。",
        }

    if defer_civitai:
        return updated_local, {
            "ok": True,
            "triggered": True,
            "deferred": True,
            "base_model": base_disp,
            "keywords": keywords,
            "style_prompt": style_prompt,
            "results": [],
            "search_links": extra_links,
            "report": f"⚡ 本地结果已抢先呈现！正在后台异步检索 C 站「{base_disp}」精选榜单（不阻塞当前操作）...",
        }

    try:
        civitai_res = search_and_rerank_civitai(
            reference_image,
            keywords=keywords,
            base_model=civ_base,
            top_k=5,
            style_prompt=style_prompt,
            base_models_list=civ_bases,
            existing_local_matches=updated_local.get("matches") or [],
            provider_override=provider_override,
            use_vlm_rerank=True,
        )
        civitai_res["triggered"] = True
        civitai_res["base_model"] = base_disp
        civitai_res["search_links"] = extra_links
        if base_spec.get("extra_search_platforms"):
            civitai_res["platform_note"] = (
                f"已严格锁定「{base_disp}」底模检索（绝不混入 Krea 2 / SDXL / Illustrious 不兼容模型）；也可点下方 HuggingFace / LiblibAI 补充搜索。"
            )
        updated_local, civitai_res = reconcile_civitai_with_local_library(
            updated_local,
            civitai_res,
            max_loras=max_loras,
            max_single_weight=max_single_weight,
            max_total_weight=max_total_weight,
            clip_weight_ratio=clip_weight_ratio,
        )
        return updated_local, civitai_res
    except Exception as e:
        return updated_local, {
            "ok": False,
            "triggered": True,
            "base_model": base_disp,
            "style_prompt": style_prompt,
            "results": [],
            "search_links": extra_links,
            "report": f"【C 站检索异常】{_sanitize_error_msg(str(e))}（仍可点下方 HuggingFace / LiblibAI / Civitai 链接直接搜索）",
        }
