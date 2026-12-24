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
- 修正版: 0.5.44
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

## B-005 道具（tools/gen/filters.py）で描く前の判定が ImportError で落ち、言葉から描く道具が動かない
- 重さ: 重い
- 状態: 修正済み
- 見つけた日: 2026-12-24
- 知った所: 部品を移したあとの試験の一式（13 件が同じ訳で落ちた）
- 症状: 判定を AtelIer の部品から読んでいた。AtelIer がその部品を持たなくなったので、描く前に必ず落ちた
- 再現の手順: python3 -m unittest tests.test_baseline tests.test_free_dict tests.test_qc_legs
- 直したコミット: 判定を tools/gen/child_safety.py に置き、このリポジトリだけで動く形にした
- 修正版: 0.5.44
- 直した日: 2026-12-24

## B-006 体の点を読めない絵のアタリで、膝・足首・頭の印が絵の体とずれる
- 重さ: 重い
- 状態: 修正済み
- 見つけた日: 2026-12-24
- 知った所: 拡張の有無を並べた比べ（AtelIer の atelier/bench/with_without.py）
- 症状: 体の点を読む模型が無いときや、点が読めないときの見当（atelier_parts/figure_guess.py）で、立ち姿の膝の印が腿の途中に、頭の丸が頭より大きく出る
- 再現の手順: AtelIer で python3 -m atelier.bench.with_without 出力 library/samples/people/anime-ideal-female.png を流し、アタリの絵を見る
- 直したコミット: 胸の肌を顔から外す、腿に触れた手の先で腕を止める、真っすぐな腕の肘を割合で直す（atari_body.py、figure_guess.py）
- 修正版: 0.5.45
- 直した日: 2026-12-24

## B-007 手の検品が、握る手・拳・頬に当てた手の正しい形を崩れと言う
- 重さ: 重い
- 状態: 一部を修正（正しい手 69 の誤った指摘 54 → 45。崩れた手 22 は 22 のまま、大きさと左右を変えても減らない）
- 見つけた日: 2026-12-24
- 知った所: AtelIer の手の固定の見本（library/handqc）
- 症状: 正しい手を崩れと言い、描き直しに回して崩す
- 原因: 関節を絵の平面の上でだけ測り、手前や奥へ曲げた指を、真っすぐで短い指・色の外れた指・足りない指と数えた
- 再現の手順: AtelIer と一緒に python3 -m unittest test_finger_count を動かす（FoldedTowardTheViewer）
- 直したコミット: 指摘を立体の関節で確かめ直す（hand_solid.py）
- 修正版:
- 直した日: 2026-12-24

## B-008 アタリで顔を肌から読む間、AtelIer の画面が何度も止まる
- 重さ: 重い
- 状態: 修正済み
- 見つけた日: 2026-12-24
- 知った所: AtelIer の窓の本物の経路で、画面のスレッドが 0.3 秒より長く止まった所のスタックを取った記録
- 症状: 肌の出た服の人物を描くと、アタリの間に 0.3〜1.6 秒の止まりが続く。1024×1536 の絵では、この計算だけで 73〜115 秒掛かり、1 回に最長 3 秒ほど止まる
- 原因: atari_body._split_skin が、半径を大きくしながら円の型で scipy の binary_opening を掛けていた。裏のスレッドの計算だが、GIL を離さないので画面も待つ
- 再現の手順: AtelIer と一緒に python3 -m unittest test_skin_split を動かす
- 直したコミット: 塊の外までの距離で比べる（atari_body._open_disk）。形は画素まで同じ
- 修正版: 0.5.53
- 直した日: 2026-12-24

## B-641 背景のある絵のアタリで、人物の骨組みが背景の壁や灯りの上に引かれる
- 重さ: 重い
- 状態: 修正済み（顔を確かめられない絵は人物の線を引かずに訳を残す。体の形が背景とつながる絵は、分け直した人物の形と、裾や袖口の先に続く肌の上にある線だけを引く。背景と色の近い袖など、人物の形から切れる腕は引かない）
- 見つけた日: 2026-12-24
- 知った所: AtelIer の Pro の工程を、体の点の模型も部位分けの模型も無い形で流した絵
- 症状: 橙色の壁の部屋の人物で、頭の丸と体の線が絵の左上の壁に出る
- 原因: 一番上の大きな肌色の塊を顔とみていた（figure_guess.face）。肌に近い色の壁・灯り・看板・手も顔になった。主役の形に背景が入った絵でも、その形から肩・腰・脚を測っていた（atari_body.mask_frame）
- 再現の手順: AtelIer と一緒に python3 -m unittest test_atari_on_person を動かす
- 直したコミット: 背景のある絵だけ、顔を目の対か囲む髪で確かめ、骨組みの頭が顔と合うかを見る（figure_guess.sure_face、eyes_in、atari_body._on_person）。体の形が背景とつながっていれば、人物の形を色の段差で分け直し、その上にある線だけを残す（atari_body.person_shape、_only_on）。形から切れた先の肌（_own_limbs）と、同じ首に載る別の骨組み（_by_paper など）で、合っている肩・腰・腕・脚を残す
- 修正版:
- 直した日: 2026-12-24
