# バグの帳簿

直していないバグと、直した記録です。1 件 1 節で、`.claude/skills/bug-first/scripts/bugs.py` が読み書きします（bug-first）。
重さは 致命的・重い・軽い、状態は 未修正・修正中・確認待ち・修正済み・対象外 です。致命的は、今の作業を止めて修正版を出します。
漏洩のバグでは、漏れた値そのものを書きません。場所と種類だけを書きます。

<!-- 節の形（bugs.py --add が作ります。手で足すときも同じ形にし、B-NNN は次の番号にします）

## B-NNN 保存のあとに起動しない
- 重さ: 致命的
- 状態: 未修正
- 見つけた日: 2026-01-01 09:00
- 知った所: ユーザーの発言
- 症状: 設定を保存して閉じると、次の起動でウィンドウが出ない
- 再現の手順: 設定を開く、保存を押す、閉じる、起動する
- 直したコミット:
- 修正版:
- 直した日:
-->

## B-001 試験 test_unknown_body_plan_raises_bible_error_not_system_exit が、BibleError ではなく FileNotFoundError で落ちる
- 重さ: 重い
- 状態: 未修正
- 見つけた日: 2026-12-05 01:21
- 知った所: 配布の検査（test.sh の段）。main の 0471aa5 で足された試験
- 症状: tests/test_report_regressions.py の setUp が ROOT を一時フォルダーに差し替えるが、そこに casts/body-plans.json が無いので、bible.body_plan が設計図の一覧を読む所で FileNotFoundError になる。Actions は test.sh を流さないので、main のチェックは通ったままになっている
- 再現の手順: QT_QPA_PLATFORM=offscreen ATELIER_SRC=<AtelIer の置き場> bash .claude/hooks/test.sh
- 直したコミット:
- 修正版:
- 直した日:
- 担当: Agent（B-001 の担当）（2026-12-05 01:21）

## B-002 試験 test_images_follow_layout_and_references_resolve が落ちる。library_check が、試験の中の見本の絵の名前 2 つを壊れた参照に数える
- 重さ: 重い
- 状態: 未修正
- 見つけた日: 2026-12-05 01:21
- 知った所: 配布の検査（test.sh の段）。main の 0471aa5 で足された試験
- 症状: tests/test_report_regressions.py の test_missing_images_are_skipped が、一時フォルダーに作る見本の manifest に bible/characters/hero/view-front.jpg と expr-smile.jpg を書いている。tools/library_check.py --check が、この 2 つをリポジトリの絵への参照と読んで「壊れた参照 2」で 1 を返す
- 再現の手順: python3 tools/library_check.py --check
- 直したコミット:
- 修正版:
- 直した日:
- 担当: Agent（B-002 の担当）（2026-12-05 01:21）
