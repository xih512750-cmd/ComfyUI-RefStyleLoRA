"""
Style Breakdown Prompts, NAI Artist-String Recipe, Adaptive Coverage Policy,
Anti-Style Guard, Local Style Reranking & Batch Style-Note Generation.

Domain layer: depends ONLY on stdlib, NumPy, Pillow, `infra.*`, and `domain.visual_metrics`.
External services (contact-sheet rendering, Few-Shot memory grounding, index building)
are cleanly injected by the `services` layer via optional callbacks/parameters.
"""

from __future__ import annotations

import re
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageOps

from ..infra import config, lora_fs, vlm_client
from . import visual_metrics

CIVITAI_BASE_MODELS = list(config.BASE_MODEL_NODE_CHOICES)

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
      - "auto": Dynamically computes threshold (50%-85%) from local catalog richness,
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


def extract_style_keywords_vlm(
    reference_image: Image.Image,
    provider_override: Optional[str] = None,
) -> Dict[str, Any]:
    raw = vlm_client.call_vlm_with_images(
        _EXTRACT_STYLE_PROMPT,
        [reference_image],
        provider_override=provider_override,
        max_tokens=4096,
        timeout=90,
        expect_json=True,
    )
    parsed = vlm_client._extract_json_from_text(raw)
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
    raw = vlm_client.call_vlm_with_images(
        _NAI_STYLE_RECIPE_PROMPT,
        [reference_image],
        provider_override=provider_override,
        max_tokens=6144,
        timeout=120,
        expect_json=True,
    )
    parsed = vlm_client._extract_json_from_text(raw)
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


def _fallback_simple_detail_crop(reference_image: Image.Image, crop_frac: float = 0.48, target_max: int = 768) -> Image.Image:
    rgb = reference_image.convert("RGB")
    w, h = rgb.size
    if min(w, h) < 280:
        return rgb
    cw, ch = max(224, int(round(w * crop_frac))), max(224, int(round(h * crop_frac)))
    x0, y0 = max(0, (w - cw) // 2), max(0, int((h - ch) * 0.25))
    crop = rgb.crop((x0, y0, min(w, x0 + cw), min(h, y0 + ch)))
    if max(crop.size) > target_max:
        crop.thumbnail((target_max, target_max), Image.Resampling.LANCZOS)
    return crop


def _fallback_simple_tile(preview_paths: Sequence[str], size: Tuple[int, int]) -> Tuple[Image.Image, str]:
    for p in preview_paths:
        if p and not str(p).startswith("<") and Path(p).is_file():
            try:
                return ImageOps.fit(Image.open(p).convert("RGB"), size, method=Image.Resampling.LANCZOS), ""
            except Exception:
                continue
    return Image.new("RGB", size, (36, 40, 52)), ""


def _fallback_simple_sheet(candidates: Sequence[Dict[str, Any]], max_items: int = 9, tile_size: int = 360, **_kw: Any) -> Image.Image:
    items = list(candidates)[:max_items]
    n = max(1, len(items))
    cols = 1 if n == 1 else (2 if n <= 4 else 3)
    rows = (n + cols - 1) // cols
    canvas = Image.new("RGB", (cols * tile_size, rows * tile_size), (18, 22, 32))
    for idx, c in enumerate(items):
        r, col = divmod(idx, cols)
        tile, _ = _fallback_simple_tile(c.get("preview_paths") or [], (tile_size, tile_size))
        canvas.paste(tile, (col * tile_size, r * tile_size))
    return canvas


def auto_generate_style_notes_vlm(
    profile_name: str = "default_style",
    base_model: str = "krea2",
    custom_base_model: str = "",
    overwrite_existing: bool = False,
    provider_override: Optional[str] = None,
    only_rel_posix: Optional[str] = None,
    *,
    ensure_index_fn: Optional[Callable[[], Any]] = None,
    hd_sheet_fn: Optional[Callable[..., Image.Image]] = None,
) -> Dict[str, Any]:
    """
    Batch-generate concise Chinese 6-dim style descriptions for local style LoRAs lacking notes:
      - Previewed LoRAs: 9 per HD 3x3 contact sheet, thinking_mode="disabled" (ultra-fast & cheap!)
      - Bare LoRAs without previews: 20 per text-only call using filename + triggers + `ss_tag_frequency`
    Persists permanently to `ComfyUI/user/.../lora_notes/<profile>.json` and patches `index_cache/<profile>.json`.
    """
    t0 = time.perf_counter()
    base_spec = config.resolve_base_model_spec(base_model, custom_base_model)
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

    idx_p = lora_fs.get_profile_cache_path(profile_name)
    if not idx_p.is_file() and ensure_index_fn is not None:
        ensure_index_fn()

    meta = lora_fs.load_index(profile_name)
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
            p and not str(p).startswith("<") and Path(p).is_file()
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
    render_sheet = hd_sheet_fn or _fallback_simple_sheet

    # 1) Visual batches (9 per HD 3x3 sheet, disabled thinking -> ~2-4s/batch)
    for start in range(0, len(targets_vis), 9):
        batch = targets_vis[start:start + 9]
        sheet = render_sheet(batch, max_items=9, tile_size=360, tile_prefix="N")
        blines: List[str] = []
        for idx, it in enumerate(batch, 1):
            trigs = ", ".join((it.get("triggers") or [])[:3])
            ttags = ", ".join((it.get("training_tags") or [])[:5])
            extra = " | ".join(x for x in (f"触发词:{trigs}" if trigs else "", f"训练词:{ttags}" if ttags else "") if x)
            blines.append(
                f"N{idx} [{config.SLOT_LABELS_ZH.get(it.get('slot', 'general'), it.get('slot', ''))}] "
                f"{it.get('display_name') or it.get('filename')}" + (f" | {extra}" if extra else "")
            )
        prompt = _AUTO_NOTE_VISUAL_PROMPT.format(count=len(batch), batch_list="\n".join(blines))
        try:
            raw = vlm_client.call_vlm_with_images(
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
            parsed = vlm_client._extract_json_from_text(raw)
            nmap = parsed.get("notes") if isinstance(parsed.get("notes"), dict) else parsed
            if isinstance(nmap, dict):
                for idx, it in enumerate(batch, 1):
                    val = str(nmap.get(f"N{idx}") or nmap.get(str(idx)) or "").strip()
                    if val:
                        notes_patch[str(it.get("rel_posix") or it.get("filename")).lower()] = val
        except Exception as e:
            errors.append(vlm_client._sanitize_error_msg(str(e)))

    # 2) Bare text-only batches (up to 20 per call)
    for start in range(0, len(targets_txt), 20):
        batch = targets_txt[start:start + 20]
        blines = []
        for idx, it in enumerate(batch, 1):
            trigs = ", ".join((it.get("triggers") or [])[:4])
            ttags = ", ".join((it.get("training_tags") or [])[:6])
            extra = " | ".join(x for x in (f"触发词:{trigs}" if trigs else "", f"训练词:{ttags}" if ttags else "") if x)
            blines.append(
                f"T{idx} [{config.SLOT_LABELS_ZH.get(it.get('slot', 'general'), it.get('slot', ''))}] "
                f"{it.get('display_name') or it.get('filename')} ({it.get('filename')})" + (f" | {extra}" if extra else "")
            )
        prompt = _AUTO_NOTE_TEXT_PROMPT.format(count=len(batch), batch_list="\n".join(blines))
        try:
            raw = vlm_client.call_vlm_with_images(
                prompt,
                [],
                provider_override=provider_override,
                max_tokens=2048,
                timeout=90,
                thinking_mode="disabled",
                expect_json=True,
            )
            parsed = vlm_client._extract_json_from_text(raw)
            nmap = parsed.get("notes") if isinstance(parsed.get("notes"), dict) else parsed
            if isinstance(nmap, dict):
                for idx, it in enumerate(batch, 1):
                    val = str(nmap.get(f"T{idx}") or nmap.get(str(idx)) or "").strip()
                    if val:
                        notes_patch[str(it.get("rel_posix") or it.get("filename")).lower()] = val
        except Exception as e:
            errors.append(vlm_client._sanitize_error_msg(str(e)))

    saved_cnt = lora_fs.save_profile_style_notes(profile_name, notes_patch)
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
    *,
    fewshot_block: str = "",
    constraints_block: str = "",
    sweetspots_map: Optional[Dict[str, Dict[str, Any]]] = None,
    fewshot_count: int = 0,
    detail_crop_fn: Optional[Callable[..., Image.Image]] = None,
    hd_sheet_fn: Optional[Callable[..., Image.Image]] = None,
    tile_loader_fn: Optional[Callable[..., Tuple[Image.Image, str]]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    High-Accuracy Online Visual Style Review:
      - Always extracts a 48% high-frequency texture/lineart detail crop from `reference_image`.
      - Two-Stage Semantic Funnel (when previewed catalog > 9):
          * Stage 1 (Fast Semantic Shortlist, thinking_mode="disabled")
          * Stage 2 (HD 3x3 Final Review, user's configured thinking_mode)
      - Optional Stage 3 (HD Precision Mode): Top-3 1v1 512px High-Res Tie-Breaker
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

    ref_physics = visual_metrics.compute_visual_physics_metrics(reference_image)
    ss_map = sweetspots_map or {}

    extra_grounding_parts = [ref_physics["summary_zh"]]
    if fewshot_block:
        extra_grounding_parts.append(fewshot_block)
    if constraints_block:
        extra_grounding_parts.append(constraints_block)
    extra_grounding_block = "\n\n".join(extra_grounding_parts)

    crop_detail = detail_crop_fn or _fallback_simple_detail_crop
    render_sheet = hd_sheet_fn or _fallback_simple_sheet
    load_tile = tile_loader_fn or _fallback_simple_tile

    ref_detail = crop_detail(
        reference_image, crop_frac=0.48, target_max=896 if hd_precision_mode else 768
    )
    previewed_all = [c for c in catalog if c.get("has_preview")]
    fallback_top9 = [c for c in (local_result.get("top_candidates") or previewed_all) if c.get("has_preview")][:9]

    hd_candidates: List[Dict[str, Any]] = []
    stage1_cue = ""
    pipeline_mode = "single_stage_hd"

    # --- Stage 1: Fast Full-Catalog Semantic Shortlist ---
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
            s1_raw = vlm_client.call_vlm_with_images(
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
            s1_parsed = vlm_client._extract_json_from_text(s1_raw)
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

    # --- Stage 2: HD 3x3 Visual Final Review ---
    images_to_send: List[Image.Image] = [reference_image, ref_detail]
    tile_by_idx: Dict[int, int] = {}
    prof_name_eff = str(local_result.get("profile_name") or "")
    if hd_candidates:
        hd_sheet = render_sheet(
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

    raw = vlm_client.call_vlm_with_images(
        prompt,
        images_to_send,
        provider_override=provider_override,
        max_tokens=8192,
        timeout=120,
        image_max_side=1536 if hd_precision_mode else 1280,
        image_quality=92 if hd_precision_mode else 88,
        expect_json=True,
    )
    parsed = vlm_client._extract_json_from_text(raw)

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
        fam = c.get("family") or lora_fs.extract_family_key(c.get("filename", ""))
        if fam and fam in used_families:
            continue
        conflict_tag = _matches_anti_style(c, anti_styles)
        if conflict_tag is not None and len(vlm_picks) > 1:
            continue
        w = min(max(w_raw * float(weight_scale), 0.0), float(max_single_weight))
        if len(new_matches) > 0 and w < float(min_weight):
            continue
        used_indices.add(one_based)
        if fam:
            used_families.add(fam)
        ss_info = ss_map.get(str(c.get("filename") or "").lower())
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
                    tile_im, _ = load_tile(m.get("preview_paths") or [], (512, 512))
                    tb_imgs.append(tile_im)
                    tb_lines.append(
                        f"T{ti} | {m['display_name']} ({m['filename']}) | 槽位:{m['slot_label']} | 初审权重:{m['strength_model']:.2f} | 理由:{m.get('vlm_reason', '')}"
                    )
                tb_prompt = _STAGE3_HD_TIEBREAK_PROMPT.format(
                    top_n=len(top_previewed),
                    last_img_idx=2 + len(top_previewed),
                    top_list="\n".join(tb_lines),
                )
                tb_raw = vlm_client.call_vlm_with_images(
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
                tb_parsed = vlm_client._extract_json_from_text(tb_raw)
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
                                nw = round(
                                    min(max(float(adj.get("weight", target_m["strength_model"])), float(min_weight)), float(max_single_weight)),
                                    2,
                                )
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
    updated["fewshot_count"] = int(fewshot_count)
    updated["review_pipeline"] = {
        "mode": pipeline_mode,
        "hd_tiles": len(hd_candidates),
        "catalog_total": len(catalog),
        "used_detail_crop": True,
        "used_physics": True,
        "fewshot_cases": int(fewshot_count),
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
