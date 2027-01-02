/**
 * ComfyUI-RefStyleLoRA — Centralized 4-Step Sidebar Wizard Store & Selectors (v2.2.1)
 * Pure native ES Module (zero side effects on import).
 */

export const FRONTEND_VERSION = "2.3.0";
export const _RSL_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE";
export const _RSL_PROVENANCE_ID = "e8478709cbd04b662557c67d";

export const DEFAULT_BASE_PRESETS = {
  krea2: { id: "krea2", label: "Krea 2", mode: "lora", default_prompt_mode: "natural_en", enable_krea2_catalog: true },
  moss: { id: "moss", label: "MOSS-Image", mode: "lora", default_prompt_mode: "moss_tags", enable_krea2_catalog: false },
  nai: { id: "nai", label: "NAI (NovelAI V4/V4.5)", mode: "nai_prompt", default_prompt_mode: "nai_artist", enable_krea2_catalog: false },
  illustrious: { id: "illustrious", label: "Illustrious (IL)", mode: "lora", default_prompt_mode: "danbooru_tags", enable_krea2_catalog: false },
  noobai: { id: "noobai", label: "NoobAI", mode: "lora", default_prompt_mode: "danbooru_tags", enable_krea2_catalog: false },
  pony: { id: "pony", label: "Pony", mode: "lora", default_prompt_mode: "danbooru_tags", enable_krea2_catalog: false },
  flux: { id: "flux", label: "Flux.1 D", mode: "lora", default_prompt_mode: "natural_en", enable_krea2_catalog: false },
  sdxl: { id: "sdxl", label: "SDXL 1.0", mode: "lora", default_prompt_mode: "danbooru_tags", enable_krea2_catalog: false },
  zimage: { id: "zimage", label: "Z-Image / Qwen", mode: "lora", default_prompt_mode: "natural_en", enable_krea2_catalog: false },
  sd15: { id: "sd15", label: "SD 1.5", mode: "lora", default_prompt_mode: "danbooru_tags", enable_krea2_catalog: false },
  all: { id: "all", label: "All (全部底模)", mode: "lora", default_prompt_mode: "natural_en", enable_krea2_catalog: false },
  custom: { id: "custom", label: "自定义底模", mode: "lora", default_prompt_mode: "natural_en", enable_krea2_catalog: false },
};

export function createInitialState() {
  let arTier = "1k";
  try {
    const savedTier = localStorage.getItem("rsl_ar_tier");
    if (savedTier === "1k" || savedTier === "1.5k" || savedTier === "sd15") arTier = savedTier;
  } catch {}
  return {
    activeStep: 1,
    stepDone: { 1: false, 2: false, 3: false },
    imageB64: "",
    refNaturalW: 0,
    refNaturalH: 0,
    refineGenB64: "",
    refineGenSeed: null,
    lastRefineResult: null,
    refineRunning: false,
    autoRefineRunning: false,
    autoRefineStopFlag: false,
    civitaiInstallItems: {},
    activePasteTarget: "ref_a",
    arTier,
    workflowW: 832,
    workflowH: 1248,
    workflowArId: "2:3",
    workflowNodeName: "",
    arModifiedByUser: false,
    lastResult: null,
    editedMatches: [],
    editedCharMatches: [],
    naiCharTags: [],
    lastNaiRecipe: null,
    lastLoraAudit: null,
    promptSegments: [],
    charSpanSource: "none",
    statusData: null,
    cachedConfig: null,
    sessionTokens: 0,
    baseModelInitialized: false,
    backendOutdated: false,
    asyncCivSeq: 0,
  };
}

export function getSelectedBaseModelInfo(state, root) {
  const bid = (root.querySelector('[data-in="base_model"]')?.value || "krea2").trim();
  const customName = (root.querySelector('[data-in="custom_base_model"]')?.value || "").trim();
  const presetsList = state.statusData?.base_model_presets || [];
  const found = presetsList.find((p) => p.id === bid) || DEFAULT_BASE_PRESETS[bid] || DEFAULT_BASE_PRESETS.krea2;
  const displayName = bid === "custom" ? (customName || "自定义底模") : (found.display_name || found.label || bid);
  return { ...found, id: bid, customName, displayName };
}

export function expectedProfileForBase(state, bmInfo) {
  const defProf = state.statusData?.defaults?.profile_name || "default_style";
  if (bmInfo.id === "krea2" || bmInfo.id === "all") return defProf;
  if (bmInfo.id === "custom") {
    const slug = (bmInfo.customName || "custom").toLowerCase().replace(/[^a-z0-9\u4e00-\u9fff_-]+/g, "_").replace(/^_+|_+$/g, "") || "custom";
    return `style_custom_${slug.slice(0, 28)}`;
  }
  return `style_${bmInfo.id}`;
}

export function getCheckedTriggersString(state) {
  const trigs = [];
  for (const nt of state.naiCharTags || []) if (nt && !trigs.includes(nt)) trigs.push(nt);
  if (state.lastNaiRecipe?.artist_string) trigs.push(state.lastNaiRecipe.artist_string);
  for (const m of [...state.editedCharMatches.filter((x) => x.checked), ...state.editedMatches.filter((x) => x.checked)]) {
    for (const t of m.triggers || []) if (t && !trigs.includes(t)) trigs.push(t);
  }
  return trigs.join(", ");
}

export function computePromptGuardOptions(state, root, bmInfo) {
  const hasActiveStyleLoras = state.editedMatches.some((m) => m.checked);
  const hasActiveCharLora = state.editedCharMatches.some((c) => c.checked && c.rel_path);
  return {
    lora_first_purify: Boolean(root.querySelector('[data-pw="lora_first_purify"]')?.checked ?? true) && (hasActiveStyleLoras || bmInfo?.mode !== "nai_prompt"),
    strip_outfit: Boolean(root.querySelector('[data-pw="strip_outfit"]')?.checked) || hasActiveCharLora,
    aspect_id: state.workflowArId && state.workflowArId !== "custom" ? state.workflowArId : "",
    framing_hint: "",
  };
}
