"""キャラクターの一括生成: .chara の組から、三面図と表情差分をまとめて描く。

頼みの一覧から絵を描く一括生成（atelier/ai/batch.py）とは別の物で、人物ごとに設定資料へ描き足して .chara に戻す。
本体の側に置くと本体がキャラクターデザインを読むことになるので、キャラクターデザインの側に置く。
"""
from __future__ import annotations

from pathlib import Path


def chara_jobs(paths) -> list[dict]:
    """キャラクターの一覧（.chara の組）を、まとめて描く物の並びにする。読めないファイルは理由を付けて返す"""
    from character_designer import chara_file as charafile
    out = []
    for p in paths:
        try:
            ch = charafile.load(p)
            out.append({"path": str(p), "name": ch["manifest"]["name"], "chara": ch})
        except charafile.BadFile as e:
            out.append({"path": str(p), "name": str(p), "error": str(e)})
    return out


def run_charas(jobs: list[dict], painter, seed: int = 0, what=("turnaround", "expressions"), say=lambda m: None,
               stopped=lambda: False, home=None, size=None) -> dict:
    """キャラクターごとに三面図と表情差分（what）を描き、.chara に足す。1 人が失敗しても残りを描き続ける"""
    from character_designer import chara_design as charadesign
    from character_designer import chara_file as charafile
    from atelier.ai.engine import Stopped
    out = {"done": [], "failed": [], "stopped": False, "total": len(jobs)}
    for k, j in enumerate(jobs, 1):
        if stopped():
            out["stopped"] = True
            break
        if j.get("error"):
            out["failed"].append((k, j["name"], j["error"]))
            continue
        ident = None
        try:
            ident = charafile.to_bible(j["chara"], home)
            for i, key in enumerate(what):
                if i and stopped():   # 人物の合間だけでなく、追加資料の合間でも止まれるようにする
                    raise Stopped()
                say(f"一括生成 {k}/{len(jobs)}: {j['name']}の{dict((e[0], e[1]) for e in charadesign.EXTRAS)[key]}")
                charadesign.run_extra(key, painter, ident, seed + k, say=say, home=home, size=size)
            charadesign.sync_chara(ident, j["path"], home)
            out["done"].append(j["path"])
        except Stopped:
            # 途中まで描いた分は .chara へ戻してから止める（資料だけ進んで .chara と食い違うのを残さない）
            if ident:
                try:
                    charadesign.sync_chara(ident, j["path"], home)
                except Exception as e:   # noqa: BLE001  戻すのに失敗しても止める。ただし、戻せなかったことは知らせる
                    from atelier.ai.engine import explain
                    out["failed"].append((k, j["name"], f"止めるまでに描いた分を {Path(j['path']).name} に保存できませんでした: {explain(e)}"
                                                        "（設定資料と .chara が食い違っています）"))
            out["stopped"] = True
            break
        except Exception as e:   # noqa: BLE001  1 人の失敗で残りを止めない
            from atelier.ai.engine import explain
            note = ""
            if ident:
                # 部分的に成功した分は .chara へ戻し、資料と .chara の食い違いを残さない。戻せなければその旨を理由に残す
                try:
                    charadesign.sync_chara(ident, j["path"], home)
                    note = "（途中までの生成結果は .chara に保存しました）"
                except Exception:   # noqa: BLE001
                    note = "（設定資料と .chara が食い違っている可能性があります）"
            out["failed"].append((k, j["name"], explain(e) + note))
    return out
