"""
Civitai REST Style Search, VLM Visual Ranking, 5-Way Local Dedup/Recall,
Missing-LoRA Lookup & Safe 1-Click `.safetensors` Download/Install Service
for ComfyUI-RefStyleLoRA.

Services layer (level 2): depends on `infra.*`, `domain.visual_metrics`,
`domain.style_rerank`, `services.contact_sheet`, and `services.index_service`.
"""

from __future__ import annotations

import base64
import io
import json
import os
import re
import struct
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import unquote, urljoin, urlparse

import numpy as np
import requests
from PIL import Image

from ..domain import style_rerank, visual_metrics
from ..infra import config, lora_fs, vlm_client
from . import contact_sheet, index_service

CIVITAI_MODELS_API = "https://civitai.com/api/v1/models"
CIVITAI_BASE_MODELS = list(config.BASE_MODEL_NODE_CHOICES)
_HTTP_UA = vlm_client._HTTP_UA

_CIVITAI_API_HOSTS = ("civitai.com",)
_CIVITAI_CDN_HOST_SUFFIXES = (
    "civitai.com",
    "r2.cloudflarestorage.com",
    "cloudfront.net",
    "amazonaws.com",
    "backblazeb2.com",
    "b-cdn.net",
    "digitaloceanspaces.com",
)
_MAX_LORA_BYTES = int(2.5 * 1024 * 1024 * 1024)  # 2.5 GB safety ceiling
_MIN_LORA_BYTES = 16 * 1024  # 16 KB minimum valid LoRA

_DOWNLOAD_LOCK = threading.Lock()
_DOWNLOAD_PROGRESS: Dict[str, Dict[str, Any]] = {}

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

_GENERIC_TRIGGER_STOPWORDS = {
    "masterpiece", "very aesthetic", "best quality", "anime", "anime style", "illustration",
    "lighting", "dramatic", "contrast", "(chiaroscuro)", "chiaroscuro", "style", "wet",
    "white", "yellow", "blue", "orange", "red", "black", "cinematic", "art nouveau",
    "cyberpunk anime", "translucent", "luminescent", "psychedelic", "surreal", "neon",
    "kaleidoscopic", "cel-shaded animation style", "manga_sketch",
}


# ---------------------------------------------------------------------------
# Civitai REST Retrieval & Preview Fetching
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


def _fetch_civitai_candidates(
    keywords: Sequence[str],
    base_model: str = "Krea 2",
    limit_per_kw: int = 10,
    max_total_candidates: int = 18,
    base_models_list: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """Concurrent Civitai REST fetcher (~5x faster than serial queries), strictly locking base models."""
    cfg = config.load_raw_config()
    proxies = config.get_requests_proxies(cfg)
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

    batch_results.sort(key=lambda x: x[0])
    dedup: Dict[int, Dict[str, Any]] = {}

    for _, q, items in batch_results:
        for m in items:
            if not isinstance(m, dict):
                continue
            tags_low = {str(t).lower() for t in (m.get("tags") or [])}
            if "character" in tags_low and "style" not in tags_low and "concept" not in tags_low:
                continue

            versions = m.get("modelVersions") or []
            if not versions:
                continue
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


# ---------------------------------------------------------------------------
# VLM Visual Ranking & Replacement Decision
# ---------------------------------------------------------------------------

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
            c["preview_b64"] = "data:image/jpeg;base64," + vlm_client._pil_to_jpeg_b64(best_im, max_side=320, quality=80)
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
        cand_sheet = contact_sheet.render_civitai_pil_sheet([x[2] for x in pool], tile_size=300, prefix="C")
        if local_list:
            loc_lines = []
            for idx, m in enumerate(local_list, 1):
                slot_l = m.get("slot_label") or m.get("slot") or "画风"
                disp = m.get("display_name") or m.get("filename") or f"L{idx}"
                fn = m.get("filename") or ""
                w = float(m.get("strength_model") or 0.5)
                reason = str(m.get("vlm_reason") or "").strip()[:48]
                loc_lines.append(
                    f"L{idx} | {disp} ({fn}) | 槽位:{slot_l} | 当前权重:{w:.2f}" + (f" | 说明:{reason}" if reason else "")
                )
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
        raw = vlm_client.call_vlm_with_images(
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
        parsed = vlm_client._extract_json_from_text(raw)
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
            c["preview_b64"] = "data:image/jpeg;base64," + vlm_client._pil_to_jpeg_b64(best_im, max_side=320, quality=80)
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

    cfg = config.load_raw_config()
    proxies = config.get_requests_proxies(cfg)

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

    ref_tone = visual_metrics.compute_tone_descriptor(reference_image)
    max_dl = max((float(c.get("downloads") or 1) for c in cands), default=1.0)

    best_by_cand: Dict[int, Tuple[float, float, Image.Image, str]] = {}
    for (ci, pi), im in fetched_map.items():
        tone_sc = visual_metrics.compute_tone_harmony(ref_tone, visual_metrics.compute_tone_descriptor(im))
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
            act_str = "➕ 建议补缺新增（不换原有）"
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


# ---------------------------------------------------------------------------
# 5-Way Local Dedup & Auto-Recall Reconciliation
# ---------------------------------------------------------------------------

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
    Cross-check EVERY Civitai recommendation against ALL locally installed LoRAs via 5-layer identity matching:
      1) Civitai `version_id`  2) Civitai `model_id`  3) exact/normalized `.safetensors` filename
      4) unique trigger word   5) compact model name containment
    """
    results = list(civitai_res.get("results") or [])
    if not results:
        return updated_local, civitai_res

    catalog_items = list(updated_local.get("catalog_items") or [])
    installed_all = lora_fs.collect_all_installed_loras_for_dedup(catalog_items)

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
    base_spec = config.resolve_base_model_spec(base_model, custom_base_model)
    civ_base = str(base_spec.get("civitai_base") or "All")
    civ_bases = list(base_spec.get("civitai_bases") or ([] if civ_base.lower() == "all" else [civ_base]))
    base_disp = str(base_spec.get("display_name") or civ_base)
    kws = [str(k).strip() for k in (keywords or []) if str(k).strip()][:4]
    extra_links = style_rerank.build_platform_search_links(kws, base_spec)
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
            "report": f"【C 站检索异常】{vlm_client._sanitize_error_msg(str(e))}（仍可点下方 HuggingFace / LiblibAI / Civitai 链接直接搜索）",
        }


def find_missing_lora_on_civitai(
    filename: str,
    *,
    display_name: str = "",
    base_model: str = "krea2",
    custom_base_model: str = "",
) -> Dict[str, Any]:
    """
    Search Civitai strictly for a specific missing Style Corridor LoRA by filename stem & display name.
    """
    fn = Path(str(filename or "").replace("\\", "/")).name.strip()
    if not fn:
        return {"ok": False, "error": "缺少 LoRA 文件名。"}
    base_spec = config.resolve_base_model_spec(base_model, custom_base_model)
    civ_base = str(base_spec.get("civitai_base") or "All")
    civ_bases = list(base_spec.get("civitai_bases") or ([] if civ_base.lower() == "all" else [civ_base]))

    stem = re.sub(r"\.safetensors$", "", fn, flags=re.IGNORECASE)
    q_clean = re.sub(
        r"(?i)(?:^krea[_-]?2[_-]?|[_-]?krea[_-]?2(?:[_-]?v\d+(?:\.\d+)?)?|[_-]?v\d+(?:\.\d+)*|[_-]?(?:ep|st|r)\d+)$",
        "",
        stem,
    )
    q_clean = re.sub(r"[_\-]+", " ", q_clean).strip()
    disp_clean = re.sub(r"^#\d+\s*", "", str(display_name or "")).strip()
    disp_en = " ".join(re.findall(r"[A-Za-z0-9][A-Za-z0-9\-']+", disp_clean))

    kws: List[str] = []
    for cand in (q_clean, stem.replace("_", " "), disp_en):
        c = str(cand or "").strip()
        if c and len(c) >= 2 and c.lower() not in {x.lower() for x in kws}:
            kws.append(c)
    if not kws:
        kws = [stem]

    candidates = _fetch_civitai_candidates(
        kws[:3],
        base_model=civ_base,
        limit_per_kw=8,
        max_total_candidates=12,
        base_models_list=civ_bases,
    )
    target_norm = re.sub(r"[^a-z0-9]+", "", stem.lower())

    def _match_score(c: Dict[str, Any]) -> Tuple[int, int]:
        cfn = re.sub(r"\.safetensors$", "", str(c.get("filename") or ""), flags=re.IGNORECASE)
        cnm = str(c.get("name") or "")
        cfn_norm = re.sub(r"[^a-z0-9]+", "", cfn.lower())
        cnm_norm = re.sub(r"[^a-z0-9]+", "", cnm.lower())
        sc = 0
        if cfn.lower() == stem.lower():
            sc += 100
        elif target_norm and cfn_norm and (target_norm in cfn_norm or cfn_norm in target_norm):
            sc += 70
        elif target_norm and cnm_norm and (target_norm in cnm_norm or cnm_norm in target_norm):
            sc += 55
        else:
            t_tokens = set(re.findall(r"[a-z0-9]{3,}", stem.lower()))
            c_tokens = set(re.findall(r"[a-z0-9]{3,}", (cfn + " " + cnm).lower()))
            sc += 15 * len(t_tokens & c_tokens)
        return (sc, int(c.get("downloads") or 0))

    candidates.sort(key=_match_score, reverse=True)
    top3 = candidates[:3]
    links = style_rerank.build_platform_search_links(kws[:2], base_spec)
    return {
        "ok": True,
        "query_used": kws[:3],
        "base_model": base_spec["display_name"],
        "results": top3,
        "search_links": links,
    }


# ---------------------------------------------------------------------------
# Safe 1-Click Civitai Download + Incremental Index + Auto AI 6-Dim Note Enrich
# ---------------------------------------------------------------------------

def _set_dl_progress(key: str, **kwargs: Any) -> None:
    with _DOWNLOAD_LOCK:
        cur = dict(_DOWNLOAD_PROGRESS.get(key) or {})
        cur.update(kwargs)
        cur["updated_at"] = time.time()
        _DOWNLOAD_PROGRESS[key] = cur


def get_download_progress(version_id: Any) -> Dict[str, Any]:
    key = str(version_id or "").strip()
    if not key:
        return {"ok": True, "found": False, "status": "idle", "percent": 0}
    with _DOWNLOAD_LOCK:
        cur = _DOWNLOAD_PROGRESS.get(key)
        if not cur:
            return {"ok": True, "found": False, "status": "idle", "percent": 0}
        return {"ok": True, "found": True, **cur}


def _host_matches_suffixes(host: str, suffixes: Sequence[str]) -> bool:
    h = (host or "").strip().lower().rstrip(".")
    if not h:
        return False
    for sfx in suffixes:
        s = sfx.lower().lstrip(".")
        if h == s or h.endswith("." + s):
            return True
    return False


def _validate_civitai_download_url(url: str, *, allow_cdn: bool = False) -> Tuple[bool, str]:
    try:
        parsed = urlparse(url)
    except Exception:
        return False, "无效的下载链接格式"
    if parsed.scheme != "https":
        return False, "安全拦截：仅允许 HTTPS 协议的 Civitai 官方下载链接"
    host = (parsed.hostname or "").lower()
    allowed = _CIVITAI_CDN_HOST_SUFFIXES if allow_cdn else _CIVITAI_API_HOSTS
    if not _host_matches_suffixes(host, allowed):
        return False, f"安全拦截：不允许的下载域名 ({host})"
    return True, ""


def _sanitize_filename(raw_name: str, fallback_stem: str) -> str:
    name = unquote(str(raw_name or "").strip())
    name = name.replace("\\", "/").split("/")[-1]
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(" .")
    if not name:
        name = fallback_stem
    low = name.lower()
    if low.endswith(".safetensors"):
        stem = name[:-12].strip(" .") or fallback_stem
    elif "." in name:
        ext = Path(name).suffix.lower()
        if ext in (".ckpt", ".pt", ".pth", ".bin", ".zip", ".rar", ".exe", ".py"):
            raise ValueError(f"安全拦截：为防止反序列化风险，一键安装仅支持 .safetensors 格式（当前为 {ext}）。")
        stem = name
    else:
        stem = name
    stem = re.sub(r"\s+", "_", stem)[:110].strip("_.") or fallback_stem
    return f"{stem}.safetensors"


def _extract_cd_filename(content_disposition: str) -> str:
    cd = str(content_disposition or "")
    if not cd:
        return ""
    m_star = re.search(r"filename\*\s*=\s*(?:UTF-8''|utf-8'')([^;\r\n]+)", cd)
    if m_star:
        return unquote(m_star.group(1).strip().strip('"'))
    m = re.search(r'filename\s*=\s*"?([^";\r\n]+)"?', cd)
    if m:
        return m.group(1).strip()
    return ""


def _verify_valid_safetensors_file(path: Path) -> Tuple[bool, str]:
    """Verify file size and valid safetensors 8-byte little-endian JSON header (catches HTML/login responses)."""
    try:
        size = path.stat().st_size
        if size < _MIN_LORA_BYTES:
            return False, f"下载文件过小（{size} bytes），可能是权限受限页而非 LoRA 模型。"
        with open(path, "rb") as f:
            head8 = f.read(8)
            if len(head8) < 8:
                return False, "文件头部不完整。"
            header_len = struct.unpack("<Q", head8)[0]
            if header_len <= 2 or header_len > min(100_000_000, size - 8):
                if head8.lstrip()[:1] in (b"<", b"{"):
                    return False, "Civitai 返回了网页或 JSON 提示而非模型文件（该模型可能需要登录或填写 Civitai API Key）。"
                return False, "文件头不符合 .safetensors 规范（下载可能中断或受限）。"
            header_raw = f.read(min(header_len, 4_000_000))
            if not header_raw.lstrip().startswith(b"{"):
                return False, "safetensors 头部不是有效的 JSON 对象。"
            if header_len <= 4_000_000:
                parsed = json.loads(header_raw.decode("utf-8", errors="strict"))
                if not isinstance(parsed, dict) or not parsed:
                    return False, "safetensors 头部 JSON 结构无效。"
        return True, ""
    except Exception as e:
        return False, f"safetensors 完整性校验失败：{e}"


def _resolve_safe_install_dir(
    loras_root: Path,
    category: str,
    base_spec: Dict[str, Any],
    default_lora_subfolder: str,
    custom_subdir: str = "",
) -> Path:
    """Resolve and strictly confine destination directory inside ComfyUI `models/loras/`."""
    root_resolved = loras_root.resolve()
    base_id = re.sub(r"[^a-z0-9_-]+", "_", str(base_spec.get("id") or "common").lower()).strip("_") or "common"

    if custom_subdir:
        parts = [
            re.sub(r'[<>:"|?*\x00-\x1f]+', "_", p).strip(" .")
            for p in custom_subdir.replace("\\", "/").split("/")
            if p.strip() and p.strip() not in (".", "..")
        ]
        if not parts:
            raise ValueError("无效的目标子目录。")
        cand = (root_resolved / Path(*parts)).resolve()
    else:
        sub_clean = str(default_lora_subfolder or "").replace("\\", "/").strip().strip("/")
        sub_path = (root_resolved / sub_clean).resolve() if sub_clean else None
        if sub_path is not None:
            try:
                sub_path.relative_to(root_resolved)
            except Exception:
                sub_path = None

        if category == "character":
            if sub_path and (sub_path / "01_角色").is_dir():
                char_cand = sub_path / "01_角色" / "Civitai_下载"
            elif (root_resolved / "01_角色").is_dir():
                char_cand = root_resolved / "01_角色" / "Civitai_下载"
            else:
                char_cand = root_resolved / "RefStyle_Downloaded" / base_id / "characters"
            cand = char_cand.resolve()
        else:
            if sub_path and sub_path.is_dir():
                cand = (sub_path / f"Civitai_下载_{base_id}").resolve()
            else:
                cand = (root_resolved / "RefStyle_Downloaded" / base_id / "style").resolve()

    cand.relative_to(root_resolved)
    cand.mkdir(parents=True, exist_ok=True)
    return cand


def _open_civitai_download_stream(
    initial_url: str,
    civ_key: str,
    proxies: Optional[Dict[str, str]],
) -> requests.Response:
    """
    Follow up to 6 redirects manually, enforcing HTTPS + Civitai/CDN allowlist on every hop
    and ONLY attaching Civitai API credentials on `civitai.com` hosts (never leaking to R2/S3).
    """
    cur_url = initial_url
    for hop in range(7):
        ok, err = _validate_civitai_download_url(cur_url, allow_cdn=(hop > 0))
        if not ok:
            raise ValueError(err)
        host = (urlparse(cur_url).hostname or "").lower()
        headers = {"User-Agent": _HTTP_UA}
        if civ_key and _host_matches_suffixes(host, _CIVITAI_API_HOSTS):
            headers["Authorization"] = f"Bearer {civ_key}"

        resp = requests.get(
            cur_url,
            headers=headers,
            proxies=proxies,
            stream=True,
            allow_redirects=False,
            timeout=(20, 90),
        )
        if resp.status_code in (301, 302, 303, 307, 308):
            loc = str(resp.headers.get("Location") or "").strip()
            resp.close()
            if not loc:
                raise RuntimeError("Civitai 重定向响应缺少目标地址。")
            cur_url = urljoin(cur_url, loc)
            continue
        return resp
    raise RuntimeError("Civitai 下载重定向次数过多。")


def _save_preview_sidecar(
    dest_lora: Path,
    preview_b64: str,
    preview_url: str,
    proxies: Optional[Dict[str, str]],
) -> str:
    prev_path = dest_lora.with_suffix(".preview.jpg")
    if prev_path.is_file():
        return str(prev_path)
    try:
        if preview_b64:
            raw_b64 = preview_b64.split("base64,", 1)[1] if "base64," in preview_b64 else preview_b64
            im = Image.open(io.BytesIO(base64.b64decode(raw_b64))).convert("RGB")
            im.save(prev_path, format="JPEG", quality=88)
            return str(prev_path)
        if preview_url:
            ok, _ = _validate_civitai_download_url(preview_url, allow_cdn=False)
            if ok:
                im = _download_preview_pil(preview_url, proxies)
                if im is not None:
                    im.save(prev_path, format="JPEG", quality=88)
                    return str(prev_path)
    except Exception:
        pass
    return ""


def download_and_install_civitai_lora(
    *,
    download_url: str = "",
    version_id: int = 0,
    model_id: int = 0,
    name: str = "",
    filename: str = "",
    civitai_base_model: str = "",
    trained_words: Optional[Sequence[str]] = None,
    preview_b64: str = "",
    preview_url: str = "",
    civitai_url: str = "",
    category: str = "style",
    profile_name: str = "",
    base_model: str = "krea2",
    custom_base_model: str = "",
    target_subdir: str = "",
    auto_enrich_note: bool = True,
    provider_override: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Download a Civitai LoRA (.safetensors) safely into ComfyUI `models/loras/`,
    write `.civitai.info` & `.preview.jpg`, immediately run incremental index update,
    and (for style LoRAs) auto-generate its permanent 6-dim Chinese style archive note!
    """
    t0 = time.perf_counter()
    vid = int(version_id or 0)
    mid = int(model_id or 0)
    prog_key = str(vid or re.sub(r"\W+", "_", name or "dl"))
    cat = "character" if str(category or "").strip().lower() == "character" else "style"

    url = str(download_url or "").strip()
    if vid > 0 and not url:
        url = f"https://civitai.com/api/download/models/{vid}"
    elif vid > 0:
        ok_u, _ = _validate_civitai_download_url(url, allow_cdn=False)
        if not ok_u:
            url = f"https://civitai.com/api/download/models/{vid}"
    ok_u, err_u = _validate_civitai_download_url(url, allow_cdn=False)
    if not ok_u:
        return {"ok": False, "error": err_u}

    loras_roots = lora_fs.get_loras_root_dirs()
    if not loras_roots:
        return {"ok": False, "error": "未找到 ComfyUI models/loras/ 目录。"}
    loras_root = loras_roots[0]

    cfg = config.load_raw_config()
    proxies = config.get_requests_proxies(cfg)
    civ_key = str(cfg.get("civitai_api_key") or "").strip()
    base_spec = config.resolve_base_model_spec(base_model, custom_base_model)
    configured_def_prof = str(cfg.get("default_profile") or "default_style").strip()
    eff_profile = (profile_name or "").strip() or config.default_profile_for_base_model(
        base_model, custom_base_model, configured_def_prof
    )
    def_sub = str(cfg.get("default_lora_subfolder") or "").strip()
    def_exc = str(cfg.get("default_exclude_subfolders") or "").strip()

    try:
        dest_dir = _resolve_safe_install_dir(loras_root, cat, base_spec, def_sub, target_subdir)
    except Exception as e:
        return {"ok": False, "error": f"目标目录校验失败：{e}"}

    fallback_stem = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff_-]+", "_", name or f"civitai_lora_{vid or int(time.time())}").strip("_")
    if vid > 0 and str(vid) not in fallback_stem:
        fallback_stem = f"{fallback_stem[:85]}_v{vid}"

    _set_dl_progress(prog_key, status="connecting", percent=0, downloaded_mb=0.0, total_mb=0.0, message="正在连接 Civitai...")

    already_existed = False
    dest_path: Optional[Path] = None
    part_path: Optional[Path] = None

    try:
        if filename:
            pre_name = _sanitize_filename(filename, fallback_stem)
            pre_dest = (dest_dir / pre_name).resolve()
            pre_dest.relative_to(loras_root.resolve())
            if pre_dest.is_file() and _verify_valid_safetensors_file(pre_dest)[0]:
                dest_path = pre_dest
                already_existed = True

        if not already_existed:
            resp = _open_civitai_download_stream(url, civ_key, proxies)
            try:
                if resp.status_code in (401, 403):
                    raise RuntimeError(
                        f"Civitai 返回 HTTP {resp.status_code}：该模型要求登录/授权下载，请点右上角「⚙️ 设置 → 目录、代理与 C 站 Key」填写 Civitai API Key 后重试。"
                    )
                if resp.status_code != 200:
                    raise RuntimeError(f"Civitai 下载失败（HTTP {resp.status_code}）。")

                ctype = str(resp.headers.get("Content-Type") or "").lower()
                if "text/html" in ctype:
                    raise RuntimeError(
                        "Civitai 返回了登录页面而非模型文件（该模型需授权下载，请在「⚙️ 设置」填写 Civitai API Key 后重试）。"
                    )

                cd_name = _extract_cd_filename(resp.headers.get("Content-Disposition") or "")
                chosen_name = _sanitize_filename(cd_name or filename or fallback_stem, fallback_stem)
                dest_path = (dest_dir / chosen_name).resolve()
                dest_path.relative_to(loras_root.resolve())

                if dest_path.is_file() and _verify_valid_safetensors_file(dest_path)[0]:
                    already_existed = True
                else:
                    total_bytes = int(resp.headers.get("Content-Length") or 0)
                    if total_bytes > _MAX_LORA_BYTES:
                        raise RuntimeError(f"文件体积超限（{total_bytes / (1024 ** 3):.2f} GB > 2.5 GB 安全上限）。")

                    part_path = dest_path.with_suffix(".safetensors.part")
                    downloaded = 0
                    last_report = 0.0
                    total_mb = round(total_bytes / (1024 * 1024), 1) if total_bytes > 0 else 0.0
                    _set_dl_progress(
                        prog_key,
                        status="downloading",
                        percent=1,
                        downloaded_mb=0.0,
                        total_mb=total_mb,
                        message="开始下载模型文件...",
                    )
                    with open(part_path, "wb") as f:
                        for chunk in resp.iter_content(chunk_size=512 * 1024):
                            if not chunk:
                                continue
                            downloaded += len(chunk)
                            if downloaded > _MAX_LORA_BYTES:
                                raise RuntimeError("下载体积超过 2.5 GB 安全上限，已中止。")
                            f.write(chunk)
                            now = time.monotonic()
                            if now - last_report >= 0.35:
                                last_report = now
                                dl_mb = round(downloaded / (1024 * 1024), 1)
                                pct = int(min(96, (downloaded * 100) / total_bytes)) if total_bytes > 0 else 50
                                _set_dl_progress(
                                    prog_key,
                                    status="downloading",
                                    percent=pct,
                                    downloaded_mb=dl_mb,
                                    total_mb=total_mb,
                                    message=f"下载中 {dl_mb}MB" + (f" / {total_mb}MB ({pct}%)" if total_mb > 0 else "..."),
                                )
            finally:
                resp.close()

            if not already_existed and part_path is not None and dest_path is not None:
                _set_dl_progress(prog_key, status="verifying", percent=97, message="校验 .safetensors 完整性...")
                valid, verr = _verify_valid_safetensors_file(part_path)
                if not valid:
                    part_path.unlink(missing_ok=True)
                    raise RuntimeError(verr)
                os.replace(part_path, dest_path)

        assert dest_path is not None
        size_mb = round(dest_path.stat().st_size / (1024 * 1024), 1)
        rel_posix = dest_path.relative_to(loras_root.resolve()).as_posix()

        tw_list = [str(w).strip() for w in (trained_words or []) if str(w).strip()]
        info_path = dest_path.with_suffix(".civitai.info")
        if not info_path.is_file():
            info_obj = {
                "id": vid,
                "modelId": mid,
                "name": name or dest_path.stem,
                "baseModel": civitai_base_model or base_spec.get("civitai_base") or base_spec.get("display_name") or "",
                "trainedWords": tw_list,
                "model": {
                    "name": name or dest_path.stem,
                    "type": "LORA",
                    "tags": ["character"] if cat == "character" else ["style"],
                },
                "images": ([{"url": preview_url, "nsfwLevel": 1}] if preview_url else []),
                "downloadUrl": url,
                "civitaiUrl": civitai_url,
            }
            try:
                info_path.write_text(json.dumps(info_obj, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass

        prev_saved = _save_preview_sidecar(dest_path, preview_b64, preview_url, proxies)

        style_note = ""
        slot = "character" if cat == "character" else "artist_style"
        slot_label = "角色·下载" if cat == "character" else "画师/特色画风"
        indexed_item: Optional[Dict[str, Any]] = None
        note_generated = False

        if cat == "style" and base_spec.get("mode") != "nai_prompt":
            _set_dl_progress(prog_key, status="indexing", percent=98, message="增量扫库入档中...")
            try:
                index_service.build_or_update_index(
                    profile_name=eff_profile,
                    lora_subfolder=def_sub,
                    exclude_subfolders=def_exc,
                    force_rebuild=False,
                    base_model=base_model,
                    custom_base_model=custom_base_model,
                )
            except Exception:
                pass

            if auto_enrich_note:
                try:
                    _, pcfg, _ = config.get_active_provider_config(provider_override)
                    has_vlm = bool(str(pcfg.get("api_key") or "").strip()) or str(pcfg.get("protocol") or "").lower() == "ollama"
                    if has_vlm:
                        _set_dl_progress(prog_key, status="enriching", percent=99, message="AI 极速补档六维风格说明...")
                        enr = index_service.enrich_profile_style_notes(
                            profile_name=eff_profile,
                            base_model=base_model,
                            custom_base_model=custom_base_model,
                            overwrite_existing=False,
                            provider_override=provider_override,
                            only_rel_posix=rel_posix,
                        )
                        note_generated = bool(enr.get("ok") and int(enr.get("generated") or 0) > 0)
                except Exception:
                    pass

            try:
                meta = lora_fs.load_index(eff_profile)
                rel_low = rel_posix.lower()
                for it in meta.get("items") or []:
                    if str(it.get("rel_posix") or "").lower() == rel_low or str(it.get("filename") or "").lower() == dest_path.name.lower():
                        indexed_item = it
                        break
            except Exception:
                pass

        if indexed_item:
            style_note = str(indexed_item.get("style_note") or "")
            slot = str(indexed_item.get("slot") or slot)
            slot_label = config.SLOT_LABELS_ZH.get(slot, slot_label)
            if indexed_item.get("triggers"):
                tw_list = list(indexed_item["triggers"])

        installed_lora = {
            "filename": rel_posix,
            "rel_posix": rel_posix,
            "display_name": name or dest_path.stem,
            "slot": slot,
            "slot_label": slot_label,
            "triggers": tw_list,
            "preview_path": prev_saved,
            "style_note": style_note,
            "size_mb": size_mb,
            "strength_model": 0.85 if cat == "character" else 0.65,
            "strength_clip": 0.85 if cat == "character" else 0.40,
            "vlm_reason": style_note or ("刚刚从 Civitai 一键安装入库" + ("（已完成 AI 六维补档）" if note_generated else "")),
            "category": cat,
            "already_existed": already_existed,
        }
        elapsed = round(time.perf_counter() - t0, 2)
        status_note = "本地已存在同名模型（已核验并同步入库）" if already_existed else f"下载入库完成（{size_mb}MB · {elapsed}s）"
        if note_generated:
            status_note += " + 已自动完成 AI 六维补档"

        _set_dl_progress(prog_key, status="done", percent=100, downloaded_mb=size_mb, total_mb=size_mb, message=status_note)
        return {
            "ok": True,
            "already_existed": already_existed,
            "note_generated": note_generated,
            "profile_name": eff_profile,
            "saved_path": str(dest_path),
            "rel_posix": rel_posix,
            "installed_lora": installed_lora,
            "elapsed_sec": elapsed,
            "report": f"✅ {status_note}：`{rel_posix}`",
        }
    except Exception as e:
        if part_path is not None and part_path.exists():
            try:
                part_path.unlink(missing_ok=True)
            except Exception:
                pass
        err_msg = vlm_client._sanitize_error_msg(str(e))
        _set_dl_progress(prog_key, status="error", percent=0, message=err_msg)
        return {"ok": False, "error": err_msg}
