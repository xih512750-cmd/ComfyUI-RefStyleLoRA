"""
Curated High-Frequency Outfit Presets (45 outfits across 5 categories) &
External User Outfit Bridge (JSON/CSV) for ComfyUI-RefStyleLoRA.

Pairs seamlessly with Built-in Characters ("取消附带原作服装") and Style Corridor 3-Block Swapping.
Zero VRAM, zero external dependencies.
"""

from __future__ import annotations

import csv
import io
import json
import random
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

try:
    from . import civitai_fallback, config_manager
except ImportError:
    import civitai_fallback  # type: ignore
    import config_manager  # type: ignore

_BUILD_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
_BUILD_PROVENANCE_ID = "e8478709cbd04b662557c67d"

OUTFIT_CATEGORIES: List[str] = [
    "日常通勤",
    "华丽礼服",
    "国风汉服",
    "赛博机能",
    "四季穿搭",
]


def _o(oid: str, name_zh: str, category: str, prompt_en: str, tags: str = "") -> Dict[str, Any]:
    return {
        "id": oid,
        "name_zh": name_zh,
        "category": category,
        "prompt_en": prompt_en,
        "tags": [t.strip() for t in tags.split(",") if t.strip()],
        "source": "builtin",
    }


BUILTIN_OUTFIT_PRESETS: List[Dict[str, Any]] = [
    # --- 1. 日常通勤 (10) ---
    _o("out_01", "白衬衫 + 格纹百褶裙", "日常通勤", "wearing a crisp tucked-in white button-up shirt with rolled cuffs, slim dark necktie, navy plaid pleated mini skirt, knee-high socks and brown leather loafers", "学院, 日常, 衬衫"),
    _o("out_02", "奶油针织开衫 + 碎花连衣裙", "日常通勤", "wearing a soft cream chunky-knit cardigan loosely draped over a light floral chiffon sundress, delicate pearl necklace and woven leather crossbody bag", "温柔, 约会, 针织"),
    _o("out_03", "复古牛仔夹克 + 白T热裤", "日常通勤", "wearing a cropped washed-indigo denim jacket over a fitted white rib-knit tee, high-waisted denim shorts, leather belt and classic canvas sneakers", "街头, 活力, 牛仔"),
    _o("out_04", "极简法式风衣 + 高领针织", "日常通勤", "wearing a tailored camel double-breasted trench coat with waist belt over an ivory ribbed turtleneck sweater, charcoal wide-leg trousers and ankle boots", "通勤, 法式, 风衣"),
    _o("out_05", "慵懒oversize卫衣 + 百褶短裙", "日常通勤", "wearing an oversized slouchy heather-grey zip-up hoodie slipping off one shoulder over a black cropped camisole, dark pleated skirt and white crew socks", "宅家, 慵懒, 卫衣"),
    _o("out_06", "知性小香风短外套 + 半裙", "日常通勤", "wearing an ivory tweed cropped collarless jacket with gold braided trim and pearl buttons over a silk blouse, matching high-waisted tweed mini skirt", "名媛, 小香风, 通勤"),
    _o("out_07", "日系水手服 · 夏日白蓝", "日常通勤", "wearing a classic crisp white Japanese summer sailor uniform with navy collar stripes, silk crimson neckerchief bow, navy pleated skirt and white socks", "校园, 水手服, 清纯"),
    _o("out_08", "日系水手服 · 暗黑金边", "日常通勤", "wearing a sleek matte-black Japanese sailor uniform with gold trim lines, deep crimson silk ribbon tie, dark pleated skirt and sheer black thigh-high stockings", "校园, 暗黑, 酷飒"),
    _o("out_09", "咖啡馆复古围裙女仆装", "日常通勤", "wearing a refined Victorian café maid dress in espresso-brown and cream with ruffled lace apron, puffed short sleeves, bow collar and Mary Jane shoes", "女仆, 复古, 咖啡馆"),
    _o("out_10", "都市干练西装套装", "日常通勤", "wearing a sharp tailored slate-charcoal blazer over a satin ivory camisole, slim silver pendant necklace, high-waisted tailored trousers and sleek heels", "御姐, 西装, 职场"),

    # --- 2. 华丽礼服 (9) ---
    _o("out_11", "星河深蓝一字肩长礼服", "华丽礼服", "wearing an ethereal off-shoulder midnight-blue tulle evening gown shimmering with silver constellation embroidery, sheer elbow gloves and sapphire pendant", "星空, 晚礼服, 梦幻"),
    _o("out_12", "象牙白蕾丝婚纱礼服", "华丽礼服", "wearing an exquisite ivory satin and French lace bridal gown with delicate pearl bodice, layered cathedral veil, satin ribbon corset back and bouquet accents", "婚纱, 圣洁, 蕾丝"),
    _o("out_13", "暗红丝绒哥特束腰洋装", "华丽礼服", "wearing an ornate deep-crimson velvet Gothic Lolita dress with black Chantilly lace ruffles, gold chain cross accents, laced corset bodice and sheer black gloves", "哥特, 丝绒, 巴洛克"),
    _o("out_14", "香槟金亮片抹胸宴会裙", "华丽礼服", "wearing a luminous champagne-gold sequined strapless cocktail gown with draped silk shawl, diamond drop earrings and delicate gold wrist chain", "宴会, 鎏金, 高贵"),
    _o("out_15", "白金圣殿骑士礼装", "华丽礼服", "wearing an aristocratic white-and-gold ceremonial knight tunic with sculpted silver shoulder pauldrons, royal-blue inner capelet, gold aiguillette cords and leather gloves", "骑士, 史诗, 礼装"),
    _o("out_16", "芭蕾天鹅绒舞裙", "华丽礼服", "wearing a graceful classical ballet costume featuring a pearl-embroidered white velvet bodice, translucent layered organza tutu skirt and satin ribbon pointe shoes", "芭蕾, 优雅, 舞台"),
    _o("out_17", "黑金丝绸露背晚礼服", "华丽礼服", "wearing a sleek obsidian-black silk-satin backless evening gown with delicate gold chain shoulder straps, high side slit and matching black opera gloves", "暗夜, 黑金, 魅惑"),
    _o("out_18", "粉白洛可可甜系茶会裙", "华丽礼服", "wearing a pastel sakura-pink and cream Rococo tea-party dress adorned with silk bows, tiered Chantilly lace petticoat, rose corsages and pearl choker", "洛可可, 甜美, 蕾丝"),
    _o("out_19", "舞台歌姬流光演出服", "华丽礼服", "wearing a dazzling pop-idol stage performance dress with iridescent crystal bodice, layered asymmetrical chiffon skirt, holographic ribbons, choker and fingerless stage gloves", "偶像, 舞台, 闪耀"),

    # --- 3. 国风汉服 (9) ---
    _o("out_20", "青瓷宋制褙子百迭裙", "国风汉服", "wearing an elegant Song-dynasty celadon-jade sheer silk beizi outer robe embroidered with bamboo leaves over a cream inner camisole and pleated bai-die long skirt", "宋制, 清雅, 汉服"),
    _o("out_21", "朱红鎏金唐制齐胸襦裙", "国风汉服", "wearing a lavish Tang-dynasty crimson-and-gold chest-high ruqun silk gown with flowing translucent gold-dusted pibo ribbon shawl and ornate phoenix hairpin", "唐制, 华贵, 红金"),
    _o("out_22", "水墨竹影新中式侠女装", "国风汉服", "wearing a sleek Neo-Chinese martial heroine outfit in ink-black and snow-white silk with ink-wash bamboo embroidery, cinched jade-tasseled waist sash and billowing split sleeves", "新中式, 侠女, 水墨"),
    _o("out_23", "素白仙侠轻纱广袖长袍", "国风汉服", "wearing an ethereal snow-white xianxia immortal robe with gossamer pale-cyan layered sleeves, silver cloud embroidery, floating silk ribbons and jade waist pendant", "仙侠, 白衣, 飘逸"),
    _o("out_24", "暗红织金明制马面裙", "国风汉服", "wearing a refined Ming-dynasty cream silk stand-collar ao jacket with gold cloud frogs paired with a sumptuous deep-crimson gold-brocade mamian pleated skirt", "明制, 马面裙, 端庄"),
    _o("out_25", "改良旗袍 · 青花瓷韵", "国风汉服", "wearing a modern fitted ivory silk cheongsam qipao painted with cobalt blue-and-white porcelain floral motifs, delicate frog buttons, jade earrings and sheer shawl", "旗袍, 青花, 温婉"),
    _o("out_26", "红金贺岁绒边新中式斗篷", "国风汉服", "wearing a festive New Year crimson velvet Neo-Chinese capelet trimmed with plush white faux fur, golden cloud brocade dress underneath and red silk tassel knots", "新年, 贺岁, 斗篷"),
    _o("out_27", "敦煌飞天橘金飘带舞衣", "国风汉服", "wearing an opulent Dunhuang apsara dancer costume in mineral-turquoise, vermilion and antique gold silk with jeweled chest collar, waist chimes and billowing celestial ribbons", "敦煌, 飞天, 异域"),
    _o("out_28", "黑金锦衣暗纹立领风衣", "国风汉服", "wearing a cool contemporary Neo-Chinese black jacquard stand-collar long coat with subtle gold dragon-cloud embroidery, silver frog clasps and dark tailored innerwear", "新中式, 酷飒, 黑金"),

    # --- 4. 赛博机能 (8) ---
    _o("out_29", "暗黑机能风冲锋外套", "赛博机能", "wearing a sleek matte-black techwear cropped shell jacket with neon-cyan reflective straps, multi-pocket tactical harness, fingerless gloves and cargo straps", "机能, 街头, 暗黑"),
    _o("out_30", "纯白科幻战术紧身驾驶服", "赛博机能", "wearing a futuristic pearl-white and metallic-silver streamlined sci-fi plugsuit with subtle glowing cyan circuit seam lines and sleek carbon-fiber collar armor", "科幻, 驾驶服, 未来"),
    _o("out_31", "霓虹赛博透明PVC雨衣", "赛博机能", "wearing an iridescent translucent holographic PVC rain jacket over a sleek black cyber-street cropped top, neon-magenta utility belt and glowing visor straps", "赛博朋克, 霓虹, 雨衣"),
    _o("out_32", "星际宇航轻甲探索服", "赛博机能", "wearing a sleek pearl-white and champagne-gold lightweight sci-fi explorer spacesuit with glowing core emblem, articulated shoulder guards and utility wristbands", "星际, 科幻, 探索"),
    _o("out_33", "废土朋克皮夹克护目镜", "赛博机能", "wearing a weathered dark-brown cropped leather biker jacket with brass buckles, distressed scarf, tactical shoulder strap, fingerless leather gloves and denim cargo pants", "废土, 机车, 皮衣"),
    _o("out_34", "暗影特工战术风衣", "赛博机能", "wearing a sharp midnight-navy tactical long coat with asymmetrical lapels, matte-black turtleneck, leather shoulder holster strap and sleek dark combat boots", "特工, 战术, 干练"),
    _o("out_35", "Y2K千禧银色金属街头装", "赛博机能", "wearing a trendy Y2K metallic-silver cropped puffer vest over a mesh graphic long-sleeve top, pleated cargo mini skirt, chunky chain belt and futuristic headphones", "Y2K, 千禧, 潮流"),
    _o("out_36", "黑红工业风摇滚舞台装", "赛博机能", "wearing an edgy black-and-crimson punk rock outfit featuring a studded asymmetrical leather vest, plaid pleated skirt with silver chains, spiked choker and fishnet sleeves", "摇滚, 朋克, 黑红"),

    # --- 5. 四季穿搭 (9) ---
    _o("out_37", "春日樱花针织背心套装", "四季穿搭", "wearing a soft pastel-pink diamond-knit sweater vest layered over a puff-sleeve white blouse, airy cream pleated midi skirt and satin ribbon hair tie", "春季, 樱花, 清新"),
    _o("out_38", "盛夏海滨清凉泳装 + 防晒衫", "四季穿搭", "wearing a stylish sailor-inspired navy-and-white sporty swimsuit layered under an unbuttoned breezy translucent white linen UV beach shirt and shell ankle bracelet", "夏季, 海边, 泳装"),
    _o("out_39", "夏日烟火祭典碎花浴衣", "四季穿搭", "wearing a traditional pastel summer cotton yukata patterned with delicate morning glories and gold goldfish, tied cleanly with a bright satin obi sash and silk cord", "夏季, 浴衣, 烟火"),
    _o("out_40", "盛夏法式泡泡袖白连衣裙", "四季穿搭", "wearing an airy pure-white cotton-linen summer sundress with delicate puff sleeves, square neckline, lace hem trim and a woven straw sun hat hanging on back", "夏季, 白裙, 治愈"),
    _o("out_41", "秋日焦糖毛呢大衣 + 贝雷帽", "四季穿搭", "wearing a warm caramel-brown wool beret, cozy oatmeal turtleneck sweater, plaid wool mini skirt, tailored espresso trench coat and warm knee-high boots", "秋季, 复古, 大衣"),
    _o("out_42", "秋日学院菱格毛衣 + 围巾", "四季穿搭", "wearing a classic burgundy-and-cream argyle knit pullover sweater over a collared shirt, dark pleated skirt and a soft camel plaid cashmere scarf", "秋季, 学院, 暖色"),
    _o("out_43", "冬日奶白羊羔毛外套 + 围巾", "四季穿搭", "wearing a plush milky-white shearling fleece winter jacket over a cable-knit turtleneck, thick cozy taupe fringed knit scarf, knitted mittens and earmuffs", "冬季, 落雪, 软萌"),
    _o("out_44", "冬日圣诞红白绒球斗篷", "四季穿搭", "wearing a cozy winter crimson velvet hooded capelet trimmed with fluffy white fur and pom-pom ties over a cream knitted sweater dress and warm winter boots", "冬季, 圣诞, 节日"),
    _o("out_45", "居家软萌云朵睡衣", "四季穿搭", "wearing cozy pastel sky-blue and white striped cotton lounge pajamas with ruffled collar, soft knit cardigan and fluffy plush house slippers", "居家, 睡衣, 治愈"),
]


def _load_external_outfits() -> List[Dict[str, Any]]:
    """Loosely-coupled bridge: load user-imported custom outfits from external_libraries/."""
    out: List[Dict[str, Any]] = []
    lib_dir = config_manager.get_external_library_dir()
    seen_ids = set()

    for path in sorted(lib_dir.glob("*")):
        if not path.is_file():
            continue
        low_name = path.name.lower()
        try:
            if path.suffix.lower() == ".json":
                data = json.loads(path.read_text(encoding="utf-8"))
                items = []
                if isinstance(data, dict) and isinstance(data.get("outfits"), list):
                    items = data["outfits"]
                elif isinstance(data, list) and ("outfit" in low_name or "服装" in low_name or "cloth" in low_name):
                    items = data
                for idx, it in enumerate(items):
                    if not isinstance(it, dict):
                        continue
                    pr = str(it.get("prompt_en") or it.get("prompt") or it.get("tags_en") or "").strip()
                    nz = str(it.get("name_zh") or it.get("name") or it.get("title") or "").strip()
                    if not pr or not nz:
                        continue
                    oid = str(it.get("id") or f"ext_out_{path.stem}_{idx}").strip()
                    if oid in seen_ids:
                        continue
                    seen_ids.add(oid)
                    cat = str(it.get("category") or "外置服装库").strip()
                    tags = it.get("tags") if isinstance(it.get("tags"), list) else [x.strip() for x in str(it.get("tags") or "").split(",") if x.strip()]
                    out.append({
                        "id": oid,
                        "name_zh": nz,
                        "category": cat,
                        "prompt_en": pr,
                        "tags": tags,
                        "source": f"external:{path.name}",
                    })
            elif path.suffix.lower() == ".csv" and ("outfit" in low_name or "服装" in low_name or "cloth" in low_name):
                text = path.read_text(encoding="utf-8-sig")
                reader = csv.DictReader(io.StringIO(text))
                for idx, row in enumerate(reader):
                    nz = str(row.get("name_zh") or row.get("name") or row.get("名称") or "").strip()
                    pr = str(row.get("prompt_en") or row.get("prompt") or row.get("提示词") or "").strip()
                    if not nz or not pr:
                        continue
                    oid = str(row.get("id") or f"ext_out_csv_{path.stem}_{idx}").strip()
                    if oid in seen_ids:
                        continue
                    seen_ids.add(oid)
                    cat = str(row.get("category") or row.get("分类") or "外置服装库").strip()
                    tags = [x.strip() for x in str(row.get("tags") or row.get("标签") or "").split(",") if x.strip()]
                    out.append({
                        "id": oid,
                        "name_zh": nz,
                        "category": cat,
                        "prompt_en": pr,
                        "tags": tags,
                        "source": f"external:{path.name}",
                    })
        except Exception:
            continue
    return out


def list_outfits_for_ui() -> Dict[str, Any]:
    ext = _load_external_outfits()
    all_items = list(BUILTIN_OUTFIT_PRESETS) + ext
    cats = list(OUTFIT_CATEGORIES)
    for item in ext:
        c = item.get("category") or "外置服装库"
        if c not in cats:
            cats.append(c)
    return {
        "ok": True,
        "builtin_count": len(BUILTIN_OUTFIT_PRESETS),
        "external_count": len(ext),
        "total": len(all_items),
        "categories": cats,
        "vibe_themes": [
            {
                "id": t["id"],
                "label": t["label"],
                "icon": t["icon"],
                "desc": t["desc"],
            }
            for t in OUTFIT_VIBE_THEMES
        ],
        "items": all_items,
    }


# ===========================================================================
# v1.8.1 Unlimited Fashion Vibe Generator (Above & Beyond the 45 Static Presets)
# ===========================================================================
# Users pick a broad fashion vibe (日常系 / 女友系 / 古风系 / 学院系 / 甜酷辣妹系 / ...)
# and click "🎲 无限灵感抽卡":
#   - When API is ready: invokes the LLM as a creative fashion stylist to invent a brand-new,
#     unbounded original outfit design (silhouette, fabric, palette, layering, accessories, footwear)
#     while strictly avoiding recently drawn designs in this session.
#   - When offline (0 API): falls back to a multi-dimensional combinatorial fashion weaver
#     (palette × top/dress × outerwear × bottom × accessories × footwear -> tens of thousands
#     of distinct outfits, NOT cycling the 45 static presets!).

OUTFIT_VIBE_THEMES: List[Dict[str, Any]] = [
    {
        "id": "random",
        "icon": "🎲",
        "label": "全类盲盒",
        "desc": "从全部 12 大穿搭风格中随机抽选并无限原创发散",
        "prompt_brief": "Surprise fashion blend — pick a fresh, visually striking aesthetic direction (daily chic, girlfriend date, Neo-Chinese, street Y2K, ethereal gown, campus, vacation, cyber, fantasy, etc.) and invent a completely original coordinated outfit.",
    },
    {
        "id": "daily",
        "icon": "☕",
        "label": "日常系",
        "desc": "松弛感通勤、日系森女、法式随性、咖啡馆针织、复古牛仔等无限发散",
        "prompt_brief": "Effortless everyday fashion (日常系): Japanese/Korean casual chic, relaxed French street wear, cozy knitwear layering, crisp shirts, vintage denim, café strolls, minimalist clean-fit silhouettes with authentic fabric textures and natural everyday accessories.",
    },
    {
        "id": "girlfriend",
        "icon": "💕",
        "label": "女友系",
        "desc": "温柔约会、心动初恋、男友风宽松衬衫、露肩软糯针织、纯欲清甜等",
        "prompt_brief": "Charming girlfriend date aesthetic (女友系): soft romantic silhouette, gentle pastel or warm cream palette, off-shoulder knitwear, airy chiffon skirts, oversized boyfriend shirt styling, delicate ribbons/chokers/pearl jewelry, sweet intimate date-night or afternoon charm.",
    },
    {
        "id": "ancient_cn",
        "icon": "🏮",
        "label": "古风系",
        "desc": "宋制清雅、唐制华贵、明制端庄、新中式改良旗袍、水墨侠女、仙侠飘纱、敦煌等",
        "prompt_brief": "Chinese traditional & Neo-Chinese aesthetic (古风系): richly varied across Song/Tang/Ming/Wei-Jin Hanfu, modern Neo-Chinese cheongsam, ink-wash wuxia martial attire, ethereal xianxia silk robes, or Dunhuang mineral-pigment silk with intricate embroidery, jade pendants, hairpins, and flowing sashes.",
    },
    {
        "id": "campus",
        "icon": "🎓",
        "label": "学院系",
        "desc": "日系水手服变体、英伦格纹西装、复古常春藤针织背心、美术生背带裙等",
        "prompt_brief": "Preppy & Academy aesthetic (学院系): creative takes on Japanese sailor uniforms, British blazer & argyle sweater vests, Ivy League pleated skirts, art-student pinafore dresses, ribbon ties, satchels, knee-high socks and classic loafers.",
    },
    {
        "id": "sweet_cool",
        "icon": "⚡",
        "label": "甜酷辣妹系",
        "desc": "Y2K 辣妹、挂脖短上衣、皮衣叠纱裙、美式复古街头、金属链条与个性叠穿",
        "prompt_brief": "Sweet-and-edgy street fashion (甜酷辣妹系): Y2K trends, cropped halter/zip tops, cropped leather or moto jackets layered with lace/pleated mini skirts, cargo hardware, silver chain belts, leg warmers, headphones, bold contrast styling.",
    },
    {
        "id": "luxury_gown",
        "icon": "✨",
        "label": "轻奢礼服系",
        "desc": "高定晚宴长裙、星空薄纱、法式缎面鱼尾、香槟亮片、芭蕾优雅、歌剧院丝绒",
        "prompt_brief": "Haute-couture & luxury eveningwear (轻奢礼服系): exquisite evening gowns, starry tulle, silk satin mermaid silhouettes, velvet opera dresses, ballet-inspired organza layers, crystal/pearl embroidery, opera gloves and statement jewelry.",
    },
    {
        "id": "cyber_tech",
        "icon": "🛸",
        "label": "赛博机能系",
        "desc": "机能冲锋短外套、战术绑带、透明霓虹 PVC、科幻轻甲、废土机车皮衣",
        "prompt_brief": "Cyberpunk & Techwear fashion (赛博机能系): technical shell jackets, holographic translucent PVC layers, asymmetric tactical straps and buckles, futuristic streamlined plugsuits, subtle glowing trim, utilitarian pockets and cyber streetwear.",
    },
    {
        "id": "fantasy_magic",
        "icon": "🔮",
        "label": "幻想魔法系",
        "desc": "星象魔女斗篷、圣殿轻甲、精灵森系织花、蒸汽朋克马甲、童话洛可可茶会",
        "prompt_brief": "High-fantasy & magical couture (幻想魔法系): astral witch cloaks, ornate ceremonial knight tunics, elven botanical silk embroidery, steampunk brass corsets, fairy-tale Rococo tea dresses, arcane trinkets and luminous fabric trims.",
    },
    {
        "id": "office_lady",
        "icon": "💼",
        "label": "职场御姐系",
        "desc": "利落剪裁西装、真丝飘带衬衫、赫本风收腰大衣、高冷黑金大衣、建筑感剪裁",
        "prompt_brief": "Sophisticated chic & modern executive woman (职场御姐系): sharply tailored blazers, flowing silk bow-blouses, belted architectural trench/wool coats, high-waisted pencil skirts or wide trousers, minimalist gold/silver jewelry and sleek heels.",
    },
    {
        "id": "vacation",
        "icon": "🏖️",
        "label": "度假海岛系",
        "desc": "法式碎花露背长裙、轻透亚麻罩衫、夏日浴衣、波西米亚流苏、草编帽海风穿搭",
        "prompt_brief": "Breezy resort & holiday fashion (度假海岛系): flowing floral backless maxi dresses, translucent linen cover-ups over resort swimwear, bohemian lace and woven straw sun hats, summer festival yukata, shell jewelry and airy coastal textures.",
    },
    {
        "id": "gothic_dark",
        "icon": "🥀",
        "label": "暗黑哥特系",
        "desc": "哥特蕾丝束腰洋装、暗红丝绒斗篷、银饰暗黑摇滚、吸血鬼贵族复古礼装",
        "prompt_brief": "Dark romantic & Gothic fashion (暗黑哥特系): dramatic black/burgundy velvet corsets, Chantilly lace tiers, Victorian high collars, antique silver crosses and chains, gothic aristocrat capes, sheer dark stockings and buckled boots.",
    },
    {
        "id": "sporty",
        "icon": "🎾",
        "label": "运动活力系",
        "desc": "复古网球百褶裙、美式棒球夹克、芭蕾风运动套装、街头滑板卫衣、冬日滑雪风",
        "prompt_brief": "Athleisure & sporty chic (运动活力系): crisp tennis pleated sets, vintage varsity bomber jackets, balletcore wrap athletic tops, energetic skater hoodies, sleek ski-resort puffer sets, sporty socks and stylish sneakers.",
    },
]

_THEME_MAP: Dict[str, Dict[str, Any]] = {t["id"]: t for t in OUTFIT_VIBE_THEMES}

# Offline multi-dimensional combinatorial pools (ensures thousands of fresh combos even with 0 API!)
_OFFLINE_WEAVE_POOLS: Dict[str, Dict[str, List[str]]] = {
    "daily": {
        "palettes": ["oatmeal and cream", "soft sage green and ivory", "washed indigo and crisp white", "warm caramel and milk-tea beige", "misty slate-blue and off-white", "muted terracotta and ecru", "charcoal grey and soft blush"],
        "tops": ["a relaxed French linen button-up shirt with half-rolled sleeves", "a cozy ribbed knit turtleneck sweater", "a cropped waffle-knit cardigan with tortoiseshell buttons", "a lightweight striped Breton cotton pullover", "a slouchy half-zip sweatshirt", "a tucked-in square-neck puff-sleeve cotton blouse", "a soft cashmere boat-neck sweater"],
        "layers": ["", "layered under an unbuttoned tailored trench coat", "with a lightweight knit sweater casually draped over her shoulders", "layered under a cropped washed denim jacket", "paired with a structured tweed vest", "under a relaxed oversized wool blazer"],
        "bottoms": ["high-waisted pleated wide-leg trousers", "an airy A-line midi skirt with soft movement", "vintage straight-leg denim jeans with a slim leather belt", "a tailored mini wrap skirt", "a flowy floral chiffon midi skirt", "corduroy high-waisted culottes"],
        "acc": ["a minimalist gold pendant necklace and leather crossbody bag", "delicate pearl stud earrings and a silk neck scarf", "a vintage wristwatch and canvas tote bag", "a soft wool beret and thin-rim glasses", "a subtle ribbon hair clip and dainty layered bracelets"],
        "shoes": ["brown leather loafers with white crew socks", "clean retro canvas sneakers", "sleek suede ankle boots", "ballet flats with delicate bow straps"],
    },
    "girlfriend": {
        "palettes": ["creamy vanilla and blush pink", "powder blue and cloud white", "warm peach-milk and ivory", "soft lavender-mist and pearl white", "champagne beige and rose-tea", "pure snow white and muted berry"],
        "tops": ["a soft fluffy mohair off-shoulder sweater gently revealing one collarbone", "an oversized crisp boyfriend button-up shirt worn loose with rolled cuffs", "a delicate lace-trimmed camisole layered under a sheer knit cardigan", "a sweet square-neck ruched milkmaid top with puff sleeves", "a fitted ribbed sweetheart-neckline knit top", "a silky satin tie-front blouse"],
        "layers": ["", "with a fuzzy open-front pastel knit cardigan slipping lightly off one shoulder", "draped with a soft cashmere shawl", "paired with a cropped tweed bolero jacket"],
        "bottoms": ["a swaying high-waisted pleated mini skirt", "a tiered airy chiffon sundress skirt with delicate lace hem", "soft high-waisted light-wash denim shorts", "a flowy bias-cut satin midi skirt", "a cute ribbon-laced A-line skirt"],
        "acc": ["a dainty pearl choker, satin hair bow, and mini quilted chain bag", "delicate rose-gold heart earrings and a sheer silk ribbon bracelet", "a soft knit scarf and sparkling crystal hairpins", "a delicate collarbone pendant and dainty ankle bracelet"],
        "shoes": ["glossy Mary Jane heels with sheer ankle socks", "soft white ribbed knee-high socks and loafers", "delicate strappy ribbon sandals", "suede low-heel ankle boots"],
    },
    "ancient_cn": {
        "palettes": ["celadon jade and moonlight white", "vermilion red and antique gold", "ink-black and snow-white with silver accents", "lotus pink and pale turquoise", "deep peacock-blue and champagne gold", "plum-crimson and ivory brocade"],
        "tops": ["a sheer Song-dynasty silk beizi outer robe embroidered with delicate bamboo motifs over a silk mo-xiong camisole", "an ornate Tang-dynasty chest-high ruqun bodice woven with golden floral brocade", "a tailored Ming-dynasty stand-collar ao jacket with cloud-shaped frog clasps", "a modern fitted Neo-Chinese silk cheongsam top with translucent embroidered sleeves", "a flowing xianxia layered gauze wrap robe with billowing wide sleeves", "a crisp wuxia cross-collar silk tunic cinched tightly with a braided leather-and-silk waist belt"],
        "layers": ["with a translucent gold-dusted pibo silk ribbon shawl floating gently around her arms", "draped in a fur-trimmed velvet ceremonial capelet", "with fluttering sheer embroidered outer sleeves catching the breeze", ""],
        "bottoms": ["a flowing pleated bai-die long silk skirt", "a lavish gold-woven mamian pleated skirt", "a multi-layered gossamer silk gradient skirt", "a modern slit Neo-Chinese jacquard skirt with tassel sash"],
        "acc": ["an intricately carved jade waist pendant, silk tassel knots, and ornate hairpin", "delicate pearl-drop ear ornaments and a painted silk folding fan", "a gilded phoenix hair ornament and jade bangle", "an embroidered silk sachet hanging at the waist"],
        "shoes": ["embroidered silk cloud-toe slippers", "refined modern Neo-Chinese satin heels", "sleek dark martial cloth boots with silk wraps"],
    },
    "campus": {
        "palettes": ["crisp navy and chalk white with crimson ribbon", "burgundy and cream plaid", "forest green and ivory", "charcoal grey and sky blue", "camel brown and classic navy"],
        "tops": ["a crisp Japanese sailor blouse with double-striped collar and silk bow tie", "a fitted white Oxford button-up shirt with striped necktie", "a diamond argyle V-neck knit vest layered over a collared blouse", "a cream cable-knit cardigan with embroidered academy crest"],
        "layers": ["layered under a tailored gold-buttoned academy blazer", "with a relaxed navy cardigan tied loosely at the waist", ""],
        "bottoms": ["a crisp knife-pleated tartan mini skirt", "a classic navy pleated academy skirt", "a vintage corduroy pinafore suspender skirt", "tailored academy plaid midi skirt"],
        "acc": ["a leather school satchel and ribbon hair tie", "vintage round glasses and enamel crest pin", "a knit plaid scarf and striped ribbon bow"],
        "shoes": ["polished dark brown penny loafers with navy knee-high socks", "classic black Mary Jane shoes with white crew socks", "clean retro leather oxfords"],
    },
    "sweet_cool": {
        "palettes": ["matte black and metallic silver with neon pink accents", "charcoal grey and icy cyan", "crimson plaid and obsidian black", "chalk white and chrome silver", "espresso brown and acid lime trim"],
        "tops": ["a sleek halter-neck cropped knit top with silver O-ring hardware", "a fitted distressed graphic baby tee layered over sheer mesh sleeves", "an asymmetrical off-shoulder zipped rib-knit crop top", "a corset-seamed denim bustier top"],
        "layers": ["under a cropped boxy faux-leather moto jacket with silver zippers", "paired with an oversized slouchy bomber jacket worn off-shoulder", "layered with a distressed cropped denim bolero", ""],
        "bottoms": ["a micro pleated cargo skirt with dangling silver pocket chains", "baggy low-rise parachute cargo pants with cinched straps", "a layered black tulle mini skirt over biker shorts", "a distressed studded denim mini skirt with wide grommet belt"],
        "acc": ["futuristic silver headphones around her neck, stacked chain necklaces, and fingerless lace gloves", "a spiked star choker, chunky silver rings, and a mini crescent shoulder bag", "studded arm warmers and Y2K tinted sunglasses resting on her head"],
        "shoes": ["chunky platform combat boots with slouchy knit leg warmers", "buckled Mary Jane platforms", "retro high-top chunky sneakers"],
    },
    "luxury_gown": {
        "palettes": ["midnight starry navy and silver", "champagne gold and ivory silk", "deep opera crimson velvet and gold", "ethereal pearl white and iridescent opal", "emerald satin and antique gold", "dusty rose-quartz and platinum"],
        "tops": ["an off-shoulder sculpted satin corset bodice with delicate crystal beadwork", "a draped Grecian one-shoulder silk evening gown with jeweled brooch", "a sweetheart-neck French lace haute-couture bodice", "a sleek backless liquid-silk halter evening gown"],
        "layers": ["paired with a gossamer floor-sweeping starry tulle cape", "draped with a luminous silk-organza shawl", "accented with sheer crystal-dusted opera gloves", ""],
        "bottoms": ["a billowing multi-tiered organza and tulle ballgown skirt", "a fluid bias-cut mermaid gown skirt with subtle high side slit", "a shimmering sequined A-line evening skirt trailing delicately"],
        "acc": ["sparkling diamond drop earrings, delicate tiara hairpiece, and tennis bracelet", "a sapphire teardrop pendant necklace and pearl hair comb", "intricate filigree gold ear cuffs and satin clutch"],
        "shoes": ["crystal-embellished satin stiletto heels", "luminous champagne strappy evening sandals", "pearl-trimmed silk ballet heels"],
    },
    "cyber_tech": {
        "palettes": ["matte obsidian black and neon cyan", "pearl white, titanium silver and electric blue", "gunmetal grey and hazard amber", "holographic iridescent silver and dark violet"],
        "tops": ["a cropped waterproof technical shell jacket with articulated seams and reflective piping", "a streamlined high-neck futuristic bodysuit with subtle luminous circuit seams", "a tactical asymmetric mock-neck knit top with magnetic chest buckles"],
        "layers": ["layered under a translucent iridescent holographic PVC rain parka", "fitted with modular utility chest straps and quick-release aluminum buckles", "paired with a sculpted lightweight sci-fi shoulder mantle", ""],
        "bottoms": ["multi-pocket articulated techwear cargo pants with hanging woven straps", "a futuristic pleated tactical mini skirt with side utility pouches", "sleek armored compression leggings with glowing trim lines"],
        "acc": ["cybernetic visor goggles resting on forehead, fingerless tactical gloves, and glowing wrist interface", "a metallic crossbody sling pack and subtle neon lanyard tags"],
        "shoes": ["futuristic lug-sole techwear combat boots", "sleek monochrome cyber high-top sneakers"],
    },
    "fantasy_magic": {
        "palettes": ["astral indigo, ivory and antique gold", "emerald forest green and warm bronze", "royal white, gold and sapphire blue", "twilight plum and moonlit silver"],
        "tops": ["an ornate embroidered starlight mage tunic with scalloped gold trim", "a laced velvet steampunk waistcoat over a billowing ruffled poet blouse", "an aristocratic ceremonial knight bodice with delicate silver shoulder filigree", "an elven botanical-embroidered silk blouse with gossamer flutter sleeves"],
        "layers": ["draped in an asymmetric hooded astral cloak fastened with a crescent-moon clasp", "paired with a royal velvet half-capelet and golden aiguillette cords", "accented with floating translucent enchanted ribbons"],
        "bottoms": ["a layered asymmetrical pleated skirt edged with constellation embroidery", "a billowing fairy-tale tiered lace petticoat dress", "tailored fantasy riding breeches with ornate waist sash"],
        "acc": ["an arcane crystal pendant, leather belt pouches, and delicate filigree hair ornaments", "jeweled compass brooch, fingerless embroidered gloves, and tiny floating charm pins"],
        "shoes": ["laced knee-high leather adventurer boots with brass buckles", "ornate gold-trimmed fantasy ankle boots"],
    },
    "office_lady": {
        "palettes": ["charcoal slate and ivory silk", "camel tan and espresso brown", "midnight navy and pearl white", "crisp black and champagne gold"],
        "tops": ["a fluid silk pussy-bow blouse with refined pearl cufflinks", "a sleek square-neck satin shell top", "a fine-gauge cashmere mock-neck sweater", "a crisp tailored French-cuff dress shirt"],
        "layers": ["layered under a sharply tailored double-breasted blazer with structured shoulders", "worn under a belted architectural wool long coat", "paired with a sleek tailored sleeveless vest"],
        "bottoms": ["a high-waisted tailored pencil skirt with subtle back vent", "flowing pleated wide-leg wool trousers with sleek leather belt", "a refined belted midi wrap skirt"],
        "acc": ["minimalist sculptural gold hoop earrings, a sleek leather wristwatch, and structured tote", "delicate silk neck scarf, thin-rimmed glasses, and silver collarbone chain"],
        "shoes": ["pointed-toe glossy leather pumps", "sleek minimalist leather ankle boots"],
    },
    "vacation": {
        "palettes": ["sunlit lemon yellow and crisp white", "ocean turquoise and ivory linen", "coral sunset pink and cream", "sky-blue floral print and natural straw"],
        "tops": ["an airy backless floral sundress bodice with tied ribbon shoulder straps", "a breezy unbuttoned translucent white linen beach shirt over a chic coastal halter swimsuit", "a delicate eyelet-lace off-shoulder summer blouse", "a pastel cotton summer yukata patterned with morning glories and gold motifs"],
        "layers": ["", "paired with a lightweight crochet knit beach cover-up", "tied with a bright satin obi sash and braided silk cord"],
        "bottoms": ["a wind-swept tiered maxi sundress skirt", "flowy high-waisted linen resort shorts", "a breezy slit sarong wrap skirt"],
        "acc": ["a wide-brimmed woven straw sun hat with ribbon trailing down her back and shell earrings", "woven raffia beach bag, tinted resort sunglasses, and dainty layered anklets"],
        "shoes": ["laced espadrille wedge sandals", "delicate leather flat resort sandals", "traditional wooden geta sandals with patterned straps"],
    },
    "gothic_dark": {
        "palettes": ["obsidian black and deep blood-crimson", "midnight velvet black and antique silver", "charcoal lace and dusty violet", "ebony satin and tarnished gold"],
        "tops": ["an ornate velvet lace-up corset bodice with sheer Victorian high lace collar", "a dramatic ruffled gothic blouse with elongated bell sleeves", "a black jacquard aristocratic tailcoat vest over a crimson jabot collar"],
        "layers": ["draped with a velvet-and-lace gothic capelet fastened with an antique silver chain", "layered with sheer black lace fingerless opera sleeves", ""],
        "bottoms": ["a sumptuous multi-tiered black Chantilly lace Gothic Lolita skirt", "a sweeping asymmetric tattered chiffon and velvet maxi skirt", "a high-waisted pleated dark tartan skirt adorned with silver cross chains"],
        "acc": ["a velvet cross choker, antique silver rings, and a delicate lace headdress ribbon", "ornate gothic cameo brooch and miniature rose corsage"],
        "shoes": ["multi-buckle black leather Victorian platform boots with sheer patterned stockings", "laced gothic platform Mary Janes"],
    },
    "sporty": {
        "palettes": ["crisp white and Wimbledon emerald green", "cobalt blue and chalk white", "soft sakura pink and heather grey", "crimson red, cream and navy varsity"],
        "tops": ["a sleek collared polo knit top with contrast stripe trim", "a fitted balletcore wrap athletic crop top with thumbhole sleeves", "a retro varsity bomber jacket worn open over a fitted white tank", "an energetic oversized zip-up track hoodie"],
        "layers": ["", "with a lightweight windbreaker shell jacket tied around her waist", "layered with a plush cropped puffer vest"],
        "bottoms": ["a crisp high-waisted pleated tennis mini skirt", "sleek flared athletic leggings with contrast piping", "relaxed sporty nylon track shorts"],
        "acc": ["a sporty visor cap, terry wristbands, and sleek wireless earbuds", "a retro gym duffel strap and satin ponytail ribbon"],
        "shoes": ["clean retro court sneakers with striped athletic crew socks", "sleek modern running sneakers"],
    },
}


def _offline_weave_outfit(
    theme_id: str,
    avoid_recent: Sequence[str],
    style_mode: str = "natural_en",
) -> Dict[str, Any]:
    """Generate a fresh combinatorial outfit design without needing any API key."""
    eff_tid = theme_id
    if eff_tid not in _OFFLINE_WEAVE_POOLS:
        eff_tid = random.choice(list(_OFFLINE_WEAVE_POOLS.keys()))
    theme = _THEME_MAP.get(eff_tid) or OUTFIT_VIBE_THEMES[1]
    pool = _OFFLINE_WEAVE_POOLS[eff_tid]
    avoid_low = {str(a or "").strip().lower() for a in (avoid_recent or []) if str(a or "").strip()}

    best_prompt = ""
    best_parts: Dict[str, str] = {}
    for _ in range(18):
        pal = random.choice(pool["palettes"])
        top = random.choice(pool["tops"])
        lay = random.choice(pool["layers"])
        bot = random.choice(pool["bottoms"])
        acc = random.choice(pool["acc"])
        sho = random.choice(pool["shoes"])
        segs = [f"wearing {top} in a {pal} color palette"]
        if lay:
            segs.append(lay)
        segs.append(f"paired with {bot}")
        segs.append(f"accessorized with {acc}")
        segs.append(f"completed with {sho}")
        cand = ", ".join(segs)
        best_prompt = cand
        best_parts = {"palette": pal, "top": top, "bottom": bot}
        if not any(cand[:48].lower() in av or av in cand.lower() for av in avoid_low):
            break

    # Compact title & summary
    short_title = f"{theme['label']} · 随机灵感 #{random.randint(100, 999)}"
    summary = f"配色：{best_parts.get('palette', '')}｜纯离线多维部位组合发散（无 API 亦可无限抽卡）"
    final_prompt = best_prompt
    if style_mode in ("danbooru_tags", "moss_tags", "nai_artist"):
        # Trim filler phrasing slightly for tag-based models while keeping rich details
        final_prompt = final_prompt.replace("wearing ", "").replace("paired with ", "").replace("accessorized with ", "").replace("completed with ", "")

    return {
        "ok": True,
        "mode": "offline_combinatorial",
        "theme_id": eff_tid,
        "theme_label": theme["label"],
        "title_zh": short_title,
        "summary_zh": summary,
        "palette": best_parts.get("palette", ""),
        "prompt_en": final_prompt,
    }


def generate_unlimited_outfit(
    theme_id: str = "daily",
    *,
    custom_hint: str = "",
    character_hint: str = "",
    base_model: str = "krea2",
    style_mode: str = "natural_en",
    avoid_recent: Optional[Sequence[str]] = None,
    use_api: bool = True,
    provider_override: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Unlimited creative fashion gacha above & beyond the 45 static presets:
      - If API is configured and `use_api=True`, calls the LLM as an unbounded fashion designer
        to invent a completely fresh, original outfit in the chosen broad vibe category
        (日常系 / 女友系 / 古风系 / 学院系 / 甜酷辣妹系 / ...), strictly avoiding recent draws.
      - Otherwise (0 API or API error), falls back seamlessly to the multi-dimensional offline
        combinatorial weaver (thousands of distinct combos per category).
    """
    t0 = time.perf_counter()
    tid = str(theme_id or "daily").strip().lower()
    if tid not in _THEME_MAP:
        tid = "random"
    picked_theme = _THEME_MAP[tid]
    eff_tid = random.choice([t["id"] for t in OUTFIT_VIBE_THEMES if t["id"] != "random"]) if tid == "random" else tid
    eff_theme = _THEME_MAP[eff_tid]

    base_spec = config_manager.resolve_base_model_spec(base_model)
    eff_fmt = style_mode if style_mode in ("natural_en", "natural_zh", "danbooru_tags", "moss_tags", "nai_artist") else str(base_spec.get("default_prompt_mode") or "natural_en")
    avoid_list = [str(x).strip()[:100] for x in (avoid_recent or []) if str(x).strip()][-10:]

    # Check if an API provider is ready before calling
    can_call_api = False
    if use_api:
        try:
            cfg_safe = config_manager.get_sanitized_config()
            pid = str(provider_override or cfg_safe.get("active_provider") or "deepseek")
            pinfo = (cfg_safe.get("providers") or {}).get(pid) or {}
            base_low = str(pinfo.get("api_base") or "").lower()
            is_local = any(h in base_low for h in ("127.0.0.1", "localhost", "0.0.0.0", "[::1]"))
            can_call_api = bool(pinfo.get("has_key")) or str(pinfo.get("protocol") or "").lower() == "ollama" or (is_local and bool(pinfo.get("model")))
        except Exception:
            can_call_api = False

    api_fallback_reason = ""
    if can_call_api:
        fmt_desc = {
            "natural_en": "fluent vivid English natural language starting with 'wearing ...' (describe garment silhouette, fabric texture, color palette, layering, subtle accessories, socks/footwear; NO character hair/eyes/face/background/art-style words!)",
            "natural_zh": "精炼富有画面感的中文服饰描述（以「身穿……」开头，写清剪裁、面料质感、配色层次、配饰与鞋袜；严禁描写发色/瞳色/背景/画风词）",
            "danbooru_tags": "clean comma-separated Danbooru clothing tags in English (e.g. off-shoulder knit sweater, cream cardigan, pleated mini skirt, pearl choker, thighhighs, loafers; NO hair/eye/background/style tags!)",
            "moss_tags": "clean comma-separated English clothing descriptors suitable for MOSS-Image (garment pieces, fabric, colors, accessories; NO hair/eye/style tags!)",
            "nai_artist": "clean comma-separated NovelAI/Danbooru clothing tags in English (garment silhouette, colors, fabric, accessories; NO artist/hair/eye/background tags!)",
        }.get(eff_fmt, "fluent English natural language starting with 'wearing ...'")

        avoid_block = (
            "\nMUST NOT repeat or closely resemble ANY of these previously drawn outfits (invent a genuinely different silhouette, color scheme, and fabric combination!):\n- "
            + "\n- ".join(avoid_list)
            if avoid_list
            else ""
        )
        char_block = f"\nCharacter context (tailor the outfit aesthetics to flatter this character, WITHOUT describing her hair/eyes/face): {character_hint.strip()[:120]}" if character_hint.strip() else ""
        hint_block = f"\nUser's extra preference (MUST incorporate): {custom_hint.strip()[:180]}" if custom_hint.strip() else ""
        seed_salt = random.randint(10000, 99999)

        prompt = f"""You are a world-class anime & editorial fashion stylist inventing ONE completely original, high-taste outfit design (creativity seed #{seed_salt}).
Broad Fashion Category: {eff_theme['label']} ({eff_theme['id']})
Category Direction: {eff_theme['prompt_brief']}{char_block}{hint_block}{avoid_block}

Rules:
1. Think BEYOND cliché templates! Be boldly creative within the «{eff_theme['label']}» vibe — vary seasonal layering, necklines, sleeve shapes, fabrics (silk, tweed, sheer organza, washed denim, mohair, jacquard, velvet, technical nylon, etc.), tasteful color harmonies, subtle jewelry/bags/ribbons, and footwear.
2. Describe ONLY clothing, accessories, and footwear. NEVER include hair color, eye color, facial features, character name, pose, camera angle, background, or rendering/art style words (no "anime", "watercolor", "cinematic", etc.).
3. Output `prompt_en` in this EXACT format: {fmt_desc}. Keep it vivid yet concise (25–55 words / 8–16 tags).

Return STRICT JSON ONLY:
{{
  "title_zh": "富有画面感的中文穿搭名称（6-14字，如：雨后雾蓝法式针织约会裙）",
  "summary_zh": "一句话中文造型亮点（<=30字）",
  "palette": "配色关键词（如：雾霾蓝 + 燕麦奶白 + 珍珠金）",
  "prompt_en": "..."
}}"""
        try:
            raw = civitai_fallback.call_vlm_with_images(
                prompt,
                [],
                provider_override=provider_override,
                max_tokens=512,
                timeout=30,
                thinking_mode="disabled",
            )
            parsed = civitai_fallback._extract_json_from_text(raw)
            pr = str(parsed.get("prompt_en") or "").strip().strip('"').strip("'")
            if pr and len(pr) >= 12:
                return {
                    "ok": True,
                    "mode": "api_unlimited",
                    "theme_id": eff_tid,
                    "theme_label": eff_theme["label"],
                    "title_zh": str(parsed.get("title_zh") or f"{eff_theme['label']} · AI 原创穿搭").strip()[:32],
                    "summary_zh": str(parsed.get("summary_zh") or "AI 无上限原创发散设计").strip()[:80],
                    "palette": str(parsed.get("palette") or "").strip()[:40],
                    "prompt_en": pr,
                    "elapsed_sec": round(time.perf_counter() - t0, 2),
                }
            api_fallback_reason = "API 返回内容为空，已自动回退离线组合发散"
        except Exception as e:
            api_fallback_reason = f"API 调用临时异常（{civitai_fallback._sanitize_error_msg(str(e))[:60]}），已自动回退离线组合发散"

    # Fallback cleanly to multi-dimensional combinatorial offline weaver
    res = _offline_weave_outfit(eff_tid, avoid_list, style_mode=eff_fmt)
    if api_fallback_reason:
        res["fallback_reason"] = api_fallback_reason
    res["elapsed_sec"] = round(time.perf_counter() - t0, 2)
    return res
