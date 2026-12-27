"""
Curated Built-In Character Anchor Library for ComfyUI-RefStyleLoRA (v1.3.0).

Design Philosophy (Quality over Quantity):
- Includes ONLY Tier-S iconic anime & game characters that Krea 2 (as well as NAI,
  Illustrious, NoobAI, MOSS-Image) has VERY strong native pretraining representation for,
  so pure-text identity anchoring achieves high visual fidelity WITHOUT a character LoRA.
- Every entry is 100% originally authored with clean identity/outfit decoupling:
    * `identity_anchor`: canonical facial vibe, hair color/style, eye color/pupil cue,
      and signature non-clothing accessories (ears, horns, hair ornaments, wings/halo).
    * `canonical_outfit`: toggleable signature official costume description (uncheck to
      freely swap outfits while preserving character identity).
    * `danbooru_tag`: standard Danbooru tag for NAI / Illustrious / NoobAI / MOSS formats.
- Characters NOT in this curated native-strong list (new releases, niche characters,
  complex multi-member groups) automatically fall through to Civitai direct download links.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence

_BUILD_PROVENANCE_B64 = "5oqW6Z+zIMK3IOats+ats+W/teefpemfsyB8IENvbWZ5VUktUmVmU3R5bGVMb1JBIHwg5LuF5L6b5a2m5Lmg5Lqk5rWB77yM6L2s6L296K+35rOo5piO5Ye65aSE"
_BUILD_PROVENANCE_ID = "e8478709cbd04b662557c67d"


FIDELITY_LABELS_ZH: Dict[str, str] = {
    "high": "高度还原",
    "medium": "中度还原",
}


def _c(
    cid: str,
    name_zh: str,
    name_en: str,
    franchise_zh: str,
    franchise_en: str,
    danbooru_tag: str,
    aliases: Sequence[str],
    identity_anchor: str,
    canonical_outfit: str,
    hair_eye_lock: str,
    fidelity: str = "high",
) -> Dict[str, Any]:
    fid = "medium" if str(fidelity or "").lower() == "medium" else "high"
    return {
        "id": cid,
        "name_zh": name_zh,
        "name_en": name_en,
        "franchise_zh": franchise_zh,
        "franchise_en": franchise_en,
        "danbooru_tag": danbooru_tag,
        "aliases": list(aliases),
        "identity_anchor": identity_anchor,
        "canonical_outfit": canonical_outfit,
        "hair_eye_lock": hair_eye_lock,
        "fidelity": fid,
        "fidelity_label": FIDELITY_LABELS_ZH[fid],
    }


# Strictly vetted Tier-S roster (~76 iconic characters with very strong native Krea 2 recall)
BUILTIN_NATIVE_CHARACTERS: List[Dict[str, Any]] = [
    # ===================== 虚拟歌姬 / VOCALOID =====================
    _c(
        "hatsune_miku", "初音未来", "Hatsune Miku", "VOCALOID", "Vocaloid",
        "hatsune miku", ["miku", "初音", "葱娘", "chuyin"],
        "Hatsune Miku from Vocaloid, iconic extremely long vibrant turquoise-teal twin tails held by black-and-magenta square ribbon hairclips, straight blunt teal bangs, bright teal-aqua anime eyes",
        "sleeveless silver-grey collared vest with teal trim, matching long turquoise necktie, detached black forearm sleeves with glowing cyan equalizer panels, pleated black-and-teal miniskirt and thigh-high boots",
        "vibrant turquoise-teal twin tails and bright aqua eyes",
    ),
    _c(
        "kagamine_rin", "镜音铃", "Kagamine Rin", "VOCALOID", "Vocaloid",
        "kagamine rin", ["rin", "镜音双子", "jingyinling"],
        "Kagamine Rin from Vocaloid, short golden-blonde bob haircut with four white hairpins on the left bang, oversized crisp white ribbon bow headband on top of her head, bright sky-blue eyes",
        "sleeveless white sailor-collar top with yellow ribbon tie and black shoulder straps, black shorts with yellow belt accents, detached black sleeves and leg warmers",
        "golden-blonde short bob, large white bow headband, sky-blue eyes",
    ),
    _c(
        "megurine_luka", "巡音流歌", "Megurine Luka", "VOCALOID", "Vocaloid",
        "megurine luka", ["luka", "巡音", "xunyin"],
        "Megurine Luka from Vocaloid, long flowing pastel sakura-pink hair with subtle waves and layered bangs framing her cheeks, calm mature blue-aqua eyes, small gold earpiece",
        "black sleeveless halter-neck gown with gold trim, thigh-high side slit revealing detached black thigh-high stockings and sleek metallic accents",
        "long pastel pink hair and calm blue-aqua eyes",
    ),
    _c(
        "luo_tianyi", "洛天依", "Luo Tianyi", "Vsinger", "Vsinger",
        "luo tianyi", ["tianyi", "天依", "luotianyi"],
        "Luo Tianyi from Vsinger, ash-grey medium-long hair tied in twin low bun loops decorated with delicate blue-and-gold Chinese knot ornaments, bright emerald-green eyes",
        "white-and-sky-blue modern Chinese-style cropped jacket with bell sleeves, pleated navy-blue miniskirt with jade pendant, white thigh-high socks",
        "ash-grey hair with twin side buns and bright emerald-green eyes",
    ),

    # ===================== 原神 / Genshin Impact =====================
    _c(
        "furina", "芙宁娜", "Furina", "原神", "Genshin Impact",
        "furina (genshin impact)", ["focalors", "水神", "芙芙", "funingna"],
        "Furina from Genshin Impact, shoulder-length snowy-white hair with pale-blue inner streaks and twin long wispy back ribbons, small tilted navy-and-gold top hat with blue gemstone crest, unmistakable heterochromatic droplet-pupil eyes (deep sapphire blue and light ice blue)",
        "aristocratic royal-blue and white theatrical tailcoat vest with ruffled white jabot cravat, gold trim, dark blue shorts, white fingerless gloves, mismatched knee socks and heeled brogues",
        "white-and-pale-blue hair, tilted mini top hat, heterochromatic blue droplet eyes",
    ),
    _c(
        "raiden_shogun", "雷电将军", "Raiden Shogun", "原神", "Genshin Impact",
        "raiden shogun", ["raiden ei", "巴尔泽布", "影", "雷神", "leidian"],
        "Raiden Shogun (Raiden Ei) from Genshin Impact, regal long deep-violet hair tied in a thick braided low ponytail down her back, ornate golden fan-and-flower hairpin on the right side, sharp glowing violet eyes with a beauty mark beneath her right eye",
        "layered lavender, magenta, and deep-purple stylized kimono robe with short pleated front skirt, crimson waist obi sash with electro tassel, black thigh-high stockings and heeled sandals",
        "long braided deep-violet hair, golden floral hairpin, violet eyes with under-eye mole",
    ),
    _c(
        "hu_tao", "胡桃", "Hu Tao", "原神", "Genshin Impact",
        "hu tao (genshin impact)", ["hutao", "堂主", "往生堂"],
        "Hu Tao from Genshin Impact, long dark-brown hair fading to crimson at the tips styled in twin tails, dark brown trilby-style funeral director hat adorned with red plum blossoms and a talisman crest, vivid crimson eyes with distinctive four-petal white plum-blossom pupils",
        "long dark-brown Mandarin-collar coat with red lining, gold brocade trim and long split coattails, black shorts, crimson rings, white socks and dark loafers",
        "dark-brown twin tails, plum-blossom hat, crimson flower-pupil eyes",
    ),
    _c(
        "ganyu", "甘雨", "Ganyu", "原神", "Genshin Impact",
        "ganyu (genshin impact)", ["椰羊", "ganyu"],
        "Ganyu from Genshin Impact, long periwinkle-blue hair gathered loosely at the nape, curved black-and-red qilin horns curving backward from her crown, gentle lavender-to-gold gradient eyes",
        "sleek black full-body bodysuit under a white-and-ice-blue draped apron bodice with gold neck bell, detached white sleeves with cyan gradient cuffs, dark thigh-high boots",
        "periwinkle-blue hair, curved black-and-red qilin horns, violet-gold eyes",
    ),
    _c(
        "nahida", "纳西妲", "Nahida", "原神", "Genshin Impact",
        "nahida (genshin impact)", ["小草神", "草神", "lesser lord kusanali", "naxida"],
        "Nahida from Genshin Impact, petite youthful elf-eared girl with snowy-white hair transitioning to pastel-green tips styled in a side ponytail, glowing emerald leaf hairpin, luminous bright green eyes with four-point star-cross pupils",
        "delicate white-and-emerald layered petal dress resembling a blooming lotus with gold filigree trim, detached ruffled cuffs and golden ankle ornaments",
        "white-to-green hair, pointed elf ears, green cross-pupil eyes",
    ),
    _c(
        "kamisato_ayaka", "神里绫华", "Kamisato Ayaka", "原神", "Genshin Impact",
        "kamisato ayaka", ["ayaka", "绫华", "白鹭公主", "shenlilinghua"],
        "Kamisato Ayaka from Genshin Impact, pale ice-blue straight hair with blunt hime-cut sidelocks and a high ponytail crowned with a gold-and-navy horned crest ornament, serene pale-violet eyes with a tiny mole under her left eye",
        "navy, sky-blue, and ivory armored pleated skirt dress with crimson silk cords, metallic breastplate over white under-robe, sakura-patterned detached sleeves",
        "pale ice-blue high ponytail with hime-cut bangs and serene pale-violet eyes",
    ),
    _c(
        "keqing", "刻晴", "Keqing", "原神", "Genshin Impact",
        "keqing (genshin impact)", ["玉衡星", "keqing"],
        "Keqing from Genshin Impact, long lilac-lavender hair styled with twin pointed cat-ear-like hair buns on top of her head and twin flowing back tails, sharp amethyst-purple eyes",
        "layered royal-violet, white, and black Liyue-style dress with ruffled petal skirt, golden feather accents, detached sleeves, sheer dark tights and heeled ankle boots",
        "lilac-lavender twin cat-ear hair buns and sharp amethyst eyes",
    ),
    _c(
        "yae_miko", "八重神子", "Yae Miko", "原神", "Genshin Impact",
        "yae miko", ["神子", "狐狸宫司", "bachongshenzi"],
        "Yae Miko from Genshin Impact, long flowing sakura-pink hair tied low at the back, drooping pink fox ears adorned with dangling golden shrine earrings, sly elegant purple eyes",
        "ornate white-and-crimson off-shoulder shrine maiden miko outfit with golden crest ornaments, wide flowing sleeves, pleated red wrap skirt and gold leg accents",
        "long sakura-pink hair, drooping pink fox ears with gold earrings, sly violet eyes",
    ),
    _c(
        "yelan", "夜兰", "Yelan", "原神", "Genshin Impact",
        "yelan (genshin impact)", ["yelan"],
        "Yelan from Genshin Impact, sleek asymmetrical dark navy-blue bob haircut with sharp fringe over one eyebrow, cool emerald-teal eyes, tiny mole near her lip",
        "form-fitting black-and-cobalt blue spy bodysuit with translucent mesh cutouts, draped white fur-trimmed dark jacket resting over her shoulders, turquoise gemstone necklace",
        "asymmetrical dark navy-blue bob and cool emerald-teal eyes",
    ),
    _c(
        "eula", "优菈", "Eula", "原神", "Genshin Impact",
        "eula (genshin impact)", ["浪花骑士", "youla"],
        "Eula from Genshin Impact, asymmetrical icy-cyan medium bob hair with long front strand and a black-and-silver hairpin on the right side, piercing pale-amber-to-violet gradient eyes",
        "tailored navy-blue and white aristocratic knight bodysuit with high-collared white cravat, short asymmetrical blue cape over one shoulder, sleek thigh-high boots",
        "icy-cyan asymmetrical bob hair and pale amber-violet eyes",
    ),
    _c(
        "shenhe", "申鹤", "Shenhe", "原神", "Genshin Impact",
        "shenhe (genshin impact)", ["shenhe"],
        "Shenhe from Genshin Impact, long silver-white hair transitioning to icy-grey braided loosely down her back with red spirit-binding tassel cords, ethereal pale-gold-and-cyan gradient eyes",
        "sleek black bodysuit with hip cutouts layered beneath a white-and-turquoise crane-motif cropped tabard, crimson braided ropes and long translucent sleeves",
        "long silver-white braided hair with red cords and ethereal pale eyes",
    ),
    _c(
        "nilou", "妮露", "Nilou", "原神", "Genshin Impact",
        "nilou (genshin impact)", ["nilou"],
        "Nilou from Genshin Impact, vivid fiery-red long wavy hair framed by a sheer white veil headdress topped with a golden curved horn-shaped crest and blue lotus jewel, warm teal-blue eyes",
        "Sumeru dancer costume in deep teal, ivory, and gold brocade with flowing translucent silk sleeves, jeweled waist sash and gold anklets",
        "vivid red wavy hair, white veil with golden horn crest, teal eyes",
    ),
    _c(
        "klee", "可莉", "Klee", "原神", "Genshin Impact",
        "klee (genshin impact)", ["火花骑士", "keli"],
        "Klee from Genshin Impact, petite cheerful elf-eared girl with golden-blonde twin pigtails, crimson newsboy beret topped with a white feather and brown clover emblem, bright ruby-red eyes",
        "crimson flared coat dress with white fluffy trim, brown leather backpack, white ruffled shorts, cozy brown boots and red scarf",
        "golden-blonde pigtails, red feathered beret, elf ears and ruby-red eyes",
    ),
    _c(
        "zhongli", "钟离", "Zhongli", "原神", "Genshin Impact",
        "zhongli (genshin impact)", ["摩拉克斯", "岩王帝君", "zhongli"],
        "Zhongli from Genshin Impact, tall composed gentleman with dark-brown hair fading to warm amber-gold tips tied in a long slim rat-tail ponytail, sharp glowing amber-gold eyes with crimson eyeliner",
        "tailored dark-brown and obsidian-black long aristocratic coat with golden diamond-pattern lapel, white waistcoat, dark gloves and glowing geo crest cufflinks",
        "dark-brown-to-amber hair with slim ponytail and sharp amber-gold eyes",
    ),
    _c(
        "xiao", "魈", "Xiao", "原神", "Genshin Impact",
        "xiao (genshin impact)", ["降魔大圣", "xiao"],
        "Xiao from Genshin Impact, sharp-featured young man with messy dark-teal-and-black layered hair, small purple diamond mark on his forehead, fierce golden-amber eyes with red eyeliner",
        "sleeveless white-and-dark-teal adeptus tunic with purple silk shoulder sash, emerald arm tattoo on his right arm, armored black-and-gold left gauntlet and hanging yaksha mask",
        "messy dark-teal-black hair, forehead diamond mark, sharp golden eyes",
    ),
    _c(
        "wanderer", "流浪者 / 散兵", "Wanderer", "原神", "Genshin Impact",
        "wanderer (genshin impact)", ["scaramouche", "散兵", "阿帽", "liulangzhe"],
        "Wanderer (Scaramouche) from Genshin Impact, indigo-blue jellyfish-cut layered bob hair, large wide-brimmed blue-and-gold Inazuman kasa hat with white hanging tassels, sharp indigo eyes with red eyeliner",
        "royal-blue, white, and black layered Inazuma-Sumeru travel robes with teal scarf collar, golden lotus chest ornament and dark shorts with leg wraps",
        "indigo-blue layered bob, wide blue-gold kasa hat, sharp indigo eyes",
    ),

    # ===================== 崩坏：星穹铁道 / Honkai: Star Rail =====================
    _c(
        "robin_hsr", "知更鸟", "Robin", "崩坏：星穹铁道", "Honkai: Star Rail",
        "robin (honkai: star rail)", ["robin", "zhigengniao"],
        "Robin from Honkai: Star Rail, long voluminous pastel periwinkle-blue wavy hair, delicate small white feathered Halovian wings sprouting behind both ears, floating golden double-ring halo above her head, sparkling aqua-violet eyes with tiny mole beneath her right eye",
        "elegant ivory-white and royal-violet idol evening gown with asymmetrical ruffled hem, gold musical-clef filigree, sheer dark gloves and delicate feathered shoulder shawl",
        "pastel periwinkle-blue wavy hair, ear wings, golden halo, sparkling aqua-violet eyes",
    ),
    _c(
        "firefly_hsr", "流萤", "Firefly", "崩坏：星穹铁道", "Honkai: Star Rail",
        "firefly (honkai: star rail)", ["liuying", "萨姆", "sam"],
        "Firefly from Honkai: Star Rail, long silky silver-ash hair styled with a sleek black-and-teal ribbon headband and twin pale-green feather hairpins on the left side, gentle luminous cyan-to-sunset-pink gradient eyes",
        "cream-white cropped jacket with dark teal lapel and green bow tie over a pleated white-and-olive-green belted skirt, sheer black thigh-high stockings and ankle boots",
        "long silver-ash hair, black headband with pale-green feathers, cyan-pink gradient eyes",
    ),
    _c(
        "kafka_hsr", "卡芙卡", "Kafka", "崩坏：星穹铁道", "Honkai: Star Rail",
        "kafka (honkai: star rail)", ["kafuka", "kafka"],
        "Kafka from Honkai: Star Rail, poised femme-fatale with layered wine-magenta hair, stylish translucent dark-tinted sunglasses perched atop her head, hypnotic dull-violet eyes with faint rings",
        "crisp white ruffled button-up blouse beneath a dark-plum jacket draped effortlessly over her shoulders, black leather shorts, wine-red gloves and spiderweb-patterned dark tights",
        "wine-magenta hair, sunglasses resting on head, hypnotic violet eyes",
    ),
    _c(
        "acheron_hsr", "黄泉", "Acheron", "崩坏：星穹铁道", "Honkai: Star Rail",
        "acheron (honkai: star rail)", ["huangquan", "雷电忘川守芽衣"],
        "Acheron from Honkai: Star Rail, long flowing deep-violet hair with windswept bangs, calm melancholic amethyst eyes with faint pale-lavender flower-like rings, subtle crimson mark near her collarbone",
        "asymmetrical black-and-deep-purple cropped leather jacket over a sleek dark-violet ribboned halter top, high-slit shorts, single black thigh-high stocking and strapped boots",
        "long deep-violet hair and calm amethyst eyes",
    ),
    _c(
        "sparkle_hsr", "花火", "Sparkle", "崩坏：星穹铁道", "Honkai: Star Rail",
        "sparkle (honkai: star rail)", ["hanabi", "huahuo"],
        "Sparkle from Honkai: Star Rail, mischievous girl with long dark-brown-black hair in asymmetrical twin tails, white-and-red kitsune fox mask pinned sideways on the right side of her head, vivid magenta-pink eyes with butterfly-shaped pupils",
        "vibrant crimson-and-black stylized short kimono dress decorated with golden goldfish motifs, knotted red obi bow, black fingerless gloves and red-strapped sandals",
        "dark twin tails, sideways red-white fox mask, pink butterfly-pupil eyes",
    ),
    _c(
        "silver_wolf_hsr", "银狼", "Silver Wolf", "崩坏：星穹铁道", "Honkai: Star Rail",
        "silver wolf (honkai: star rail)", ["yinlang", "silverwolf"],
        "Silver Wolf from Honkai: Star Rail, petite gamer girl with silver-grey hair gathered in a high voluminous drill-like ponytail, glowing holographic pink visor shades pushed onto her forehead, cool grey-violet eyes",
        "cropped cyber-punk black-and-purple techwear jacket over a dark cutout bodysuit, asymmetrical shorts with glowing cyan straps and chunky sneaker boots",
        "silver-grey high ponytail, glowing visor on forehead, grey-violet eyes",
    ),
    _c(
        "jingliu_hsr", "镜流", "Jingliu", "崩坏：星穹铁道", "Honkai: Star Rail",
        "jingliu (honkai: star rail)", ["jingliu"],
        "Jingliu from Honkai: Star Rail, long cascading snow-white hair fading to pale ice-blue at the tips, sharp piercing crimson-red eyes, cool serene immortal aura",
        "flowing dark-navy, obsidian, and cyan Xianzhou swordmaster robe with silver crescent-moon filigree, detached sleeves and dark armored boots",
        "long snow-white-to-ice-blue hair and piercing crimson-red eyes",
    ),
    _c(
        "black_swan_hsr", "黑天鹅", "Black Swan", "崩坏：星穹铁道", "Honkai: Star Rail",
        "black swan (honkai: star rail)", ["heitiane", "blackswan"],
        "Black Swan from Honkai: Star Rail, wavy lavender-lilac long hair framed by a sheer black lace veil headdress pinned with golden sun-and-crescent charms, mysterious glowing lilac eyes",
        "seductive deep-violet and obsidian-black sheer lace halter dress with gold chain belts, long dark gloves and thigh-high lace stockings",
        "wavy lavender hair, black lace veil with gold charms, glowing lilac eyes",
    ),
    _c(
        "ruan_mei_hsr", "阮·梅", "Ruan Mei", "崩坏：星穹铁道", "Honkai: Star Rail",
        "ruan mei (honkai: star rail)", ["阮梅", "ruanmei"],
        "Ruan Mei from Honkai: Star Rail, graceful long dark-brown hair with a delicate golden-and-jade plum-blossom hairpin tucked on the side, calm jade-teal eyes",
        "refined teal, ivory, and black modern cheongsam dress embroidered with golden plum branches, flowing translucent shawl and sleek black gloves",
        "long dark-brown hair, jade plum hairpin, calm jade-teal eyes",
    ),
    _c(
        "march_7th_hsr", "三月七", "March 7th", "崩坏：星穹铁道", "Honkai: Star Rail",
        "march 7th (honkai: star rail)", ["sanyueqi", "小三月"],
        "March 7th from Honkai: Star Rail, cheerful girl with bouncy pastel sakura-pink bob hair and a tiny blue-and-pink hairpin, sparkling dual-tone cyan-to-pink gradient eyes",
        "white-and-sky-blue asymmetrical trailblazer blouse with gold trim, pleated navy skirt with hanging vintage camera strap, mismatched socks and boots",
        "pastel pink bob hair and sparkling cyan-to-pink gradient eyes",
    ),
    _c(
        "bronya_hsr", "布洛妮娅", "Bronya", "崩坏：星穹铁道", "Honkai: Star Rail",
        "bronya (honkai: star rail)", ["buluoniya", "大鸭鸭"],
        "Bronya Rand from Honkai: Star Rail, long silver-grey hair styled in elegant twin spiraling drill curls at the ends, composed steel-grey eyes",
        "regal white-and-navy Belobog Supreme Guardian uniform dress with gold epaulets, royal blue capelet, pleated white skirt and dark thigh-high boots",
        "silver-grey hair with twin drill curls and steel-grey eyes",
    ),
    _c(
        "fu_xuan_hsr", "符玄", "Fu Xuan", "崩坏：星穹铁道", "Honkai: Star Rail",
        "fu xuan (honkai: star rail)", ["fuxuan", "太卜"],
        "Fu Xuan from Honkai: Star Rail, petite dignified diviner with long pastel-pink hair tied in twin braided side loops with golden ornaments, glowing golden omniscia eye-crest gem centered on her forehead, vivid golden-amber eyes",
        "white, magenta, and gold Xianzhou diviner dress with scalloped collar, sheer white tights patterned with celestial lines and delicate golden anklets",
        "long pastel-pink hair, glowing forehead gem, golden-amber eyes",
    ),

    # ===================== 鸣潮 / Wuthering Waves =====================
    _c(
        "jinhsi_wuwa", "今汐", "Jinhsi", "鸣潮", "Wuthering Waves",
        "jinhsi (wuthering waves)", ["jinxi", "今州令尹"],
        "Jinhsi from Wuthering Waves, long flowing snowy-white hair with soft cyan-tinted inner highlights and delicate crystalline hair ornaments, clear pale-gold-to-cyan eyes",
        "graceful ivory-white, pale-celadon, and obsidian silk cheongsam-inspired gown adorned with silver-blue dragon-scale filigree, sheer flowing sleeves and white heels",
        "long snowy-white hair with pale cyan sheen and pale gold-cyan eyes",
    ),
    _c(
        "changli_wuwa", "长离", "Changli", "鸣潮", "Wuthering Waves",
        "changli (wuthering waves)", ["changli"],
        "Changli from Wuthering Waves, long lustrous silver-pink hair transitioning to warm vermilion-crimson at the ends with a golden phoenix-feather hairpin, alluring glowing amber-gold eyes",
        "layered ivory-white and fiery crimson phoenix-motif silk robe with gold embroidery, draped translucent sash, open-back cut and elegant crimson heels",
        "silver-pink hair fading to crimson ends, golden phoenix hairpin, amber-gold eyes",
    ),
    _c(
        "shorekeeper_wuwa", "守岸人", "Shorekeeper", "鸣潮", "Wuthering Waves",
        "shorekeeper (wuthering waves)", ["shouanren", "the shorekeeper"],
        "Shorekeeper from Wuthering Waves, serene ethereal woman with long pale glacier-blue hair fading into translucent crystalline tips, delicate glowing blue butterfly-crystal hairpiece, luminous starlight-aqua eyes",
        "flowing iridescent white-and-midnight-blue starry chiffon veil dress draped gracefully over her shoulders with crystalline butterfly motifs and dark sheer stockings",
        "pale glacier-blue long hair, glowing blue butterfly hairpiece, starlight-aqua eyes",
    ),
    _c(
        "camellya_wuwa", "椿", "Camellya", "鸣潮", "Wuthering Waves",
        "camellya (wuthering waves)", ["chun", "山茶花"],
        "Camellya from Wuthering Waves, tousled silvery-white twin pigtails transitioning to deep crimson-red tips, delicate white camellia flower ornament on her hair, playful hypnotic crimson eyes",
        "asymmetrical white-and-obsidian gothic ballerina dress adorned with crimson vine embroidery and blooming camellia petals, dark lace gloves and strapped heels",
        "silver-white pigtails with crimson tips and hypnotic crimson eyes",
    ),
    _c(
        "yinlin_wuwa", "吟霖", "Yinlin", "鸣潮", "Wuthering Waves",
        "yinlin (wuthering waves)", ["yinlin"],
        "Yinlin from Wuthering Waves, long fiery crimson-red hair styled in twin flowing tails with black-and-gold hair accessories, slightly pointed elf-like ears, sharp emerald-green eyes",
        "form-fitting black-and-crimson leather spy cheongsam dress with gold geometric buckles, sheer black thigh-high stockings and sleek crimson-heeled boots",
        "long fiery crimson twin tails and sharp emerald-green eyes",
    ),

    # ===================== 绝区零 / Zenless Zone Zero =====================
    _c(
        "ellen_joe_zzz", "艾莲·乔", "Ellen Joe", "绝区零", "Zenless Zone Zero",
        "ellen joe", ["艾莲", "鲨鱼妹", "ailian", "ellen"],
        "Ellen Joe from Zenless Zone Zero, sleek black short bob haircut with bold crimson-red inner bangs and hairclips, sharp crimson eyes, large glossy dark-grey shark tail extending behind her",
        "stylish black-and-white Victoria Housekeeping gothic maid dress with ruffled white apron, lace headband, sheer dark thigh-high stockings and chunky platform Mary Janes",
        "black bob with red inner bangs, crimson eyes, large glossy shark tail",
    ),
    _c(
        "hoshimi_miyabi_zzz", "星见雅", "Hoshimi Miyabi", "绝区零", "Zenless Zone Zero",
        "hoshimi miyabi", ["雅", "星见雅", "xingjianya", "miyabi"],
        "Hoshimi Miyabi from Zenless Zone Zero, long straight raven-black hair, tall upright black-and-white fox ears atop her head, composed sharp crimson eyes",
        "crisp white-and-navy Section 6 uniform shirt with crimson tie, dark haori coat with blue flame trim, pleated black skirt and sleek armored left gauntlet",
        "long raven-black hair, tall upright black fox ears, sharp crimson eyes",
    ),
    _c(
        "zhu_yuan_zzz", "朱鸢", "Zhu Yuan", "绝区零", "Zenless Zone Zero",
        "zhu yuan", ["zhuyuan"],
        "Zhu Yuan from Zenless Zone Zero, long dark-black hair tied in a crisp high ponytail with subtle bright-vermilion inner streaks, earnest warm amber-red eyes",
        "sleek navy-blue and white PubSec tactical officer jacket over a fitted dark bodysuit with high-visibility orange stripes, utility belt and combat boots",
        "black high ponytail with vermilion inner streak and warm amber-red eyes",
    ),
    _c(
        "jane_doe_zzz", "简·杜", "Jane Doe", "绝区零", "Zenless Zone Zero",
        "jane doe (zenless zone zero)", ["简", "鼠鼠", "janedoe"],
        "Jane Doe from Zenless Zone Zero, tousled dark-charcoal hair with crimson underside highlights, rounded rat ears pinned with metallic ear piercings, sly golden-amber eyes, slender dark-grey rat tail with a spiked cuff",
        "cropped black-and-crimson biker jacket over a torn dark bodysuit, fitted dark shorts, fishnet-patterned distressed tights and combat boots",
        "charcoal-red messy hair, pierced rat ears, sly amber eyes, slender tail",
    ),
    _c(
        "nicole_demara_zzz", "妮可·德玛拉", "Nicole Demara", "绝区零", "Zenless Zone Zero",
        "nicole demara", ["妮可", "nike", "nicole"],
        "Nicole Demara from Zenless Zone Zero, voluminous wavy bubblegum-pink hair tied in playful asymmetrical side pigtails with dark hairpins, bright emerald-green eyes",
        "cropped black-and-white urban streetwear top with pink ribbon accent, distressed denim micro-shorts, asymmetrical thigh-high stockings and street sneakers",
        "voluminous pink wavy pigtails and bright emerald-green eyes",
    ),

    # ===================== 明日方舟 / Arknights =====================
    _c(
        "amiya_ak", "阿米娅", "Amiya", "明日方舟", "Arknights",
        "amiya (arknights)", ["amiya", "驴", "阿米娅"],
        "Amiya from Arknights, chestnut-brown medium hair, tall upright dark-brown Cautus bunny ears atop her head, earnest clear turquoise-blue eyes",
        "oversized slate-blue Rhodes Island hooded coat with rolled cuffs over a white collared shirt, dark skirt, black tights and multiple black-gold finger rings",
        "chestnut-brown hair, tall brown bunny ears, turquoise-blue eyes",
    ),
    _c(
        "texas_ak", "德克萨斯", "Texas", "明日方舟", "Arknights",
        "texas (arknights)", ["dekesasi", "德狗"],
        "Texas from Arknights, cool sleek black wolf ears with subtle grey inner tips, shoulder-length jet-black hair, calm piercing golden-amber eyes, fluffy dark-black wolf tail",
        "crisp dark-navy tactical jacket with orange inner lining over a white shirt, fitted dark shorts, utility thigh strap and rugged black boots",
        "jet-black hair, black wolf ears, golden-amber eyes, fluffy black wolf tail",
    ),
    _c(
        "lappland_ak", "拉普兰德", "Lappland", "明日方舟", "Arknights",
        "lappland (arknights)", ["lapulande", "拉狗"],
        "Lappland from Arknights, wild silver-white layered hair with dark-grey undersides, pointed white-and-black wolf ears, fierce ecstatic silver-grey eyes, fluffy silver wolf tail",
        "tattered charcoal-grey and white asymmetric tactical coat with leather belts, dark scarf, bandages around limbs and heavy combat boots",
        "wild silver-white hair, wolf ears and tail, fierce silver-grey eyes",
    ),
    _c(
        "skadi_ak", "斯卡蒂", "Skadi", "明日方舟", "Arknights",
        "skadi (arknights)", ["sikadi", "蒂蒂"],
        "Skadi from Arknights, very long cascading snowy-white hair, dark wide-brimmed Abyssal Hunter bicorne hat adorned with crimson ribbons, calm melancholic crimson-red eyes",
        "dramatic black-and-crimson Abyssal Hunter long coat with flared collar over a sleek dark dress, crimson scarf and tall black leather boots",
        "very long snowy-white hair, crimson-red eyes, dark Abyssal Hunter hat",
    ),
    _c(
        "exusiai_ak", "能天使", "Exusiai", "明日方舟", "Arknights",
        "exusiai (arknights)", ["nengtianshi", "阿能"],
        "Exusiai from Arknights, short spiky vibrant crimson-red hair, glowing bright golden halo ring floating behind her head, cheerful amber-gold eyes, subtle glowing feathered light-wings at her back",
        "streetwise black-and-white Penguin Logistics bomber jacket over a grey hoodie, dark shorts, red belt straps and chunky sneakers",
        "short spiky red hair, glowing golden halo, cheerful amber eyes",
    ),
    _c(
        "surtr_ak", "史尔特尔", "Surtr", "明日方舟", "Arknights",
        "surtr (arknights)", ["42姐", "shierteer"],
        "Surtr from Arknights, long fiery scarlet-red straight hair, two small curved black-obsidian Sarkaz demon horns peeking from her bangs, cool aloof violet-purple eyes",
        "sleek black-and-crimson asymmetric leather mini-dress layered with an off-shoulder dark streetwear jacket, silver chains and laced boots",
        "long fiery scarlet-red hair, small black demon horns, violet eyes",
    ),
    _c(
        "w_ak", "W / 维什戴尔", "W", "明日方舟", "Arknights",
        "w (arknights)", ["wisadel", "维什戴尔", "蟑螂"],
        "W from Arknights, long ash-silver hair with red inner tips and two long curved black Sarkaz demon horns crowned by black-and-red antenna-like hair strands, mischievous crimson-red eyes",
        "tactical black-and-scarlet cropped mercenary jacket with red ribbon ties, dark pleated skirt, utility grenades on thigh strap and combat boots",
        "ash-silver-and-red hair, curved black horns, mischievous crimson eyes",
    ),

    # ===================== 蔚蓝档案 / Blue Archive =====================
    _c(
        "shiroko_ba", "砂狼白子", "Sunaookami Shiroko", "蔚蓝档案", "Blue Archive",
        "shiroko (blue archive)", ["白子", "baizi", "shiroko"],
        "Sunaookami Shiroko from Blue Archive, medium ash-silver wolf-cut hair with a tiny hairpin, pointed grey wolf ears atop her head, luminous cyan concentric-ring halo above her head, calm turquoise-cyan eyes",
        "crisp white-and-navy Abydos High School sailor uniform wrapped with a long pale-cyan knitted scarf, pleated navy skirt and white athletic socks",
        "ash-silver hair, grey wolf ears, cyan ring halo, turquoise eyes",
    ),
    _c(
        "arona_ba", "阿罗娜", "Arona", "蔚蓝档案", "Blue Archive",
        "arona (blue archive)", ["aluona", "arona"],
        "Arona from Blue Archive, bright sky-blue bob hair pinned with white-and-pink whale hairclips, floating translucent cyan-ring halo above her head, sparkling sapphire-blue eyes",
        "crisp white-and-sky-blue futuristic sailor dress with flowing translucent ribbon tie, pleated white skirt and cute sky-blue shoes",
        "sky-blue bob hair, floating cyan halo, sapphire-blue eyes",
    ),
    _c(
        "mika_ba", "圣园未花", "Misono Mika", "蔚蓝档案", "Blue Archive",
        "mika (blue archive)", ["未花", "weihua", "mika"],
        "Misono Mika from Blue Archive, long wavy peach-pink hair transitioning to pale lavender at the ends, delicate white feathered angel wings on her back, ornate golden starry halo above her head, sparkling golden-amber eyes",
        "elegant white-and-sky-blue Trinity Tea Party princess dress with golden lace trim, ruffled sleeves, starry blue inner skirt lining and white ribbon heels",
        "long peach-pink wavy hair, white angel wings, golden starry halo, amber eyes",
    ),
    _c(
        "hina_ba", "空崎日奈", "Sorasaki Hina", "蔚蓝档案", "Blue Archive",
        "hina (blue archive)", ["日奈", "rinai", "hina"],
        "Sorasaki Hina from Blue Archive, petite girl with extraordinarily voluminous cascading pale-lilac-white hair, two slender curved obsidian demon horns, dark geometric crimson-glowing Gehenna halo, weary yet sharp violet eyes",
        "oversized black-and-gold Gehenna Prefect Team military coat draped over her shoulders, crisp white shirt with crimson tie, pleated black skirt and dark demon tail",
        "voluminous pale-lilac-white hair, curved black horns, violet eyes",
    ),
    _c(
        "hoshino_ba", "小鸟游星野", "Takanashi Hoshino", "蔚蓝档案", "Blue Archive",
        "hoshino (blue archive)", ["星野", "大叔", "xingye", "hoshino"],
        "Takanashi Hoshino from Blue Archive, petite sleepy-eyed girl with long pastel-pink hair and a stray ahoge strand, floating pink concentric-ring Eye-of-Horus halo, distinctive heterochromatic eyes (sky-blue and warm golden-amber)",
        "neat white Abydos school shirt with navy tie, dark utility tactical harness vest, pleated navy skirt and white socks",
        "long pastel-pink hair, pink concentric halo, blue-and-gold heterochromatic eyes",
    ),
    _c(
        "yuuka_ba", "早濑优香", "Hayase Yuuka", "蔚蓝档案", "Blue Archive",
        "yuuka (blue archive)", ["优香", "youxiang", "yuuka"],
        "Hayase Yuuka from Blue Archive, long deep-indigo-purple hair styled in neat twin tails held by dark ribbons, clean geometric blue Millennium halo above her head, sharp indigo eyes",
        "tailored white-and-navy Millennium Science School blazer with blue tie, pleated grey-blue skirt, dark thigh-high stockings and neat loafers",
        "deep-indigo twin tails, blue geometric halo, indigo eyes",
    ),

    # ===================== Fate / 型月 =====================
    _c(
        "artoria_fate", "阿尔托莉雅 (Saber)", "Artoria Pendragon", "Fate", "Fate",
        "artoria pendragon (fate)", ["saber", "呆毛王", "吾王", "altria", "aertuoliya"],
        "Artoria Pendragon (Saber) from Fate, noble golden-blonde hair braided into a neat crown bun tied with a royal-blue ribbon and her unmistakable single upright ahoge strand, clear emerald-green eyes",
        "classic royal-blue knee-length gown layered with polished silver knight breastplate, gauntlets, and armored waist faulds trimmed in gold",
        "golden-blonde bun with upright ahoge and emerald-green eyes",
    ),
    _c(
        "jalter_fate", "贞德·Alter (黑贞)", "Jeanne d'Arc Alter", "Fate", "Fate",
        "jeanne d'arc alter (fate)", ["黑贞", "jalter", "heizhen"],
        "Jeanne d'Arc Alter from Fate, choppy pale ash-blonde short hair, dark metallic engraved circlet headpiece across her forehead, fierce golden-amber eyes",
        "gothic obsidian-black and silver armored dress with dark fur-trimmed shoulder cape, purple-lined cloak, gauntlets and thigh-high armored boots",
        "ash-blonde short hair, dark metallic forehead circlet, fierce golden eyes",
    ),
    _c(
        "rin_tohsaka_fate", "远坂凛", "Rin Tohsaka", "Fate", "Fate",
        "tohsaka rin", ["远坂凛", "yuanbanlin", "rin"],
        "Rin Tohsaka from Fate, long lustrous jet-black hair tied in twin side tails with crisp black ribbon bows, sharp intelligent turquoise-blue eyes",
        "iconic bright crimson turtleneck sweater with a white cross emblem on the chest, pleated black miniskirt and black thigh-high stockings",
        "long jet-black twin tails with black ribbons and turquoise-blue eyes",
    ),
    _c(
        "morgan_fate", "摩根", "Morgan", "Fate", "Fate",
        "morgan (fate)", ["morgan le fay", "mogen", "妖精女王"],
        "Morgan from Fate/Grand Order, regal pale silver-white long flowing hair beneath a dark sheer lace veil crown, cool icy turquoise-blue eyes",
        "majestic obsidian-black and icy-blue gothic queen gown with plunging neckline, silver embroidery, translucent dark veil sleeves and tall slit skirt",
        "long pale silver-white hair, dark veil crown, icy turquoise-blue eyes",
    ),

    # ===================== 热门日漫 & 经典游戏 =====================
    _c(
        "frieren", "芙莉莲", "Frieren", "葬送的芙莉莲", "Sousou no Frieren",
        "frieren", ["fulilian", "葬送的芙莉莲"],
        "Frieren from Sousou no Frieren, petite serene elf mage with pale silver-white hair tied in high twin tails, prominent long pointed elf ears wearing dangling crimson gem earrings, calm pale emerald-green eyes",
        "crisp white-and-gold trimmed mage coat and capelet over a striped shirt, black belted skirt, warm cream scarf, dark tights and brown leather boots",
        "pale silver-white twin tails, long elf ears with red earrings, emerald eyes",
    ),
    _c(
        "fern_frieren", "费伦", "Fern", "葬送的芙莉莲", "Sousou no Frieren",
        "fern (sousou no frieren)", ["feilun", "fern"],
        "Fern from Sousou no Frieren, very long straight deep-violet hair pinned on one side with a silver butterfly hairclip, composed calm violet eyes",
        "classic full-length black hooded mage coat worn over a long crisp white dress with buttoned collar and simple dark shoes",
        "long straight deep-violet hair, silver butterfly hairclip, calm violet eyes",
    ),
    _c(
        "rem_rezero", "雷姆", "Rem", "Re:从零开始的异世界生活", "Re:Zero",
        "rem (re:zero)", ["leimu", "rem"],
        "Rem from Re:Zero, soft sky-blue bob haircut sweeping neatly over her right eye, adorned with a pink ribbon and white hairpins on the left bang, gentle bright sky-blue eye",
        "classic black-and-white ruffled maid dress with white lace headband, detached white cuffs, sheer white thigh-high stockings and black Mary Janes",
        "sky-blue bob covering right eye, pink ribbon hairpin, sky-blue eyes",
    ),
    _c(
        "emilia_rezero", "爱蜜莉雅", "Emilia", "Re:从零开始的异世界生活", "Re:Zero",
        "emilia (re:zero)", ["aimiliya", "emt", "emilia"],
        "Emilia from Re:Zero, long lustrous silver-white hair styled with a side braid adorned by a delicate white rose and green-crystal hair ornament, pointed half-elf ears, vivid amethyst-violet eyes",
        "elegant white-and-lavender fantasy tunic dress with gold trim, sheer white thigh-high stockings and matching white-purple heeled boots",
        "long silver-white hair with white flower braid, half-elf ears, amethyst eyes",
    ),
    _c(
        "kurumi_dal", "时崎狂三", "Kurumi Tokisaki", "约会大作战", "Date A Live",
        "tokisaki kurumi", ["狂三", "kuangsan", "kurumi"],
        "Kurumi Tokisaki from Date A Live, long jet-black hair tied in asymmetrical twin tails (one long, one shorter) with black ribbons, unmistakable heterochromatic eyes (vivid crimson right eye and glowing golden clock-face left eye)",
        "ornate crimson-and-black gothic Lolita Astral Dress with ruffled tiers, lace corset, sheer stockings and delicate black lace choker",
        "asymmetrical black twin tails, crimson right eye and golden clock left eye",
    ),
    _c(
        "misaka_mikoto", "御坂美琴", "Misaka Mikoto", "某科学的超电磁炮", "Toaru",
        "misaka mikoto", ["炮姐", "超电磁炮", "yubanmeiqin", "mikoto"],
        "Misaka Mikoto from Toaru Kagaku no Railgun, chestnut-brown shoulder-length bob hair with a tiny silver hairpin, energetic warm chestnut-brown eyes",
        "classic Tokiwadai Middle School uniform with cream cable-knit sweater vest over white collared shirt, pleated grey-plaid skirt and loose white socks",
        "chestnut-brown bob hair with small hairpin and brown eyes",
    ),
    _c(
        "asuna_sao", "亚丝娜", "Asuna Yuuki", "刀剑神域", "Sword Art Online",
        "asuna (sao)", ["yasina", "asuna", "结城明日奈"],
        "Asuna Yuuki from Sword Art Online, very long straight warm chestnut-orange hair with two thin braids meeting at the back in a half-up loop, gentle hazel-brown eyes",
        "iconic crisp white-and-crimson Knights of the Blood Oath tunic dress with red-trimmed leather breastplate, pleated skirt, white thigh-high stockings and red-white boots",
        "long chestnut-orange half-braided hair and warm hazel-brown eyes",
    ),
    _c(
        "2b_nier", "2B", "YoRHa No.2 Type B", "尼尔：机械纪元", "NieR:Automata",
        "2b (nier:automata)", ["yorha 2b", "2b小姐姐", "nier 2b"],
        "2B (YoRHa No.2 Type B) from NieR:Automata, crisp platinum-silver short bob haircut, sleek black headband and signature black tactical blindfold (or piercing pale blue-grey eyes when unmasked) with a small beauty mark near the left corner of her lips",
        "iconic gothic black velvet YoRHa combat dress with high collar, feathered shoulder trim, silver embroidered high-slit skirt, white chest cutout, black gloves and thigh-high heeled boots",
        "platinum-silver bob, black blindfold or blue-grey eyes, beauty mark near lip",
    ),
    _c(
        "tifa_ff7", "蒂法·洛克哈特", "Tifa Lockhart", "最终幻想VII", "Final Fantasy VII",
        "tifa lockhart", ["蒂法", "difa", "tifa"],
        "Tifa Lockhart from Final Fantasy VII, very long straight jet-black hair tied near the bottom in a dolphin-tail silhouette, expressive warm crimson-red eyes",
        "fitted crisp white crop tank top with black sports under-layer and twin suspenders, pleated black miniskirt, dark red leather fingerless combat gloves, black thigh-high socks and red combat boots",
        "very long straight black hair and warm crimson-red eyes",
    ),
    _c(
        "elysia_hi3", "爱莉希雅", "Elysia", "崩坏3", "Honkai Impact 3rd",
        "elysia (honkai impact)", ["爱莉", "粉色妖精小姐", "ailixiya", "elysia"],
        "Elysia from Honkai Impact 3rd, long wavy iridescent pastel-pink hair with delicate pointed elf ears, radiant sparkling sky-blue-to-violet crystalline eyes",
        "ornate white, magenta, and obsidian crystal-elf gown with gold filigree, sheer ruffled veil sleeves, crystal rose embellishments and sheer dark stockings",
        "long wavy pastel-pink hair, pointed elf ears, sparkling blue-violet eyes",
    ),
    _c(
        "reimu_touhou", "博丽灵梦", "Reimu Hakurei", "东方Project", "Touhou",
        "hakurei reimu", ["灵梦", "红白", "lingmeng", "reimu"],
        "Reimu Hakurei from Touhou Project, dark-brown hair with side hair tubes tied with white paper ribbons, oversized bright red ribbon bow resting at the back of her head, warm crimson-brown eyes",
        "classic crimson-and-white shrine maiden miko outfit with yellow necktie, wide detached white sleeves tied with red ribbons and pleated red skirt",
        "dark-brown hair, huge red hair bow, crimson-brown eyes",
    ),
    _c(
        "marisa_touhou", "雾雨魔理沙", "Marisa Kirisame", "东方Project", "Touhou",
        "kirisame marisa", ["魔理沙", "黑白", "molisha", "marisa"],
        "Marisa Kirisame from Touhou Project, wavy golden-blonde hair with a small left side braid, large black pointed witch hat decorated with a crisp white ribbon bow, bright golden-amber eyes",
        "classic black-and-white witch outfit with ruffled white blouse, black waistcoat, white frilled apron over black skirt and sturdy boots",
        "wavy golden-blonde hair, large black witch hat with white bow, golden eyes",
    ),
    _c(
        "zero_two", "零二 (02)", "Zero Two", "DARLING in the FRANXX", "Darling in the Franxx",
        "zero two (darling in the franxx)", ["02", "ling'er", "zerotwo"],
        "Zero Two from Darling in the Franxx, very long flowing pastel sakura-pink hair, two small pointed crimson horns growing from her crown held by a white headband, sharp teal-green eyes with vivid red eyeliner",
        "iconic bright crimson military jacket uniform with white trim, golden cords, black tie, short skirt and white thigh-high boots",
        "long pastel-pink hair, small red horns with white headband, sharp teal eyes",
    ),
    _c(
        "sakurajima_mai", "樱岛麻衣", "Mai Sakurajima", "青春猪头少年", "Seishun Buta Yarou",
        "sakurajima mai", ["麻衣学姐", "yingdaomayi", "mai"],
        "Mai Sakurajima from Seishun Buta Yarou, sleek very long straight jet-black hair with a small golden bunny-shaped hairclip pinned on her right bang, composed cool sapphire-blue eyes",
        "neat cream-beige school blazer over a white collared shirt with red plaid ribbon tie, pleated red plaid skirt and dark tights",
        "long straight black hair, bunny hairclip on bang, cool sapphire-blue eyes",
    ),
    _c(
        "kitagawa_marin", "喜多川海梦", "Marin Kitagawa", "更衣人偶坠入爱河", "Sono Bisque Doll",
        "kitagawa marin", ["海梦", "haimeng", "marin"],
        "Marin Kitagawa from Sono Bisque Doll, stylish long blonde gyaru hair fading into bright sakura-pink tips, multiple silver ear piercings, lively bright rosy-pink eyes with long lashes",
        "trendy loose white Japanese school shirt with blue striped necktie, black choker, pleated plaid miniskirt and colorful bracelets",
        "long blonde hair with pink tips, ear piercings, lively rosy-pink eyes",
    ),
    _c(
        "yor_forger", "约尔·福杰", "Yor Forger", "间谍过家家", "Spy x Family",
        "yor forger", ["约尔", "荆棘公主", "yueer", "yor"],
        "Yor Forger from Spy x Family, long jet-black hair styled in twin braided buns looped around a gleaming golden rose-thorn headband with hanging rose pendants, gentle yet striking crimson-red eyes",
        "iconic off-shoulder black halter Thorn Princess evening dress with red satin inner lining, golden trim, long fingerless black gloves and tall gold-accented boots",
        "jet-black hair with golden thorn-rose headband and crimson eyes",
    ),
    _c(
        "makima_csm", "玛奇玛", "Makima", "链锯人", "Chainsaw Man",
        "makima (chainsaw man)", ["maqima", "makima"],
        "Makima from Chainsaw Man, long light-reddish-amber hair styled in a single loose low braid down her back with soft bangs, unmistakable hypnotic golden-yellow eyes with concentric dark rings",
        "crisp white button-up dress shirt, slim black necktie, high-waisted black trousers and a long tailored dark trench coat",
        "light-amber braided hair and golden concentric-ring eyes",
    ),
    _c(
        "hitori_gotoh", "后藤一里 (波奇)", "Hitori Gotoh", "孤独摇滚！", "Bocchi the Rock!",
        "gotoh hitori", ["波奇", "波奇酱", "bocchi", "houtengyili"],
        "Hitori Gotoh (Bocchi) from Bocchi the Rock!, long straight bright pastel-pink hair pinned on the right side with iconic yellow-and-blue cube hair ornaments, shy translucent cyan-blue eyes",
        "oversized bright pink zip-up tracksuit jersey over a pleated dark grey school skirt, white socks and simple loafers",
        "long pastel-pink hair, yellow-and-blue cube hairclips, cyan-blue eyes",
    ),

    # =========================================================================
    # TIER A: 中度还原（Medium Fidelity · 精修身份锚点免 LoRA 可用，支持一键补查 C 站 LoRA）
    # 覆盖较新版本人气角色、服饰结构较复杂角色及次高频经典角色
    # =========================================================================

    # --------------------- 原神（中度还原） ---------------------
    _c(
        "arlecchino_gi", "阿蕾奇诺 (仆人)", "Arlecchino", "原神", "Genshin Impact",
        "arlecchino (genshin impact)", ["仆人", "puren", "aleiqinuo", "knave"],
        "Arlecchino from Genshin Impact, tall aristocratic woman with snowy-white hair streaked boldly with jet-black locks tied in a low ponytail, unmistakable black sclera eyes marked with glowing crimson X-shaped pupils",
        "sharp tailored white, crimson, and obsidian-black Fatui tailcoat suit with high ruffled collar, dark waistcoat, red diamond accents and blackened clawed hands",
        "white hair with black streaks, black eyes with crimson X-pupils",
        fidelity="medium",
    ),
    _c(
        "navia_gi", "娜维娅", "Navia", "原神", "Genshin Impact",
        "navia (genshin impact)", ["naweiya", "大小姐"],
        "Navia from Genshin Impact, long golden-blonde hair cascading in voluminous ringlets beneath an ornate dark-brown-and-gold wide-brimmed Fontainian hat with blue rose and white feathers, bright sapphire-blue eyes",
        "opulent golden-yellow, ivory, and dark-chocolate ruffled Victorian-inspired corset dress with black-and-gold striped ribbons, lace fingerless gloves and heeled lace-up boots",
        "long golden curly hair, wide feathered hat, sapphire-blue eyes",
        fidelity="medium",
    ),
    _c(
        "clorinde_gi", "克洛琳德", "Clorinde", "原神", "Genshin Impact",
        "clorinde (genshin impact)", ["keluolinde"],
        "Clorinde from Genshin Impact, composed duelist with long dark-indigo-violet hair tied low behind her, sleek dark-violet Fontainian tricorn hat trimmed with gold and a silver plume, cool sharp violet eyes",
        "crisp white button-up shirt with black necktie beneath a deep-navy belted corset dress and short royal-blue shoulder capelet, sheer black tights and tall heeled boots",
        "long dark-violet hair, navy tricorn hat, sharp violet eyes",
        fidelity="medium",
    ),
    _c(
        "mavuika_gi", "玛薇卡 (火神)", "Mavuika", "原神", "Genshin Impact",
        "mavuika (genshin impact)", ["火神", "maweika", "pyro archon"],
        "Mavuika from Genshin Impact, radiant warrior woman with long flame-red hair transitioning to blazing golden-orange tips, bold crimson sunglasses pushed up or worn, glowing golden-sun eyes with sun-ring pupils",
        "form-fitting obsidian-black leather biker bodysuit adorned with blazing gold tribal filigree, metallic zipper down the front, flame-patterned trim and armored boots",
        "long flame-red-to-gold hair and glowing golden sun-ring eyes",
        fidelity="medium",
    ),
    _c(
        "xilonen_gi", "希诺宁", "Xilonen", "原神", "Genshin Impact",
        "xilonen (genshin impact)", ["xinuoning"],
        "Xilonen from Genshin Impact, tanned athletic woman with voluminous sun-bleached blonde hair streaked with dark ocelot spots, fluffy spotted ocelot ears atop her head, sharp golden-emerald eyes and spotted leopard tail",
        "cropped cream-white fur-collared streetwear jacket over a dark geometric halter top, ultra-short distressed denim shorts, chunky gold bracelets and high-top roller sneakers",
        "spotted blonde hair, ocelot ears and tail, tanned skin, golden-green eyes",
        fidelity="medium",
    ),
    _c(
        "citlali_gi", "茜特菈莉", "Citlali", "原神", "Genshin Impact",
        "citlali (genshin impact)", ["黑曜石奶奶", "qintelali", "xitelali"],
        "Citlali from Genshin Impact, pastel bubblegum-pink hair fading to icy-cyan tips pinned with dark tribal feathered ornaments and twin woven front braids, vivid rosy-pink-to-violet eyes",
        "off-shoulder translucent white, lilac, and deep-plum Natlan shaman dress decorated with glowing cyan tribal patterns, golden bracelets and strapped sandals",
        "pink-to-cyan braided hair with feather ornament and rosy-violet eyes",
        fidelity="medium",
    ),
    _c(
        "yoimiya_gi", "宵宫", "Yoimiya", "原神", "Genshin Impact",
        "yoimiya (genshin impact)", ["xiaogong"],
        "Yoimiya from Genshin Impact, energetic girl with warm strawberry-blonde hair tied in a messy high bun decorated with red floral rope ornaments and long wispy side locks, bright warm amber-gold eyes",
        "festive crimson-and-white half-worn Inazuman kimono draped off one shoulder over wrapped white chest bandages, gold goldfish-motif obi sash, dark shorts and asymmetrical leg wraps",
        "messy strawberry-blonde high bun with red cords and bright amber eyes",
        fidelity="medium",
    ),
    _c(
        "kokomi_gi", "珊瑚宫心海", "Sangonomiya Kokomi", "原神", "Genshin Impact",
        "sangonomiya kokomi", ["心海", "xinhai", "kokomi"],
        "Sangonomiya Kokomi from Genshin Impact, long pastel salmon-pink hair fading to pale aqua-blue tips tied in a neat ribboned ponytail with pearl-shell hair ornaments, shimmering deep periwinkle-violet eyes",
        "delicate lavender, pastel-blue, and ivory mermaid-inspired Watatsumi priestess tunic with flowing translucent split coattails, blue ribbon bow and sheer pearl thigh-high stockings",
        "pink-to-aqua long hair with shell ornaments and shimmering periwinkle eyes",
        fidelity="medium",
    ),
    _c(
        "mona_gi", "莫娜", "Mona", "原神", "Genshin Impact",
        "mona (genshin impact)", ["mona"],
        "Mona from Genshin Impact, long dark-indigo-black hair tied in twin low tails, iconic oversized deep-navy-and-gold astrologer witch hat adorned with golden compass stars, bright emerald-teal eyes",
        "glossy royal-blue, burgundy, and gold starry astrologer bodysuit with sheer dark tights, golden starry shoulder capelet and heeled boots",
        "dark-indigo twin tails, large navy-gold witch hat, emerald-teal eyes",
        fidelity="medium",
    ),
    _c(
        "fischl_gi", "菲谢尔", "Fischl", "原神", "Genshin Impact",
        "fischl (genshin impact)", ["皇女", "feixieer"],
        "Fischl from Genshin Impact, bright golden-blonde hair styled in twin tails with black ribbon bows, signature black eyepatch covering her left eye, sharp emerald-green right eye",
        "ornate black-and-violet gothic raven corset dress with sheer lace panels, ruffled purple-lined split coattails, detached lace gloves and mismatched dark stockings",
        "golden-blonde twin tails, black eyepatch over left eye, emerald right eye",
        fidelity="medium",
    ),
    _c(
        "venti_gi", "温迪", "Venti", "原神", "Genshin Impact",
        "venti (genshin impact)", ["风神", "巴巴托斯", "wendi"],
        "Venti from Genshin Impact, youthful bard with dark navy-black hair styled in twin short braids fading vividly to glowing teal-cyan tips, green beret decorated with a white Cecilia flower, sparkling teal-green eyes",
        "crisp white ruffled poet blouse with green ribbon bow, emerald-green Mondstadt bard capelet, dark green shorts, white tights and laced shoes",
        "navy-to-teal twin short braids, green flower beret, teal eyes",
        fidelity="medium",
    ),
    _c(
        "kazuha_gi", "枫原万叶", "Kaedehara Kazuha", "原神", "Genshin Impact",
        "kaedehara kazuha", ["万叶", "wanye", "kazuha"],
        "Kaedehara Kazuha from Genshin Impact, gentle wandering samurai with tousled platinum-blonde hair accented by a single bold crimson-red streak on the right side tied in a low ponytail, calm warm scarlet-red eyes",
        "layered crimson, obsidian-black, and ivory Inazuma ronin haori patterned with autumn maple leaves, dark scarf, single armored sleeve and traditional sandals",
        "platinum-blonde hair with single red streak and calm scarlet eyes",
        fidelity="medium",
    ),

    # --------------------- 崩坏：星穹铁道（中度还原） ---------------------
    _c(
        "feixiao_hsr", "飞霄", "Feixiao", "崩坏：星穹铁道", "Honkai: Star Rail",
        "feixiao (honkai: star rail)", ["feixiao", "天击将军"],
        "Feixiao from Honkai: Star Rail, commanding Foxian general with long snowy-white hair tied in a high sweeping ponytail, tall upright snowy-white fox ears clearly visible above her hair, fierce glowing turquoise-teal eyes",
        "crisp white, dark-teal, and crimson Xianzhou general coat with gold-trimmed shoulder armor over a fitted black sleeveless turtleneck, belted shorts and tall tactical boots",
        "snowy-white high ponytail, tall white fox ears, fierce turquoise eyes",
        fidelity="medium",
    ),
    _c(
        "the_herta_hsr", "大黑塔", "The Herta", "崩坏：星穹铁道", "Honkai: Star Rail",
        "the herta (honkai: star rail)", ["黑塔", "herta", "daheita"],
        "The Herta from Honkai: Star Rail, proud genius witch with long wavy chestnut-brown hair beneath an extravagant oversized deep-violet-and-gold pointed witch hat adorned with keyhole ornaments and blue roses, sharp amethyst-purple eyes",
        "layered deep-violet, ivory, and gold baroque witch dress with giant satin bow, ruffled sleeves, sheer starry stockings and ornate heeled boots",
        "wavy brown hair, grand violet-gold witch hat, sharp amethyst eyes",
        fidelity="medium",
    ),
    _c(
        "castorice_hsr", "瑕蝶", "Castorice", "崩坏：星穹铁道", "Honkai: Star Rail",
        "castorice (honkai: star rail)", ["xiadie", "castorice"],
        "Castorice from Honkai: Star Rail, ethereal gentle maiden with long wavy pastel-lavender hair framed by delicate golden-and-purple butterfly floral hair ornaments and slightly pointed ears, dreamy pale-violet-to-pink eyes",
        "flowing lavender, ivory, and dark-plum Amphoreus greco-fantasy gown adorned with translucent butterfly motifs, sheer draped shawl and golden lace sandals",
        "long wavy lavender hair with butterfly hairpieces and dreamy violet-pink eyes",
        fidelity="medium",
    ),
    _c(
        "lingsha_hsr", "灵砂", "Lingsha", "崩坏：星穹铁道", "Honkai: Star Rail",
        "lingsha (honkai: star rail)", ["lingsha"],
        "Lingsha from Honkai: Star Rail, graceful Vidyadhara woman with long silky dark-brown hair tied in a loose side loop with red-and-gold floral hairpins, slightly pointed ears, vivid glowing vermilion-red eyes and subtle crimson-tinted fingertips",
        "refined ivory-white, crimson, and dark-obsidian Xianzhou silk dress with flowing translucent sleeves, incense-motif gold trim and crimson gradient accents",
        "long dark-brown hair with red hairpins and glowing vermilion-red eyes",
        fidelity="medium",
    ),
    _c(
        "topaz_hsr", "托帕", "Topaz", "崩坏：星穹铁道", "Honkai: Star Rail",
        "topaz (honkai: star rail)", ["tuopa", "topaz"],
        "Topaz from Honkai: Star Rail, sharp-witted IPC executive with choppy silver-white short bob hair accented by a bold crimson streak on the left fringe, bright icy-blue eyes with crimson-ringed highlights",
        "sleek white, obsidian, and crimson tailored corporate bodysuit with cut-out waist, gold-buttoned half-capelet and high-gloss dark thigh boots",
        "silver-white bob with crimson streak and icy-blue eyes",
        fidelity="medium",
    ),
    _c(
        "huohuo_hsr", "藿藿", "Huohuo", "崩坏：星穹铁道", "Honkai: Star Rail",
        "huohuo (honkai: star rail)", ["huohuo"],
        "Huohuo from Honkai: Star Rail, timid petite Foxian girl with soft mint-green hair and drooping mint-green fox ears, small black-and-green judge cap pinned with a paper talisman, big teary pale-amber eyes and a glowing spectral green flame tail",
        "oversized sage-green, white, and dark-teal Ten-Lords Commission robe jacket with wide sleeves, white pleated skirt and dark flats",
        "mint-green hair, drooping fox ears, talisman cap, spectral green flame tail",
        fidelity="medium",
    ),
    _c(
        "tingyun_hsr", "停云", "Tingyun", "崩坏：星穹铁道", "Honkai: Star Rail",
        "tingyun (honkai: star rail)", ["忘归人", "tingyun", "fugue"],
        "Tingyun from Honkai: Star Rail, charming Foxian envoy with long dark-chestnut hair, upright chestnut-brown fox ears with white inner fluff, gentle warm emerald-green eyes and a large fluffy dark-brown fox tail",
        "elegant crimson, gold, and ivory Xianzhou silk cheongsam dress with wide fluttering sleeves, golden bells and red tassel accents",
        "dark-chestnut hair, upright fox ears, fluffy fox tail, emerald eyes",
        fidelity="medium",
    ),
    _c(
        "aventurine_hsr", "砂金", "Aventurine", "崩坏：星穹铁道", "Honkai: Star Rail",
        "aventurine (honkai: star rail)", ["shajin", "aventurine"],
        "Aventurine from Honkai: Star Rail, charismatic young man with stylish tousled honey-blonde hair, unmistakable tri-color concentric eyes (deep indigo outer ring, vivid magenta middle, bright cyan pupil), gold spade earrings",
        "luxurious teal-green and obsidian fur-trimmed IPC gambling coat with spade-shaped chest cutout, layered gold chains, black gloves and stylish dark trousers",
        "honey-blonde hair and signature magenta-cyan-indigo concentric eyes",
        fidelity="medium",
    ),

    # --------------------- 鸣潮（中度还原） ---------------------
    _c(
        "carlotta_wuwa", "珂莱塔", "Carlotta", "鸣潮", "Wuthering Waves",
        "carlotta (wuthering waves)", ["kelaita", "carlotta"],
        "Carlotta from Wuthering Waves, refined aristocratic girl with long silvery-white hair styled in twin low ribbons with delicate crimson-and-black bow ornaments, sparkling crystalline sapphire-violet eyes",
        "tailored ivory-white, burgundy-crimson, and obsidian Rinascita noble dress with off-shoulder ruffled collar, jeweled corset, dark sheer tights and sleek crimson-soled heels",
        "silvery-white hair with crimson ribbon bows and crystalline blue-violet eyes",
        fidelity="medium",
    ),
    _c(
        "phoebe_wuwa", "菲比", "Phoebe", "鸣潮", "Wuthering Waves",
        "phoebe (wuthering waves)", ["feibi", "phoebe"],
        "Phoebe from Wuthering Waves, warm-hearted acolyte with long golden-blonde hair styled in a thick side braid, crisp white-and-gold wide-brimmed liturgical hat adorned with a blue ribbon, bright sky-blue eyes",
        "elegant white, sky-blue, and gold Order acolyte capelet dress with pleated skirt, golden sun emblems, white tights and polished brown ankle boots",
        "golden-blonde braided hair, white-gold wide hat, bright sky-blue eyes",
        fidelity="medium",
    ),
    _c(
        "zani_wuwa", "赞妮", "Zani", "鸣潮", "Wuthering Waves",
        "zani (wuthering waves)", ["zanni", "zani"],
        "Zani from Wuthering Waves, weary cool bank guard woman with tousled silver-white hair with dark undersides, two curved dark obsidian devil horns on her forehead, sharp tired amber-gold eyes and slender dark demon tail",
        "crisp fitted white dress shirt with loosened crimson tie and black leather shoulder holster, dark pinstripe high-waisted trousers and dark jacket draped over her shoulders",
        "silver-white hair, curved obsidian horns, tired amber eyes, dark tail",
        fidelity="medium",
    ),
    _c(
        "zhezhi_wuwa", "折枝", "Zhezhi", "鸣潮", "Wuthering Waves",
        "zhezhi (wuthering waves)", ["zhezhi"],
        "Zhezhi from Wuthering Waves, shy painter girl with soft dark-grey-brown hair tied in twin braided side tails with red ribbon ties, round thin-rimmed glasses, gentle turquoise-blue eyes",
        "artistic ivory-white, pale-cyan, and crimson painter smock dress accented with ink-brush tassels, detached sleeves and dark strapped shoes",
        "dark twin braided tails, round glasses, gentle turquoise eyes",
        fidelity="medium",
    ),
    _c(
        "encore_wuwa", "安可", "Encore", "鸣潮", "Wuthering Waves",
        "encore (wuthering waves)", ["anke", "encore"],
        "Encore from Wuthering Waves, cheerful petite girl with wavy pastel-pink hair styled in fluffy twin buns with dark hair ribbons, sparkling bright turquoise-blue eyes",
        "cute white-and-black wool-inspired fantasy tunic dress with fluffy sleeves, crimson capelet accents, mismatched socks and tiny buckled boots",
        "pastel-pink twin buns and bright turquoise-blue eyes",
        fidelity="medium",
    ),

    # --------------------- 绝区零（中度还原） ---------------------
    _c(
        "burnice_zzz", "柏妮思", "Burnice White", "绝区零", "Zenless Zone Zero",
        "burnice white", ["bonisi", "burnice"],
        "Burnice White from Zenless Zone Zero, energetic biker girl with bright golden-blonde hair styled in twin playful side tails, glossy red-tinted visor glasses resting on her head, vibrant crimson-red eyes",
        "fiery red-and-black cropped leather biker vest with flame trim, black leather miniskirt with chains, dark arm warmers and heavy platform combat boots",
        "golden-blonde twin tails, red visor shades on head, vibrant red eyes",
        fidelity="medium",
    ),
    _c(
        "astra_yao_zzz", "耀嘉音", "Astra Yao", "绝区零", "Zenless Zone Zero",
        "astra yao", ["yaojiayin", "astrayao"],
        "Astra Yao from Zenless Zone Zero, glamorous New Eridu pop diva with long lustrous jet-black hair adorned with golden star-and-butterfly hairpins and delicate white pearl earrings, radiant warm golden-amber eyes",
        "dazzling crimson-red, ivory-white, and gold retro-modern singer dress with sheer shawl, gold vinyl-record brooch, long dark gloves and elegant heels",
        "long jet-black hair with golden star pins and warm golden-amber eyes",
        fidelity="medium",
    ),
    _c(
        "evelyn_zzz", "伊芙琳", "Evelyn Chevalier", "绝区零", "Zenless Zone Zero",
        "evelyn chevalier", ["yifulin", "evelyn"],
        "Evelyn Chevalier from Zenless Zone Zero, sharp poised bodyguard with sleek pale-blonde hair tied back in a high tidy ponytail, piercing cool silver-blue eyes",
        "sleek tailored black leather cropped jacket over a crisp white vest top with crimson tie, form-fitting black trousers with gold chains, leather gloves and stiletto boots",
        "pale-blonde sleek high ponytail and piercing silver-blue eyes",
        fidelity="medium",
    ),
    _c(
        "yanagi_zzz", "月城柳", "Tsukishiro Yanagi", "绝区零", "Zenless Zone Zero",
        "tsukishiro yanagi", ["柳", "yuechengliu", "yanagi"],
        "Tsukishiro Yanagi from Zenless Zone Zero, poised office-warrior woman with long soft pastel-pink hair, thin rectangular silver-framed glasses, calm pale-blue eyes",
        "crisp white short-sleeve collared office shirt with dark tie and Section 6 blue shoulder pauldron, fitted dark pencil skirt, sheer black tights and sleek heels",
        "long pastel-pink hair, rectangular glasses, calm pale-blue eyes",
        fidelity="medium",
    ),
    _c(
        "qingyi_zzz", "青衣", "Qingyi", "绝区零", "Zenless Zone Zero",
        "qingyi (zenless zone zero)", ["qingyi"],
        "Qingyi from Zenless Zone Zero, petite android officer with pale jade-green hair tied in twin fluffy low buns with dark mechanical bands, bright emerald-green eyes",
        "sporty white, dark-navy, and orange PubSec cropped jacket over a dark sleeveless tank top, pleated utility shorts, mechanical leg joints and chunky sneakers",
        "pale jade-green twin low buns and bright emerald-green eyes",
        fidelity="medium",
    ),
    _c(
        "anby_zzz", "安比·德玛拉", "Anby Demara", "绝区零", "Zenless Zone Zero",
        "anby demara", ["安比", "anbi", "anby"],
        "Anby Demara from Zenless Zone Zero, stoic girl with crisp silver-white chin-length bob haircut, oversized glossy neon-green-and-black headphones around her head or neck, calm golden-amber eyes",
        "cropped lime-green, charcoal, and white Cunning Hares techwear jacket over a dark pleated mini-dress, orange-accented straps and sturdy street boots",
        "silver-white bob hair, green-black headphones, calm golden-amber eyes",
        fidelity="medium",
    ),

    # --------------------- 明日方舟（中度还原） ---------------------
    _c(
        "chen_ak", "陈", "Ch'en", "明日方舟", "Arknights",
        "ch'en (arknights)", ["陈sir", "chen", "老陈"],
        "Ch'en from Arknights, disciplined Lungmen officer with long deep navy-blue hair tied in a high ponytail with crimson ribbons, curved dark-grey dragon horns growing from her temples, fierce crimson-red eyes and a dark dragon tail",
        "crisp dark-navy and white L.G.D. police officer uniform jacket with red lapel accents, black shorts, tactical belt and tall dark boots",
        "deep navy high ponytail, curved dragon horns, crimson eyes, dragon tail",
        fidelity="medium",
    ),
    _c(
        "muelsyse_ak", "缪尔赛思", "Muelsyse", "明日方舟", "Arknights",
        "muelsyse (arknights)", ["缪缪", "miuersaisi"],
        "Muelsyse from Arknights, graceful elf scientist with long wavy golden-blonde hair framed by delicate pointed elf ears and subtle botanical hair ornaments, bright clear emerald-green eyes",
        "sleek white-and-emerald Rhine Lab ecological coat over a fitted dark tunic, translucent water-droplet accents and crisp white boots",
        "long wavy golden-blonde hair, pointed elf ears, bright emerald eyes",
        fidelity="medium",
    ),
    _c(
        "kaltsit_ak", "凯尔希", "Kal'tsit", "明日方舟", "Arknights",
        "kal'tsit (arknights)", ["kaierxi", "老女人"],
        "Kal'tsit from Arknights, stern calm doctor with pale ash-blonde-grey medium hair, upright pale lynx-cat ears atop her head, sharp cool emerald-green eyes",
        "crisp white-and-obsidian Rhodes Island medical lab coat layered over a sleek black high-neck dress with emerald collar straps and dark boots",
        "ash-blonde-grey hair, upright lynx ears, sharp emerald eyes",
        fidelity="medium",
    ),
    _c(
        "mudrock_ak", "泥岩", "Mudrock", "明日方舟", "Arknights",
        "mudrock (arknights)", ["niyan", "mudrock"],
        "Mudrock from Arknights, gentle Sarkaz woman with long flowing silver-white hair, two slender curved dark-grey demon horns, calm luminous crimson-red eyes",
        "fitted dark-charcoal tactical undersuit with heavy weathered armored gauntlets, utility straps and rugged combat boots",
        "long silver-white hair, dark curved demon horns, luminous crimson eyes",
        fidelity="medium",
    ),
    _c(
        "silverash_ak", "银灰", "SilverAsh", "明日方舟", "Arknights",
        "silverash (arknights)", ["yinhui", "silverash"],
        "SilverAsh from Arknights, aristocratic snow-leopard gentleman with swept-back silver-grey hair, rounded silver snow-leopard ears, piercing icy-blue eyes and a thick spotted snow-leopard tail",
        "luxurious charcoal-black military trench coat with heavy white fur collar draped over a tailored formal waistcoat, crimson tie and leather gloves",
        "swept silver-grey hair, snow-leopard ears and tail, icy-blue eyes",
        fidelity="medium",
    ),

    # --------------------- 蔚蓝档案（中度还原） ---------------------
    _c(
        "asuna_ba", "一之濑明日奈", "Ichinose Asuna", "蔚蓝档案", "Blue Archive",
        "asuna (blue archive)", ["明日奈", "mingrinai"],
        "Ichinose Asuna from Blue Archive, radiant tall girl with extraordinarily long straight warm-brown hair, delicate blue geometric Millennium halo above her head, bright cheerful sapphire-blue eyes",
        "classic black-and-white C&C ruffled maid dress with crisp white apron, lace headband, sheer dark thigh-high stockings and sleek loafers",
        "very long straight brown hair, blue Millennium halo, sapphire-blue eyes",
        fidelity="medium",
    ),
    _c(
        "aru_ba", "陆八魔阿露", "Rikuhachima Aru", "蔚蓝档案", "Blue Archive",
        "aru (blue archive)", ["阿露", "alu", "aru"],
        "Rikuhachima Aru from Blue Archive, theatrical girl with long wavy salmon-pink hair, two sleek curved obsidian demon horns, dark crimson cross-ring halo above her head, vivid golden-amber eyes",
        "black-and-crimson fur-trimmed boss trench coat draped dramatically over her shoulders, crisp white shirt with red tie, pleated dark skirt and black demon tail",
        "long wavy salmon-pink hair, curved black horns, golden-amber eyes",
        fidelity="medium",
    ),
    _c(
        "aris_ba", "天童爱丽丝", "Tendou Aris", "蔚蓝档案", "Blue Archive",
        "aris (blue archive)", ["爱丽丝", "ailisi", "alice"],
        "Tendou Aris from Blue Archive, sweet petite girl with ultra-long straight jet-black hair reaching past her knees, bright cyan geometric square-ring halo above her head, innocent clear sapphire-blue eyes",
        "crisp white-and-navy Millennium sailor-style jacket with oversized cyan ribbon tie, pleated dark skirt and dark loafers",
        "ultra-long straight black hair, cyan geometric halo, sapphire-blue eyes",
        fidelity="medium",
    ),
    _c(
        "kisaki_ba", "龙华妃咲", "Ryuuge Kisaki", "蔚蓝档案", "Blue Archive",
        "kisaki (blue archive)", ["妃咲", "feixiao_ba", "kisaki"],
        "Ryuuge Kisaki from Blue Archive, regal petite student council president with long jet-black hair tied in twin braided bun loops decorated with red tassels, glowing golden-crimson circular Shanhaijing halo, poised piercing dark-amber eyes",
        "ornate jet-black satin cheongsam embroidered with gleaming golden dragon motifs, high mandarin collar, sheer dark thigh-high stockings and sleek heels",
        "jet-black twin braided buns with red tassels, crimson-gold halo, piercing dark eyes",
        fidelity="medium",
    ),
    _c(
        "rio_ba", "调月莉音", "Tsukatsuki Rio", "蔚蓝档案", "Blue Archive",
        "rio (blue archive)", ["莉音", "liyin", "rio"],
        "Tsukatsuki Rio from Blue Archive, composed tall woman with very long straight jet-black hair with blunt fringe, sleek crimson-red geometric halo above her head, sharp crimson-red eyes",
        "tailored dark-charcoal Millennium executive blazer with crimson lining over a crisp white shirt, black pencil skirt, sheer black tights and crimson-soled heels",
        "very long straight black hair, crimson geometric halo, sharp crimson eyes",
        fidelity="medium",
    ),

    # --------------------- Fate（中度还原） ---------------------
    _c(
        "sakura_fate", "间桐樱", "Sakura Matou", "Fate", "Fate",
        "matou sakura", ["jiantongying", "sakura"],
        "Sakura Matou from Fate, gentle girl with wavy deep-violet-purple shoulder-length hair pinned on the side with a bright red satin ribbon, soft melancholic violet eyes",
        "classic Homurahara Academy navy sailor-collar blazer with crisp white tie and pleated dark skirt (or cozy home apron over knit sweater)",
        "wavy deep-violet hair with red ribbon and soft violet eyes",
        fidelity="medium",
    ),
    _c(
        "mash_fate", "玛修·基列莱特", "Mash Kyrielight", "Fate", "Fate",
        "mash kyrielight", ["学妹", "maxiu", "mash"],
        "Mash Kyrielight from Fate/Grand Order, warm-hearted girl with soft pastel-lavender bob hair sweeping neatly over her right eye, thin red-rimmed oval glasses, gentle lilac-violet eye",
        "sleek obsidian-black and lavender Chaldea Demi-Servant armored dress with metallic shoulder pauldrons, white inner collar and armored boots",
        "pastel-lavender bob covering right eye, red-rimmed glasses, lilac eye",
        fidelity="medium",
    ),
    _c(
        "ishtar_fate", "伊什塔尔", "Ishtar", "Fate", "Fate",
        "ishtar (fate)", ["凛女神", "yishitaer", "ishtar"],
        "Ishtar from Fate/Grand Order, radiant goddess with very long lustrous jet-black hair crowned by a golden crescent-and-feathered tiara headpiece, vivid glowing crimson-red eyes",
        "ornate royal-gold and crimson Babylonian goddess attire with jeweled collar, flowing translucent crimson waist sash, golden armbands and jeweled anklets",
        "very long black hair, golden crescent tiara, glowing crimson eyes",
        fidelity="medium",
    ),
    _c(
        "scathach_fate", "斯卡哈", "Scathach", "Fate", "Fate",
        "scathach (fate)", ["师匠", "sikaha", "scathach"],
        "Scathach from Fate/Grand Order, majestic warrior queen with very long flowing deep-crimson-violet hair, piercing glowing crimson-red eyes",
        "form-fitting obsidian-black and dark-violet Celtic warrior bodysuit accented with bright crimson sash ribbons, metallic silver shoulder trim and thigh-high boots",
        "very long deep-crimson-violet hair and piercing crimson eyes",
        fidelity="medium",
    ),

    # --------------------- 经典日漫 / 游戏（中度还原） ---------------------
    _c(
        "kiana_hi3", "琪亚娜", "Kiana Kaslana", "崩坏3", "Honkai Impact 3rd",
        "kiana kaslana", ["草履虫", "qiyana", "kiana"],
        "Kiana Kaslana from Honkai Impact 3rd, radiant girl with long flowing snowy-white hair styled in a high sweeping ponytail (or twin braids), vivid glowing sapphire-blue eyes",
        "elegant white, royal-violet, and gold Herrscher of Finality combat gown with starry cape accents, sleek dark gloves and white heeled boots",
        "long snowy-white hair and vivid sapphire-blue eyes",
        fidelity="medium",
    ),
    _c(
        "raiden_mei_hi3", "雷电芽衣", "Raiden Mei", "崩坏3", "Honkai Impact 3rd",
        "raiden mei", ["芽衣", "yayi", "mei"],
        "Raiden Mei from Honkai Impact 3rd, graceful tall woman with very long straight deep-indigo-violet hair, poised luminous violet-indigo eyes",
        "sleek crimson, obsidian, and violet cyber-samurai battlesuit with flowing red ribbon accents, armored gauntlets and tall heeled boots",
        "very long deep-indigo-violet hair and luminous violet eyes",
        fidelity="medium",
    ),
    _c(
        "gojo_satoru", "五条悟", "Gojo Satoru", "咒术回战", "Jujutsu Kaisen",
        "gojo satoru", ["wutiaowu", "gojo"],
        "Gojo Satoru from Jujutsu Kaisen, tall charismatic sorcerer with spiky snowy-white hair, unmistakably luminous crystalline sky-blue Six Eyes with white eyelashes (or sleek black blindfold / round dark sunglasses)",
        "minimalist jet-black high-collared Jujutsu Tech uniform jacket with dark trousers and sleek black boots",
        "spiky snowy-white hair and luminous crystalline sky-blue Six Eyes",
        fidelity="medium",
    ),
    _c(
        "nezuko_kny", "灶门祢豆子", "Nezuko Kamado", "鬼灭之刃", "Kimetsu no Yaiba",
        "kamado nezuko", ["祢豆子", "midouzi", "nezuko"],
        "Nezuko Kamado from Kimetsu no Yaiba, long wavy black hair fading vividly into warm flame-orange tips pinned with a small pink ribbon, signature green bamboo muzzle tied with a red ribbon, big bright rosy-pink eyes",
        "classic pale-pink hemp-leaf patterned kimono with red-and-white checkered obi sash, dark brown haori coat and traditional leg wraps",
        "wavy black-to-orange hair, green bamboo gag, bright pink eyes",
        fidelity="medium",
    ),
    _c(
        "shinobu_kny", "蝴蝶忍", "Shinobu Kocho", "鬼灭之刃", "Kimetsu no Yaiba",
        "kocho shinobu", ["hudieren", "shinobu"],
        "Shinobu Kocho from Kimetsu no Yaiba, graceful woman with jet-black hair fading to deep-violet tips pinned up at the back with a large pale-violet butterfly ornament, serene luminous deep-violet insect-like eyes",
        "dark Demon Slayer Corps uniform layered beneath an iconic ivory-white haori patterned like translucent teal-and-pink butterfly wings",
        "black-to-violet hair with butterfly ornament and deep-violet eyes",
        fidelity="medium",
    ),
    _c(
        "rei_eva", "绫波丽", "Rei Ayanami", "新世纪福音战士", "Neon Genesis Evangelion",
        "ayanami rei", ["lingboli", "rei"],
        "Rei Ayanami from Neon Genesis Evangelion, quiet ethereal girl with short pale glacier-blue bob haircut with wispy bangs, piercing translucent ruby-red eyes",
        "iconic crisp white-and-black futuristic Plugsuit 00 (or classic white-and-blue Tokyo-3 school uniform with crimson ribbon)",
        "short pale glacier-blue bob hair and ruby-red eyes",
        fidelity="medium",
    ),
    _c(
        "asuka_eva", "明日香", "Asuka Langley", "新世纪福音战士", "Neon Genesis Evangelion",
        "souryuu asuka langley", ["mingrixiang", "asuka"],
        "Asuka Langley from Neon Genesis Evangelion, fiery girl with very long wavy auburn-ginger hair clipped with twin red-and-white A10 interface clips on both sides, sharp sparkling sapphire-blue eyes",
        "iconic glossy crimson-red futuristic Plugsuit 02 (or crisp white-and-blue Tokyo-3 school uniform)",
        "long wavy ginger hair, twin red interface hairclips, sapphire-blue eyes",
        fidelity="medium",
    ),
    _c(
        "chisato_lycoris", "锦木千束", "Chisato Nishikigi", "莉可丽丝", "Lycoris Recoil",
        "nishikigi chisato", ["千束", "qianshu", "chisato"],
        "Chisato Nishikigi from Lycoris Recoil, radiant cheerful girl with short golden-blonde bob haircut tied on the left side with a bright crimson-red satin ribbon bow, sparkling vivid crimson-red eyes",
        "iconic bright crimson-red First-Rank Lycoris belted school dress uniform with navy collar, white ribbon accents, dark navy socks and brown loafers",
        "golden-blonde bob with red side ribbon and sparkling crimson eyes",
        fidelity="medium",
    ),
    _c(
        "takina_lycoris", "井之上泷奈", "Takina Inoue", "莉可丽丝", "Lycoris Recoil",
        "inoue takina", ["泷奈", "longnai", "takina"],
        "Takina Inoue from Lycoris Recoil, composed girl with long straight lustrous jet-black hair with neat blunt bangs, cool clear slate-blue eyes",
        "crisp deep-navy Second-Rank Lycoris belted dress uniform with red-accented ribbon tie, white cuffs, dark socks and neat loafers",
        "long straight jet-black hair and cool slate-blue eyes",
        fidelity="medium",
    ),
    _c(
        "ai_hoshino", "星野爱", "Ai Hoshino", "我推的孩子", "Oshi no Ko",
        "hoshino ai", ["小爱", "xingyeai"],
        "Ai Hoshino from Oshi no Ko, dazzling pop idol with long lustrous deep-violet hair tied on one side with a bright bunny-ear hair ornament, unmistakable glowing violet eyes sparkling with bright white six-pointed stars",
        "sparkling crimson-pink and white frilled B-Komachi stage idol dress adorned with golden stars, ribbons and sheer ruffled sleeves",
        "long deep-violet hair, bunny hair ornament, glowing star-pupil violet eyes",
        fidelity="medium",
    ),
    _c(
        "cc_geass", "C.C.", "C.C.", "叛逆的鲁路修", "Code Geass",
        "c.c.", ["cc", "魔女cc"],
        "C.C. from Code Geass, enigmatic slender woman with very long cascading chartreuse-lime-green straight hair, calm piercing golden-amber eyes",
        "classic cream-white and black collared long-sleeve outfit (or sleek black Ashford Academy jacket with golden trim)",
        "very long lime-green straight hair and piercing golden-amber eyes",
        fidelity="medium",
    ),
    _c(
        "yukino_oregairu", "雪之下雪乃", "Yukino Yukinoshita", "我的青春恋爱物语果然有问题", "Oregairu",
        "yukinoshita yukino", ["雪乃", "xuenai", "yukino"],
        "Yukino Yukinoshita from Oregairu, elegant cool-beauty student with very long straight jet-black hair tied symmetrically with twin small red ribbons at the temples, clear sapphire-blue eyes",
        "crisp navy-blue Sobu High School blazer over white shirt with crimson ribbon bow, pleated plaid skirt and black thigh-high stockings",
        "very long straight black hair with tiny red ribbons and cool blue eyes",
        fidelity="medium",
    ),
    _c(
        "power_csm", "帕瓦", "Power", "链锯人", "Chainsaw Man",
        "power (chainsaw man)", ["pawa", "power"],
        "Power from Chainsaw Man, wild chaotic Blood Fiend with long messy pale strawberry-blonde hair, two prominent crimson-red devil horns atop her head, sharp golden-red eyes with distinct cross-shaped pupils and tiny sharp fangs",
        "casual unbuttoned white Public Safety shirt with messy black necktie, dark blazer jacket and fitted dark trousers",
        "messy strawberry-blonde hair, crimson devil horns, red-gold cross-pupil eyes",
        fidelity="medium",
    ),
    _c(
        "ryo_bocchi", "山田凉", "Ryo Yamada", "孤独摇滚！", "Bocchi the Rock!",
        "yamada ryo", ["凉", "shantianliang", "ryo"],
        "Ryo Yamada from Bocchi the Rock!, cool deadpan bassist with asymmetrical royal-blue bob haircut (longer on one side) pinned with two tiny yellow hairpins, calm golden-amber eyes and a small mole on her chin",
        "minimalist dark-navy high school sailor blazer or oversized cool streetwear shirt with relaxed trousers",
        "asymmetrical royal-blue bob with yellow hairpins and golden-amber eyes",
        fidelity="medium",
    ),
]


def _norm_key(s: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(s or "").lower())


def _build_lookup_tables() -> Dict[str, List[Dict[str, Any]]]:
    by_norm: Dict[str, List[Dict[str, Any]]] = {}

    def _add(k: str, ch: Dict[str, Any]) -> None:
        if not k:
            return
        bucket = by_norm.setdefault(k, [])
        if all(x["id"] != ch["id"] for x in bucket):
            bucket.append(ch)

    for ch in BUILTIN_NATIVE_CHARACTERS:
        keys = [ch["id"], ch["name_zh"], ch["name_en"], ch["danbooru_tag"]] + list(ch.get("aliases") or [])
        for k in keys:
            _add(_norm_key(k), ch)
            base_k = re.sub(r"\s*\([^)]*\)\s*", "", str(k or "")).strip()
            nb = _norm_key(base_k)
            if nb and len(nb) >= 3:
                _add(nb, ch)
    return by_norm


_LOOKUP_BY_NORM: Dict[str, List[Dict[str, Any]]] = _build_lookup_tables()
_BY_ID: Dict[str, Dict[str, Any]] = {ch["id"]: ch for ch in BUILTIN_NATIVE_CHARACTERS}


def get_character_by_id(char_id: str) -> Optional[Dict[str, Any]]:
    ch = _BY_ID.get(str(char_id or "").strip())
    return dict(ch) if ch else None


def match_builtin_character(
    name_zh: str = "",
    name_en: str = "",
    aliases: Sequence[str] = (),
    franchise_zh: str = "",
    franchise_en: str = "",
) -> Optional[Dict[str, Any]]:
    """
    Strictly match a recognized or user-queried character against the curated
    high-fidelity (`high`) and medium-fidelity (`medium`) built-in roster.
    Disambiguates same-name characters across franchises (e.g. Asuna SAO vs Blue Archive).
    """
    raw_candidates = [name_zh, name_en] + list(aliases or [])
    fran_hint = _norm_key(f"{franchise_zh} {franchise_en}")

    hits: List[Dict[str, Any]] = []
    seen_ids = set()
    for raw in raw_candidates:
        s = str(raw or "").strip()
        if not s:
            continue
        nk = _norm_key(s)
        if not nk:
            continue
        if nk in _LOOKUP_BY_NORM:
            for ch in _LOOKUP_BY_NORM[nk]:
                if ch["id"] not in seen_ids:
                    seen_ids.add(ch["id"])
                    hits.append(ch)
            continue
        has_cjk = bool(re.search(r"[\u4e00-\u9fff]", nk))
        if (has_cjk and len(nk) >= 2) or (not has_cjk and len(nk) >= 4):
            for ch in BUILTIN_NATIVE_CHARACTERS:
                if ch["id"] in seen_ids:
                    continue
                ch_keys = [_norm_key(ch["name_zh"]), _norm_key(ch["name_en"])] + [
                    _norm_key(a) for a in (ch.get("aliases") or [])
                ]
                if any(nk == ck or (len(nk) >= 3 and ck and nk in ck) for ck in ch_keys if ck):
                    seen_ids.add(ch["id"])
                    hits.append(ch)

    if not hits:
        return None
    if len(hits) == 1:
        hit = hits[0]
        if fran_hint:
            hf = _norm_key(f"{hit['franchise_zh']} {hit['franchise_en']}")
            short_query = all(len(_norm_key(x)) <= 6 for x in raw_candidates if x)
            if short_query and hf and (hf not in fran_hint) and (fran_hint not in hf):
                return None
        return dict(hit)

    # Disambiguate multiple hits by franchise hint first, then prefer `high` fidelity
    if fran_hint:
        for ch in hits:
            hf = _norm_key(f"{ch['franchise_zh']} {ch['franchise_en']}")
            if hf and (hf in fran_hint or fran_hint in hf):
                return dict(ch)
    hits.sort(key=lambda c: 0 if c.get("fidelity") == "high" else 1)
    return dict(hits[0])


def format_character_prompt(
    ch: Dict[str, Any],
    base_model: str = "krea2",
    include_outfit: bool = True,
) -> str:
    """
    Build a high-fidelity character prompt string adapted to the active base model:
      - Krea 2 / Flux / Z-Image / All / Custom: rich natural-language identity anchor (+ optional canonical outfit)
      - NAI: Danbooru character tag (+ concise visual cue)
      - Illustrious / NoobAI / Pony / SDXL / MOSS: Danbooru tag + compact identity cue
    """
    bid = str(base_model or "krea2").strip().lower()
    if bid in ("nai", "novelai", "nai (novelai v4/v4.5)"):
        return str(ch.get("danbooru_tag") or ch.get("name_en") or "").strip()

    if bid in ("illustrious", "noobai", "pony", "sdxl", "sdxl 1.0", "sd15", "sd 1.5", "moss", "moss-image"):
        parts = [str(ch.get("danbooru_tag") or "").strip(), str(ch.get("hair_eye_lock") or "").strip()]
        if include_outfit and ch.get("canonical_outfit"):
            parts.append(str(ch["canonical_outfit"]).strip())
        return ", ".join(p for p in parts if p)

    # Krea 2 / Flux / Z-Image / All / Custom -> full natural-language high-fidelity identity anchor
    anchor = str(ch.get("identity_anchor") or "").strip()
    outfit = str(ch.get("canonical_outfit") or "").strip() if include_outfit else ""
    if anchor and outfit:
        return f"{anchor}; wearing {outfit}"
    return anchor


_MAJOR_GROUPS = {
    "VOCALOID": "VOCALOID",
    "Vsinger": "VOCALOID",
    "原神": "原神",
    "崩坏：星穹铁道": "崩坏：星穹铁道",
    "鸣潮": "鸣潮",
    "绝区零": "绝区零",
    "明日方舟": "明日方舟",
    "蔚蓝档案": "蔚蓝档案",
    "Fate": "Fate",
}


def list_builtin_characters_for_ui() -> Dict[str, Any]:
    """Return grouped summary of built-in high-fidelity & medium-fidelity characters for the sidebar picker."""
    franchises: List[str] = []
    items: List[Dict[str, Any]] = []
    high_count = 0
    medium_count = 0
    for ch in BUILTIN_NATIVE_CHARACTERS:
        fz = ch["franchise_zh"]
        grp = _MAJOR_GROUPS.get(fz, "经典日漫 / 游戏")
        if grp not in franchises:
            franchises.append(grp)
        fid = ch.get("fidelity", "high")
        if fid == "medium":
            medium_count += 1
        else:
            high_count += 1
        items.append({
            "id": ch["id"],
            "name_zh": ch["name_zh"],
            "name_en": ch["name_en"],
            "franchise_zh": fz,
            "franchise_en": ch["franchise_en"],
            "group": grp,
            "fidelity": fid,
            "fidelity_label": ch.get("fidelity_label") or FIDELITY_LABELS_ZH.get(fid, "高度还原"),
            "danbooru_tag": ch["danbooru_tag"],
            "hair_eye_lock": ch["hair_eye_lock"],
            "identity_anchor": ch["identity_anchor"],
            "canonical_outfit": ch["canonical_outfit"],
            "aliases": ch["aliases"],
        })
    return {
        "total": len(items),
        "high_count": high_count,
        "medium_count": medium_count,
        "franchises": franchises,
        "items": items,
    }
