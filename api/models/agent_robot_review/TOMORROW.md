# 明日の実験メニュー

2026-10-10実行済み: [初回・校正復旧後の結果](DAY1_2026-10-10.md)。side登録復旧を確認し、検査を再開済み。
新画像のDecisions API比較2回は完了。現在は手首姿勢を変更するhub実行経路が未対応。
下向きhoverの計画候補は得られたが、関節指令を直接送る試作の実行はしていない。

2026-10-09作成。入口は `bash models/agent_robot_review/bench.sh`。
workspaceルートで実行する。最初はこれだけでよい:

```bash
bash models/agent_robot_review/bench.sh quickcheck
```

照明が戻っていれば、画像→校正と状態→工具overlay→フラスコ検出→hover計画の順に進む。
失敗した段階で停止し、結果のフォルダと次の操作を表示する。
**quickcheck / observe / geometry / plan は腕もグリッパーも動かさない。**
`completed` は診断処理の完了で、把持可能や工具一致の認定ではない。

## 時間別に選ぶ

| 使える時間 | 実施すること | 得たい答え |
|---|---|---|
| 最初の5分 | 照明を点けて `quickcheck` | 今止まる原因は画像・校正・対象・IK・経路のどれか |
| ロボットを使わない数分 | `decisions` で通信なし確認→必要な2条件だけ `--live` | 前セッションのDecision API比較を小さく再開 |
| さらに10分 | `tool-overlay.jpg` を見て、必要なら `geometry` を再実行 | 開口・工具取付角・カメラとの位置対応が正しいか |
| さらに10分 | モデル/校正が正しければ `plan`。フラスコ位置を変えて再度 `plan` | 接近候補の可到達性が配置に依存するか |
| 実機操作できる時間 | 既存手順でzeroを確認し、空閉じの `baseline` | 空閉じの開口の実測範囲はいくつか |
| 把持の実行経路が整った後 | まず中央で1試行。成功後に別配置2か所を各1試行 | 未見配置でも同じコードで掴めるか |
| 上の3配置が成立した後 | 各配置を計3回まで追加し、計9試行 | 一発成功・再試行・介入の傾向。大規模認証ではない |

時間は目安。画像不良や校正不良のまま下流を試す必要はない。
最初から9試行を回さず、中央1回→別配置各1回→反復の順に広げる。
同じ入力の検出を繰り返すより、失敗原因を直すか配置を変えた観測に時間を使う。

## 個別コマンド

```bash
# メニュー。実機へ接続しない
bash models/agent_robot_review/bench.sh list

# 現行hubを模擬入力で検証 + 全オフラインテスト。実機へ接続しない
bash models/agent_robot_review/bench.sh offline

# 最新画像の利用可否だけ。失敗時はSAMや腕の状態取得に進まない
bash models/agent_robot_review/bench.sh observe

# 最新画像・登録校正・現在姿勢・工具overlay。人が輪郭を確認する
bash models/agent_robot_review/bench.sh geometry

# 現在のフラスコ支持位置の150 mm上に顎点を置くhover候補の診断
bash models/agent_robot_review/bench.sh plan --height-mm 150

# まとめて上記を実施。対象名も変更可能
bash models/agent_robot_review/bench.sh quickcheck --object culture_flask --height-mm 150

# 空閉じ測定の説明を表示するpreview。閉じない
bash models/agent_robot_review/bench.sh baseline

# 過去の診断と、記録済みの実機試行を集計
bash models/agent_robot_review/bench.sh summary
```

150 mmは観測用hoverの実験パラメータで、フラスコから測った把持高さではない。
コードは支持位置を毎回再検出し、鉛直方向・工具・関節範囲をhubから読む。
`plan` は現行hubの補償目標を計算し、IKで失敗すれば高価な経路検査を省く。
全経路を診断するので、以前のように30 mmずつ実機を動かして進めるものではない。

`--arm`、`--camera`、`--runs`、`--hub-root` はサブコマンドより前:

```bash
bash models/agent_robot_review/bench.sh --camera side --arm arm1 quickcheck
```

環境に応じて `WETROBO_REVIEW_PYTHON` と `WETROBO_HUB_ROOT` で設置場所を指定できる。
既存のrobot-test環境で実行でき、新しいパッケージのインストールは不要だった。

## 空閉じ基準の測定

この項目だけは `--execute` を付けるとグリッパーが動く。
顎の中が空であることを画像と現場で確認し、hubのleaseを取得する。
腕がzeroでなければ、まず既存の経路確認付き手順で `Arm.go_zero()` を実施する。
このランナーはzeroへ自動移動しない。zero確認はprofileの可動関節と実測の差で行う。

```bash
# 空のグリッパーを2回開閉し、最後は開いた状態にする
bash models/agent_robot_review/bench.sh baseline --cycles 2 --execute --empty-verified
```

`--empty-verified` は現在の顎が空という操作者の宣言であり、自動検出の代用ではない。
自分の有効なlease、利用可能な最新画像、確認済みdirective、zero姿勢が必要。
lease tokenは引数やログに書かずhubの本人用保存先から読む。
新たなleaseを勝手に取り直さず、呼び出し元のleaseを更新して使う。終了後の解放はhubで行う。

各開閉の実測開口と画像を保存し、空閉じの中央値・最小・最大を出す。
撮影失敗や開口不追従では停止を要求し、以降の開閉を実行しない。
空閉じの値だけから「フラスコを掴んだ」閾値を自動生成しない。
少数回では分布の裾まで評価できないため、後の把持画像・実測との比較材料にする。

## 把持試行の記録と集計

評価の意味を [GRASP_EVALUATION.md](GRASP_EVALUATION.md) に固定した。
一つの初期配置からの試行を一つのepisodeとし、再試行数を `--attempts` に入れる。
同じepisode IDは二重登録できない。方策、評価仕様、証拠ファイルをrun内へコピーしてhashを残す。
表示される成功数は操作者のラベルの集計であり、自動判定した成功率ではない。

以下の `実行した方策.py` と `試行後の画像.jpg` は、その試行の実ファイルに置き換える。
この記録コマンド自体はロボットを動かさない。

```bash
bash models/agent_robot_review/bench.sh record \
  --episode day1-centre-01 \
  --policy 実行した方策.py \
  --verifier models/agent_robot_review/GRASP_EVALUATION.md \
  --condition centre \
  --outcome unknown \
  --attempts 1 \
  --elapsed-s 60 \
  --interventions 0 \
  --evidence 試行後の画像.jpg \
  --note '閉鎖後に対象が遮蔽され、保持を確認できない'

bash models/agent_robot_review/bench.sh summary
```

`--outcome` は `success / failure / unknown`。方策hash・評価仕様hash・配置条件別に集計する。
unknownを分母から捨てない。一発成功と再試行込み成功を分ける。
計画診断だけを把持episodeとして登録しない。人の手助けは `--interventions` に入れる。

## 出力と再開

全実行は `runs/日時-ランダムID/` に保存し、同日の再実行でも上書きしない。
`result.json` に段階ごとの所要秒数・状態・失敗理由を逐次保存する。
通常の例外やCtrl-Cでも、それまでの記録を残す。
終了コードは0=処理完了、2=前提条件不足、1=実行エラー。

生成した観測画像・工具overlay・対象マスクは本人の解析ページにも保存する:
http://100.64.0.1:8090/analysis/labowner

再開は同じコマンドを再実行する。過去の合格結果を使って観測や校正確認を省略しない。
明るい保存画像を現在画像として渡す機能は設けていない。
現在の暗画像で `quickcheck` を実行し、画像段階で終了することを確認済み。

## Decision APIも同じ入口で試す

別セッションの `models/decisions_api/` のクライアント・8問・画像変換・採点を再利用する。
既存の実験ファイルと中断結果は書き換えない。
[公式Decisions API仕様](https://developers.openai.com/api/docs/guides/decisions)を2026-10-09に確認。

まず保存済み `evaluation_data/side_000` の正立と切り出しの2条件を、通信なしで準備する:

```bash
bash models/agent_robot_review/bench.sh decisions
```

同じ2条件を実通信で比較する場合:

```bash
bash models/agent_robot_review/bench.sh decisions --live --max-calls 2
```

これは新しい小規模比較。**1条件につき8問まとめて1回**なので、最大2回の通信で16回答。
既定は1画像、正立とcrop、比較ごとの予算$0.10、開始間隔6.2秒以上。
予算は実応答の入力トークンと標準単価から集計し、呼出し前に保守的な費用予約を行う。
請求書の実額ではなく、他セッションや他の比較の費用は含まない。API側の課金上限ではない。
上限値は `--budget-usd` で指定でき、過去の方針に合わせ最大$0.90まで。

4条件を必要とするときだけ広げる:

```bash
bash models/agent_robot_review/bench.sh decisions \
  --modes upright,crop,sideways,text_only --live --max-calls 4
```

新しい観測で比較したい場合は、照明を戻した後で1画像だけ収集する:

```bash
bash models/agent_robot_review/bench.sh decisions-capture
```

腕のlease・動作APIを使わず、RGB、撮影時の回転、flask/gripper検出枠、ラベル雛形を
表示されたrunの `data/` に保存する。暗画像なら検出・API送信に進まない。
次の `DATA_DIR` は実際に表示された `runs/日時-ID/data` に置き換える:

```bash
bash models/agent_robot_review/bench.sh decisions --data DATA_DIR --frame-id side_000
bash models/agent_robot_review/bench.sh decisions --data DATA_DIR --frame-id side_000 --live --max-calls 2
```

新画像の正解は**全てunknownから開始**する。`data/review/` の正立画像とcropをそれぞれ見て、
`data/review_labels.json` のreviewer・理由・値を編集する。`status` は確認済み項目を
`visual_review`、見えない項目は `unknown` / `value: null` のままとする。
実通信前にラベルを固定して、以前のreviewツールで適用できる:

```bash
/home/user/miniforge3/envs/robot-test/bin/python3 models/decisions_api/review.py \
  --data DATA_DIR --apply DATA_DIR/review_labels.json
```

未採点のままAPI出力を見ることもできるが、accuracy/Brierの根拠には使わない。
検出されないことを自動的に「ない」とラベル付けしない。
「台にある=yes、フラスコが見える=no」などの食い違いは `consistency_flags` に出す。
これは確認を促すフラグで、モデルの確率を修正する処理ではない。

今回の比較を途中再開する場合、表示されたrun内の **decisions/ ディレクトリ**を指定する:

```bash
bash models/agent_robot_review/bench.sh decisions \
  --data DATA_DIR --frame-id side_000 --modes upright,crop \
  --resume COMPARISON_DIR --live --max-calls 2
```

データ・ラベル・質問・前処理・予算が同じことを確認し、完了済み送信を飛ばす。
HTTP 429はその場で終了し、長時間待機や自動連打をしない。
通信タイムアウトなど送達不明の場合は自動再送を拒否する。結果ファイルを確認してから扱う。
比較ごとの排他ロックも設け、同じ出力先へ二つのプロセスから同時送信しない。

前セッションの156条件の大規模バッチを再開する場合は、引き続き既存の入口を使う:

```bash
/home/user/miniforge3/envs/robot-test/bin/python3 models/decisions_api/batch_evaluate.py --resume
```

この大規模再開には今回の `--max-calls 2` は適用されない。
明日はまず新しい状態を1画像×2条件で比較し、必要なら大規模評価を続ける方が効率的。
前回はキャップ判定の失敗や述語間の不整合があったため、Decision出力は参考情報として記録し、
動作許可・衝突判定・把持成功の自動認定には接続しない。

## まだ動作に接続していないもの

hoverから把持までの自動実行は未配備。`plan --execute` は引数エラーにする。
今回見つけた開口を反映しない衝突モデル、未収束IK、固定関節、実軌道の確認を
整えてから既存hubの動作経路へ統合する。診断が通るだけではこれらは解決しない。
透明フラスコの実際の接触位置と把持後の判定も現場の画像で確認が必要。

この制約があるため、明日の最初の成果は「一つの大きな把持スクリプトを試す」ことではなく、
どの前提が整っているかを短いコマンドで確定し、足りない箇所だけ直すことになる。
