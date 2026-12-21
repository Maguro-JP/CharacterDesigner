"""Original eye design catalog; normalized Bézier coordinates."""
def _eye(key, label, left, right, top, bottom):
    return dict(id=key, label=label, upper=(*left, *top, *right), lower=(*right, *bottom, *left))


SHAPES = (
    _eye("almond","アーモンド",(.06,.52),(.94,.48),(.31,.03,.72,.06),(.70,.86,.29,.89)),
    _eye("wide_round","ぱっちり丸目",(.07,.53),(.93,.52),(.21,.00,.73,.01),(.77,.98,.24,.98)),
    _eye("slender","細い切れ長",(.03,.54),(.97,.46),(.35,.23,.72,.25),(.75,.66,.27,.72)),
    _eye("upturned","つり目",(.05,.65),(.96,.28),(.29,.12,.74,.03),(.77,.66,.34,.98)),
    _eye("downturned","たれ目",(.05,.40),(.95,.66),(.27,.05,.76,.08),(.75,.99,.26,.83)),
    _eye("tall","縦長",(.16,.51),(.84,.51),(.27,.01,.74,.02),(.73,.98,.26,.97)),
    _eye("soft_flat","眠たげ",(.07,.48),(.93,.55),(.29,.24,.67,.27),(.67,.88,.31,.86)),
    _eye("sharp_corner","目尻シャープ",(.06,.57),(.96,.39),(.38,.08,.70,.18),(.65,.70,.27,.91)),
    _eye("flat_bottom","下まぶた水平",(.07,.66),(.93,.66),(.29,.02,.76,.08),(.78,.75,.28,.77)),
    _eye("arch_low","上まぶたなだらか",(.07,.46),(.93,.46),(.28,.29,.70,.28),(.76,.99,.24,.99)),
    _eye("inner_peak","目頭寄りアーチ",(.06,.57),(.94,.57),(.12,.04,.53,.00),(.72,.86,.29,.92)),
    _eye("outer_peak","目尻寄りアーチ",(.06,.57),(.94,.57),(.47,.00,.88,.04),(.70,.92,.28,.86)),
    _eye("narrow_round","小さな丸目",(.18,.52),(.82,.52),(.29,.16,.71,.16),(.71,.87,.29,.87)),
    _eye("soft_square","角丸スクエア",(.06,.51),(.94,.51),(.08,.07,.92,.07),(.91,.91,.08,.91)),
    _eye("heavy_lid","まぶた重め",(.06,.62),(.94,.52),(.39,.27,.73,.25),(.73,.85,.26,.89)),
    _eye("angular","吊り角のある横長",(.03,.64),(.97,.34),(.38,.30,.88,.18),(.79,.61,.31,.73)),
)

COLORS = tuple(dict(id=key,label=label,color=color) for key,label,color in (
    ("jet","墨色","#26232E"),("ash","灰色","#787F8C"),("silver","銀色","#B8C8D6"),("white","乳白","#EEE6DB"),
    ("umber","焦げ茶","#513324"),("chestnut","栗色","#865339"),("honey","蜂蜜色","#C68A35"),("gold","金色","#E0B04E"),
    ("amber","琥珀色","#DB7536"),("olive","オリーブ","#84913F"),("moss","苔緑","#56744B"),("emerald","翡翠色","#279A70"),
    ("mint","ミント","#85D3B1"),("teal","青緑","#267983"),("ice","氷青","#93D5EC"),("sky","空色","#588DC9"),
    ("sapphire","瑠璃色","#354FA7"),("navy","紺色","#303C69"),("lilac","藤色","#AE91CB"),("violet","紫","#7650AB"),
    ("pink","桜色","#E59BAE"),("crimson","紅色","#AE3D55"),("coral","珊瑚色","#E57972"),("copper","赤銅色","#A85E47"),
))


def _labels(rows):
    return tuple(dict(id=key,label=label) for key,label in rows)


PATTERNS = _labels((("plain","無地"),("radial","放射筋"),("double_ring","二重リング"),("halo","外周ハロー"),
    ("starburst","星芒"),("freckles","斑点"),("petals","花弁"),("chevrons","山形紋"),("marble","大理石うねり"),
    ("spiral","渦巻き"),("diamond","ひし形格子"),("crescent_flecks","三日月の粒")))
PUPILS = _labels((("round","丸"),("oval","縦楕円"),("slit","縦スリット"),("horizontal","横長"),
    ("diamond","ひし形"),("star","星"),("heart","ハート"),("none","なし")))
HIGHLIGHTS = _labels((("none","なし"),("single","大きな一点"),("double","大小二点"),("catchlight","長方形の反射"),
    ("crescent","三日月の反射"),("sparkle","十字の反射")))

PRESETS = tuple(dict(zip(("id","label","shape","color","pattern","pupil","highlight"),row)) for row in (
    ("classic_brown","自然な茶目","almond","chestnut","radial","round","double"),
    ("quiet_gray","静かな灰目","slender","ash","halo","oval","single"),
    ("sunny_honey","陽だまりの蜂蜜","wide_round","honey","freckles","round","double"),
    ("sea_glass","海辺のガラス","downturned","teal","marble","round","catchlight"),
    ("frost_window","霜の窓","tall","ice","diamond","oval","catchlight"),
    ("night_ink","夜の墨","heavy_lid","jet","plain","round","none"),
    ("young_leaf","若葉","narrow_round","mint","petals","round","single"),
    ("forest_guard","森の番人","upturned","moss","chevrons","horizontal","crescent"),
    ("moon_halo","月暈","soft_flat","silver","halo","round","crescent"),
    ("spring_festival","春祭り","arch_low","pink","petals","heart","sparkle"),
    ("winter_harbor","冬の港","sharp_corner","navy","double_ring","oval","catchlight"),
    ("evening_sky","夕空","outer_peak","lilac","crescent_flecks","round","crescent"),
    ("amber_cat","琥珀の猫目","angular","amber","radial","slit","single"),
    ("ruby_guard","紅玉の番人","upturned","crimson","starburst","diamond","sparkle"),
    ("polar_star","北極星","tall","sapphire","starburst","star","sparkle"),
    ("copper_gear","赤銅の歯車","soft_square","copper","double_ring","diamond","catchlight"),
    ("moss_spore","苔の胞子","flat_bottom","olive","freckles","horizontal","none"),
    ("lotus_pool","蓮池","inner_peak","emerald","petals","oval","double"),
    ("violet_vortex","紫の渦","outer_peak","violet","spiral","round","single"),
    ("coral_tide","珊瑚の潮","downturned","coral","marble","oval","crescent"),
    ("gold_sigil","金の印章","sharp_corner","gold","diamond","diamond","sparkle"),
    ("porcelain","白磁","soft_square","white","plain","none","catchlight"),
    ("blue_breeze","青い風","flat_bottom","sky","chevrons","horizontal","single"),
    ("warm_umber","暖炉の茶色","heavy_lid","umber","crescent_flecks","round","double"),
))
