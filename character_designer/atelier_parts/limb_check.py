"""アタリで、元の絵の腕と脚の骨の長さの食い違いを見つけ、直す所の囲みを作る。

体の点（17 点）から、上腕と前腕、太ももとすねの長さの比を出す。比が外れ（atelier/person/sanity.py の bone_off）、長い方の骨が
胴と反対側の腕・脚に比べてもあり得ない長さの所は、長すぎるか、別の腕をまたいで描かれている。線になってからでは直せないので、色の絵の間に見つける。
手前や奥へ向いた骨は、正しい絵でも短く写る。比だけで決めると、鞄の持ち手を握った正しい腕（比 0.19）を描き直し、肩とマフラーがにじんだ。
"""
import math

from atelier.person.sanity import ARM_CHAINS, LEG_CHAINS, bone_off, bone_ratio

WORDS = {"腕": "one natural arm, correct arm anatomy, elbow, same clothes", "脚": "one natural leg, correct leg anatomy, knee, same clothes"}
BAND = 0.32   # 描き直す帯の幅の半分（骨 1 本の平均の長さの倍。袖・ズボンの幅を含む。私の推測）
LONGEST = {"腕": 0.9, "脚": 1.5}   # 骨 1 本が、胴（肩から腰）のこの倍を超えたらあり得ない。本物の模型の正しい絵 3 枚では、腕 0.55・脚 0.94 まで（余裕は私の推測）
TWICE = 1.5   # 反対側の腕・脚の一番長い骨の、この倍を超えたらあり得ない（前かがみで胴が短く写った絵を崩れとみないため。私の推測）
KEEP = 0.25   # 付け根（肩・腰）が動いてよい距離（骨 1 本の平均の長さの倍。私の推測）


def _length(a, b) -> float:
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5


def _too_long(points, chain, part) -> bool:
    """長い方の骨が、胴と反対側の腕・脚に比べて、人の体であり得ない長さか。胴が読めなければ決めない"""
    def bones(names):
        return [_length(points[a], points[b]) for a, b in zip(names, names[1:]) if a in points and b in points]
    side, other = ("left", "right") if chain[0].startswith("left") else ("right", "left")
    longest = max(bones(chain))
    torso = max(bones((f"{side}_shoulder", f"{side}_hip")) + bones((f"{other}_shoulder", f"{other}_hip")), default=math.inf)
    across = max(bones([k.replace(side, other) for k in chain]), default=0.0)
    return longest > LONGEST[part] * torso and longest > TWICE * across


def broken(points: dict) -> list:
    """骨の長さの比が外れ、長い方の骨があり得ない長さの腕・脚。1 つは {"name", "chain", "path", "bone", "why", "words"}（path は付け根・関節・先の点）"""
    out = []
    for part, chains, bones in (("腕", ARM_CHAINS, "前腕と上腕"), ("脚", LEG_CHAINS, "すねと太もも")):
        for chain in chains:
            ratio = bone_ratio(points, chain)
            if bone_off(ratio) and _too_long(points, chain, part):
                path = [tuple(map(float, points[k][:2])) for k in chain]
                out.append({"name": ("左" if chain[0].startswith("left") else "右") + part, "chain": chain, "path": path,
                            "bone": (_length(path[0], path[1]) + _length(path[1], path[2])) / 2,
                            "why": f"{bones}の長さの比が {ratio}", "words": WORDS[part]})
    return out


def mask(size, limb):
    """描き直す所: 骨に沿った帯（L の絵）。枠の四角にすると、胴や背景まで描き直して物が変わる"""
    from PIL import Image, ImageDraw
    out = Image.new("L", size, 0)
    draw = ImageDraw.Draw(out)
    half = max(2.0, BAND * limb["bone"])
    draw.line(limb["path"], fill=255, width=max(1, round(2 * half)))
    for x, y in limb["path"]:
        draw.ellipse((x - half, y - half, x + half, y + half), fill=255)
    return out


def settled(limb, before: dict, after: dict) -> bool:
    """直した絵で、この腕・脚の骨の比が合い、付け根が動かず、ほかの腕・脚が新しく外れていないか。点が読めなければ直ったと数えない"""
    if not all(k in after for k in limb["chain"]):
        return False
    if _length(after[limb["chain"][0]], limb["path"][0]) > max(2.0, KEEP * limb["bone"]):
        return False
    return {b["name"] for b in broken(after)} <= {b["name"] for b in broken(before)} - {limb["name"]}
