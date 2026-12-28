"""
Character LoRA Recognition, Local Matching & Missing-LoRA Download Search
for ComfyUI-RefStyleLoRA.

Two-Stage Unbiased Architecture + Zero-Bias Visual-Fact Verification:
  Stage 1 — Blind Visual Fact Extraction & Identification:
    Send ONLY the reference image to VLM (ZERO local LoRA list in the vision prompt so folder
    counts like 18 Wuthering Waves LoRAs can NEVER bias the model away from HSR/Genshin/ZZZ!).
    Explicitly counts ALL characters (`person_count`), detects multi-character groups/factions/
    idol units (`is_group`, `group_name_zh/en`), extracts objective per-character visual facts
    (`visual_summary`, `visual_desc`), and handles tight close-up crops & festival/alternate skins.
  Stage 1.5 — Zero-Bias Visual-Fact Cross-Check (Text-Only, triggered ONLY when needed):
    If Stage 1 is uncertain (`confidence < 88`), detected a multi-character group without a local
    hit, or hesitated on a newer 2025/2026 character in an alternate outfit, cross-checks ONLY
    Stage 1's objective visual facts (person count, hair/eye/accessory traits) against local
    LoRA metadata (`display_name` + appearance cues) with strict anti-forcing rejection rules.
  Stage 2 — Local Character/Group LoRA Matching & Missing-LoRA Download Search:
    - Fast deterministic token/alias/pinyin matching first (<1ms, 0 extra tokens), supporting
      both unified multi-character/group LoRAs and individual character LoRAs (deduplicated).
    - Text-only LLM pinyin/abbreviation fallback ONLY if deterministic match misses.
    - If matched locally -> ready-to-apply character LoRA card (default weight 0.85).
    - If missing locally -> Civitai REST API download cards (target base model first, fallback All)
      + direct Civitai & LiblibAI search links.
  Bonus — Manual Character Lookup (`lookup_character_by_name`):
    Lets users type any character or group name in the sidebar (e.g. "妄想天使" / "知更鸟" / "今汐")
    to instantly match locally or fetch Civitai/Liblib download links.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import requests
from PIL import Image

try:
    from . import builtin_characters, civitai_fallback, config_manager, style_engine
except ImportError:
    import builtin_characters  # type: ignore
    import civitai_fallback  # type: ignore
    import config_manager  # type: ignore
    import style_engine  # type: ignore


_BUILD_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
_BUILD_PROVENANCE_ID = "e8478709cbd04b662557c67d"

DEFAULT_CHAR_FOLDER_HINTS = (
    # Generic character folder names
    "01_角色",
    "角色",
    "人物",
    "character",
    "characters",
    "char",
    "chars",
    "cosplay",
    # Mainstream gacha / ACGN / PC games
    "鸣潮",
    "wuwa",
    "wuthering",
    "绝区零",
    "zzz",
    "原神",
    "genshin",
    "星铁",
    "崩铁",
    "星穹铁道",
    "hsr",
    "star_rail",
    "崩坏",
    "honkai",
    "碧蓝档案",
    "blue_archive",
    "明日方舟",
    "arknights",
    "碧蓝航线",
    "azur_lane",
    "少女前线",
    "girls_frontline",
    "妮姬",
    "nikke",
    "fgo",
    "fate",
    "重返未来",
    "尘白禁区",
    "战双",
    "阴阳师",
    "赛马娘",
    "umamusume",
    "东方",
    "touhou",
    "宝可梦",
    "pokemon",
    "最终幻想",
    "ff7",
    "ff14",
    "女神异闻录",
    "persona",
    "尼尔",
    "nier",
    "英雄联盟",
    "王者荣耀",
    "守望先锋",
    "overwatch",
    "hololive",
    "vtuber",
    "vocaloid",
    "初音",
    # Mainstream anime / manga / donghua folders
    "动漫角色",
    "番剧角色",
    "鬼灭",
    "咒术回战",
    "海贼王",
    "火影",
    "进击的巨人",
    "电锯人",
    "间谍过家家",
    "芙莉莲",
    "孤独摇滚",
    "我推的孩子",
    "败犬女主",
    "刀剑神域",
    "约会大作战",
    "无职转生",
    "高达",
    "gundam",
    "国漫",
)

# Stage 1: PURE BLIND visual identification — NEVER includes local filenames to avoid prior bias!
_BLIND_CHARACTER_ID_PROMPT = """你是顶级二次元动漫、游戏与虚拟偶像角色考据专家，全面精通以下主流作品的角色设定、组合/阵营与中英日译名：
- **主流热门游戏**：崩坏：星穹铁道（Honkai: Star Rail）、鸣潮（Wuthering Waves）、原神（Genshin Impact）、绝区零（Zenless Zone Zero，含 1.x–2.x 全部阵营与偶像团体）、崩坏3（Honkai Impact 3rd）、碧蓝档案（Blue Archive）、明日方舟（Arknights）、碧蓝航线（Azur Lane）、胜利女神：妮姬（NIKKE）、少女前线/追放（Girls' Frontline）、Fate / FGO、赛马娘（Umamusume）、重返未来：1999、尘白禁区、战双帕弥什、阴阳师、东方Project（Touhou）、宝可梦（Pokémon）、最终幻想（FF7/FF14）、女神异闻录（Persona）、尼尔（NieR）、英雄联盟（League of Legends）、王者荣耀、无畏契约、守望先锋、Vocaloid / 初音未来、Hololive / 彩虹社等主流 VTuber；
- **主流日漫 / 轻小说 / 剧场版**：葬送的芙莉莲、鬼灭之刃、咒术回战、海贼王、火影忍者、死神、进击的巨人、电锯人、间谍过家家、孤独摇滚、败犬女主太多了、我推的孩子、新世纪福音战士（EVA）、刀剑神域、Re:从零开始的异世界生活、约会大作战、辉夜大小姐想让我告白、我的青春恋爱物语（春物）、青春猪头少年、无职转生、紫罗兰永恒花园、魔法少女小圆、赛博朋克：边缘行者、名侦探柯南、犬夜叉、机动战士高达、轻音少女、凉宫春日等；
- **热门国漫 / 影视动画**：凡人修仙传、斗罗大陆、斗破苍穹、完美世界、吞噬星空、刺客伍六七、时光代理人、狐妖小红娘、白蛇/青蛇、哪吒之魔童、雾山五行等。

请同时观察【图1：参考图全图】与【图2：自动裁切的人物主体/面部高清放大特写】（尤其在远景图、全身大片或小图时，务必放大核查【图2】里的发色挑染、瞳孔花纹、耳侧羽翼、发饰、兽耳/光环与衣领徽记），按以下两步独立考据（最多识别 3 个主要角色，支持识别多人组合/偶像团体/阵营）：
第一步：**先数清人数并客观记录外貌事实**
  - 准确数清画面中有几名主要人物（`person_count`）。
  - 从左到右客观记录每位人物的发色、挑染、发型、发饰（耳机/发夹/蝴蝶结/头饰等）、瞳色、兽耳/翅膀/光环等核心特征到 `visual_summary` 与各人物的 `visual_desc` 中。
第二步：**综合识别角色与多人团体/阵营**
  1. **多人团体整体判断（极其重要）**：若画面有 2～4 名角色同框（如偶像三人组、同阵营小队贺图等），必须把**所有人物作为一个整体**共同考据！若属于同一团体/阵营，务必填写 `is_group: true` 以及 `group_name_zh`、`group_name_en`、`group_aliases`；**绝不要忽略旁边其他角色，仅凭其中某一个人的发色或发夹就把整张多人图硬套给一个外观略有相似的单人旧角色！**
  2. **裁切与换装容错**：若画面是局部特写、半身裁切图或节日/新年/圣诞/私服/二创换装贺图，头顶光环、头冠、武器或常规原皮服装可能不在画面内或已更换，**请锁定发色挑染、瞳色花纹、耳侧羽翼、兽耳/尾巴/角、标志性发饰/耳机等不随换装改变的生理与设定特征**，绝不要仅因换了节日衣服或裁掉光环就误判！
  3. **诚实置信度**：若对某个 2025～2026 年较新角色或节日换装组合的准确名字把握不足，请如实将 `confidence` 标低于 75（不要盲目虚高到 90+），但务必把 `person_count`、`is_group`、`suspected_franchise_zh` 和每位角色的 `visual_desc` 写得准确详尽。若确认为纯风景/静物/原创 OC，请将 `has_known_character` 设为 `false`。
  4. 在 `aliases` 中尽量同时给出中英文官方名、常见简称与无空格汉语拼音。

请只返回合法 JSON（不要输出其他解释文字）：
{
  "person_count": 1,
  "is_group": false,
  "group_name_zh": "",
  "group_name_en": "",
  "group_aliases": [],
  "suspected_franchise_zh": "<推测所属作品中文名，不确定可留空>",
  "suspected_franchise_en": "<Official Franchise Name>",
  "visual_summary": "<按从左到右顺序，客观简明概括画面中所有主要人物的发色/挑染/发饰/瞳色与同框关系>",
  "has_known_character": true,
  "characters": [
    {
      "position": "主体/左/中/右",
      "name_zh": "<角色中文常用名，不确定可留空>",
      "name_en": "<Official English Name>",
      "aliases": ["<EnglishName>", "<pinyin_without_spaces>", "<常见别名>"],
      "franchise_zh": "<所属作品中文名>",
      "franchise_en": "<Official Franchise Name>",
      "visual_desc": "<该人物的客观发色/挑染/发饰/瞳色/特征>",
      "confidence": 92,
      "recommended_weight": 0.85,
      "search_queries": ["<English Name Franchise>", "<English Name>"],
      "reason": "<一句话说明决定性视觉特征依据>"
    }
  ]
}"""

# Stage 1.5 (Zero-Bias Text-Only Visual-Fact Cross-Check):
# ONLY invoked when Stage 1 had NO local hit AND was uncertain / detected a multi-character group!
# Strictly compares objective visual facts against local LoRA metadata; NEVER forces a guess.
_VISUAL_FACTS_VERIFY_PROMPT = """你是极其严谨的二次元角色外貌核验专家。
前方视觉模型对一张参考图提取了【客观外貌事实】（人数、每位角色的发色/挑染/发饰/瞳色等），但对其名称把握不足或存在多人组合待核验。
请你仅凭这些【客观外貌事实】，对照下方【本地角色 LoRA 元数据清单】（含模型名、角色名及外貌特征词），判断是否存在**严格吻合**的本地 LoRA。

严苛防误判铁律（必须全部遵守）：
1. **人数与组合一致性**：若画面是多人团体（如 3 人同框），只能匹配明确包含这些成员的「多人/组合 LoRA」（或分别严格匹配各成员的独立 LoRA），**绝不能**把 3 人团硬配给无关的单人 LoRA！
2. **核心生理外貌零矛盾**：发色、挑染颜色、瞳色、标志性发饰（如耳机/发夹/蝴蝶结/羽翼/兽耳/尾巴）必须与目标角色设定或元数据的外貌描述高度吻合，若发色/瞳色/人数/作品存在明显冲突，**必须否定**！
3. **宁缺毋滥，绝不硬凑**：如果本地清单里确实没有与这些客观外貌严格吻合的角色（例如该角色本地未安装，或是原创 OC），**必须返回 `"confirmed": false` 和空数组 `[]`**！

【客观外貌事实】：
- 画面主要人数：{person_count}
- 是否多人同框/组合：{is_group}
- 视觉模型推测组合：{group_hint}
- 视觉模型推测作品：{franchise_hint}
- 画面人物外貌汇总：{visual_summary}
- 分人物外貌明细：
{per_char_facts}

【本地角色 LoRA 元数据清单】：
{local_list}

请只返回合法 JSON（不要输出其他解释文字）：
{{
  "confirmed": false,
  "matches": [
    {{
      "matched_local_id": "<Cxx>",
      "is_group_lora": false,
      "name_zh": "<核验确认后的角色名或组合名（如 妄想天使（爱芮 / 千夏 / 南宫羽））>",
      "name_en": "<Official English Name or Group Name>",
      "franchise_zh": "<所属作品中文名>",
      "franchise_en": "<Official Franchise Name>",
      "confidence": 90,
      "reason": "<一句话说明外貌事实与该 LoRA 角色设定逐项吻合的依据>"
    }}
  ]
}}"""

# Stage 2 (Text-Only Fallback): Match an ALREADY-identified character against local filenames
_LOCAL_MATCH_TEXT_PROMPT = """请判断下方【已识别角色/组合】是否与【本地角色 LoRA 清单】中的某一个文件对应同一角色或同一多人组合（注意文件名可能是英文、中文、汉语拼音或简称；若某文件是包含该成员的多人组合 LoRA 且标题明确写有该角色名，也可匹配）。
严格规则：
- 只有当清单中**确实是同一个角色或包含该角色的明确组合 LoRA**时，才返回对应的 `Cxx` 编号；
- 若同一角色有多个文件，选最通用/最贴合的 1 个；
- **如果清单里没有这个角色，必须返回 `null`，绝不要硬凑其他角色！**

【已识别角色/组合】：
- 中文名：{name_zh}
- 英文名：{name_en}
- 别名/拼音：{aliases}
- 所属作品：{franchise_zh} ({franchise_en})

【本地角色 LoRA 清单】：
{local_list}

只返回合法 JSON：
{{"matched_local_id": "<Cxx 或 null>"}}"""

_MANUAL_NAME_NORMALIZE_PROMPT = """请将用户输入的动漫/游戏角色或多人组合查询词标准化为中英文名、拼音别名和所属作品，并判断其是否匹配下方【本地角色 LoRA 清单】中的某一个文件（没有则填 null）。

用户输入：{user_query}

【本地角色 LoRA 清单】：
{local_list}

只返回合法 JSON：
{{
  "name_zh": "<中文常用名>",
  "name_en": "<Official English Name>",
  "aliases": ["<EnglishName>", "<pinyin>"],
  "franchise_zh": "<作品中文名，不确定留空>",
  "franchise_en": "<Official Franchise Name，不确定留空>",
  "matched_local_id": "<Cxx 或 null>",
  "search_queries": ["<English Name Franchise>", "<English Name>"]
}}"""


def _parse_hints(raw: str) -> List[str]:
    merged: List[str] = list(DEFAULT_CHAR_FOLDER_HINTS)
    if raw and raw.strip():
        for x in re.split(r"[,;\n]+", raw):
            xl = x.strip().lower()
            if xl and xl not in merged:
                merged.append(xl)
    return merged


def _extract_appearance_cue(lora_path: Path, max_len: int = 380) -> str:
    """
    Extract concise character appearance cues across ALL `trainedWords` entries from
    `.rgthree-info.json` / `.civitai.info` / `.info` (especially valuable for multi-character
    or 2025/2026 LoRAs where each member has a short hair/eye/accessory description).
    """
    parent = lora_path.parent
    stem = lora_path.stem
    sidecars = (
        Path(f"{lora_path}.rgthree-info.json"),
        parent / f"{stem}.civitai.info",
        parent / f"{stem}.info",
        parent / f"{stem}.json",
    )
    chunks: List[str] = []
    seen_prefix = set()

    for sc in sidecars:
        if not sc.is_file():
            continue
        try:
            data = json.loads(sc.read_text(encoding="utf-8", errors="replace"))
            if not isinstance(data, dict):
                continue
            raw_tw = (
                data.get("trainedWords")
                or ((data.get("raw") or {}).get("civitai") or {}).get("trainedWords")
                or []
            )
            if isinstance(raw_tw, str):
                raw_tw = [raw_tw]
            if isinstance(raw_tw, list):
                for entry in raw_tw:
                    if isinstance(entry, dict):
                        entry = entry.get("word") or entry.get("text") or ""
                    s = re.sub(r"\s+", " ", str(entry or "")).strip()
                    if not s:
                        continue
                    snippet = s[:115].rstrip(" ,.;，。；")
                    key = snippet[:24].lower()
                    if key not in seen_prefix:
                        seen_prefix.add(key)
                        chunks.append(snippet)
            if chunks:
                break
        except Exception:
            continue

    merged = " | ".join(chunks)
    if len(merged) > max_len:
        merged = merged[:max_len].rstrip() + "..."
    return merged


def scan_local_character_loras(
    character_subfolders: str = "",
    base_model: str = "all",
    custom_base_model: str = "",
) -> List[Dict[str, Any]]:
    """
    Scan local character LoRAs in `models/loras/` without requiring preview images.
    Matches any folder segment containing character hints (e.g. `01_角色`, `character`, `鸣潮`),
    and respects the selected target base model to prevent cross-base character mounting.
    """
    base_spec = config_manager.resolve_base_model_spec(base_model, custom_base_model)
    if base_spec.get("mode") == "nai_prompt":
        return []

    cfg = config_manager.load_raw_config()
    if not character_subfolders:
        character_subfolders = str(cfg.get("default_character_subfolders") or "")
    hints = _parse_hints(character_subfolders)

    roots = style_engine.get_loras_root_dirs()
    results: List[Dict[str, Any]] = []
    seen_rel = set()

    for root in roots:
        if not root.is_dir():
            continue
        for p in sorted(root.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in style_engine.LORA_EXTS:
                continue
            rel_posix = p.relative_to(root).as_posix()
            parts_low = [seg.lower() for seg in rel_posix.split("/")[:-1]]
            if not any(any(h in seg for h in hints) for seg in parts_low):
                continue
            if rel_posix.lower() in seen_rel:
                continue
            seen_rel.add(rel_posix.lower())

            rel_os = os.path.relpath(str(p), str(root))
            st_meta = style_engine._read_safetensors_meta(p)
            det_base, raw_base_hint = style_engine.detect_lora_base_model(p, rel_posix, st_meta)
            if not style_engine.matches_target_base_model(
                det_base, base_spec, rel_posix=rel_posix, filename=p.name, raw_base_hint=raw_base_hint
            ):
                continue
            triggers, display_name, civitai_url = style_engine._extract_triggers_and_display(p, st_meta)
            appearance_cue = _extract_appearance_cue(p)
            _, prev_paths = style_engine._discover_preview_images(p, st_meta)
            first_prev = next(
                (pp for pp in prev_paths if pp and not str(pp).startswith("<") and Path(pp).is_file()),
                "",
            )
            folder_tag = p.parent.name if p.parent != root else ""
            results.append({
                "rel_path": rel_os,
                "rel_posix": rel_posix,
                "filename": p.name,
                "stem": p.stem,
                "display_name": display_name,
                "detected_base": det_base,
                "folder_tag": folder_tag,
                "triggers": triggers,
                "appearance_cue": appearance_cue,
                "civitai_url": civitai_url,
                "preview_path": first_prev,
            })

    return results


def _normalize_ascii_tokens(s: str) -> List[str]:
    return [t for t in re.split(r"[^a-z0-9]+", (s or "").lower()) if len(t) >= 2]


def _deterministic_match_local(
    name_zh: str,
    name_en: str,
    aliases: Sequence[str],
    local_chars: Sequence[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """
    Fast, zero-cost exact/word-boundary local matcher (handles English names like `Robin`,
    `Ellen Joe`, `Furina`, `Cartethyia`, Chinese filenames like `长离`, and pinyin aliases like `shouanren`).
    """
    if not local_chars:
        return None

    cand_terms: List[str] = []
    for raw in [name_zh, name_en, *(aliases or [])]:
        s = str(raw or "").strip()
        if s and s not in cand_terms:
            cand_terms.append(s)

    best_score = 0
    best_item: Optional[Dict[str, Any]] = None

    for item in local_chars:
        hay_raw = f"{item['stem']} {item['display_name']} {' '.join(item.get('triggers') or [])}".lower()
        hay_compact = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", hay_raw)
        hay_tokens = set(_normalize_ascii_tokens(hay_raw))
        stem_tokens = _normalize_ascii_tokens(item["stem"])
        score = 0

        for term in cand_terms:
            tl = term.lower().strip()
            if not tl:
                continue
            # Chinese substring match (require >= 2 Chinese chars to prevent false 1-char hits)
            zh_chars = re.findall(r"[\u4e00-\u9fff]+", tl)
            for z in zh_chars:
                if len(z) >= 2 and z in hay_raw:
                    score = max(score, 100 + len(z) * 5)

            # ASCII / English / Pinyin exact or full-phrase match
            t_tokens = _normalize_ascii_tokens(tl)
            t_compact = re.sub(r"[^a-z0-9]+", "", tl)
            if t_compact and len(t_compact) >= 4:
                if t_compact == re.sub(r"[^a-z0-9]+", "", item["stem"].lower()):
                    score = max(score, 120)
                elif len(t_tokens) >= 2 and all(tk in hay_tokens for tk in t_tokens):
                    score = max(score, 105 + len(t_tokens) * 5)
                elif len(t_tokens) == 1 and t_tokens[0] in hay_tokens:
                    # Require meaningful length (>=4) and prefer matching the leading name token
                    bonus = 15 if (stem_tokens and stem_tokens[0] == t_tokens[0]) else 0
                    score = max(score, 85 + bonus)
                elif len(t_compact) >= 5 and t_compact in hay_compact:
                    score = max(score, 80)

        if score > best_score:
            best_score = score
            best_item = item

    return dict(best_item) if (best_item is not None and best_score >= 80) else None


def _format_local_list(local_chars: Sequence[Dict[str, Any]], include_appearance: bool = False) -> str:
    if not local_chars:
        return "（当前本地未扫描到角色 LoRA 文件）"
    lines: List[str] = []
    for idx, c in enumerate(local_chars[:160], 1):
        code = f"C{idx:02d}"
        folder_s = f"[{c['folder_tag']}] " if c.get("folder_tag") else ""
        dname_s = f" ({c['display_name']})" if c["display_name"] != c["stem"] else ""
        if include_appearance and c.get("appearance_cue"):
            cue_s = f" | 外貌特征:{c['appearance_cue']}"
        else:
            trigs = ", ".join((c.get("triggers") or [])[:3])
            cue_s = f" | 触发词:{trigs}" if trigs else ""
        lines.append(f"{code} {folder_s}{c['filename']}{dname_s}{cue_s}")
    return "\n".join(lines)


def _visual_facts_verify_local(
    person_count: int,
    is_group: bool,
    group_hint: str,
    franchise_hint: str,
    visual_summary: str,
    raw_chars: Sequence[Dict[str, Any]],
    local_chars: Sequence[Dict[str, Any]],
    provider_override: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Stage 1.5: Pure-text zero-bias appearance verification against local LoRA metadata.
    ONLY returns items when objective hair/eye/accessory/count facts strictly match a local LoRA.
    """
    if not local_chars or not visual_summary.strip():
        return []

    fact_lines: List[str] = []
    for idx, ch in enumerate(raw_chars[:4], 1):
        pos = str(ch.get("position") or f"人物{idx}").strip()
        vdesc = str(ch.get("visual_desc") or ch.get("reason") or "").strip()
        guess = " / ".join(x for x in (str(ch.get("name_zh") or "").strip(), str(ch.get("name_en") or "").strip()) if x)
        conf = int(ch.get("confidence") or 0)
        if vdesc or guess:
            guess_s = f"（盲猜:{guess}, 置信度:{conf}%）" if guess else ""
            fact_lines.append(f"  - [{pos}]{guess_s}: {vdesc}")

    prompt = _VISUAL_FACTS_VERIFY_PROMPT.format(
        person_count=max(1, int(person_count or 1)),
        is_group="是（多人团体/组合）" if is_group else "否",
        group_hint=group_hint or "未确定",
        franchise_hint=franchise_hint or "未确定",
        visual_summary=visual_summary,
        per_char_facts="\n".join(fact_lines) if fact_lines else "  （见上方汇总）",
        local_list=_format_local_list(local_chars, include_appearance=True),
    )

    try:
        raw = civitai_fallback.call_vlm_with_images(
            prompt,
            [],  # pure text — 0 image tokens, fast & unbiased!
            provider_override=provider_override,
            max_tokens=1024,
            timeout=45,
            thinking_mode="low",
        )
        parsed = civitai_fallback._extract_json_from_text(raw)
        if not bool(parsed.get("confirmed", False)):
            return []
        verified: List[Dict[str, Any]] = []
        seen_rel = set()
        for m in (parsed.get("matches") or [])[:3]:
            if not isinstance(m, dict):
                continue
            raw_mid = str(m.get("matched_local_id") or "").strip()
            m_num = re.search(r"\d+", raw_mid)
            if not m_num:
                continue
            idx1 = int(m_num.group(0))
            if not (1 <= idx1 <= len(local_chars)):
                continue
            conf = int(max(0, min(100, int(m.get("confidence") or 0))))
            if conf < 80:
                continue
            loc = dict(local_chars[idx1 - 1])
            rel_key = loc["rel_posix"].lower()
            if rel_key in seen_rel:
                continue
            seen_rel.add(rel_key)
            verified.append({
                "local_lora": loc,
                "is_group_lora": bool(m.get("is_group_lora", False)),
                "name_zh": str(m.get("name_zh") or loc["display_name"]).strip(),
                "name_en": str(m.get("name_en") or "").strip(),
                "franchise_zh": str(m.get("franchise_zh") or loc.get("folder_tag") or "").strip(),
                "franchise_en": str(m.get("franchise_en") or "").strip(),
                "confidence": conf,
                "reason": str(m.get("reason") or "外貌特征与本地角色元数据高度吻合").strip(),
            })
        return verified
    except Exception:
        return []


def _llm_text_match_local(
    name_zh: str,
    name_en: str,
    aliases: Sequence[str],
    franchise_zh: str,
    franchise_en: str,
    local_chars: Sequence[Dict[str, Any]],
    provider_override: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Fast text-only LLM fallback for tricky pinyin/abbreviations if deterministic match missed."""
    if not local_chars:
        return None
    prompt = _LOCAL_MATCH_TEXT_PROMPT.format(
        name_zh=name_zh or "未知",
        name_en=name_en or "Unknown",
        aliases=", ".join(aliases or []) or "无",
        franchise_zh=franchise_zh or "未知",
        franchise_en=franchise_en or "Unknown",
        local_list=_format_local_list(local_chars),
    )
    try:
        raw = civitai_fallback.call_vlm_with_images(
            prompt,
            [],  # pure text — 0 image tokens, ~1s!
            provider_override=provider_override,
            max_tokens=256,
            timeout=35,
            thinking_mode="disabled",
        )
        parsed = civitai_fallback._extract_json_from_text(raw)
        raw_mid = parsed.get("matched_local_id")
        if raw_mid is not None and str(raw_mid).strip().lower() not in ("", "null", "none"):
            m_num = re.search(r"\d+", str(raw_mid))
            if m_num:
                idx1 = int(m_num.group(0))
                if 1 <= idx1 <= len(local_chars):
                    return dict(local_chars[idx1 - 1])
    except Exception:
        pass
    return None


def _search_civitai_character_loras(
    queries: Sequence[str],
    base_model: str = "Krea 2",
    top_k: int = 3,
    base_models_list: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """
    Search Civitai REST API for character LoRAs STRICTLY matching the requested base model(s).
    NEVER returns incompatible base-model versions (e.g. Krea 2 / SD 1.5 / Pony under MOSS Image).
    """
    cfg = config_manager.load_raw_config()
    proxies = config_manager.get_requests_proxies(cfg)
    civ_key = str(cfg.get("civitai_api_key") or "").strip()
    allow_soft = bool(cfg.get("allow_soft_nsfw_search", True))

    headers = {"User-Agent": civitai_fallback._HTTP_UA, "Accept": "application/json"}
    if civ_key:
        headers["Authorization"] = f"Bearer {civ_key}"

    if base_models_list is not None:
        query_bases = [str(b).strip() for b in base_models_list if str(b).strip() and str(b).strip().lower() != "all"]
    else:
        bm = (base_model or "").strip()
        query_bases = [bm] if (bm and bm.lower() != "all") else []
    allowed_low = {b.lower() for b in query_bases}
    strict_base = len(allowed_low) > 0

    dedup: Dict[int, Dict[str, Any]] = {}
    bases_to_call: List[Optional[str]] = list(query_bases) if strict_base else [None]

    for kw in queries[:2]:
        q = str(kw or "").strip()
        if not q:
            continue
        for req_bm in bases_to_call:
            params: Dict[str, Any] = {
                "types": "LORA",
                "query": q,
                "sort": "Most Downloaded",
                "limit": 10,
                "primaryFileOnly": "true",
            }
            if not allow_soft:
                params["nsfw"] = "false"
            if req_bm:
                params["baseModels"] = req_bm
            try:
                r = requests.get(
                    civitai_fallback.CIVITAI_MODELS_API,
                    params=params,
                    headers=headers,
                    proxies=proxies,
                    timeout=18,
                )
                if r.status_code != 200:
                    continue
                items = (r.json() or {}).get("items") or []
            except Exception:
                continue

            for m in items:
                if not isinstance(m, dict):
                    continue
                versions = m.get("modelVersions") or []
                if not versions:
                    continue
                chosen_ver = None
                if strict_base:
                    for v in versions:
                        if str(v.get("baseModel") or "").strip().lower() in allowed_low:
                            chosen_ver = v
                            break
                    if chosen_ver is None:
                        continue
                else:
                    chosen_ver = versions[0]

                vid = int(chosen_ver.get("id") or 0)
                if not vid or vid in dedup:
                    continue
                files = chosen_ver.get("files") or []
                dl_url = ""
                file_name = ""
                size_mb = 0.0
                for f in files:
                    if f.get("primary") or f.get("type") == "Model":
                        dl_url = str(f.get("downloadUrl") or "")
                        file_name = str(f.get("name") or "").strip()
                        size_mb = round(float(f.get("sizeKB") or 0.0) / 1024.0, 1)
                        break
                if not dl_url:
                    dl_url = f"https://civitai.com/api/download/models/{vid}"

                prev_urls = civitai_fallback._pick_sfw_preview_urls(chosen_ver.get("images") or [], max_imgs=1)
                preview_b64 = ""
                best_prev_url = ""
                if prev_urls:
                    best_prev_url = civitai_fallback._resize_civitai_url(prev_urls[0], width=384)
                    pim = civitai_fallback._download_preview_pil(prev_urls[0], proxies)
                    if pim is not None:
                        preview_b64 = "data:image/jpeg;base64," + civitai_fallback._pil_to_jpeg_b64(
                            pim, max_side=256, quality=78
                        )

                mid = int(m.get("id") or 0)
                tw = [str(w).strip() for w in (chosen_ver.get("trainedWords") or []) if str(w).strip()][:5]
                dedup[vid] = {
                    "model_id": mid,
                    "version_id": vid,
                    "name": str(m.get("name") or f"Model {mid}"),
                    "filename": file_name,
                    "base_model": str(chosen_ver.get("baseModel") or ""),
                    "size_mb": size_mb,
                    "downloads": int(((m.get("stats") or {}).get("downloadCount")) or 0),
                    "trained_words": tw,
                    "civitai_url": f"https://civitai.com/models/{mid}?modelVersionId={vid}",
                    "download_url": dl_url,
                    "best_preview_url": best_prev_url,
                    "preview_b64": preview_b64,
                }
                if len(dedup) >= top_k * 2:
                    break
            if len(dedup) >= top_k:
                break
        if len(dedup) >= top_k:
            break

    ranked = sorted(dedup.values(), key=lambda x: -x["downloads"])[:top_k]
    return {
        "results": ranked,
        "base_model_used": " / ".join(query_bases) if query_bases else "All",
        "fallback_to_all": False,
    }


def _build_danbooru_character_tag(name_en: str, fran_en: str) -> str:
    n = re.sub(r"\s+", " ", (name_en or "").strip()).lower()
    f = re.sub(r"\s+", " ", (fran_en or "").strip()).lower()
    if n and f:
        return f"{n} ({f})"
    return n


def _finalize_character_entry(
    name_zh: str,
    name_en: str,
    aliases: Sequence[str],
    fran_zh: str,
    fran_en: str,
    conf: int,
    reason: str,
    rec_w: float,
    q_list: List[str],
    matched_local: Optional[Dict[str, Any]],
    civitai_base_model: str,
    force_civitai: bool = False,
) -> Dict[str, Any]:
    base_spec = config_manager.resolve_base_model_spec(civitai_base_model)
    civ_base = str(base_spec.get("civitai_base") or "All")
    base_disp = str(base_spec.get("display_name") or civ_base)

    # Check curated Tier-S native-strong built-in character roster
    builtin_hit = builtin_characters.match_builtin_character(
        name_zh=name_zh,
        name_en=name_en,
        aliases=aliases,
        franchise_zh=fran_zh,
        franchise_en=fran_en,
    )
    if builtin_hit is not None:
        if not name_zh:
            name_zh = builtin_hit["name_zh"]
        if not name_en:
            name_en = builtin_hit["name_en"]
        if not fran_zh:
            fran_zh = builtin_hit["franchise_zh"]
        if not fran_en:
            fran_en = builtin_hit["franchise_en"]

    if not q_list:
        if name_en and fran_en:
            q_list.append(f"{name_en} {fran_en}")
        if name_en:
            q_list.append(name_en)
        elif name_zh:
            q_list.append(name_zh)

    civ_q = q_list[0] if q_list else (name_en or name_zh)
    lib_q = f"{name_zh} {fran_zh}".strip() if name_zh else civ_q
    search_links = {
        "civitai_search": f"https://civitai.com/search/models?query={urllib.parse.quote(civ_q)}",
        "liblib_search": f"https://www.liblib.art/search?keyword={urllib.parse.quote(lib_q)}",
    }
    if base_spec.get("extra_search_platforms"):
        hf_q = f"{base_disp} {civ_q} lora".strip()
        search_links["huggingface_search"] = f"https://huggingface.co/models?search={urllib.parse.quote(hf_q)}"

    nai_tag = (
        builtin_hit["danbooru_tag"]
        if builtin_hit is not None
        else _build_danbooru_character_tag(name_en, fran_en)
    )
    civitai_downloads: List[Dict[str, Any]] = []
    civ_note = ""
    builtin_payload: Optional[Dict[str, Any]] = None

    if base_spec.get("mode") == "nai_prompt":
        status = "nai_tag"
        civ_note = (
            f"NAI 原生支持角色 Danbooru 标签（无需挂载本地 LoRA）：{nai_tag}"
            if nai_tag
            else "NAI 模式无需本地角色 LoRA，请直接在提示词中描述该角色外貌与作品名。"
        )
    elif matched_local is not None and not force_civitai:
        matched_local["strength_model"] = rec_w
        matched_local["strength_clip"] = rec_w
        status = "found_local"
    elif builtin_hit is not None and not force_civitai:
        status = "builtin_native"
        bid = str(base_spec.get("id") or "krea2")
        fid = str(builtin_hit.get("fidelity") or "high")
        fid_lbl = str(builtin_hit.get("fidelity_label") or ("中度还原" if fid == "medium" else "高度还原"))
        builtin_payload = {
            "id": builtin_hit["id"],
            "name_zh": builtin_hit["name_zh"],
            "name_en": builtin_hit["name_en"],
            "franchise_zh": builtin_hit["franchise_zh"],
            "franchise_en": builtin_hit["franchise_en"],
            "fidelity": fid,
            "fidelity_label": fid_lbl,
            "danbooru_tag": builtin_hit["danbooru_tag"],
            "hair_eye_lock": builtin_hit["hair_eye_lock"],
            "identity_anchor": builtin_hit["identity_anchor"],
            "canonical_outfit": builtin_hit["canonical_outfit"],
            "prompt_with_outfit": builtin_characters.format_character_prompt(
                builtin_hit, base_model=bid, include_outfit=True
            ),
            "prompt_identity_only": builtin_characters.format_character_prompt(
                builtin_hit, base_model=bid, include_outfit=False
            ),
        }
        if fid == "medium":
            civ_note = (
                f"🟡 命中内置【中度还原】角色库（{base_disp} 靠精修身份锚点可免 LoRA 出图；"
                "若追求 95%+ 极致还原或复杂官服细节，建议点下方「🌐 搜 C 站 LoRA」补充下载）。"
            )
        else:
            civ_note = (
                f"🟢 命中内置【高度还原】角色库（{base_disp} 原生识别极强），免角色 LoRA 即可稳定高还原"
                "（默认带原作服装，取消勾选可自由换装；如需极致精修也可点下方搜 C 站 LoRA）。"
            )
    else:
        status = "missing_local"
        civ_bases = list(base_spec.get("civitai_bases") or ([] if civ_base.lower() == "all" else [civ_base]))
        civ_search = _search_civitai_character_loras(
            q_list,
            base_model=civ_base,
            top_k=3,
            base_models_list=civ_bases,
        )
        civitai_downloads = civ_search["results"]
        if civitai_downloads:
            civ_note = f"内置强识别库未收录该角色，C 站严格检索到 {len(civitai_downloads)} 个适配「{civ_search['base_model_used']}」的直链下载源："
        elif civ_bases:
            civ_note = f"内置强识别库未收录，且 C 站暂未收录严格适配「{base_disp}」底模的该角色 LoRA（已拦截不兼容底模防报错；可点下方直搜最新模型）："
        else:
            civ_note = "内置强识别库未收录，且 C 站暂未直接搜到该角色 LoRA，请点下方链接直达搜索："

    return {
        "name_zh": name_zh,
        "name_en": name_en,
        "franchise_zh": fran_zh,
        "franchise_en": fran_en,
        "nai_tag": nai_tag,
        "confidence": conf,
        "reason": reason,
        "status": status,
        "local_lora": matched_local,
        "builtin_char": builtin_payload,
        "civitai_note": civ_note,
        "civitai_downloads": civitai_downloads,
        "search_links": search_links,
    }


def identify_and_match_characters(
    reference_image: Image.Image,
    civitai_base_model: str = "Krea 2",
    character_subfolders: str = "",
    provider_override: Optional[str] = None,
    thinking_mode_override: Optional[str] = None,
    hd_precision_mode: bool = False,
) -> Dict[str, Any]:
    """
    Two-stage unbiased character & group identification + dual-image head/body zoom + zero-bias check:
      1) Pure blind VLM vision ID sending [Full Reference, Character Focus Zoom Crop] (ZERO local LoRA
         list in vision prompt; crisp zoom boosts distant/full-body character accuracy!).
      2) Local matching -> Built-in 136 priority -> External imported library -> Civitai direct download links.
    """
    t0 = time.perf_counter()
    local_chars = scan_local_character_loras(
        character_subfolders=character_subfolders,
        base_model=civitai_base_model,
    )

    try:
        cfg = config_manager.load_raw_config()
        user_tm = str(thinking_mode_override or cfg.get("thinking_mode", "high")).strip().lower()
        char_tm = user_tm if user_tm in ("high", "low", "disabled") else "high"
        focus_crop = style_engine.extract_character_focus_crop(
            reference_image, target_max=896 if hd_precision_mode else 768
        )
        raw = civitai_fallback.call_vlm_with_images(
            _BLIND_CHARACTER_ID_PROMPT,
            [reference_image, focus_crop],
            provider_override=provider_override,
            max_tokens=4096 if char_tm == "high" else 2048,
            timeout=120,
            thinking_mode=char_tm,
            image_max_side=1536 if hd_precision_mode else 1080,
            image_quality=92 if hd_precision_mode else 86,
        )
        parsed = civitai_fallback._extract_json_from_text(raw)
    except Exception as e:
        err = civitai_fallback._sanitize_error_msg(str(e))
        return {
            "ok": False,
            "has_known_character": False,
            "local_count": len(local_chars),
            "characters": [],
            "elapsed_sec": round(time.perf_counter() - t0, 2),
            "report": f"角色识别未执行（需配置在线 VLM API，不影响画风识别）：{err}",
        }

    has_known = bool(parsed.get("has_known_character", False))
    raw_chars = [c for c in (parsed.get("characters") or []) if isinstance(c, dict)][:3]
    person_count = int(parsed.get("person_count") or len(raw_chars) or 0)
    is_group = bool(parsed.get("is_group", False)) or (person_count >= 2)
    group_zh = str(parsed.get("group_name_zh") or "").strip()
    group_en = str(parsed.get("group_name_en") or "").strip()
    group_aliases = [str(x).strip() for x in (parsed.get("group_aliases") or []) if str(x).strip()]
    susp_fran_zh = str(parsed.get("suspected_franchise_zh") or "").strip()
    susp_fran_en = str(parsed.get("suspected_franchise_en") or "").strip()
    visual_summary = str(parsed.get("visual_summary") or "").strip()

    named_chars = [
        c for c in raw_chars
        if str(c.get("name_zh") or "").strip() or str(c.get("name_en") or "").strip()
    ]

    out_chars: List[Dict[str, Any]] = []
    report_lines: List[str] = []
    matched_group_local: Optional[Dict[str, Any]] = None

    # --- Stage 2A: Group / Faction First Match (e.g. Angels of Delusion / 妄想天使) ---
    if (is_group or group_zh or group_en) and (group_zh or group_en) and local_chars:
        matched_group_local = _deterministic_match_local(group_zh, group_en, group_aliases, local_chars)
        if matched_group_local is None:
            matched_group_local = _llm_text_match_local(
                group_zh, group_en, group_aliases, susp_fran_zh, susp_fran_en, local_chars,
                provider_override=provider_override,
            )

    if matched_group_local is not None:
        member_names = [
            str(c.get("name_zh") or c.get("name_en") or "").strip()
            for c in named_chars
            if str(c.get("name_zh") or c.get("name_en") or "").strip()
        ]
        # Prefer the clean verified group name directly (avoids displaying an uncertain minor member guess)
        title_zh = group_zh or " / ".join(member_names[:3])
        fran_zh = susp_fran_zh or (str(named_chars[0].get("franchise_zh") or "").strip() if named_chars else "")
        fran_en = susp_fran_en or (str(named_chars[0].get("franchise_en") or "").strip() if named_chars else "")
        confs = [int(c.get("confidence") or 0) for c in named_chars if int(c.get("confidence") or 0) > 0]
        conf = max(88, max(confs)) if confs else 90
        reason = f"识别为 {person_count} 人组合「{group_zh or group_en}」并命中本地多人组合 LoRA。"
        entry = _finalize_character_entry(
            title_zh, group_en, group_aliases, fran_zh, fran_en, conf, reason, 0.85,
            [x for x in (f"{group_en} {fran_en}".strip(), group_en, group_zh) if x],
            matched_group_local, civitai_base_model,
        )
        out_chars.append(entry)
        report_lines.append(
            f"✅ 命中本地组合角色：{title_zh}（{fran_zh or fran_en}，置信度 {conf}%）→ {matched_group_local['rel_path']} (权重 0.85)"
        )
        return {
            "ok": True,
            "has_known_character": True,
            "local_count": len(local_chars),
            "characters": out_chars,
            "elapsed_sec": round(time.perf_counter() - t0, 2),
            "report": "\n".join(report_lines),
        }

    # --- Stage 2B: Individual Character Local Match (deduplicate shared multi-character LoRAs) ---
    indiv_matches: List[Dict[str, Any]] = []
    if has_known and named_chars:
        for ch in named_chars:
            name_zh = str(ch.get("name_zh") or "").strip()
            name_en = str(ch.get("name_en") or "").strip()
            aliases = [str(x).strip() for x in (ch.get("aliases") or []) if str(x).strip()]
            fran_zh = str(ch.get("franchise_zh") or susp_fran_zh or "").strip()
            fran_en = str(ch.get("franchise_en") or susp_fran_en or "").strip()
            conf = int(max(0, min(100, int(ch.get("confidence") or 85))))
            reason = str(ch.get("reason") or ch.get("visual_desc") or "").strip()
            rec_w = round(min(max(float(ch.get("recommended_weight") or 0.85), 0.3), 1.2), 2)
            q_list = [str(x).strip() for x in (ch.get("search_queries") or []) if str(x).strip()]

            matched_local = _deterministic_match_local(name_zh, name_en, aliases, local_chars)
            if matched_local is None and local_chars:
                matched_local = _llm_text_match_local(
                    name_zh, name_en, aliases, fran_zh, fran_en, local_chars,
                    provider_override=provider_override,
                )
            indiv_matches.append({
                "name_zh": name_zh,
                "name_en": name_en,
                "aliases": aliases,
                "fran_zh": fran_zh,
                "fran_en": fran_en,
                "conf": conf,
                "reason": reason,
                "rec_w": rec_w,
                "q_list": q_list,
                "matched_local": matched_local,
            })

    found_local_cnt = sum(1 for x in indiv_matches if x["matched_local"] is not None)

    # --- Stage 1.5: Zero-Bias Objective Visual-Fact Verification ---
    # Trigger ONLY when local matching found nothing AND Stage 1 was uncertain / hesitated / multi-person mismatch!
    max_conf = max((x["conf"] for x in indiv_matches), default=0)
    group_undercount = (person_count >= 2 and len(indiv_matches) < person_count)
    should_verify_visual = (
        bool(local_chars)
        and found_local_cnt == 0
        and person_count >= 1
        and bool(visual_summary)
        and ((not has_known) or (not indiv_matches) or (max_conf < 88) or group_undercount or is_group)
    )

    if should_verify_visual:
        group_hint = " / ".join(x for x in (group_zh, group_en) if x)
        fran_hint = " / ".join(x for x in (susp_fran_zh, susp_fran_en) if x)
        verified_list = _visual_facts_verify_local(
            person_count=person_count,
            is_group=is_group,
            group_hint=group_hint,
            franchise_hint=fran_hint,
            visual_summary=visual_summary,
            raw_chars=raw_chars,
            local_chars=local_chars,
            provider_override=provider_override,
        )
        if verified_list:
            for vm in verified_list:
                loc = vm["local_lora"]
                entry = _finalize_character_entry(
                    vm["name_zh"],
                    vm["name_en"],
                    [vm["name_zh"], vm["name_en"]],
                    vm["franchise_zh"],
                    vm["franchise_en"],
                    vm["confidence"],
                    f"外貌核验确认：{vm['reason']}",
                    0.85,
                    [x for x in (f"{vm['name_en']} {vm['franchise_en']}".strip(), vm["name_en"], vm["name_zh"]) if x],
                    loc,
                    civitai_base_model,
                )
                out_chars.append(entry)
                report_lines.append(
                    f"✅ 命中本地角色：{vm['name_zh'] or vm['name_en']}（{vm['franchise_zh'] or vm['franchise_en']}，外貌核验 {vm['confidence']}%）→ {loc['rel_path']} (权重 0.85)"
                )
            return {
                "ok": True,
                "has_known_character": True,
                "local_count": len(local_chars),
                "characters": out_chars,
                "elapsed_sec": round(time.perf_counter() - t0, 2),
                "report": "\n".join(report_lines),
            }

    # --- Finalize Stage 2B results (merge members that share one local group LoRA) ---
    if not has_known or (not indiv_matches and not group_zh and not group_en):
        return {
            "ok": True,
            "has_known_character": False,
            "local_count": len(local_chars),
            "characters": [],
            "elapsed_sec": round(time.perf_counter() - t0, 2),
            "report": f"未在参考图中识别到已知二次元/游戏 IP 角色（本地共索引 {len(local_chars)} 款角色 LoRA）。",
        }

    # If multiple members matched the exact same local multi-character LoRA, collapse into 1 unified entry
    grouped_by_rel: Dict[str, List[Dict[str, Any]]] = {}
    missing_items: List[Dict[str, Any]] = []
    for item in indiv_matches:
        loc = item["matched_local"]
        if loc is not None:
            grouped_by_rel.setdefault(loc["rel_posix"].lower(), []).append(item)
        else:
            missing_items.append(item)

    for _rel_k, bucket in grouped_by_rel.items():
        first = bucket[0]
        loc = first["matched_local"]
        if len(bucket) >= 2:
            m_zh = [x["name_zh"] or x["name_en"] for x in bucket]
            m_en = [x["name_en"] for x in bucket if x["name_en"]]
            title_zh = f"{group_zh}（{' / '.join(m_zh)}）" if group_zh else " / ".join(m_zh)
            title_en = group_en or " / ".join(m_en)
            conf = max(x["conf"] for x in bucket)
            reason = f"同框角色 {'、'.join(m_zh)} 共同命中本地多人组合 LoRA。"
        else:
            title_zh = first["name_zh"]
            title_en = first["name_en"]
            conf = first["conf"]
            reason = first["reason"]
        entry = _finalize_character_entry(
            title_zh, title_en, first["aliases"], first["fran_zh"], first["fran_en"],
            conf, reason, first["rec_w"], first["q_list"], loc, civitai_base_model,
        )
        out_chars.append(entry)
        report_lines.append(
            f"✅ 命中本地角色：{title_zh or title_en}（{first['fran_zh'] or first['fran_en']}，置信度 {conf}%）→ {loc['rel_path']} (权重 {first['rec_w']})"
        )

    # Emit missing-local cards (prefer group card if group was identified & nothing matched locally)
    if not out_chars and is_group and (group_zh or group_en):
        m_zh = [x["name_zh"] or x["name_en"] for x in missing_items if (x["name_zh"] or x["name_en"])]
        title_zh = f"{group_zh}（{' / '.join(m_zh)}）" if (group_zh and m_zh) else (group_zh or " / ".join(m_zh))
        fran_zh = susp_fran_zh or (missing_items[0]["fran_zh"] if missing_items else "")
        fran_en = susp_fran_en or (missing_items[0]["fran_en"] if missing_items else "")
        conf = max((x["conf"] for x in missing_items), default=80)
        q_list = [x for x in (f"{group_en} {fran_en}".strip(), group_en, group_zh) if x]
        entry = _finalize_character_entry(
            title_zh, group_en, group_aliases, fran_zh, fran_en, conf,
            f"识别为 {person_count} 人组合「{group_zh or group_en}」", 0.85, q_list, None, civitai_base_model,
        )
        out_chars.append(entry)
        report_lines.append(
            f"🔍 识别到组合：{title_zh}（{fran_zh or fran_en}，置信度 {conf}%）— 本地暂无，已生成下载链接"
        )
    else:
        for item in missing_items[:2]:
            entry = _finalize_character_entry(
                item["name_zh"], item["name_en"], item["aliases"], item["fran_zh"], item["fran_en"],
                item["conf"], item["reason"], item["rec_w"], item["q_list"], None, civitai_base_model,
            )
            out_chars.append(entry)
            if entry["status"] == "builtin_native":
                fl = (entry.get("builtin_char") or {}).get("fidelity_label", "高度还原")
                ico = "🟡" if (entry.get("builtin_char") or {}).get("fidelity") == "medium" else "🟢"
                report_lines.append(
                    f"{ico} 命中内置【{fl}】角色：{entry['name_zh'] or entry['name_en']}（{entry['franchise_zh'] or entry['franchise_en']}，置信度 {item['conf']}%）— 免 LoRA 写入精修身份锚点"
                )
            elif entry["status"] == "nai_tag":
                report_lines.append(
                    f"✨ 识别到 NAI 角色标签：{entry['name_zh'] or entry['name_en']} → {entry['nai_tag']}"
                )
            else:
                report_lines.append(
                    f"🔍 识别到角色：{item['name_zh'] or item['name_en']}（{item['fran_zh'] or item['fran_en']}，置信度 {item['conf']}%）— 本地与内置库均无，已生成 C 站直链下载"
                )

    return {
        "ok": True,
        "has_known_character": bool(out_chars),
        "local_count": len(local_chars),
        "characters": out_chars,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "report": "\n".join(report_lines),
    }


def lookup_character_by_name(
    user_query: str,
    civitai_base_model: str = "Krea 2",
    character_subfolders: str = "",
    provider_override: Optional[str] = None,
    force_civitai: bool = False,
) -> Dict[str, Any]:
    """
    Manual 1-click character lookup / built-in picker:
      1) Local character LoRA (0 Token instant hit)
      2) Curated Built-in Krea 2 native-strong character library (0 Token instant hit, unless `force_civitai=True`)
      3) Unknown / niche / new character -> fast text LLM normalization + strict Civitai direct download links
    """
    t0 = time.perf_counter()
    q = (user_query or "").strip()
    if not q:
        return {"ok": False, "has_known_character": False, "characters": [], "report": "请输入要查找的角色名称。"}

    local_chars = scan_local_character_loras(
        character_subfolders=character_subfolders,
        base_model=civitai_base_model,
    )
    name_zh = q if re.search(r"[\u4e00-\u9fff]", q) else ""
    name_en = "" if name_zh else q
    aliases = [q]
    fran_zh = ""
    fran_en = ""
    q_list: List[str] = []

    # Fast 0-token built-in ID or name hit first (also populates official English/Chinese aliases for local LoRA matching!)
    direct_builtin = builtin_characters.get_character_by_id(q) or builtin_characters.match_builtin_character(
        name_zh=name_zh, name_en=name_en, aliases=aliases
    )
    if direct_builtin is not None:
        name_zh = direct_builtin["name_zh"]
        name_en = direct_builtin["name_en"]
        fran_zh = direct_builtin["franchise_zh"]
        fran_en = direct_builtin["franchise_en"]
        aliases = list(dict.fromkeys([q, name_zh, name_en] + list(direct_builtin.get("aliases") or [])))

    matched_local = None if force_civitai else _deterministic_match_local(name_zh, name_en, aliases, local_chars)

    # Normalize name & check aliases via fast text-only LLM ONLY when neither local nor built-in matched (saves 100% tokens!)
    if matched_local is None and direct_builtin is None:
        try:
            prompt = _MANUAL_NAME_NORMALIZE_PROMPT.format(
                user_query=q,
                local_list=_format_local_list(local_chars),
            )
            raw = civitai_fallback.call_vlm_with_images(
                prompt,
                [],
                provider_override=provider_override,
                max_tokens=300,
                timeout=35,
                thinking_mode="disabled",
            )
            parsed = civitai_fallback._extract_json_from_text(raw)
            name_zh = str(parsed.get("name_zh") or name_zh or q).strip()
            name_en = str(parsed.get("name_en") or name_en).strip()
            aliases = [str(x).strip() for x in (parsed.get("aliases") or []) if str(x).strip()] or aliases
            fran_zh = str(parsed.get("franchise_zh") or "").strip()
            fran_en = str(parsed.get("franchise_en") or "").strip()
            q_list = [str(x).strip() for x in (parsed.get("search_queries") or []) if str(x).strip()]
            if not force_civitai:
                matched_local = _deterministic_match_local(name_zh, name_en, aliases, local_chars)
                if matched_local is None:
                    raw_mid = parsed.get("matched_local_id")
                    if raw_mid is not None and str(raw_mid).strip().lower() not in ("", "null", "none"):
                        m_num = re.search(r"\d+", str(raw_mid))
                        if m_num:
                            idx1 = int(m_num.group(0))
                            if 1 <= idx1 <= len(local_chars):
                                matched_local = dict(local_chars[idx1 - 1])
        except Exception:
            pass

    entry = _finalize_character_entry(
        name_zh or q,
        name_en,
        aliases,
        fran_zh,
        fran_en,
        100,
        f"指定角色：{name_zh or q}",
        0.85,
        q_list,
        matched_local,
        civitai_base_model,
        force_civitai=force_civitai,
    )
    if entry["status"] == "found_local" and entry["local_lora"]:
        rep = f"✅ 命中本地角色 LoRA：{entry['name_zh'] or entry['name_en']} → {entry['local_lora']['rel_path']}"
    elif entry["status"] == "builtin_native":
        bc = entry.get("builtin_char") or {}
        fl = bc.get("fidelity_label", "高度还原")
        ico = "🟡" if bc.get("fidelity") == "medium" else "🟢"
        rep = f"{ico} 命中内置【{fl}】角色：{entry['name_zh'] or entry['name_en']}（免 LoRA，勾选即可一键写入提示词）"
    elif entry["status"] == "nai_tag":
        rep = f"✨ NAI 原生角色标签：{entry['name_zh'] or entry['name_en']} → {entry['nai_tag']}"
    else:
        rep = f"🔍 本地与内置强识别库均无「{entry['name_zh'] or entry['name_en']}」，已为您检索 C 站直链下载"
    return {
        "ok": True,
        "has_known_character": True,
        "local_count": len(local_chars),
        "characters": [entry],
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "report": rep,
    }


# ---------------------------------------------------------------------------
# Loosely-Coupled External Character & Outfit Library Bridge (JSON / CSV / Local Plugins)
# Built-in 136 characters ALWAYS stay highest priority ("⭐ 精品档")!
# ---------------------------------------------------------------------------

def _normalize_external_char_record(raw: Dict[str, Any], source_label: str, idx: int) -> Optional[Dict[str, Any]]:
    name_zh = str(raw.get("name_zh") or raw.get("name") or raw.get("名称") or raw.get("角色") or "").strip()
    name_en = str(raw.get("name_en") or raw.get("english") or raw.get("英文名") or "").strip()
    id_anchor = str(raw.get("identity_anchor") or raw.get("prompt") or raw.get("prompt_en") or raw.get("提示词") or raw.get("tags") or "").strip()
    if not (name_zh or name_en) or not id_anchor:
        return None
    outfit_anchor = str(raw.get("outfit_anchor") or raw.get("outfit") or raw.get("服装") or "").strip()
    fran_zh = str(raw.get("franchise_zh") or raw.get("franchise") or raw.get("series") or raw.get("作品") or "外置扩展库").strip()
    fran_en = str(raw.get("franchise_en") or "").strip()
    aliases_raw = raw.get("aliases") or raw.get("别名") or []
    if isinstance(aliases_raw, str):
        aliases = [x.strip() for x in re.split(r"[,，;/|]+", aliases_raw) if x.strip()]
    elif isinstance(aliases_raw, list):
        aliases = [str(x).strip() for x in aliases_raw if str(x).strip()]
    else:
        aliases = []
    cid = str(raw.get("id") or f"ext_ch_{idx}_{re.sub(r'[^a-zA-Z0-9]+', '_', (name_en or name_zh).lower())[:24]}").strip()
    danbooru_tag = str(raw.get("danbooru_tag") or name_en.lower().replace(" ", "_")).strip()
    hair_eye_lock = str(raw.get("hair_eye_lock") or id_anchor[:72]).strip()
    return {
        "id": cid,
        "name_zh": name_zh or name_en,
        "name_en": name_en or name_zh,
        "franchise_zh": fran_zh,
        "franchise_en": fran_en,
        "group": fran_zh,
        "fidelity": "external",
        "fidelity_label": "外置扩展",
        "danbooru_tag": danbooru_tag,
        "aliases": list(dict.fromkeys([name_zh, name_en] + aliases)),
        "identity_anchor": id_anchor,
        "outfit_anchor": outfit_anchor,
        "hair_eye_lock": hair_eye_lock,
        "prompt_with_outfit": f"{id_anchor}, {outfit_anchor}" if outfit_anchor else id_anchor,
        "prompt_identity_only": id_anchor,
        "source": source_label,
    }


def load_external_characters() -> Tuple[List[Dict[str, Any]], List[str]]:
    """
    Zero-hard-dependency external character bridge:
      1) Reads user-imported JSON/CSV files from ComfyUI/user/default/ComfyUI-RefStyleLoRA/external_libraries/
      2) Optionally probes sibling ComfyUI custom_nodes wildcards/character JSONs if present (read-only, silent skip).
    Deduplicates against Built-in 136 so Built-in curated characters ALWAYS remain priority #1.
    """
    lib_dir = config_manager.get_external_library_dir()
    items: List[Dict[str, Any]] = []
    sources: List[str] = []
    seen_keys = set()

    for bc in builtin_characters.BUILTIN_NATIVE_CHARACTERS:
        for k in (bc.get("name_zh"), bc.get("name_en")):
            if k:
                seen_keys.add(str(k).strip().lower())

    def _ingest_file(path: Path, src_tag: str) -> int:
        added = 0
        low = path.name.lower()
        if any(k in low for k in ("outfit", "服装", "cloth")) and "char" not in low and "角色" not in low:
            return 0
        try:
            if path.suffix.lower() == ".json":
                data = json.loads(path.read_text(encoding="utf-8"))
                rows = []
                if isinstance(data, dict) and isinstance(data.get("characters"), list):
                    rows = data["characters"]
                elif isinstance(data, list):
                    rows = data
                for idx, row in enumerate(rows):
                    if not isinstance(row, dict):
                        continue
                    rec = _normalize_external_char_record(row, src_tag, idx)
                    if not rec:
                        continue
                    k1 = rec["name_zh"].lower()
                    k2 = rec["name_en"].lower()
                    if k1 in seen_keys or k2 in seen_keys:
                        continue
                    seen_keys.add(k1)
                    seen_keys.add(k2)
                    items.append(rec)
                    added += 1
            elif path.suffix.lower() == ".csv":
                text = path.read_text(encoding="utf-8-sig")
                for idx, row in enumerate(csv.DictReader(io.StringIO(text))):
                    rec = _normalize_external_char_record(dict(row), src_tag, idx)
                    if not rec:
                        continue
                    k1 = rec["name_zh"].lower()
                    k2 = rec["name_en"].lower()
                    if k1 in seen_keys or k2 in seen_keys:
                        continue
                    seen_keys.add(k1)
                    seen_keys.add(k2)
                    items.append(rec)
                    added += 1
        except Exception:
            return 0
        return added

    for path in sorted(lib_dir.glob("*")):
        if path.is_file() and path.suffix.lower() in (".json", ".csv"):
            n = _ingest_file(path, f"external:{path.name}")
            if n > 0:
                sources.append(f"{path.name} ({n})")

    try:
        custom_nodes_root = config_manager.PLUGIN_DIR.parent
        for cand_rel in (
            "ComfyUI-RefStyleLoRA-CharPack/characters.json",
            "comfyui-character-prompts/characters.json",
        ):
            cp = custom_nodes_root / cand_rel
            if cp.is_file():
                n = _ingest_file(cp, f"plugin:{cp.parent.name}")
                if n > 0:
                    sources.append(f"{cp.parent.name} ({n})")
    except Exception:
        pass

    return items, sources


def import_external_library_content(
    filename: str,
    content_text: str,
    lib_type: str = "auto",
) -> Dict[str, Any]:
    """Validate & persist a user-imported JSON or CSV external character/outfit library."""
    raw_name = Path(str(filename or "custom_library.json").replace("\\", "/")).name
    stem = re.sub(r"[^a-zA-Z0-9_\-\u4e00-\u9fff]+", "_", Path(raw_name).stem).strip("_")[:48] or "custom_library"
    ext = Path(raw_name).suffix.lower()
    if ext not in (".json", ".csv"):
        return {"ok": False, "error": "仅支持导入 .json 或 .csv 格式的角色/服装词库文件。"}
    text = str(content_text or "").strip()
    if not text:
        return {"ok": False, "error": "导入文件内容为空。"}
    if len(text.encode("utf-8")) > 4 * 1024 * 1024:
        return {"ok": False, "error": "词库文件不能超过 4 MB。"}

    if ext == ".json":
        try:
            json.loads(text)
        except Exception as e:
            return {"ok": False, "error": f"JSON 格式校验失败：{e}"}

    prefix = ""
    lt = str(lib_type or "auto").strip().lower()
    if lt == "outfit" and "outfit" not in stem.lower() and "服装" not in stem:
        prefix = "outfits_"
    elif lt == "character" and "char" not in stem.lower() and "角色" not in stem:
        prefix = "chars_"

    out_path = config_manager.get_external_library_dir() / f"{prefix}{stem}{ext}"
    out_path.write_text(text, encoding="utf-8")

    ext_chars, _ = load_external_characters()
    try:
        from . import outfit_presets
    except ImportError:
        import outfit_presets  # type: ignore
    outfits_info = outfit_presets.list_outfits_for_ui()

    return {
        "ok": True,
        "saved_filename": out_path.name,
        "external_character_count": len(ext_chars),
        "external_outfit_count": outfits_info["external_count"],
        "message": f"✅ 已成功导入外置词库「{out_path.name}」（当前外置角色 {len(ext_chars)} 位 · 外置服装 {outfits_info['external_count']} 套）！",
    }


def list_all_characters_for_ui() -> Dict[str, Any]:
    """Return Built-in 136 curated characters (Priority #1) + external bridged characters."""
    base = builtin_characters.list_builtin_characters_for_ui()
    ext_chars, ext_sources = load_external_characters()
    if not ext_chars:
        base["external_count"] = 0
        base["external_sources"] = []
        return base
    merged_items = list(base.get("items") or []) + ext_chars
    franchises = list(base.get("franchises") or [])
    for c in ext_chars:
        g = c.get("group") or "外置扩展库"
        if g not in franchises:
            franchises.append(g)
    base["items"] = merged_items
    base["franchises"] = franchises
    base["external_count"] = len(ext_chars)
    base["external_sources"] = ext_sources
    base["total"] = len(merged_items)
    return base
