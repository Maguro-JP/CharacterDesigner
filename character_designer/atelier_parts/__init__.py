"""人物専用の描き方・測り方・検品の部品。AtelIer は、この置き場があればここの物で人物を描く（AtelIer の atelier/specialties.py）。

AtelIer は何でも描く道具なので、人物（目・口・手・髪・骨組み・人物の検品）の作り込みはここに入れる。AtelIer は道具だけを持ち、
人物の部品は持たない。

ここのファイルは `atelier.person.<名前>` として読まれる。互いを読むときも `from atelier.person import ...` と書く
（この置き場の名前で読むと、同じ部品が 2 つ読まれて、読んだ模型も 2 つ持つ）。
AtelIer が見るのは次の 3 行。この行は動かさずに読まれるので、数をそのまま書く。
"""
API = 1              # 口の版。AtelIer の atelier/specialties.py の api と同じ物だけが読まれる
REVISION = 6         # 中身の版。部品を変えたら 1 つ上げる
NEEDS = "0.1.512"    # 要る AtelIer の版
