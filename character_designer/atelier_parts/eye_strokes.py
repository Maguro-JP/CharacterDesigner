"""目を、絵師が描く順と線の形で描くための、目の位置と形の見当（元絵から測る）と、目の線・目の塗りの順。

前の線画と清書は、目の所も他の線と同じく、なぞった道を同じ太さの段（細部）で「上の端から」引いた。上まぶたと下まぶたが
同じ細い線になり、まつ毛の束も無く、目が描き込まれていない顔に見えた。塗りは色を広い順に塗るので、瞳の暗い所・瞳孔・
光の順が広さで決まり、ハイライトが瞳の下塗りより先に塗られることもあった。
人は、線画で上まぶたを太く引いてまつ毛を束で入れ、下まぶたは細く引く。塗りは 白目 → 瞳の下塗り → 瞳の縁と上の暗い所 →
瞳孔 → 下の光 の順で、ハイライトは最後に線画より上に置く（CLIP STUDIO 講座 149339、
docs/knowledge/tech/2026-12-12-human-like-drawing.md）。

目が読めない絵（顔の肌の中に、対になる目の穴が見つからない絵）では None を返し、呼ぶ側は前と同じ描き方のままにする。
"""
from __future__ import annotations

import hashlib
import math


WORK_SIDE = 900        # 目を探す大きさ（長い辺）。全身の絵でも目が数画素に潰れない大きさ（私の推測）
FULL_SIDE = 2000       # 900 で目の対が見つからない絵を、前の決まり（_skin）で探し直す大きさ（長い辺）。模型の絵（832×1216）を 900 に縮めると、
                       # 目が 20 画素ほどの塊になり、目の穴がまぶたの線で閉じずに読めなかった（library/feedback/body ほか 47 枚で、
                       # 読めた目は 12 組から 22 組。前に読めた 12 組は同じ）。これより大きい絵（4K）は、縮めずに読んでも読める目が増えず、
                       # 時間だけが 3 倍になったので、ここで止める
FACE_LEAST = 0.0015    # 肌の塊とみる広さの下限（測る大きさの絵の広さの倍。私の推測）
EYE_LEAST = 12         # 目の穴とみる画素の数の下限（測る大きさで。私の推測）
DARK = 95              # これより暗い画素（明るさ 0〜255）を、まぶたの線・まつ毛・瞳孔の暗い所とみる（私の推測）
DARK_SHARE = 0.10      # 目の穴の中で暗い画素がこの割合より少ない穴は、目でない（私の推測）
SCLERA_LUM = 165       # 白目とみる明るさの下限（私の推測）
SCLERA_SAT = 0.22      # 白目とみる彩度（0〜1）の上限（私の推測）
SHINE_LUM = 228        # ハイライトとみる明るさの下限（私の推測）
SHINE_LEAST = 0.01     # ハイライトの線を引く粒の広さの下限（瞳の楕円の広さの倍。これより小さな粒は jpg のむら。私の推測）
SHINE_MOST = 0.35      # ハイライトとみる広さの上限（瞳の楕円の広さの倍。これより広い白は白目。私の推測）
SHINE_IN = 1.0         # ハイライトの粒は、瞳の楕円（中心からの距離の倍）の内に収まる（はみ出す白は白目。私の推測）
SHINE_WIDTH = 0.8      # ハイライトの線の太さ（瞳の線の太さの倍。私の推測）
INSIDE_FINE = 4        # 瞳の中を測るとき、1 画素を割る数。全身の絵の光は 2〜4 画素しかなく、画素のままでは縁が角張る（私の推測）
SPARK_GAIN = 90        # 小さな光とみる、周りの瞳との明るさの差の下限。にじんだ光は SHINE_LUM まで明るくならない（目 34 個を拡大して決めた）
SPARK_LEAST = 2.8      # 小さな光の短い方の幅の下限（画素）。2.9 画素以上は輪に見え、2.5 画素以下は中が 1 画素しか空かず、点の汚れに見えた（線画 7 枚を拡大して見た）
SPARK_ODD, SPARK_EVEN = 3.0, 4.0   # 輪の短い幅がこれより狭いと、置く所しだいで中が埋まる。順に、中心を画素の真ん中・画素の境へ寄せると必ず空く（同じく見た）
SPARK_MOST = 0.2       # 小さな光の広さの上限（瞳の楕円の広さの倍。私の推測）
SPARK_SOLID, SPARK_LONG = 0.85, 2.6   # 小さな光の形（くぼみの無さの下限と、縦横の比の上限）。崩れた形は瞳の色の境（同じ目で決めた）
SPARK_COUNT = 2        # 瞳 1 つに足す小さな光の数の上限（私の推測）
SPARK_NEXT = 0.7       # 2 つ目の光とみる明るさの差の下限（一番はっきりした光の倍）。弱い照り返しまで輪にすると、瞳孔の横に細かい線が詰まった
PUPIL_LEAST = 3.0      # 瞳孔の横の半径の下限（画素）。これより小さいと、縁の線と中が見分けられない
PUPIL_STEP = 8.0       # 瞳孔の縁とみる、外と内の明るさの差の下限（私の推測）
PUPIL_MOST = 0.44      # 瞳孔の横の半径の上限（瞳の半径の倍）。写真に近い暗い瞳では、瞳のほとんどを囲む丸を瞳孔と読んだ（同じ目で決めた）
PUPIL_SEEN = 0.8       # 瞳孔の縁の続く割合の下限。横と下は全部続くこと（上は瞳の上の暗い所に溶ける。同じ目で決めた）
PUPIL_CLEAR = 20.0     # 瞳孔の縁の明るさの差の中央値の下限（同じ目で決めた）
PUPIL_APART = (0.19, 0.31)   # 左右の瞳の中での瞳孔の位置の差の上限（瞳の半径の倍、横と縦）。両目は同じ向きを見る（私の推測）
PUPIL_WIDTH = 0.55     # 瞳孔の線の太さ（瞳の線の太さの倍。私の推測）
FINE_LEAST = 0.8       # 瞳の中の線の太さの下限（画素）。1 画素の線になる（同じく輪を引いて見た）
SPARK_THIN = 0.25      # 小さな光の線の太さの上限（輪の短い幅の倍）。瞳の線と同じ太さで囲むと中が埋まる（私の推測）
SHADE_IRIS = (4.5, 12.0)   # 瞳の横の半径がこの範囲（画素）の目は、中の暗い所（瞳孔と、上まぶたの影）を輪にせず塗る。瞳孔の半径は瞳の 1/4〜1/3（私の推測）で、
                       # 12 より小さい瞳では PUPIL_LEAST を切り、縁と光を線で囲むと中が線で埋まる。
                       # 4.5 より小さい瞳（3.7 の絵で見た）は、塗ると光が残らず、まぶたの線とつながった塊になる
SHADE_GAP = 60.0       # 塗る暗い所と、残す明るい所の明るさの中央値の差の下限。これより近い瞳は、一様な色のむらとみて塗らない（私の推測）
SHADE_SHARE = (0.08, 0.8)   # 塗る暗い所の、瞳の見える所に占める割合の範囲。外れる瞳は中が読めていない（私の推測）
SHADE_WIDTH = 1.2      # 暗い所を塗る線の太さの上限（画素。私の推測）
SHADE_SPARK = 50.0     # 暗い所の中の光とみる、周りの瞳との明るさの差の下限。輪で囲むときの SPARK_GAIN より弱い、にじんだ 1 画素の光も抜く（私の推測）
SHADE_PAIR = 0.7       # 左右の瞳の横の半径の比の下限。これより違う目は、片方の瞳を読み違えている（私の推測）
SHADE_LIGHT = 3.0      # 暗い所の中に残す光の幅の下限（画素）。元の絵の 1 画素の光は、このくらい空けないと線画で灰色に沈む（私の推測）
INSIDE_ROOM = 0.7      # 瞳の中の線と、まぶた・瞳の線の間に残す白い所の下限（画素）。残らない線は引かない（くっついて太い塊になる。私の推測）
ASPECT = (0.75, 5.0)   # 目の穴の幅÷高さの範囲（私の推測）
PAIR_DY = 0.7          # 2 つの目の高さの差の上限（目の高さの倍。私の推測）
PAIR_GAP = (0.5, 4.5)  # 2 つの目の間（中心の横の距離から幅の平均を引いた物）の範囲（幅の平均の倍。私の推測）
PAIR_AREA = 3.5        # 2 つの目の広さの比の上限（私の推測）
SEAL = 0.02           # 目の穴を顔の外から閉じる幅（肌の塊の幅の倍）。細い髪の筋の幅（私の推測）
SKIN_NEAR = 12.0       # 肌の色味からこの差（Lab の a・b）の内を肌とみる（私の推測）
FACE_TOP = 0.42        # 目の穴は肌の塊の高さの上からこの割合の内にある（私の推測）
CORE_SHARE = 0.15      # 顔とみる肌の塊の中で、はっきり肌の色の画素の割合の下限（私の推測）
TOP_DARK = 0.3         # 目の穴の上の 3.5 割の行で、暗い画素の割合の下限（まぶたの線とまつ毛。私の推測）
SKIN_SAT = 0.07        # これより彩度の低い画素（白目・白い服）は肌とみない（私の推測）
# 白い肌の顔の読み方（_pale_skin）。前の決まりで目の対が見つからない絵だけに使う（前に読めていた絵の読み方は変えない）
SKIN_SAT_SHARE = 0.75  # 色の無い画素の境を、肌の芯の彩度の中央値のこの倍にする（私の推測）
SKIN_SAT_MOST = 0.6    # これより彩度の強い画素（赤いマフラー 0.8 など）は肌の芯に数えない（私の推測）
PALE_LUM = 200         # 白っぽい肌とみる明るさの下限（私の推測）
PALE_WARM = 16         # 白っぽい肌とみる r − b の下限。剣士の顔は 21〜24、白っぽい灰の兜は 13（私の推測）
SKIN_SAT_FLOOR = 0.05  # 白っぽい肌とみる彩度の下限（白い背景・白い服は 0〜0.04。私の推測）
PALE_FACE_TOP = 0.5    # 白い肌の読み方での FACE_TOP。マフラーで口元から下が隠れた顔は、肌の塊が短く目が下寄りになる（剣士で 0.43。私の推測）
PALE_SEAL = 0.04       # 白い肌の読み方での SEAL。剣士の目尻は横の髪の束に 3〜5 画素の隙でつながり、0.02 では目が穴にならなかった（私の推測）
PALE_FACE_SHARE = 0.4  # 白い肌の顔とみる、肌の塊の中の白っぽい肌の画素の割合の下限（剣士 0.82、白い紙 0.89 は次で落とす。私の推測）
PALE_STRICT_SHARE = 0.1  # 同じく、はっきり肌の色の画素（影の側の肌）の割合の下限（剣士 0.12、クリーム色の紙 0〜0.04。私の推測）
PALE_BETWEEN = 0.7     # 2 つの目の間の帯のうち、肌の画素の割合の下限（顔 0.99〜1.0、口の両端・模様 0.2〜0.5。私の推測）
PALE_FIT = 0.6         # 白い肌の読み方の目を線画・清書の目の形の線に替える、手本の縁に合う割合の下限。剣士の正面 0.42・0.47、
#                      library の白い肌の顔 0.54〜1.0（私の推測）
EDGE_NEAR = 2          # 手本の縁に合うとみる距離（画素。tests/test_face_lines と同じ）
PALE_SIDE = 2000       # 白い肌の読み方で、全身の縦長の絵の目を探す大きさ（長い辺）。900 では目が 18 画素ほどになり、
                       # まぶたの線が 2 画素に潰れて目の穴が閉じなかった（剣士の設定画の正面の人物。私の推測）
IRIS_DIM = 0.9         # 白い肌の読み方の目で、穴の外の肌の明るさのこの倍より暗い所を目に足す（剣士の瞳の明るい所 191、肌 240。私の推測）
LOWER_FIT = 0.12       # 下まぶたを曲線に合わせるとき、曲線からこれ（目の高さの倍）より離れた点は外れとみる（私の推測）
LID_THIN = 0.12       # 瞳が上まぶたの線と続いて暗い目で、上まぶたの線とみる太さ（目の高さの倍。私の推測）
IRIS_LEAST = 0.05     # 瞳とみる所が目の穴の広さのこの割合より狭ければ、上まぶたの線を外さずに探し直す（私の推測）
RIM = 0.12             # 瞳を探すとき、目の穴の縁から内へ離す幅（目の高さの倍。私の推測）
LASH_LEAST = 4.0       # これより短く（画素）なるまつ毛は引かない。小さな目で 2 画素のまつ毛を引くと、線画に点が残った
                       # （Plus の anime-ideal-female の 512 画素で 2 つ。私の推測）
LID_DIP = 1.5         # 上まぶたの点のうち、窓の中央値より下へこれ（画素）より外れた点は隙間の谷とみて中央値へ戻す（私の推測）
EYE_DETAIL = 10.0      # 目の高さがこれより低い（画素）小さな目は、上まぶたとまつ毛だけを引く。下まぶたと瞳の線は上まぶたから
                       # 2〜4 画素の内を並び、同じ所を 2 本で引いた線になった（384 画素の全身の絵で 6 本。私の推測）
CUT_LEAST = 0.02       # 目の囲みで切った道の残りが、この割合（短い辺）より短ければ捨てる（目尻に浮く切れ端になる。私の推測）
TAIL_LEAST = 0.25      # 点の周りから探した目で、囲みの外に残す線の長さの下限（目の幅の倍。目尻と二重の線を残す。私の推測）
OVER_LID = 0.11          # 上まぶたの弧からこれ（目の幅の倍）より上の線は、目の線でなく眉や前髪とみる（私の推測）
EYE_SHARE = 0.6        # 道の点のこの割合より多くが目の所（少し広げた）にある線を、目の線とみる（私の推測）

# 塗りの順の役目（小さいほど先に塗る）
SCLERA, IRIS, IRIS_DARK, PUPIL, IRIS_LIGHT, SHINE = range(6)
ROLE_NAMES = {SCLERA: "白目", IRIS: "瞳の下塗り", IRIS_DARK: "瞳の縁と上の暗い所", PUPIL: "瞳孔", IRIS_LIGHT: "下の光", SHINE: "ハイライト"}

_CACHE: dict = {}


def _key(rgb) -> str:
    import numpy as np
    a = np.ascontiguousarray(rgb)
    return hashlib.md5(a[::7, ::7].tobytes() + str(a.shape).encode()).hexdigest()


def _lum_sat(rgb):
    import numpy as np
    a = rgb.astype(np.float32)
    lum = 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]
    mx, mn = a.max(-1), a.min(-1)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1.0), 0.0)
    return lum, sat


def _pale(rgb, sat, lum):
    """白っぽい肌の画素。明るく（PALE_LUM 以上）、赤みが青みより少しだけ強い（r ≧ g ≧ b、r − b が PALE_WARM 以上）所。
    はっきり肌の色の決まり（hair_strokes._skin、r − b ≧ 25）は、白い肌（剣士の顔 254・238・231、r − b は 21〜24）を 1 画素も拾わなかった"""
    r, g, b = (rgb[..., k].astype(int) for k in range(3))
    return (lum >= PALE_LUM) & (r >= g) & (g >= b) & (r - b >= PALE_WARM) & (sat >= SKIN_SAT_FLOOR) & (sat <= SKIN_SAT_MOST)


def _core(rgb):
    """はっきり肌の色の画素（hair_strokes._skin から彩度の強すぎる画素を外した所）と白っぽい肌の画素（_pale）"""
    from atelier.person.hair_strokes import _skin as strict
    lum, sat = _lum_sat(rgb)
    return (strict(rgb) & (sat <= SKIN_SAT_MOST)) | _pale(rgb, sat, lum)


def _skin(rgb):
    """肌の画素。はっきり肌の色の画素（hair_strokes._skin）の色味（Lab の a・b の中央値）を肌の色味とし、色味が SKIN_NEAR の内で、
    白目のような色の無い画素（彩度 SKIN_SAT 未満）でない所を肌とみる。明るさは見ない（アニメの顔は光の側が白く飛び、影の側が
    暗く沈むので、明るさまで比べると顔が半分に割れた）"""
    import numpy as np
    from skimage import color
    from atelier.person.hair_strokes import _skin as strict
    core = strict(rgb)
    if core.sum() < 30:
        return core
    lab = color.rgb2lab(rgb.astype(np.float32) / 255.0)
    tone = np.median(lab[core][:, 1:], axis=0)
    _, sat = _lum_sat(rgb)
    near = np.linalg.norm(lab[..., 1:] - tone, axis=2) < SKIN_NEAR
    return core | (near & (sat >= SKIN_SAT) & (lab[..., 0] > 25))


def _pale_skin(rgb):
    """白い肌も読む肌の画素。_skin は、白い肌（剣士の顔 254・238・231。r − b が 21〜24、彩度 0.08〜0.09）の顔を読めなかった。
    はっきり肌の色の決まり（r − b ≧ 25）に顔の画素が 1 つも入らず、肌の色味の芯が赤いマフラーになり、顔の色味が遠いと出た。
    芯は、はっきり肌の色の画素から彩度の強すぎる画素（赤いマフラーなど）を外した所と、白っぽい肌の画素（_pale）にする。
    色の無い画素の境（彩度）は、芯の彩度の中央値の SKIN_SAT_SHARE 倍にし、SKIN_SAT より上げない（白い肌の顔では 0.07 の境で
    頬と目の周りの画素が落ちた）"""
    import numpy as np
    from skimage import color
    _, sat = _lum_sat(rgb)
    core = _core(rgb)
    if core.sum() < 30:
        return core
    lab = color.rgb2lab(rgb.astype(np.float32) / 255.0)
    tone = np.median(lab[core][:, 1:], axis=0)
    least = min(SKIN_SAT, SKIN_SAT_SHARE * float(np.median(sat[core])))
    near = np.linalg.norm(lab[..., 1:] - tone, axis=2) < SKIN_NEAR
    return core | (near & (sat >= least) & (lab[..., 0] > 25))


def _pale_face(small, comp, sl, lum, sat):
    """白い肌の読み方で、肌の塊が白い肌の顔らしいか。白っぽい肌の画素（_pale）が PALE_FACE_SHARE より多く、はっきり肌の色の画素
    （影の側の肌）も PALE_STRICT_SHARE より多く、絵の縁に 3 辺より多く触れない（クリーム色の紙・背景は、はっきり肌の色が無く、
    絵の縁に広がる）。前の決まりで読めなかった library の 70 枚の目を見て決めた（白い肌でない顔は、前の決まりのまま読まない）"""
    from atelier.person.hair_strokes import _skin as strict
    h, w = comp.shape
    c = comp[sl]
    if float(_pale(small[sl], sat[sl], lum[sl])[c].mean()) < PALE_FACE_SHARE:
        return False
    if float(strict(small[sl])[c].mean()) < PALE_STRICT_SHARE:
        return False
    touches = (sl[0].start == 0) + (sl[1].start == 0) + (sl[0].stop == h) + (sl[1].stop == w)
    return touches <= 2


def find(image, labels=None):
    """元絵（PIL か RGB の配列）から、目の見当の並び（左から。対になる 2 つ）を返す。読めなければ None。
    目は dict: box（x0, y0, x1, y1。元絵の画素）、mask（box の中の目の穴の真偽の配列）、upper（上まぶたの点の列、目頭から目尻へ）、
    lower（下まぶたの点の列、目尻から目頭へ）、iris（cx, cy, rx, ry）、pupil（x, y）、width、height"""
    import numpy as np
    from PIL import Image
    if isinstance(image, Image.Image):
        rgb = np.asarray(image.convert("RGB"))
    else:
        rgb = np.asarray(image)[..., :3]
    k = _key(rgb)
    if k in _CACHE:
        return _CACHE[k]
    try:
        eyes = _find(rgb, labels)
    except (ValueError, IndexError, MemoryError):
        eyes = None
    if len(_CACHE) > 8:
        _CACHE.clear()
    _CACHE[k] = eyes
    return eyes


def _find_holes(small, skin, strict, lum, sat, face_top=FACE_TOP, seal_share=SEAL, pale=False):
    """顔の肌の塊の中の穴（白目・瞳・まぶたの線）から、対になる 2 つを探す。返すのは左から 2 つの候補（測る大きさの囲みと穴の形）か None。
    pale（白い肌の読み方）では、白い肌の顔らしい塊（_pale_face）と、2 つの目の間が肌の対（PALE_BETWEEN）だけを採る"""
    import numpy as np
    from scipy import ndimage
    h, w = small.shape[:2]
    skin = ndimage.binary_opening(skin, iterations=1)
    parts, n = ndimage.label(skin)
    if not n:
        return None
    sizes = ndimage.sum(np.ones_like(parts), parts, index=np.arange(1, n + 1))
    best = None
    for idx in np.argsort(-sizes)[:4]:
        if sizes[idx] < FACE_LEAST * h * w:
            break
        comp = parts == idx + 1
        sl = ndimage.find_objects(comp.astype(np.int32))[0]
        if strict is not None and strict[sl][comp[sl]].mean() < CORE_SHARE:
            continue   # はっきり肌の色の画素の少ない塊（肌に近い色の服・背景）は顔とみない
        if pale and not _pale_face(small, comp, sl, lum, sat):
            continue
        c = comp[sl]
        # 髪の筋が目の上を横切ると、目の穴が顔の外へつながって穴にならなかった。細い筋だけを閉じてから穴を埋める
        seal = max(1, int(round(seal_share * c.shape[1])))
        c_pad = np.pad(c, seal + 1)
        closed = ndimage.binary_closing(c_pad, iterations=seal)[seal + 1:-seal - 1, seal + 1:-seal - 1]
        holes = ndimage.binary_fill_holes(closed | c) & ~c
        hl, hn = ndimage.label(holes)
        cands = []
        for j, hs in enumerate(ndimage.find_objects(hl), start=1):
            m = hl[hs] == j
            area = int(m.sum())
            if area < EYE_LEAST:
                continue
            bh, bw = m.shape
            if not (ASPECT[0] <= bw / bh <= ASPECT[1]) or bw > 0.5 * c.shape[1]:
                continue
            y0, x0 = sl[0].start + hs[0].start, sl[1].start + hs[1].start
            if y0 + bh / 2 - sl[0].start > face_top * c.shape[0]:
                continue   # 目は人物の肌の上の方にある（手をポケットに入れた所の穴を目と読んだ）
            L = lum[y0:y0 + bh, x0:x0 + bw][m]
            S = sat[y0:y0 + bh, x0:x0 + bw][m]
            dark = float((L < DARK).mean())
            light = float(((L >= SCLERA_LUM) & (S <= SCLERA_SAT)).mean())
            if dark < DARK_SHARE or light <= 0.0:
                continue
            # 目の穴は上の端にまぶたの線（暗い画素）がある。上の端に暗い画素の無い穴（服の模様、口の中）は目でない
            top = m[:max(1, int(round(bh * 0.35)))]
            Lt = lum[y0:y0 + top.shape[0], x0:x0 + bw][top]
            if not len(Lt) or float((Lt < DARK).mean()) < TOP_DARK:
                continue
            cands.append(dict(x0=x0, y0=y0, w=bw, h=bh, area=area, mask=m, cx=x0 + bw / 2, cy=y0 + bh / 2))
        for a_i in range(len(cands)):
            for b_i in range(a_i + 1, len(cands)):
                a, b = sorted((cands[a_i], cands[b_i]), key=lambda e: e["cx"])
                hh = max(a["h"], b["h"])
                ww = (a["w"] + b["w"]) / 2
                gap = (b["cx"] - a["cx"]) - ww
                ratio = max(a["area"], b["area"]) / min(a["area"], b["area"])
                if abs(a["cy"] - b["cy"]) > PAIR_DY * hh or not (PAIR_GAP[0] * ww <= gap <= PAIR_GAP[1] * ww) or ratio > PAIR_AREA:
                    continue
                if pale:
                    # 目の間（鼻の付け根）は肌。白い肌の読み方で、口の両端・動物の耳と目・模様の対を目と読んだ
                    rows = sorted((int(a["cy"]), int(b["cy"])))
                    band = skin[max(0, rows[0] - 2):rows[1] + 3, a["x0"] + a["w"]:b["x0"]]
                    if not band.size or band.mean() < PALE_BETWEEN:
                        continue
                score = (-(a["cy"] + b["cy"]) / 2, (a["area"] + b["area"]) / ratio)
                if best is None or score > best[0]:
                    best = (score, a, b)
    if best is None:
        return None
    return [dict(x0=e["x0"], y0=e["y0"], x1=e["x0"] + e["w"], y1=e["y0"] + e["h"], mask=e["mask"], cx=e["cx"]) for e in best[1:]]


def _find(rgb, labels):
    """目の対を探して形を測る（顔の肌の穴から。まぶたの線の暗い塊から探す形も試したが、library の 107 枚で、穴で読めなかった絵を 1 枚も足さず、
    ミミズクの羽の模様を目と読んだので入れていない）。
    前の決まり（_skin、長い辺 900）で対が見つからない絵だけ、白い肌も読む決まり（_pale_skin）で、900 と PALE_SIDE の大きさで探し直す。
    前に読めていた絵は、前と同じ読み方のまま"""
    import numpy as np
    from PIL import Image

    from atelier.person.hair_strokes import _skin as strict_skin
    H, W = rgb.shape[:2]
    # 900 で読めなかった絵は、最後に元の大きさに近い FULL_SIDE で、前の決まり（_skin）でも探す。900 で読めた絵は前と同じ読み方のまま
    tries = [(WORK_SIDE, False), (FULL_SIDE, False)] if labels is not None else \
        [(WORK_SIDE, False), (WORK_SIDE, True), (PALE_SIDE, True), (FULL_SIDE, False)]
    pair = None
    for side, pale in tries:
        f = min(1.0, side / max(H, W))
        if side > WORK_SIDE and f * max(H, W) <= WORK_SIDE:
            continue   # 900 より大きく探せない絵（元が小さい）は、同じ大きさで 2 度探さない
        if f < 1.0:
            small = np.asarray(Image.fromarray(np.ascontiguousarray(rgb)).resize(
                (max(8, round(W * f)), max(8, round(H * f))), Image.BILINEAR))
        else:
            small = rgb
        h, w = small.shape[:2]
        lum, sat = _lum_sat(small)
        if labels is not None:
            lab = np.asarray(Image.fromarray(np.asarray(labels, np.uint8)).resize((w, h), Image.NEAREST))
            pair = _find_holes(small, lab == 11, None, lum, sat)
        elif pale:
            pair = _find_holes(small, _pale_skin(small), _core(small), lum, sat, face_top=PALE_FACE_TOP, seal_share=PALE_SEAL, pale=True)
        else:
            pair = _find_holes(small, _skin(small), strict_skin(small), lum, sat)
        if pair is not None:
            break
    if pair is None:
        return None
    s = 1.0 / f
    face_cx = (pair[0]["cx"] + pair[1]["cx"]) / 2 * s
    out = []
    for e in pair:
        X0, Y0 = int(math.floor(e["x0"] * s)), int(math.floor(e["y0"] * s))
        X1, Y1 = min(W, int(math.ceil(e["x1"] * s))), min(H, int(math.ceil(e["y1"] * s)))
        m = np.asarray(Image.fromarray(e["mask"].astype(np.uint8) * 255).resize((X1 - X0, Y1 - Y0), Image.NEAREST)) > 0
        eye = _shape(rgb, (X0, Y0, X1, Y1), m, face_cx, pale=pale)
        if eye is None:
            return None
        eye["fits"] = (not pale) or _edge_fit(rgb, eye) >= PALE_FIT
        out.append(eye)
    return with_inside(rgb, out)


def _edge_fit(rgb, eye):
    """目の形（上まぶた・下まぶた・瞳の楕円）が、手本の強い縁（上位 10%、Canny）の EDGE_NEAR 画素の内を通る割合。
    広げた目の囲み（目の幅の 0.15）の中の縁で数える"""
    import numpy as np
    from scipy import ndimage
    from skimage import feature
    from atelier.ai import stroke_shapes as sh
    H, W = rgb.shape[:2]
    x0, y0, x1, y1 = eye["box"]
    pad = 0.15 * eye["width"]
    bx0, by0 = int(max(0, x0 - pad)), int(max(0, y0 - pad))
    bx1, by1 = int(min(W, x1 + pad)), int(min(H, y1 + pad))
    if bx1 - bx0 < 4 or by1 - by0 < 4:
        return 0.0
    g = rgb[by0:by1, bx0:bx1].astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
    edges = feature.canny(g, sigma=1.0, low_threshold=0.8, high_threshold=0.9, use_quantiles=True)
    if not edges.any():
        return 0.0
    cx, cy, rx, ry = eye["iris"]
    ring = [(cx + rx * math.cos(t * math.tau / 72), cy + ry * math.sin(t * math.tau / 72)) for t in range(73)]
    drawn = np.zeros(g.shape, bool)
    for seq in (eye["upper"], eye["lower"], ring):
        if len(seq) < 2:
            continue
        for x, y in sh.densify([tuple(q[:2]) for q in seq], 0.5):
            xi, yi = int(x) - bx0, int(y) - by0
            if 0 <= yi < g.shape[0] and 0 <= xi < g.shape[1]:
                drawn[yi, xi] = True
    if not drawn.any():
        return 0.0
    near = ndimage.distance_transform_edt(~drawn) <= EDGE_NEAR
    return float(near[edges].mean())


def for_ink(eyes):
    """線画・清書で目の形の線（strokes・replace・cut_paths）に替えてよい目だけを返す。白い肌の読み方で読んだ目は、
    目の形が手本の縁に合う（_edge_fit が PALE_FIT 以上）ときだけ替え、合わないときは None（手本をなぞった線のまま）にする。
    剣士の正面の目（合う割合 0.42・0.47）を形の線に替えると、目と眉の枠の一致が清書 0.932→0.746、線画 0.845→0.655 に下がった"""
    if not eyes or not all(e.get("fits", True) for e in eyes):
        return None
    return eyes


def _shape(rgb, box, m, face_cx, pale=False):
    """目の穴（元絵の大きさ）から、上まぶた・下まぶた・瞳・瞳孔を測る。
    pale（白い肌の読み方で見つけた目）では、肌と同じ色味の明るい瞳（剣士の薄い茶の瞳の下の方）が肌に数えられて穴から抜けるので、
    囲みの中で穴の外の肌より IRIS_DIM 倍より暗い所のうち、穴につながる所を穴に足してから測る（瞳が穴の上の暗い所だけになり、
    瞳の輪を上まぶたの所に小さく読み、下まぶたの線が瞳の下の端を上下した）"""
    import numpy as np
    from scipy import ndimage
    x0, y0, x1, y1 = box
    lum, sat = _lum_sat(rgb[y0:y1, x0:x1])
    bh, bw = m.shape
    if pale and (~m).any():
        dim = lum < IRIS_DIM * float(np.median(lum[~m]))
        parts, n = ndimage.label(dim | m)
        keep = np.unique(parts[m])
        m = m | (np.isin(parts, keep[keep > 0]) & dim)
        m = ndimage.binary_fill_holes(m)
    cols = [x for x in range(bw) if m[:, x].any()]
    if len(cols) < 3:
        return None
    upper, lower, lid, lid_thin = [], [], np.zeros_like(m), np.zeros_like(m)
    thin = max(2, int(round(LID_THIN * bh)))
    for x in cols:
        ys = np.nonzero(m[:, x])[0]
        dk = ys[lum[ys, x] < DARK]
        top = int(dk[0]) if len(dk) else int(ys[0])
        upper.append((x0 + x + 0.5, y0 + top + 0.5))
        lower.append((x0 + x + 0.5, y0 + ys[-1] + 0.5))
        # 上まぶたの線の太さ（上の端から続く暗い画素）。瞳の見当から外す
        run = top
        while run + 1 < bh and m[run + 1, x] and lum[run + 1, x] < DARK and run - top < max(2, bh // 3):
            run += 1
        lid[int(ys[0]):run + 1, x] = True
        lid_thin[int(ys[0]):min(run, top + thin) + 1, x] = True
    upper = _lid_without_lashes(upper)
    if pale:
        lower = _smooth_lower(lower, upper, bh)
    inner_left = (x0 + x1) / 2 > face_cx   # 右の目（絵の右）は目頭が左
    if not inner_left:
        upper, lower = upper[::-1], lower[::-1]
    lower = lower[::-1]   # 下まぶたは目尻から目頭へ
    sclera = m & (lum >= SCLERA_LUM) & (sat <= SCLERA_SAT)
    # 瞳は、目の穴の縁（上まぶたと下まぶたの線）から内へ離れた所で探す。縁を入れると下まぶたの線が瞳につながり、瞳を目より
    # 大きく読んだ
    rim = max(1, int(round(RIM * bh)))
    inner = ndimage.binary_erosion(m, iterations=rim)
    # 暗い瞳（剣士の茶の瞳）は上まぶたの線と続いて暗く、上まぶたの線の太さ（目の高さの 3 分の 1 まで）に瞳の上半分が入って、
    # 縁から離した残りに瞳が無くなった（目を読めなかった）。そのときは上まぶたの線を細く（目の高さの LID_THIN）とって探す
    for allowed in (m & ~sclera & ~lid, m & ~sclera & ~lid_thin):
        iris_px = inner & allowed
        parts, n = ndimage.label(iris_px)
        if not n:
            continue
        sizes = ndimage.sum(iris_px, parts, index=np.arange(1, n + 1))
        iris = parts == int(np.argmax(sizes)) + 1
        # 縁から離した分だけ、瞳の色の所（白目とまぶたの線でない所）の中で戻す（小さな目では瞳が目の高さいっぱいにある）
        iris = ndimage.binary_dilation(iris, iterations=rim, mask=allowed)
        ys, xs = np.nonzero(iris)
        if len(ys) >= IRIS_LEAST * m.sum():
            break
    else:
        return None
    if len(ys) < 4:
        return None
    cx, cy = x0 + xs.mean() + 0.5, y0 + ys.mean() + 0.5
    rx = min(max(1.0, (xs.max() - xs.min() + 1) / 2), 0.45 * bw)
    ry = min(max(rx, (ys.max() - ys.min() + 1) / 2), 0.6 * bh)
    il = lum[ys, xs]
    dk = il <= np.percentile(il, 20)
    px, py = (x0 + xs[dk].mean() + 0.5, y0 + ys[dk].mean() + 0.5) if dk.any() else (cx, cy)
    return dict(box=(x0, y0, x1, y1), mask=m, upper=upper, lower=lower, iris=(cx, cy, rx, ry), pupil=(px, py),
                width=float(x1 - x0), height=float(y1 - y0), inner_left=inner_left,
                shines=_shines(lum, sat, m, (x0, y0), (cx, cy, rx, ry)))


def _shines(lum, sat, m, origin, iris):
    """瞳の中のハイライト（白く抜けた所）の縁の輪（元絵の座標の点の列）の並び。白目とつながる所（瞳の輪の外へ出る塊）と、
    SHINE_LEAST より小さな粒は数えない。前は目の線に瞳の輪までしか無く、ハイライトが線画に残らなかった（塗りで白く置く所が線で分からない）"""
    import numpy as np
    from scipy import ndimage
    from skimage import measure
    x0, y0 = origin
    cx, cy, rx, ry = iris
    yy, xx = np.mgrid[0:m.shape[0], 0:m.shape[1]] + 0.5
    d = np.hypot((xx + x0 - cx) / rx, (yy + y0 - cy) / ry)
    bright = m & (lum >= SHINE_LUM) & (sat <= SCLERA_SAT)
    parts, n = ndimage.label(bright)
    out = []
    least = max(3.0, SHINE_LEAST * math.pi * rx * ry)
    for k, sl in enumerate(ndimage.find_objects(parts), start=1):
        blob = parts[sl] == k
        area = int(blob.sum())
        if area < least or area > SHINE_MOST * math.pi * rx * ry or d[sl][blob].max() > SHINE_IN:
            continue
        pad = np.pad(blob.astype(float), 1)
        rings = measure.find_contours(pad, 0.5)
        if not rings:
            continue
        ring = max(rings, key=len)
        pts = [(x0 + sl[1].start + float(c) - 0.5, y0 + sl[0].start + float(r) - 0.5) for r, c in ring]
        if len(pts) >= 4:
            out.append(pts)
    return out


def _inside(rgb, iris):
    """瞳の周りの明るさを INSIDE_FINE 倍に細かく取り出す。返すのは (明るさ, 横の位置, 縦の位置)。位置は瞳の中心から（画素）"""
    import numpy as np
    from scipy import ndimage
    cx, cy, rx, ry = (float(v) for v in iris)
    pad = 3
    x0, y0 = max(0, int(cx - 1.3 * rx) - pad), max(0, int(cy - 1.3 * ry) - pad)
    lum, _sat = _lum_sat(rgb[y0:int(cy + 1.3 * ry) + pad + 2, x0:int(cx + 1.3 * rx) + pad + 2])
    ys, xs = np.meshgrid(np.arange(-1.3 * ry, 1.3 * ry, 1 / INSIDE_FINE), np.arange(-1.3 * rx, 1.3 * rx, 1 / INSIDE_FINE), indexing="ij")
    at = [cy + ys - y0 - 0.5, cx + xs - x0 - 0.5]
    return np.clip(ndimage.map_coordinates(lum, at, order=3, mode="nearest"), 0, 255), xs, ys


def _sparks(rgb, iris, least=SPARK_LEAST, clear=SPARK_GAIN):
    """瞳の中の小さな光の [(縁の輪, 光の形)]。はっきりした順。短い方の幅が least（画素）より狭い物と、
    周りとの明るさの差が clear より小さい物は数えない。縁は、光の頂と周りの瞳の明るさの真ん中を通る所にする。
    全身の絵の光は 2〜4 画素で、周りとにじんで SHINE_LUM まで明るくならず、_shines では 1 つも読めなかった。
    瞳の下半分の明るい所は映り込みなので、光と数えない"""
    import numpy as np
    from scipy import ndimage
    from skimage import measure
    cx, cy, rx, ry = (float(v) for v in iris)
    lum, xs, ys = _inside(rgb, iris)
    d = np.hypot(xs / rx, ys / ry)
    top = (lum == ndimage.maximum_filter(lum, size=3 * INSIDE_FINE + 1)) & (d < 0.9) & (ys <= 0)
    used, out = np.zeros(lum.shape, bool), []
    for i, j in sorted(zip(*np.nonzero(top)), key=lambda q: -lum[q]):
        if used[i, j]:
            continue
        near = (np.hypot(xs - xs[i, j], ys - ys[i, j]) <= 0.55 * rx) & (d < 0.95)
        around, peak = float(np.percentile(lum[near], 35)), float(lum[i, j])
        if peak - around < clear:
            continue
        parts, _n = ndimage.label(lum > (peak + around) / 2)
        blob = parts == parts[i, j]
        used |= blob
        area = float(blob.sum()) / INSIDE_FINE ** 2
        if d[blob].max() > SHINE_IN or area > SPARK_MOST * math.pi * rx * ry:
            continue
        shape = measure.regionprops(blob.astype(np.uint8))[0]
        if shape.solidity < SPARK_SOLID or shape.axis_major_length > SPARK_LONG * shape.axis_minor_length:
            continue
        # 輪は、光と同じ広さ・向き・縦横の比の楕円にする（数画素の光の縁をそのままたどると、角のある形になる）
        (row, col), turn = shape.centroid, shape.orientation
        ratio = shape.axis_major_length / shape.axis_minor_length
        short = math.sqrt(area / math.pi / ratio)
        long, mx, my = short * ratio, cx + float(xs[0, 0]) + col / INSIDE_FINE, cy + float(ys[0, 0]) + row / INSIDE_FINE
        if 2 * short < least or my > cy:
            continue
        pts = [(mx + long * math.cos(t) * math.sin(turn) + short * math.sin(t) * math.cos(turn),
                my + long * math.cos(t) * math.cos(turn) - short * math.sin(t) * math.sin(turn)) for t in (k * math.tau / 24 for k in range(24))]
        out.append((peak - around, pts, blob))
    return [(pts, blob) for gain, pts, blob in out if gain >= SPARK_NEXT * max(q[0] for q in out)]


def _shade(rgb, eye):
    """小さな瞳の中の暗い所（瞳孔と、上まぶたの影。小さな絵ではつながっている）の形を、縁の輪（元絵の座標）の並びで返す。
    輪の中の輪は、光の抜けた所。明るい所と暗い所の差が読めない瞳は []。
    暗い所は、瞳の見える所の明るさを 2 つに分けて測る。瞳の縁の線は瞳の線と重なるので、細い筋は落とす"""
    import numpy as np
    from scipy import ndimage
    from skimage import filters, measure
    cx, cy, rx, ry = (float(v) for v in eye["iris"])
    lum, xs, ys = _inside(rgb, eye["iris"])
    up = sorted((float(x) - cx, float(y) - cy) for x, y in eye["upper"])
    room = (np.hypot(xs / rx, ys / ry) < 1.0) & (ys > np.interp(xs, [q[0] for q in up], [q[1] for q in up]))
    core = room & (np.hypot(xs / rx, ys / ry) < 0.86)   # 瞳の縁の線を数えない所
    if core.sum() < 9 * INSIDE_FINE ** 2 or np.ptp(lum[core]) < SHADE_GAP:
        return []
    level = filters.threshold_otsu(lum[core])
    dark = lum < level
    if np.median(lum[core & ~dark]) - np.median(lum[core & dark]) < SHADE_GAP:
        return []
    for _pts, blob in _sparks(rgb, eye["iris"], least=0.0, clear=SHADE_SPARK):
        # 光は、測れた形のまま抜く。1 画素の光は SHADE_LIGHT まで広げる
        thick = 2 * ndimage.distance_transform_edt(blob).max() / INSIDE_FINE
        grow = max(0.0, (SHADE_LIGHT - thick) / 2) * INSIDE_FINE
        dark &= ndimage.distance_transform_edt(~blob) > grow
    ball = np.hypot(*np.mgrid[-3:4, -3:4]) <= 0.75 * INSIDE_FINE
    dark = ndimage.binary_opening(dark & room, ball)
    parts, n = ndimage.label(dark)
    sizes = ndimage.sum_labels(dark, parts, range(1, n + 1)) / INSIDE_FINE ** 2
    dark = np.isin(parts, [k for k, size in enumerate(sizes, start=1) if size >= max(4.0, 0.03 * math.pi * rx * ry)])
    if not SHADE_SHARE[0] <= (dark & core).sum() / core.sum() <= SHADE_SHARE[1]:
        return []
    soft = ndimage.gaussian_filter(np.pad(dark.astype(float), 2), 0.35 * INSIDE_FINE)
    x0, y0 = cx + float(xs[0, 0]), cy + float(ys[0, 0])
    return [[(x0 + (float(c) - 2) / INSIDE_FINE, y0 + (float(r) - 2) / INSIDE_FINE) for r, c in ring]
            for ring in measure.find_contours(soft, 0.5) if len(ring) >= 12]


def _pupil_table(rgb, iris, hidden):
    """瞳孔の大きさ (横の半径, 縦横の比) ごとの、置き場所の並びそれぞれの (点数, 縁の続く割合, 横と下の続く割合, 縁の差の中央値)。
    hidden は光の形（縁を隠す所なので数えない）。返すのは (横の位置, 縦の位置, 表)。位置と大きさは瞳の半径の倍"""
    import numpy as np
    from scipy import ndimage
    _cx, _cy, rx, ry = (float(v) for v in iris)
    lum, xs, ys = _inside(rgb, iris)
    lum = ndimage.gaussian_filter(lum, 0.5 * INSIDE_FINE)
    hide = ndimage.binary_dilation(hidden, iterations=INSIDE_FINE).astype(np.float32) if hidden.any() else hidden.astype(np.float32)
    a = np.radians(np.arange(0, 360, 12))
    ca, sa = np.cos(a), np.sin(a)
    low = sa > -0.35
    ux, uy = (v.ravel() for v in np.meshgrid(np.arange(-0.24, 0.25, 0.06), np.arange(-0.36, 0.31, 0.06)))
    ox, oy = (ux * rx)[:, None], (uy * ry)[:, None]
    off = max(0.9, 0.1 * rx)

    def at(m, x, y):
        return ndimage.map_coordinates(m, [(y - ys[0, 0]) * INSIDE_FINE, (x - xs[0, 0]) * INSIDE_FINE], order=1, mode="nearest")
    table = {}
    for k in np.arange(0.24, PUPIL_MOST + 0.01, 0.04):
        if k * rx < PUPIL_LEAST:
            continue
        for tall in (1.0, 1.2, 1.4):
            p, q = k * rx, k * rx * tall
            if tall > 1.15 * ry / rx + 0.05:
                continue
            step = at(lum, ox + (p + off) * ca, oy + (q + off) * sa) - at(lum, ox + (p - off) * ca, oy + (q - off) * sa)
            free = at(hide, ox + p * ca, oy + q * sa) < 0.3
            inner = [(at(lum, ox + f * p * ca, oy + f * q * sa), at(hide, ox + f * p * ca, oy + f * q * sa) >= 0.3) for f in (0.0, 0.35, 0.65)]
            uneven = np.ma.masked_array(np.concatenate([v for v, _ in inner], 1), np.concatenate([m for _, m in inner], 1)).std(1).filled(99.0)
            count = np.maximum(free.sum(1), 1)
            sharp = (step > PUPIL_STEP) & free
            seen = sharp.sum(1) / count
            under = (sharp & low).sum(1) / np.maximum((free & low).sum(1), 1)
            clear = np.ma.median(np.ma.masked_array(step, ~free), axis=1).filled(0.0)
            score = np.where(free, np.clip(step, -10, 40), 0).sum(1) / count + 15 * seen - 0.5 * uneven
            table[round(float(k), 2), tall] = np.where(count >= 0.6 * len(a), score, -99.0), seen, under, clear
    return ux, uy, table


def _pupils(rgb, irises, hidden):
    """両目の瞳孔の楕円 [(cx, cy, rx, ry), …]。両目を同じ大きさとして一緒に選び、どちらも縁が読めたときだけ返す。無ければ None。
    瞳孔は、多くの絵で瞳の上の暗い所に溶けている。片目ずつ選ぶと、暗い所の端や映り込みの間を瞳孔と読んだ"""
    import numpy as np
    (ux, uy, one), (_ux, _uy, two) = (_pupil_table(rgb, i, h) for i, h in zip(irises, hidden))
    apart = (np.abs(ux[:, None] - ux[None]) > PUPIL_APART[0]) | (np.abs(uy[:, None] - uy[None]) > PUPIL_APART[1])
    best = None
    for key in one.keys() & two.keys():
        total = np.where(apart, -999.0, one[key][0][:, None] + two[key][0][None])
        i, j = np.unravel_index(int(total.argmax()), total.shape)
        if best is None or (float(total[i, j]), key) > best[:2]:
            best = float(total[i, j]), key, (int(i), int(j))
    if best is None:
        return None
    _score, (k, tall), places = best
    out = []
    for (cx, cy, rx, ry), table, i in zip(irises, (one, two), places):
        _s, seen, under, clear = (float(v[i]) for v in table[k, tall])
        if seen < PUPIL_SEEN or under < 1.0 or clear < PUPIL_CLEAR:
            return None
        out.append((float(cx + ux[i] * rx), float(cy + uy[i] * ry), float(k * rx), float(k * rx * tall)))
    return out


def with_inside(rgb, eyes):
    """目の見当（2 つ）に、瞳の中の小さな光の輪（sparks）と瞳孔の縁（pupil_ring）を足して返す。読めない目には足さない。
    線画の瞳が中の空いた輪になり、元の絵ではっきり見える光と瞳孔が、塗るまで無かった"""
    import numpy as np
    if len(eyes) != 2 or any(e["height"] < EYE_DETAIL or min(e["iris"][2:]) < 2 for e in eyes):
        return eyes
    out, hidden = [], []
    for e in eyes:
        found = _sparks(rgb, e["iris"])
        hide = np.zeros(_inside(rgb, e["iris"])[0].shape, bool)
        for _pts, blob in found:
            hide |= blob
        hidden.append(hide)
        old = e.get("shines") or []   # 前から読めている光（_shines）は、前の輪のまま
        fresh = [pts for pts, _blob in found if not any(_within(ring, *q) for ring in old for q in pts + [_middle(pts)])
                 and not any(_within(pts, *_middle(ring)) for ring in old)]
        out.append(dict(e, sparks=fresh[:SPARK_COUNT]))
    pupils = _pupils(rgb, [e["iris"] for e in eyes], hidden)
    if pupils is not None:
        return [dict(e, pupil_ring=p) for e, p in zip(out, pupils)]
    across = sorted(e["iris"][2] for e in out)
    if SHADE_IRIS[0] <= across[0] and across[1] < SHADE_IRIS[1] and across[0] >= SHADE_PAIR * across[1]:
        shades = [_shade(rgb, e) for e in out]
        if all(shades):   # 片目だけ中が黒いと、もう片方の空の輪が描き落としに見えるので、両目とも読めたときだけ塗る
            # 光は塗り残しで見えるので、輪では囲まない
            return [dict(e, shade=rings, sparks=[], shines=[]) for e, rings in zip(out, shades)]
    return out


def _middle(ring):
    return sum(q[0] for q in ring) / len(ring), sum(q[1] for q in ring) / len(ring)


def _within(ring, x, y):
    """点が閉じた輪の中にあるか"""
    inside = False
    for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            inside = not inside
    return inside


def scale(eyes, size_from, size_to):
    """目の見当を、size_from の絵の座標から size_to の絵の座標へ移す（線画の紙が元絵と違う大きさのとき）"""
    import numpy as np
    from PIL import Image
    if not eyes or tuple(size_from) == tuple(size_to):
        return eyes
    sx, sy = size_to[0] / size_from[0], size_to[1] / size_from[1]
    out = []
    for e in eyes:
        x0, y0, x1, y1 = e["box"]
        box = (int(math.floor(x0 * sx)), int(math.floor(y0 * sy)), max(int(math.floor(x0 * sx)) + 1, int(math.ceil(x1 * sx))),
               max(int(math.floor(y0 * sy)) + 1, int(math.ceil(y1 * sy))))
        m = np.asarray(Image.fromarray(e["mask"].astype(np.uint8) * 255).resize((box[2] - box[0], box[3] - box[1]), Image.NEAREST)) > 0
        cx, cy, rx, ry = e["iris"]
        ring = {} if e.get("pupil_ring") is None else {"pupil_ring": tuple(v * s for v, s in zip(e["pupil_ring"], (sx, sy, sx, sy)))}
        out.append(dict(e, **ring, box=box, mask=m, upper=[(x * sx, y * sy) for x, y in e["upper"]],
                        lower=[(x * sx, y * sy) for x, y in e["lower"]], iris=(cx * sx, cy * sy, rx * sx, ry * sy),
                        pupil=(e["pupil"][0] * sx, e["pupil"][1] * sy), width=e["width"] * sx, height=e["height"] * sy,
                        shines=[[(x * sx, y * sy) for x, y in ring] for ring in e.get("shines") or []],
                        sparks=[[(x * sx, y * sy) for x, y in ring] for ring in e.get("sparks") or []],
                        shade=[[(x * sx, y * sy) for x, y in ring] for ring in e.get("shade") or []]))
    return out


# ---- 線（線画・清書） ----

def eye_paths(paths, eyes, size):
    """道ごとに、目の線か（点の EYE_SHARE より多くが、少し広げた目の囲みの中）"""
    if not eyes:
        return [False] * len(paths)
    boxes = []
    for e in eyes:
        x0, y0, x1, y1 = e["box"]
        pad = 0.15 * e["width"]
        boxes.append((x0 - pad, y0 - pad, x1 + pad, y1 + pad))
    out = []
    for path in paths:
        if len(path) < 2:
            out.append(False)
            continue
        inside = sum(1 for p in path if any(b[0] <= p[0] <= b[2] and b[1] <= p[1] <= b[3] and not _over_lid(e, p[0], p[1])
                                            for b, e in zip(boxes, eyes)))
        out.append(inside / len(path) > EYE_SHARE)
    return out


def _over_lid(eye, x, y):
    """体の点から測った目（eye_fit）で、上まぶたの弧より上へ離れた点（眉、前髪の先）か。目の線は受け持たないので切らない"""
    if not eye.get("measured"):
        return False
    lid = min(eye["upper"], key=lambda q: abs(q[0] - x))
    return lid[1] - y >= OVER_LID * eye["width"]


def cut_paths(paths, major_count, eyes, size):
    """目の線（strokes）が受け持つ目の囲み（少し広げた）の中を走る所を、道から切った (道, 主の線の数)。
    目の囲みを横切る長い線（目尻から出る顔や髪の線）は丸ごと残ると、上まぶたの線と同じ所を 2 本で引いた（線画・清書の二重線）。
    囲みの外の所は元の道の種類（顔の線の印など）のまま残す。閉じた輪（眉）が広げた縁にだけ掛かるときは、輪を切らずに残す
    （白い肌の剣士で目が読めるようになると、眉の輪の下の端が広げた縁で切れて C の字になった）"""
    from atelier.ai import stroke_shapes as sh
    if not eyes:
        return paths, major_count
    boxes, cores = [], []
    for e in eyes:
        x0, y0, x1, y1 = e["box"]
        pad = 0.15 * e["width"]
        side = 0.0 if e.get("sought") else pad
        boxes.append((x0 - side, y0 - pad, x1 + side, y1 + pad))
        cores.append((x0, y0, x1, y1))
    least = max(CUT_LEAST * min(size), 4.0)
    sought = all(e.get("sought") for e in eyes)   # 点の周りから探した目は、まぶたの端の先の線（髪の影に入る目尻）を持たないので、道ごと外さず囲みの中だけを切る
    if sought:
        least = max(4.0, TAIL_LEAST * min(e["width"] for e in eyes))
    major, minor = [], []
    for i, path in enumerate(paths):
        if len(path) < 2:
            continue
        dense = sh.densify([tuple(p[:2]) for p in path], 1.0)
        hit = [any(b[0] <= x <= b[2] and b[1] <= y <= b[3] and not _over_lid(e, x, y) for b, e in zip(boxes, eyes)) for x, y in dense]
        if not any(hit):
            (major if i < major_count else minor).append(path)
            continue
        if sum(hit) / len(hit) > EYE_SHARE and not sought:
            continue   # 目の線そのもの（前と同じく strokes に任せる）
        if math.dist(dense[0], dense[-1]) <= 1.5 and not any(
                b[0] <= x <= b[2] and b[1] <= y <= b[3] for x, y in dense for b in cores):
            (major if i < major_count else minor).append(path)
            continue
        run = []
        for q, inside in zip(dense + [None], hit + [True]):
            if not inside and q is not None:
                run.append(q)
                continue
            if len(run) >= 2 and sum(math.dist(a, b) for a, b in zip(run, run[1:])) >= least:
                piece = type(path)(sh.rdp(run, 0.4)) if type(path) is not list else sh.rdp(run, 0.4)
                (major if i < major_count else minor).append(piece)
            run = []
    return major + minor, len(major)


def _lid_without_lashes(upper):
    """上まぶたの点の列（左から右、列ごとに一番上の暗い画素）から、まつ毛の先で上へ跳ねた点を外す。
    列ごとの一番上の暗い画素は、まぶたの線から上へ伸びるまつ毛の先を拾い、上まぶたの線がまつ毛の形のギザギザになった。
    まつ毛は数列の幅の細い突き出しなので、目の幅の 5 分の 1 ほどの窓の中央値でならす（まぶたの弧はゆるやかで、中央値では
    形が変わらない）。まつ毛はまつ毛の束（lash_paths）が別に引く"""
    import numpy as np
    n = len(upper)
    k = max(3, (n // 5) | 1)
    if n < 5:
        return upper
    ys = np.array([p[1] for p in upper], np.float64)
    half = k // 2
    pad = np.pad(ys, half, mode="edge")
    med = np.array([np.median(pad[i:i + k]) for i in range(n)])
    # まつ毛の先（上へ跳ねた点。y が小さい）は中央値へ下ろす。下へ外れた点は、1 列だけの谷（まつ毛の間の明るい隙間で
    # 一番上の暗い画素が下がった所）になる DIP 画素より深い所だけを戻し、ゆるやかな下がりは元のまま（目の形を変えない）
    out = np.maximum(ys, med)
    out = np.where(out - med > LID_DIP, med, out)
    return [(x, float(y)) for (x, _), y in zip(upper, out)]


def _smooth_lower(lower, upper, height):
    """下まぶたの点の列（左から右、列ごとの目の穴の下の端）を、外れを除いた 2 次の曲線に合わせる（白い肌の読み方の目）。
    穴の下の端は、白目の下の白い所と肌の間を上下して、下まぶたの線が縦に折れ曲がった（剣士の目）。上まぶたより下に置く"""
    import numpy as np
    if len(lower) < 5:
        return lower
    xs = np.array([p[0] for p in lower])
    ys = np.array([p[1] for p in lower])
    keep = np.ones(len(xs), bool)
    for _ in range(4):
        c = np.polyfit(xs[keep], ys[keep], 2)
        res = ys - np.polyval(c, xs)
        ok = np.abs(res) <= LOWER_FIT * height
        if ok.sum() < 5 or (ok == keep).all():
            break
        keep = ok
    fitted = np.polyval(c, xs)
    top = np.array([p[1] for p in upper])
    fitted = np.maximum(fitted, top + 1.0) if len(top) == len(fitted) else fitted
    return [(float(x), float(y)) for x, y in zip(xs, fitted)]


def _smooth_pts(pts, times=2):
    from atelier.ai import stroke_shapes as sh
    if len(pts) < 3:
        return [tuple(p) for p in pts]
    return sh.chaikin(list(pts), closed=False, times=times)


def _taper(n, *, rise=0.25, fall=0.15, low=0.3, peak_at=0.7):
    """点 n 個の筆圧。入り（rise の長さで low から太く）、一番太いのは peak_at のあたり、抜き（fall の長さで細く）"""
    out = []
    for k in range(n):
        t = k / max(1, n - 1)
        up = min(1.0, t / rise) if rise > 0 else 1.0
        down = min(1.0, (1 - t) / fall) if fall > 0 else 1.0
        body = 0.85 + 0.15 * math.exp(-((t - peak_at) / 0.35) ** 2)
        out.append(round(low + (body - low) * min(up * up * (3 - 2 * up), down * down * (3 - 2 * down)), 3))
    return out


def lash_paths(eye):
    """まつ毛の束（2〜3 本）。目尻の側の上まぶたから、外へ・上へ払う。長さは目の幅の割合（私の推測）"""
    up = eye["upper"]
    if len(up) < 3:
        return []
    sx0, ex = up[0][0], up[-1][0]
    outward = 1 if ex >= sx0 else -1   # 目尻の向き（右の目は右、左の目は左）
    wdt = eye["width"]
    out = []
    for frac, lift, length in ((1.0, 0.3, 0.24), (0.9, 0.65, 0.19), (0.78, 1.0, 0.14)):
        i = min(len(up) - 1, int(round(frac * (len(up) - 1))))
        sx, sy = up[i]
        # 横の外向きから lift だけ上へ起こす（絵の座標は下が正なので、上は sin が負）。目尻の線の向きは使わない
        # （目尻で下がる上まぶたの向きを元にすると、まつ毛が下を向いた）
        a = (0.0 if outward > 0 else math.pi) - lift * outward
        L = length * wdt
        if L < LASH_LEAST:
            continue
        bend = a + 0.2 * outward   # 根元は少し横へ寝かせ、先で起こす（払う形）
        mx, my = sx + 0.5 * L * math.cos(bend), sy + 0.5 * L * math.sin(bend)
        out.append([(sx, sy), (mx, my), (sx + L * math.cos(a), sy + L * math.sin(a))])
    return out


def iris_path(eye):
    """瞳の輪郭のうち、上まぶたより下に見える所（下から左右へ回って上まぶたで止まる 1 本）"""
    cx, cy, rx, ry = eye["iris"]
    up = eye["upper"]
    xs = [p[0] for p in up]

    def lid_y(x):
        j = min(range(len(xs)), key=lambda i: abs(xs[i] - x))
        return up[j][1]
    pts = []
    for k in range(0, 49):
        a = math.pi / 2 + (k / 48) * 2 * math.pi   # 下から回る
        x, y = cx + rx * math.cos(a), cy + ry * math.sin(a)
        pts.append((x, y, y > lid_y(x) + 0.5))
    # 下の点を含む、上まぶたより下の続き
    start = 0
    if not pts[start][2]:
        return []
    i0 = start
    while i0 - 1 > -len(pts) and pts[i0 - 1][2]:
        i0 -= 1
    i1 = start
    while i1 + 1 < len(pts) and pts[i1 + 1][2] and i1 + 1 - i0 < len(pts) - 1:
        i1 += 1
    seq = [pts[i] for i in range(i0, i1 + 1)]
    return [(x, y) for x, y, _ in seq] if len(seq) >= 3 else []


def pupil_paths(eye, shines=()):
    """瞳孔の縁の線。閉じた 1 本の輪で、上まぶたと光の輪（shines。実際に引く物）に隠れる所だけは引かない"""
    if eye.get("pupil_ring") is None:
        return []
    cx, cy, rx, ry = eye["pupil_ring"]
    up = eye["upper"]
    pts = [(cx + rx * math.cos(k * math.tau / 72), cy + ry * math.sin(k * math.tau / 72)) for k in range(72)]
    seen = [y > min(up, key=lambda q: abs(q[0] - x))[1] + 0.5 and not any(_within(ring, x, y) for ring in shines) for x, y in pts]
    if all(seen):
        return [pts + [pts[0]]]
    if not any(seen):
        return []
    start = next(k for k in range(72) if seen[k] and not seen[k - 1])
    out, run = [], []
    for k in range(start, start + 73):
        if k < start + 72 and seen[k % 72]:
            run.append(pts[k % 72])
            continue
        if len(run) >= 12:   # 隠れた所の間に残る短い切れ端は引かない
            out.append(run)
        run = []
    return out


def _clear(eye, pts, width, width_of):
    """瞳の中の輪（太さ width）と、上まぶた・瞳の線の間に INSIDE_ROOM だけ白い所が残るか"""
    from atelier.ai import stroke_shapes as sh
    lid, ring = sh.densify(_smooth_pts(eye["upper"]), 0.5), iris_path(eye)
    ring = sh.densify(ring, 0.5) if ring else []
    return all(math.dist(p[:2], q[:2]) >= (width_of(tier) + width) / 2 + INSIDE_ROOM
               for line, tier in ((lid, "lid"), (ring, "iris")) for q in line for p in pts)


def shade_paths(eye, width):
    """瞳の中の暗い所（shade）を太さ width の線で塗る道。縁の内側を 1 周し、内へ少しずつ寄せた輪で中まで埋める（光の輪の中は空く）"""
    import numpy as np
    from scipy import ndimage
    from skimage import draw, measure
    rings = eye.get("shade") or []
    if not rings:
        return []
    fine, pad = 8, 1.0
    x0, y0 = min(q[0] for r in rings for q in r) - pad, min(q[1] for r in rings for q in r) - pad
    x1, y1 = max(q[0] for r in rings for q in r) + pad, max(q[1] for r in rings for q in r) + pad
    shape = (int((y1 - y0) * fine) + 1, int((x1 - x0) * fine) + 1)
    inside = np.zeros(shape, bool)
    for r in rings:
        inside ^= draw.polygon2mask(shape, [((y - y0) * fine, (x - x0) * fine) for x, y in r])
    deep = ndimage.distance_transform_edt(inside) / fine
    out, at = [], width / 2
    while at < deep.max():
        for ring in measure.find_contours(deep, at):
            path = [(x0 + float(c) / fine, y0 + float(r) / fine) for r, c in ring[::2]]
            if len(path) >= 4:
                out.append(path + [path[0]])
        at += 0.5 * width   # これより粗いと、塗った所の芯に薄い点が残る
    return out


def _spark_lines(eyes, width_of):
    """目ごとの、引ける小さな光の [(輪, 線の太さ)]。片方の目にしか光の輪が無いと目の描き間違いに見えるので、両目にそろうときだけ引く"""
    out = []
    for e in eyes:
        rings = []
        for spark in e.get("sparks") or []:
            x, y = _middle(spark)
            across = 2 * min(math.dist(q, (x, y)) for q in spark)
            sw = min(width_of("iris") * SHINE_WIDTH, max(FINE_LEAST, SPARK_THIN * across))
            if across < SPARK_EVEN:   # 数画素の輪は、中心が画素の途中にあると片側の線が太って中が埋まる
                dx, dy = ((math.floor(v) + 0.5 if across < SPARK_ODD else round(v)) - v for v in (x, y))
                spark = [(px + dx, py + dy) for px, py in spark]
            if _clear(e, spark, sw, width_of):
                rings.append((spark, sw))
        out.append(rings)
    return out if all(rings or e.get("shines") for rings, e in zip(out, eyes)) else [[] for _ in eyes]


def strokes(eyes, size, tool, *, width_of):
    """目の線のストローク。順は目ごとに 上まぶた（目頭から目尻へ）→ まつ毛の束（根元から払う）→ 下まぶた（目尻から目頭へ）→ 瞳 → 瞳孔 → 光。
    width_of(tier) は線の太さの段（"lid", "lash", "lower", "iris"）の太さ（画素）を返す"""
    from atelier.ai import stroke_shapes as sh
    w, h = size
    ink = (22, 22, 25)
    out = []
    sparks = _spark_lines(eyes, width_of)
    for e, rings in zip(eyes, sparks):
        upper = _smooth_pts(e["upper"])
        lw = width_of("lid")
        st = sh.stroke(tool, ink, lw, upper, "目・上まぶた", w, h, step=max(0.6, lw * 0.3))
        pr = _taper(len(st["points"]), rise=0.3, fall=0.12, low=0.35, peak_at=0.75)
        st["points"] = [(x, y, p) for (x, y, _), p in zip(st["points"], pr)]
        out.append(st)
        for lash in e["lashes"] if e.get("sought") else lash_paths(e):
            sw = width_of("lash")
            st = sh.stroke(tool, ink, sw, _smooth_pts(lash, 2), "目・まつ毛", w, h, step=max(0.5, sw * 0.3))
            n = len(st["points"])
            pr = [round(0.2 + 0.8 * (1 - k / max(1, n - 1)) ** 1.5, 3) for k in range(n)]   # 根元で太く、先へ払って細く
            st["points"] = [(x, y, p) for (x, y, _), p in zip(st["points"], pr)]
            out.append(st)
        if e.get("height", EYE_DETAIL) < EYE_DETAIL:
            continue
        lower = e["lower"]
        # 下まぶたは目尻の側の 6 割だけを細く引く（全部を引くと目が線で囲まれて見えた。私の推測）
        # 点の周りから探した目の下まぶたは、瞳の縁に触れる所までしか測っていないので、そのまま引く
        lower = lower if e.get("sought") else lower[:max(2, int(round(0.6 * len(lower))))]
        if len(lower) >= 2:
            sw = width_of("lower")
            st = sh.stroke(tool, ink, sw, _smooth_pts(lower), "目・下まぶた", w, h, step=max(0.5, sw * 0.3))
            pr = _taper(len(st["points"]), rise=0.3, fall=0.4, low=0.35, peak_at=0.4)
            st["points"] = [(x, y, p) for (x, y, _), p in zip(st["points"], pr)]
            out.append(st)
        ring = iris_path(e)
        if ring:
            sw = width_of("iris")
            st = sh.stroke(tool, ink, sw, ring, "目・瞳", w, h, step=max(0.5, sw * 0.3))
            pr = _taper(len(st["points"]), rise=0.15, fall=0.15, low=0.45, peak_at=0.5)
            st["points"] = [(x, y, p) for (x, y, _), p in zip(st["points"], pr)]
            out.append(st)
        for part in pupil_paths(e, (e.get("shines") or []) + [ring for ring, _sw in rings]):
            sw = max(FINE_LEAST, width_of("iris") * PUPIL_WIDTH)
            st = sh.stroke(tool, ink, sw, part, "目・瞳孔", w, h, step=max(0.4, sw * 0.3))
            st["points"] = [(x, y, 0.8) for x, y, _ in st["points"]]
            out.append(st)
        sw = min(SHADE_WIDTH, width_of("iris"))
        for part in shade_paths(e, sw):
            st = sh.stroke(tool, ink, sw, part, "目・瞳孔", w, h, step=max(0.4, sw * 0.3))
            st["points"] = [(x, y, 1.0) for x, y, _ in st["points"]]
            out.append(st)
        for shine in e.get("shines") or []:
            # ハイライトは瞳の線のあとに、細い線で輪にして囲む（塗りで白く残す所）。太さは瞳の線より細く、筆圧は一定
            sw = width_of("iris") * SHINE_WIDTH
            loop = _smooth_pts(shine + [shine[0]], 1)
            st = sh.stroke(tool, ink, sw, loop, "目・ハイライト", w, h, step=max(0.4, sw * 0.3))
            st["points"] = [(x, y, 0.8) for x, y, _ in st["points"]]
            out.append(st)
        for spark, sw in rings:
            st = sh.stroke(tool, ink, sw, spark + [spark[0]], "目・ハイライト", w, h, step=max(0.4, sw * 0.3))
            st["points"] = [(x, y, 0.8) for x, y, _ in st["points"]]
            out.append(st)
    return out


def replace(paths, strokes_of_paths, eyes, size, tool, *, width_of):
    """道ごとのストローク（strokes_of_paths、道と同じ並び）から目の線を外し、目の線（strokes）を最初の目の線のあった所に入れる。
    目の線が道に無いときは、ほかの線の後に入れる"""
    flags = eye_paths(paths, eyes, size)
    mine = strokes(eyes, size, tool, width_of=width_of)
    out, put = [], False
    for flag, st in zip(flags, strokes_of_paths):
        if flag:
            if not put:
                out += mine
                put = True
            continue
        out.append(st)
    if not put:
        out += mine
    return out


# ---- 塗り ----

def paint_roles(goal_rgb, eyes=None):
    """塗りの手本（RGB の配列）の画素ごとの、目の塗りの役目（SCLERA〜SHINE、目でない所は -1）。目が読めなければ None"""
    import numpy as np
    rgb = np.asarray(goal_rgb)[..., :3]
    if eyes is None:
        try:
            eyes = find(rgb)
        except Exception:   # noqa: BLE001  目を測れなくても塗りは止めない（前の塗る順のまま）。訳は記録に残す
            import logging
            logging.getLogger(__name__).warning("目の位置を測れませんでした", exc_info=True)
            return None
    if not eyes:
        return None
    H, W = rgb.shape[:2]
    roles = np.full((H, W), -1, np.int8)
    for e in eyes:
        x0, y0, x1, y1 = e["box"]
        m = e["mask"]
        if m.shape != (y1 - y0, x1 - x0):
            continue
        lum, sat = _lum_sat(rgb[y0:y1, x0:x1])
        yy, xx = np.mgrid[y0:y1, x0:x1] + 0.5
        cx, cy, rx, ry = e["iris"]
        d = np.hypot((xx - cx) / rx, (yy - cy) / ry)
        iris = m & (d <= 1.05)
        r = roles[y0:y1, x0:x1]
        r[m & ~iris & (lum >= SCLERA_LUM - 30)] = SCLERA
        if iris.any():
            med = float(np.median(lum[iris]))
            px, py = e["pupil"]
            dp = np.hypot((xx - px) / rx, (yy - py) / ry)
            dark_cut = float(np.percentile(lum[iris], 20))
            r[iris] = IRIS
            r[iris & (lum < med - 6)] = IRIS_DARK
            r[iris & (d >= 0.8) & (lum < med + 6)] = IRIS_DARK
            r[iris & (dp <= 0.45) & (lum <= dark_cut)] = PUPIL
            r[iris & (yy > cy) & (lum > med + 6)] = IRIS_LIGHT
        r[m & (lum >= SHINE_LUM) & (sat <= SCLERA_SAT) & (d <= 1.05)] = SHINE
    return roles if (roles >= 0).any() else None


def _fresh(color, taken):
    """color と 1〜2 段だけ違う、まだ使っていない芯の色。Pro の塗り（fill_ops.shape_ops）と道具の色ごとの整え
    （tool_player の refine_group）は、芯の色で組を見分けるので、分けた組に同じ色を持たせると前の組と 1 つに数えられた"""
    import numpy as np
    if color is None:
        return None
    base = [int(v) for v in color]
    for step in (0, 1, -1, 2, -2):
        for ch in (2, 1, 0):
            c = list(base)
            c[ch] = min(255, max(0, c[ch] + step))
            t = tuple(c)
            if t not in taken:
                taken.add(t)
                return np.asarray(c, dtype=color.dtype) if hasattr(color, "dtype") else tuple(c)
    taken.add(tuple(base))
    return color


def reorder_groups(key, seeds, order, roles):
    """塗りの色の組（key: 画素ごとの色の番号、seeds: 番号ごとの色、order: 塗る順）を、目の所だけ別の組に分け、
    目でない所を前の順のまま塗り終えてから、目の所を 白目 → 瞳の下塗り → 瞳の縁と上の暗い所 → 瞳孔 → 下の光 → ハイライト の順に塗る。
    返すのは (key, seeds, order)。roles が None なら前のまま"""
    import numpy as np
    if roles is None:
        return key, seeds, order
    eye = (roles >= 0) & (key >= 0)
    if not eye.any():
        return key, seeds, order
    key = key.copy()
    seeds = list(seeds)
    taken = {tuple(int(v) for v in c) for c in seeds}
    made = []
    for g in np.unique(key[eye]).tolist():
        pix = eye & (key == g)
        role_counts = np.bincount(roles[pix].astype(np.int64), minlength=6)
        for role in np.nonzero(role_counts)[0].tolist():
            part = pix & (roles == role)
            new = len(seeds)
            seeds.append(_fresh(seeds[g], taken))
            key[part] = new
            made.append((role, -int(part.sum()), new))
    sizes = np.bincount(key[key >= 0], minlength=len(seeds))
    rest = [g for g in order if sizes[g]]
    return key, seeds, rest + [g for _, _, g in sorted(made)]
