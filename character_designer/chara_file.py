"""キャラクターファイル（.chara）: 1 人分の設定と絵を 1 つのファイルにまとめる。

設定資料集（tools/gen/bible.py の bible/characters/<id>.json と絵のディレクトリ）は、道具が読み書きする置き場で、
人に渡したり別の手元へ移したりするには、JSON・絵・シートの PSD・参考画像の組・LoRA の選び方がばらばらだった。
そこで 1 人分を zip 1 つ（manifest.json と画像）にまとめ、設定資料集とは行き来できるようにする。
設計は docs/knowledge/character-file.md。

- 中身は zip。manifest.json に文字の設定、images/ に三面図・表情差分・色の手本、sheet.psd にキャラクターシート、
  refs/ に参考画像の組（学習セット）、thumb.png に一覧で見せる小さな絵
- LoRA の重みは入れない（数百 MB あり、配ってよいかは LoRA ごとに違う）。ファイルの名前・強さ・系統・きっかけの言葉だけを持つ
- manifest の version で形を見分ける。前の版は migrate で今の形に直してから読む（書くのは今の版だけ）
"""
from __future__ import annotations

import io
import json
import threading
import time
import uuid
import zipfile
from pathlib import Path

FORMAT = "chatdraw.character"
VERSION = 2
SUFFIX = ".chara"
# 設定資料集の文字の欄のうち、profile に持たないもの（ほかの欄で持つ）。qc は検品の内部記録なので .chara には入れない
_OWN = ("id", "images", "items", "eyes", "expressions", "palette", "loras", "words", "qc")


_SAVING = threading.Lock()   # 保存は 1 件ずつ。同じ .chara への保存が重なると、先の保存が後の中身を確定していた


class BadFile(ValueError):
    """キャラクターファイルとして読めない。理由は利用者に見せる日本語で持つ"""


def library_dir(home=None) -> Path:
    """アプリが .chara を置く場所（データの置き場の characters/）。ライブラリーの「キャラクター」はここを並べる"""
    if home is None:
        from atelier.files.paths import HOME
        home = HOME
    return Path(home) / "characters"


def files_in_library(home=None) -> list[Path]:
    d = library_dir(home)
    if not d.is_dir():
        return []

    def mtime(p: Path):
        try:
            return p.stat().st_mtime
        except OSError:
            return None   # 並べ替えの最中に消えたファイルは、その 1 件だけ飛ばして一覧全体は落とさない

    # 保存と読み込みは大文字の .CHARA も受け付けるので、一覧も同じ基準で拾う（glob は Windows 以外で大文字を区別し、一覧から漏れていた）
    pairs = [(mtime(p), p) for p in d.iterdir() if p.suffix.lower() == SUFFIX]
    return [p for t, p in sorted((x for x in pairs if x[0] is not None), key=lambda x: x[0], reverse=True)]


def new(name: str, look: str = "", outfit: str = "", **profile) -> dict:
    """新しいキャラクター（まだ絵の無いもの）。files は zip の中の名前 → 中身（bytes）"""
    now = time.strftime("%Y-%m-%d %H:%M")
    man = {"format": FORMAT, "version": VERSION, "id": profile.pop("ident", ""), "name": name.strip() or "名前のない人物",
           "created": now, "updated": now,
           "profile": {"look": look, "outfit": outfit, **{k: v for k, v in profile.items() if v not in (None, "")}},
           "eyes": {"tags": "", "notes": ""}, "expressions": [], "items": [], "palette": [],
           "images": {}, "sheet": "", "refset": {"name": "", "words": "", "images": []}, "loras": [],
           "words": {"prompt": "", "negative": ""}}
    return {"manifest": man, "files": {}}


# ---- 読む・書く ----

def save(ch: dict, path) -> Path:
    """zip で書く。書き終えてから置き換える（途中で落ちても前のファイルを壊さない）"""
    path = Path(path)
    if path.suffix.lower() != SUFFIX:
        path = path.with_suffix(SUFFIX)
    man = dict(ch["manifest"], format=FORMAT, version=VERSION, updated=time.strftime("%Y-%m-%d %H:%M"))
    missing = [p for p in _referenced(man) if p not in ch["files"]]
    if missing:
        raise BadFile("manifest が指す絵が中身にありません: " + ", ".join(missing))
    path.parent.mkdir(parents=True, exist_ok=True)
    # 途中の物の名前は保存ごとに変える。同じ名前だと、別の窓の保存が書いた中身を、自分の物として確定してしまう
    part = path.with_name(f"{path.name}.{uuid.uuid4().hex}.part")
    with _SAVING:
        try:
            with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("manifest.json", json.dumps(man, ensure_ascii=False, indent=1))
                for name, data in ch["files"].items():
                    # 絵と PSD は縮まないので、詰めずに入れる（詰めても数 % で、書く時間だけが延びた）
                    z.writestr(name, data, zipfile.ZIP_STORED if name.endswith((".png", ".jpg", ".psd")) else zipfile.ZIP_DEFLATED)
            part.replace(path)
        finally:
            part.unlink(missing_ok=True)   # 書けなかったときに途中の物を残さない（書けたときは、もう無い）
    ch["manifest"] = man
    return path


def _version(man: dict) -> int:
    """manifest の版。load と migrate で同じ物差しを使う。書かれていない物は、版 1 の形（character を抱える）なら 1、
    それ以外は今の版として読む（前に load は 0、migrate は 1 と食い違い、版の無い今の形が版 1 として移行されて中身を取りこぼした）"""
    raw = man.get("version", 1 if "character" in man else VERSION)
    try:
        v = int(raw)
    except (TypeError, ValueError):
        raise BadFile(f"manifest の version が読めません（{raw!r}）") from None
    if v < 1:
        raise BadFile(f"manifest の version が不正です（{v}）。1 以上の版でなければ読めません")
    return v


def load(path) -> dict:
    path = Path(path)
    try:
        with zipfile.ZipFile(path) as z:
            man = json.loads(z.read("manifest.json").decode("utf-8"))
            files = {n: z.read(n) for n in z.namelist() if n != "manifest.json" and not n.endswith("/")}
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as e:
        raise BadFile(f"キャラクターファイルとして読めませんでした（{path.name}: {e}）") from e
    if not isinstance(man, dict):
        raise BadFile(f"キャラクターファイルではありません（{path.name}）")
    if man.get("format") != FORMAT:
        raise BadFile(f"キャラクターファイルではありません（{path.name}）")
    v = _version(man)
    if v > VERSION:
        raise BadFile(f"新しい版（{v}）のキャラクターファイルです。アプリを新しくしてから開いてください")
    man, files = migrate(man, files)
    if not str(man.get("name") or "").strip():
        raise BadFile(f"キャラクターファイルに名前がありません（{path.name}）")
    missing = [p for p in _referenced(man) if p not in files]
    if missing:
        raise BadFile("manifest が指す絵が中身にありません: " + ", ".join(missing))
    _safe_names(man, path.name)
    _readable_images(man, files, path.name)
    return {"manifest": man, "files": files, "path": str(path)}


def _safe_names(man: dict, name: str) -> None:
    """id と絵の役目は、設定資料集に書くときのファイル名になる。道の区切りが入った物は、置き場の外へ書くので読まない"""
    for word in [str(man.get("id") or ""), *map(str, man.get("images", {}))]:
        if word in (".", "..") or any(c in word for c in "/\\:\0"):
            raise BadFile(f"キャラクターファイルの名前に使えない文字があります（{name}: {word!r}）")


def _readable_images(man: dict, files: dict, name: str) -> None:
    """絵を全部開けることを、窓の人物を替える前に確かめる。替えたあとで落ちると、選んだ人物と描く人物が食い違った"""
    from PIL import Image
    for arc in [*man.get("images", {}).values(), *man.get("refset", {}).get("images", [])]:
        try:
            Image.open(io.BytesIO(files[arc])).load()
        except Exception as e:   # noqa: BLE001  壊れ方で例外の型が変わる（形が読めない・途中で切れている・大きすぎる）
            raise BadFile(f"絵が壊れていて読めません（{name} の {arc}: {type(e).__name__}）") from e


def library_path(ident: str, home=None) -> Path:
    """この人物をライブラリーに置くときの道。同じ名前のファイルが別の人物の物なら、上書きしないように番号を付ける"""
    d = library_dir(home)
    n = 1
    while True:
        p = d / f"{ident}{'' if n == 1 else f'-{n}'}{SUFFIX}"
        try:
            with zipfile.ZipFile(p) as z:
                man = json.loads(z.read("manifest.json").decode("utf-8"))
            owner = man.get("id") or (man.get("character") or {}).get("id") or ident
        except FileNotFoundError:
            return p
        except (OSError, KeyError, ValueError, AttributeError, zipfile.BadZipFile):
            owner = None   # 読めないファイルは、だれの物か分からないので残す
        if owner == ident:
            return p
        n += 1


def migrate(man: dict, files: dict) -> tuple[dict, dict]:
    """前の版の manifest を今の形（VERSION）に直す。版ごとに 1 段ずつ上げる"""
    v = _version(man)
    if v == 1:
        # 版 1: 設定資料集の JSON をそのまま "character" に入れ、絵の道を zip の中の名前に替えただけの形
        c = dict(man.get("character", {}))
        ch = new(c.get("name", ""), c.get("look", ""), c.get("outfit", ""),
                 **{k: v for k, v in c.items() if k not in _OWN + ("name", "look", "outfit")})
        m = ch["manifest"]
        m.update(id=c.get("id", ""), created=man.get("created", m["created"]),
                 eyes=c.get("eyes", m["eyes"]), expressions=c.get("expressions", []), items=c.get("items", []),
                 palette=c.get("palette", []), images=dict(c.get("images", {})),
                 # LoRA の参照と学習セットは移行で落とさない（開いて保存し直すだけで記録が消えていた）
                 loras=list(man.get("loras") or c.get("loras") or []),
                 refset=man.get("refset") or c.get("refset") or m["refset"],
                 words={"prompt": "", "negative": c.get("negative", "")})
        if "sheet.psd" in files:
            m["sheet"] = "sheet.psd"
        man, v = m, 2
    man["version"] = v
    return man, files


def _referenced(man: dict) -> list[str]:
    return [*man.get("images", {}).values(), *([man["sheet"]] if man.get("sheet") else []),
            *man.get("refset", {}).get("images", [])]


# ---- 設定資料集と行き来する ----

def from_bible(ident: str, home=None, loras=None, spare: dict | None = None) -> dict:
    """設定資料集の 1 人を .chara の形にする。シートの PSD（<id>-sheet.psd）と、その人の学習セットも入れる。
    資料に登録した絵のファイルが見つからないときは、同じ人物の前の .chara（spare）が持つ絵を使い、どちらにも無ければ警告に残す"""
    from character_designer import chara_design as charadesign
    b = charadesign.bible(home)
    root = charadesign._home(home)
    c = b.load("characters", ident)
    ch = new(c.get("name", ident), c.get("look", ""), c.get("outfit", ""),
             **{k: v for k, v in c.items() if k not in _OWN + ("name", "look", "outfit")})
    m, files = ch["manifest"], ch["files"]
    # expressions は人物固有の分だけを持つ（既定の 8 種は bible.DEFAULT_EXPRESSIONS が常に足す。
    # 往復のたびに既定が「固有の表情」として資料へ固定されるのを防ぐ）
    m.update(id=ident, eyes=c.get("eyes", {"tags": "", "notes": ""}), expressions=c.get("expressions", []),
             items=c.get("items", []), palette=c.get("palette", []), loras=list(loras if loras is not None else c.get("loras", [])),
             words=dict(c.get("words") or {"prompt": "", "negative": c.get("negative", "")}))
    warnings = []
    before = spare if spare and spare["manifest"].get("id") == ident else {"manifest": {}, "files": {}}

    def missing(what: str, old_arc: str, arc: str) -> bool:
        """置き場から消えた絵を、前の .chara から戻す。戻せたら True。どちらのときも知らせる"""
        data = before["files"].get(old_arc) if old_arc else None
        if data is None:
            warnings.append(f"登録した{what}のファイルが見つからないため、入れていません")
            return False
        files[arc] = data
        warnings.append(f"登録した{what}のファイルが見つからないため、前のキャラクターファイルの絵を使いました")
        return True
    for role, rel in c.get("images", {}).items():
        p = root / rel
        if p.is_file():
            arc = f"images/{role}{p.suffix.lower()}"
            files[arc] = p.read_bytes()
            m["images"][role] = arc
        else:
            old = before["manifest"].get("images", {}).get(role, "")
            arc = f"images/{role}{Path(old or rel).suffix.lower()}"
            if missing(f"絵「{role}」（{p.name}）", old, arc):
                m["images"][role] = arc
    psd = b.BIBLE / "characters" / f"{ident}-sheet.psd"
    if psd.is_file():
        files["sheet.psd"] = psd.read_bytes()
        m["sheet"] = "sheet.psd"
    try:
        from atelier.ai import references as refs
        sets = refs.RefSets().for_target("character", ident)
    except Exception as e:   # 学習セットの記録が読めなくても、キャラクターは書く。ただし無言で落とさず、理由を警告に残す
        sets = []
        warnings.append(f"学習セットを読めなかったため、学習セットなしで書きました（{e}）")
    if sets:
        rs = sets[0]
        m["refset"] = {"name": rs["name"], "words": rs.get("words", ""), "images": []}
        for i, p in enumerate(Path(x) for x in rs.get("images", [])):
            if p.is_file():
                arc = f"refs/{i + 1:03d}{p.suffix.lower()}"
                files[arc] = p.read_bytes()
                m["refset"]["images"].append(arc)
            else:
                old = next((a for a in before["manifest"].get("refset", {}).get("images", []) if Path(a).name == p.name), "")
                arc = f"refs/{i + 1:03d}{p.suffix.lower()}"
                if missing(f"参考画像「{p.name}」", old, arc):
                    m["refset"]["images"].append(arc)
    thumb(ch)
    if warnings:
        ch["warnings"] = warnings   # 呼び出し側（窓の保存・書き出し）が通知に出すための記録。manifest には入れない
    return ch


def to_bible(ch: dict, home=None) -> str:
    """.chara を設定資料集に書き戻す（同じ id は上書き）。返すのは id。学習セットも戻す"""
    from character_designer import chara_design as charadesign
    b = charadesign.bible(home)
    m, files = ch["manifest"], ch["files"]
    missing = [p for p in _referenced(m) if p not in files]
    if missing:
        raise BadFile("manifest が指す絵が中身にありません: " + ", ".join(missing))
    ident = m.get("id") or charadesign.slug(m["name"], home)
    m["id"] = ident
    folder = b.BIBLE / "characters" / ident
    folder.mkdir(parents=True, exist_ok=True)
    c = {"id": ident, "name": m["name"], **m.get("profile", {}), "items": m.get("items", []), "images": {},
         "palette": m.get("palette", []), "eyes": m.get("eyes", {}), "expressions": m.get("expressions", []),
         "loras": m.get("loras", []), "words": m.get("words", {})}
    c.setdefault("look", "")
    c.setdefault("outfit", "")
    if m.get("words", {}).get("negative") and not c.get("negative"):
        c["negative"] = m["words"]["negative"]
    root = charadesign._home(home)
    for role, arc in m.get("images", {}).items():
        dst = folder / f"{role}{Path(arc).suffix}"
        dst.write_bytes(files[arc])
        c["images"][role] = str(dst.relative_to(root))
    if m.get("sheet"):
        (b.BIBLE / "characters" / f"{ident}-sheet.psd").write_bytes(files[m["sheet"]])
    # 資料側だけにあった絵・欄は、上書きで無言に消さない（道具側で描き足した三面図や、資料で直した設定が
    # .chara を開いただけで消えていた。一括生成の開始時の上書きも同じ経路を通る）
    try:
        old = b.load("characters", ident)
    except Exception:   # noqa: BLE001  既存の資料が無い・読めないときは、新しい中身のまま書く
        old = None
    if old:
        for role, rel in (old.get("images") or {}).items():
            c["images"].setdefault(role, rel)
        for key, value in old.items():
            c.setdefault(key, value)
    b.save("characters", c)
    rs = m.get("refset") or {}
    if rs.get("images"):
        from atelier.ai import references as refs
        out, used = [], set()
        for arc in rs["images"]:
            # zip の中では別の場所にある同じ名前の絵を、1 つに重ねない（大文字と小文字だけの違いも、Windows では同じ名前）
            stem, suffix, n = Path(arc).stem, Path(arc).suffix, 1
            while (name := f"{stem}{'' if n == 1 else f'-{n}'}{suffix}").casefold() in used:
                n += 1
            used.add(name.casefold())
            dst = folder / "refs" / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(files[arc])
            out.append(str(dst))
        refs.RefSets().put(rs.get("name") or m["name"], "character", ident, out, rs.get("words", ""))
    return ident


def thumb(ch: dict, size: int = 256):
    """一覧に出す小さな絵（三面図の正面、無ければ色の手本）を thumb.png に入れる"""
    from PIL import Image
    imgs = ch["manifest"].get("images", {})
    arc = next((imgs[r] for r in ("turn-front", "view-front", "color") if r in imgs), None) or next(iter(imgs.values()), None)
    if not arc or arc not in ch["files"]:
        ch["files"].pop("thumb.png", None)
        return
    im = Image.open(io.BytesIO(ch["files"][arc])).convert("RGB")
    im.thumbnail((size, size))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    ch["files"]["thumb.png"] = buf.getvalue()


# ---- 描くときに使う ----

def _split(text: str) -> list[str]:
    return [t.strip() for t in (text or "").replace("\n", ",").split(",") if t.strip()]


def prompt_words(ch: dict) -> tuple[str, str]:
    """描く言葉の前に足す、その人物の変えない言葉（見た目・目・服・描く言葉）と、禁止ワード。同じ言葉は 1 回だけ"""
    m = ch["manifest"]
    p = m.get("profile", {})
    seen, words = set(), []
    for t in _split(p.get("look", "")) + _split(m.get("eyes", {}).get("tags", "")) + _split(p.get("outfit", "")) + \
            _split(m.get("words", {}).get("prompt", "")):
        if t.lower() not in seen:
            seen.add(t.lower())
            words.append(t)
    neg = list(dict.fromkeys(_split(p.get("negative", "")) + _split(m.get("words", {}).get("negative", ""))))
    return ", ".join(words), ", ".join(neg)


def reference(ch: dict):
    """参考画像（IP-Adapter）に渡す絵。学習セットがあれば並べた 1 枚、無ければ三面図の正面か色の手本。無ければ None"""
    from PIL import Image
    m, files = ch["manifest"], ch["files"]
    arcs = list(m.get("refset", {}).get("images", []))
    if not arcs:
        imgs = m.get("images", {})
        arcs = [imgs[r] for r in ("turn-front", "view-front", "color") if r in imgs][:1]
    ims = [Image.open(io.BytesIO(files[a])).convert("RGB") for a in arcs if a in files]
    if not ims:
        return None
    if len(ims) == 1:
        return ims[0]
    from atelier.ai import references as refs
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        paths = []
        for i, im in enumerate(ims):
            p = Path(d) / f"{i}.png"
            im.save(p)
            paths.append(str(p))
        return refs.reference_image(paths)


def lora_choice(ch: dict) -> tuple[list[tuple[str, float]], list[str]]:
    """manifest の LoRA の参照を、手元の LoRA の置き場のファイルに結ぶ。返すのは (選ぶ物, 手元に無い名前)"""
    from atelier.ai import lora
    have = {p.name: p for p in lora.loras()}
    got, gone = [], []
    for r in ch["manifest"].get("loras", []):
        p = have.get(r.get("file", ""))
        (got.append((str(p), float(r.get("scale", 0.8)))) if p else gone.append(r.get("file", "")))
    return got, gone


def lora_refs(chosen) -> list[dict]:
    """描き手の LoRA の選び方（道の文字か、(道, 強さ) の並び）を manifest の参照にする"""
    from atelier.ai import lora
    if not chosen:
        return []
    items = [(chosen, 0.8)] if isinstance(chosen, (str, Path)) else list(chosen)
    out = []
    for p, s in items:
        p = Path(p)
        out.append({"file": p.name, "scale": float(s), "family": lora.family_of(p) if p.is_file() else "",
                    "trigger": lora.trigger_words(p) if p.is_file() else []})
    return out


def for_studio(ch: dict) -> dict:
    """engine.Studio.character に入れる形（描く言葉・禁止ワード・参考画像・LoRA）"""
    words, negative = prompt_words(ch)
    chosen, _gone = lora_choice(ch)
    return {"name": ch["manifest"]["name"], "words": words, "negative": negative,
            "reference": reference(ch), "lora": chosen}


def summary(ch: dict) -> str:
    m = ch["manifest"]
    imgs = m.get("images", {})
    turn = sum(1 for k in imgs if k.startswith(("turn-", "view-")))
    expr = sum(1 for k in imgs if k.startswith("expr-"))
    return (f"{m['name']}: 三面図 {turn} 枚、表情差分 {expr} 枚、参考画像 {len(m.get('refset', {}).get('images', []))} 枚、"
            f"LoRA {len(m.get('loras', []))} 件、シート {'あり' if m.get('sheet') else 'なし'}")
