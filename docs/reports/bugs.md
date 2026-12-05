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
- 状態: 修正済み
- 見つけた日: 2026-12-05 01:21
- 知った所: 配布の検査（test.sh の段）。main の 0471aa5 で足された試験
- 症状: 試験の全部を流すと、tests/test_report_regressions.py の BibleErrorTest が bible.body_plan を呼ぶ所で FileNotFoundError になる（casts の下の body-plans.json を、一時フォルダーの下で探す）。先に流れる別の試験が、chara_design の bible() で全域の bible.ROOT を一時フォルダーに向けたまま戻さず、BibleErrorTest の setUp がその値を元の値として控えるため（担当の調べ。この試験のファイルだけを流すと通る）。Actions は test.sh を流さないので、main のチェックは通ったままになっている
- 再現の手順: QT_QPA_PLATFORM=offscreen ATELIER_SRC=<AtelIer の置き場> bash .claude/hooks/test.sh
- 直したコミット: 0d23f06（claude/SYNC-20261205 の PR でマージ）
- 修正版:
- 直した日: 2026-12-05 01:27
- 担当: Agent（B-001 の担当）（2026-12-05 01:21）

## B-002 試験 test_images_follow_layout_and_references_resolve が落ちる。library_check が、試験の中の見本の絵の名前 2 つを壊れた参照に数える
- 重さ: 重い
- 状態: 修正済み
- 見つけた日: 2026-12-05 01:21
- 知った所: 配布の検査（test.sh の段）。main の 0471aa5 で足された試験
- 症状: tests/test_report_regressions.py の test_missing_images_are_skipped が、一時フォルダーに作る見本の manifest に、bible の下の hero の絵 2 つ（view-front と expr-smile）の名前を書いている。tools/library_check.py --check が、この 2 つをリポジトリの絵への参照と読んで「壊れた参照 2」で 1 を返す
- 再現の手順: python3 tools/library_check.py --check
- 直したコミット: 65cc85a（claude/SYNC-20261205 の PR でマージ）
- 修正版:
- 直した日: 2026-12-05 01:27
- 担当: Agent（B-002 の担当）（2026-12-05 01:21）

## B-003 試験の中に、全域の bible.ROOT と BIBLE を一時フォルダーに向けたまま戻さない物がある。あとに流れる試験が、流す順番で落ちる
- 重さ: 軽い
- 状態: 未修正
- 見つけた日: 2026-12-05 01:27
- 知った所: B-001 の担当の調べ
- 症状: chara_design の bible() は全域の置き場を差し替える。呼んだあとに戻さない試験があると、あとの試験が一時フォルダーを製品の根として読む。B-001 では、落ちた試験の側で ROOT を明示して直した。戻していない試験そのものは、まだ探していない
- 再現の手順: 試験の全部を流す（B-001 はこの形で落ちた）
- 直したコミット:
- 修正版:
- 直した日:

## B-004 記録の基準のテストが、決まりの名前（条件の形の「指摘されたら直す」）を、反応の引用と数えて落ちる
- 重さ: 軽い
- 状態: 修正済み
- 見つけた日: 2026-12-05 18:30
- 知った所: 配布の precheck（2026-12-05）
- 症状: tests/test_record_policy.py の形が、条件の形（たら、たとき、ても）を通す例外を「言われ」にだけ持っていました。決まりの名前の行で、テストの一式が落ちました
- 再現の手順: CLAUDE.md に「指摘されたら直す」の行を入れて、python3 -m unittest tests.test_record_policy を動かす
- 直したコミット: 1a85843
- 修正版:
- 直した日: 2026-12-05 18:30
