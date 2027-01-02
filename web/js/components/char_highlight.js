/**
 * ComfyUI-RefStyleLoRA — Colored Character-Span Highlight & 1-Click Swap Studio (v2.2.1)
 * Pure native ES Module (zero side effects on import).
 */

import { escapeHtml } from "../core/api.js";
import { getCheckedTriggersString } from "../core/store.js";

const _CLIENT_CHAR_EN_RE = /\b(?:1girl|2girls|3girls|1boy|2boys|solo|young\s+(?:woman|girl|man|boy)|anime\s+(?:girl|boy)|girl|woman|boy|man|female|male|character|maiden|heroine|(?:long|short|medium|wavy|curly|straight|messy|flowing|silky|braided|twin|silver|white|black|blonde|golden|pink|blue|red|purple|violet|green|brown|teal|cyan|ash|lavender|crimson)\s+hair|hair|twintails|twin\s+tails|pigtails|ponytail|bangs|braids?|ahoge|bob\s+cut|hairpin|hairclip|hair\s+ribbon|(?:blue|red|green|violet|purple|amber|golden|yellow|pink|aqua|teal|crimson|emerald|ruby|heterochromatic|glowing|bright|sharp|gentle)\s+eyes?|eyes?|pupils?|fox\s+ears?|cat\s+ears?|bunny\s+ears?|wolf\s+ears?|elf\s+ears?|pointed\s+ears?|horns?|halo|wings?|tail|wearing|dressed\s+in|clad\s+in|outfit|uniform|dress|gown|skirt|blouse|shirt|sweater|cardigan|hoodie|jacket|coat|cape|kimono|cheongsam|maid|bodysuit|shorts|thigh[- ]highs?|stockings|socks|gloves|boots|shoes|heels|hat|beret|top\s+hat|veil|choker|necktie|scarf|ribbon|glasses|mask)\b/i;
const _CLIENT_CHAR_ZH_RE = /(?:少女|女孩|男孩|青年|女性|角色|主角|头发|长发|短发|卷发|直发|双马尾|马尾|刘海|麻花辫|呆毛|发色|发饰|发卡|发带|蝴蝶结|眼瞳|瞳色|双眼|眼睛|异色瞳|猫耳|狐耳|兔耳|狼耳|精灵耳|兽耳|恶魔角|龙角|光环|翅膀|尾巴|身穿|穿着|身着|连衣裙|长裙|短裙|礼服|校服|制服|水手服|女仆装|汉服|旗袍|和服|衬衫|毛衣|卫衣|外套|风衣|大衣|披风|斗篷|西装|丝袜|过膝袜|长筒袜|手套|靴子|高跟鞋|帽子|贝雷帽|面纱|眼镜|颈饰|领结|领带)/;

export function mergeAdjacentSegments(segs) {
  const out = [];
  for (const s of segs || []) {
    const t = String(s?.text || "");
    if (!t) continue;
    const isChar = Boolean(s?.is_char);
    const replaced = Boolean(s?.replaced);
    const prev = out[out.length - 1];
    if (prev && prev.is_char === isChar && prev.replaced === replaced) {
      prev.text += t;
    } else {
      out.push({ text: t, is_char: isChar, replaced });
    }
  }
  return out;
}

export function detectClientCharacterSegments(text, triggersStr = "") {
  const s = String(text || "");
  if (!s.trim()) return [];
  const trigSet = new Set(
    String(triggersStr || "")
      .split(/[,;\n]+/)
      .map((x) => x.trim().toLowerCase())
      .filter(Boolean)
  );
  const parts = s.split(/([,，;；.。]\s*)/);
  const raw = [];
  for (let i = 0; i < parts.length; i += 2) {
    const chunk = parts[i] || "";
    const delim = parts[i + 1] || "";
    const trimmed = chunk.trim();
    let isChar = false;
    if (trimmed && !trigSet.has(trimmed.toLowerCase()) && !/^(\{?artist:|1\.|0\.)/i.test(trimmed)) {
      if (_CLIENT_CHAR_EN_RE.test(trimmed) || _CLIENT_CHAR_ZH_RE.test(trimmed)) {
        isChar = true;
      }
    }
    if (chunk) raw.push({ text: chunk, is_char: isChar, replaced: false });
    if (delim) raw.push({ text: delim, is_char: false, replaced: false });
  }
  return mergeAdjacentSegments(raw);
}

export function createCharHighlightController(ctx) {
  const { state, $, pwEditor } = ctx;

  function getStep2CharacterReplacementHint() {
    const ch = state.editedCharMatches.find((c) => c.checked);
    if (ch) {
      const trigs = (ch.triggers || []).filter(Boolean).join(", ");
      return trigs || ch.nameEn || ch.nameZh || "";
    }
    if (state.naiCharTags.length) return state.naiCharTags.join(", ");
    return "";
  }

  function renderCharacterHighlightPanel() {
    const panel = $('[data-role="char-hl-panel"]');
    const preview = $('[data-role="char-hl-preview"]');
    const s2Btn = $('[data-role="char-swap-step2-btn"]');
    if (!panel || !preview) return;

    const hasCharSpans = state.promptSegments.some((s) => s.is_char && String(s.text || "").trim());
    if (!hasCharSpans) {
      panel.classList.add("rsl-hidden");
      preview.innerHTML = "";
      return;
    }

    const s2Hint = getStep2CharacterReplacementHint();
    if (s2Btn) {
      s2Btn.classList.toggle("rsl-hidden", !s2Hint);
      if (s2Hint) s2Btn.title = `一键填入第 2 步角色词：${s2Hint}`;
    }

    let charIdx = 0;
    preview.innerHTML = state.promptSegments
      .map((seg) => {
        if (seg.is_char && String(seg.text || "").trim()) {
          const ci = charIdx++;
          const cls = seg.replaced ? "rsl-char-hl-span replaced" : "rsl-char-hl-span";
          return `<span class="${cls}" data-act="click-char-span" data-cspan="${ci}" title="点击复制这段角色词（并在下方文本框中选中）">${escapeHtml(seg.text)}</span>`;
        }
        return `<span>${escapeHtml(seg.text)}</span>`;
      })
      .join("");
    panel.classList.remove("rsl-hidden");
  }

  function setPromptWithSegments(promptText, segments = null, source = "none") {
    const clean = String(promptText || "");
    pwEditor.value = clean;
    if (Array.isArray(segments) && segments.length && segments.map((s) => s.text || "").join("") === clean) {
      state.promptSegments = mergeAdjacentSegments(segments);
      state.charSpanSource = source || (state.promptSegments.some((s) => s.is_char) ? "vlm" : "none");
    } else if (clean.trim()) {
      state.promptSegments = detectClientCharacterSegments(clean, getCheckedTriggersString(state));
      state.charSpanSource = state.promptSegments.some((s) => s.is_char) ? "heuristic" : "none";
    } else {
      state.promptSegments = [];
      state.charSpanSource = "none";
    }
    renderCharacterHighlightPanel();
    ctx.wizardNav.updateStepSummaries();
  }

  function replaceAllCharacterSpansInPrompt(replacementText) {
    const rep = String(replacementText || "").trim();
    if (!state.promptSegments.some((s) => s.is_char)) {
      ctx.wizardNav.showToast("main-msg", "当前提示词里暂未检测到粉色角色词，可先点「🖍️ 标角色色」或「🖼️ 重推全图」。", "info");
      return;
    }
    let inserted = false;
    const nextSegs = [];
    for (const seg of state.promptSegments) {
      if (seg.is_char) {
        if (rep && !inserted) {
          nextSegs.push({ text: rep, is_char: true, replaced: true });
          inserted = true;
        }
      } else {
        nextSegs.push({ text: seg.text, is_char: false, replaced: false });
      }
    }
    const cleaned = [];
    for (const seg of nextSegs) {
      let t = seg.text;
      if (!seg.is_char) {
        t = t.replace(/,\s*(?:,\s*)+/g, ", ").replace(/，\s*(?:，\s*)+/g, "，");
      }
      if (t) cleaned.push({ ...seg, text: t });
    }
    const full = cleaned.map((s) => s.text).join("");
    const leadTrim = full.match(/^[\s,，;；]+/);
    if (leadTrim && cleaned.length && !cleaned[0].is_char) {
      cleaned[0].text = cleaned[0].text.slice(leadTrim[0].length);
    }
    const trailTrim = full.match(/[\s,，;；]+$/);
    if (trailTrim && cleaned.length && !cleaned[cleaned.length - 1].is_char) {
      cleaned[cleaned.length - 1].text = cleaned[cleaned.length - 1].text.slice(0, Math.max(0, cleaned[cleaned.length - 1].text.length - trailTrim[0].length));
    }
    state.promptSegments = mergeAdjacentSegments(cleaned.filter((s) => s.text));
    pwEditor.value = state.promptSegments.map((s) => s.text).join("");
    renderCharacterHighlightPanel();
    ctx.wizardNav.updateStepSummaries();
    ctx.wizardNav.showToast(
      "main-msg",
      rep
        ? `✅ 已将粉色角色词一键替换为「${rep}」（其余画风/场景/光影词 100% 保留）！`
        : "✅ 已一键清空原图粉色角色词，保留纯画风与场景描述！",
      "ok"
    );
  }

  function extractPromptByCharRole(wantCharOnly) {
    const raw = state.promptSegments
      .filter((s) => (wantCharOnly ? s.is_char : !s.is_char))
      .map((s) => s.text)
      .join(wantCharOnly ? ", " : "");
    return raw
      .replace(/\s*,\s*(?:,\s*)+/g, ", ")
      .replace(/\s*，\s*(?:，\s*)+/g, "，")
      .replace(/\s{2,}/g, " ")
      .replace(/^[\s,，;；]+|[\s,，;；]+$/g, "")
      .trim();
  }

  function handleEditorInputSync() {
    const val = pwEditor.value;
    if (!val.trim()) {
      state.promptSegments = [];
      renderCharacterHighlightPanel();
      ctx.wizardNav.updateStepSummaries();
      return;
    }
    const prevChars = state.promptSegments
      .filter((s) => s.is_char && s.text.trim())
      .map((s) => ({ text: s.text, replaced: s.replaced }));
    if (prevChars.length) {
      let remaining = val;
      const rebuilt = [];
      let matchedAny = false;
      for (const pc of prevChars) {
        const idx = remaining.indexOf(pc.text);
        if (idx >= 0) {
          matchedAny = true;
          if (idx > 0) rebuilt.push({ text: remaining.slice(0, idx), is_char: false, replaced: false });
          rebuilt.push({ text: pc.text, is_char: true, replaced: pc.replaced });
          remaining = remaining.slice(idx + pc.text.length);
        }
      }
      if (matchedAny) {
        if (remaining) rebuilt.push({ text: remaining, is_char: false, replaced: false });
        state.promptSegments = mergeAdjacentSegments(rebuilt);
        renderCharacterHighlightPanel();
      }
    }
    ctx.wizardNav.updateStepSummaries();
  }

  async function handleCharSpanClick(charIndex) {
    let seen = 0;
    let hitText = "";
    for (const s of state.promptSegments) {
      if (s.is_char && s.text.trim()) {
        if (seen === charIndex) { hitText = s.text.trim(); break; }
        seen++;
      }
    }
    if (hitText) {
      try { await navigator.clipboard.writeText(hitText); } catch {}
      const pos = pwEditor.value.indexOf(hitText);
      if (pos >= 0) {
        pwEditor.focus();
        pwEditor.setSelectionRange(pos, pos + hitText.length);
      }
      ctx.wizardNav.showToast("main-msg", `📋 已复制并选中这段角色词：「${hitText.slice(0, 60)}${hitText.length > 60 ? "..." : ""}」`, "ok");
    }
  }

  function retagCharacterHighlights() {
    const txt = pwEditor.value.trim();
    if (!txt) { ctx.wizardNav.showToast("main-msg", "提示词框为空。", "info"); return; }
    state.promptSegments = detectClientCharacterSegments(txt, getCheckedTriggersString(state));
    renderCharacterHighlightPanel();
    const cnt = state.promptSegments.filter((s) => s.is_char).length;
    ctx.wizardNav.showToast(
      "main-msg",
      cnt ? `🖍️ 已用粉色标出 ${cnt} 处角色相关词，点击可复制或在下方一键替换！` : "未在当前文本中检测到明显角色词。",
      "info"
    );
  }

  return {
    getStep2CharacterReplacementHint,
    setPromptWithSegments,
    renderCharacterHighlightPanel,
    replaceAllCharacterSpansInPrompt,
    extractPromptByCharRole,
    handleEditorInputSync,
    handleCharSpanClick,
    retagCharacterHighlights,
  };
}
