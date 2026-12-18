# SO101 native API

Piper の `hub.motion.Arm` と `robot.rpc` を参考にした、SO101 用のローカル API。
シリアル接続・キネマティクス・RGB/RGB-D カメラを常駐させ、軌道補間、実測、
接触候補検出、補正、複数操作を Python 内で実行する。
低レベルループに LLM 呼び出しはない。

## Piperの知見を必要な時に取り出す

```python
arm.knowhow("フラスコ 横置き 掴む")     # ローカル検索のみ、機器アクセスなし
view = arm.prepare_grasp("フラスコ 空振り")  # 最新画像・深度・関連知見を一括取得
```

65件のmethod記録と25件のskillをローカル検索し、SO101向けに整理した10項目から
通常4件を返す。出典パス・ハッシュ・元の実験の限界を保持する。索引化は全文を
LLMが読んだことでも、SO101実機で検証したことでもない。出典変更時には要確認とする。
検索履歴は `~/.local/state/so101-control/knowhow.jsonl` の `retrieved` として記録する。
Piperのライブlesson DBはこのcheckoutに無いため検索対象外。
CLIは `python knowhow.py '空振り 片指' --limit 2`。

把持直前は最終姿勢の `prepare_grasp` 画像で左右の指を別々に確認する。
`view["judgment_fields"]` の unknown/None を実際の観測で埋めて渡す:

```python
result = arm.grasp_reviewed(
    view, judgment, camera="wrist", idempotency_key="flask-grasp-001",
    lift_m=.015, keep_pitch=True)
```

`judgment` は左右各指の `placement` / `evidence`、`target_in_gap`、
`opposing_sides`、`target_moved`、`bounded_trial_justified`、`depth_limitations`。
placementは `beside_target / above_target / on_top_or_rim / occluded / unknown`。
自動視覚検出ではなく、呼び出し側が行った画像判断の構造化である。
両指の側面配置が不明、片指だけ上面接触、対象移動、古い/変更された画像、
観測後の姿勢変化では閉動作を送らない。追加の人への承認質問は不要。
位置合わせはこの観測より前に行う。観測後のalignmentを一緒に渡すと拒否する。
通過後は既存の接触候補付き閉動作・短い上昇・撮影が1呼び出しで走る。
`grasp_lift`/`phase` は低レベルの検討済みシーケンス用に残す。
空振り時は関連回復知見を結果に添える。実機の再試行・STOP解除は自動化しない。

## LLM判断を動作の区切りだけにする

現在の標準手順は「粗い接近を一括実行 → 最後の画像で位置合わせ →
把持と短い上昇を一括実行 → 結果確認」。途中の微小移動ごとに画像を見直さない。
`approach()` は開く・移動・撮影を1呼び出しにまとめ、Cartesian 移動は
既定1回、モデル許容誤差20 mmで実行する。20 mm以下の移動はこの許容誤差内
として省略されるので、最後の小さい補正には適した `tolerance_m` を明示する。
必要な経路点はまとめて渡せる。関節移動は指定した終点へ1回で進む。

```python
# 現在のシーンから検討済みの接近経路。古い座標を再利用しない。
result = arm.approach(
    reviewed_moves, open_percent=28, idempotency_key="tube-approach-001")
print(result["overview"])  # ここだけ画像で最終位置合わせを判断

result = arm.grasp_lift(
    alignment=reviewed_final_moves, close_percent=0, lift_m=0.035,
    speed_percent_s=2, idempotency_key="tube-grasp-001")
print(result["overview"])  # チューブが追従したことを確認
```

`grasp_lift()` は最終補正・接触候補検出付き閉動作・10〜50 mmの試験上昇・撮影。
接触候補が得られなければ上昇せず、画像を取得して戻る。電流・負荷異常、
移動残差超過などでも後続動作を進めない。閉動作と上昇の間にはLLM呼び出しがない。
これらは既存の `/v1/actions` を使う標準ライブラリのクライアント関数で、
サーバー再起動は不要。`phase(steps, idempotency_key=...)` で一般の連続操作も
同じ形式にできる。同期呼び出しでは途中停止時も終端画像を取得し、
結果、所要時間、実測状態、overview をまとめて返す。
`wait=False` はジョブを即時返す方式で、途中停止後の追加撮影は呼び出し側で行う。
実機再試行や STOP 解除は自動では行わない。同じキーによる再照会で返る
追加撮影は現在時点の画像であり、過去の動作直後の画像とは限らない。

## 起動

作業ディレクトリ `/home/user/src/google/so101_control` で:

```bash
sg dialout -c 'uv run --no-project --python /home/user/miniforge3/envs/lerobot/bin/python api_server.py'
```

接続先は `http://127.0.0.1:8091`。シリアルのプロセスロックを起動中保持する。
従来のシリアル CLI と同時実行しない。カメラもこのプロセスが使用する。
起動・終了でサーボを有効化、脱力、原点復帰、再設定しない。
終了時は STOP を立て、実行中の制御を終了して保持トルクを残す。
`api.pid`、`api.log`、STOP、実行記録は
`/home/user/.local/state/so101-control/`。

## Python

```python
from api_client import Arm

arm = Arm()
state = arm.state()                         # 実測位置、電流、負荷、異常、STOP
view = arm.observe()                        # 最新RGB・取得可能な深度・実測値
print(view["overview"])

# 現在の映像を確認済みで、次の動作が承認された作業範囲にある場合。
arm.resume()                               # STOPだけ解除。サーボの再有効化はしない
print(arm.preview({
    "op": "move_by", "dz": 0.02, "tolerance_m": 0.008
}))                                        # 実機書き込みなし
job = arm.move_by(dz=0.02)                  # モデル座標で上へ20 mm
job = arm.grip(28)                          # 開き率。0閉、40が現在の確認範囲上限
arm.stop()
```

角度は **degrees**、移動は **robot_model の metres**、グリッパーは **percent**。
Piper の radian / ratio をそのまま渡さない。
`tip_model_m` はモデルの固定指先フレームで、実物の把持中心ではない。
現在のカメラと指先の絶対位置には cm 単位のずれがある。`move_by` は相対移動用。

## 一度の要求で連続実行

```python
job = arm.run([
    {"op": "move_by", "dz": 0.02, "tolerance_m": 0.008},
    {"op": "grip", "percent": 28},
    {"op": "observe", "checkpoint": True},
], idempotency_key="reviewed-retreat-001", wait=False)

print(arm.job(job["id"]))                   # queued / running / completed 等
# 実行中でも別クライアントから即時要求できる
arm.stop("operator stop")
```

`checkpoint: true` でその操作の後に停止し、`review_required` を返す。
未実行部分は自動再開しない。再確認後、残りの操作を新しいキーで送る。
`grip` の `require_contact: true` は接触候補がないとそこで停止する。
接触候補は把持成功ではない。物体が追従する映像を確認してから持ち上げ成功とする。

全操作の構文を最初に検証し、各動作の経路は直前の実測位置から検証する。
実行中の別動作はキューに積まず `409` を返す。
同じ `idempotency_key` と内容を再送しても動作を重複させない。
同じキーで異なる内容を送ると拒否する。キーと結果はディスクに保存され、
プロセスが途中終了した動作は `interrupted` となり、自動再実行しない。
通信タイムアウトは動作停止を意味しない。ジョブ照会または STOP を使う。

## 操作

| op | 引数 | 動作 |
|---|---|---|
| `move_joints` | `delta_deg: {joint: degrees}` または `target_deg` | 既存の実機制御で移動。`simultaneous`、`tip_floor_z_m` 指定可 |
| `move_by` | `dx,dy,dz`、`tolerance_m`、`max_passes`、`keep_pitch` / `pitch_deg` / `dpitch_deg` | 局所IKと実測残差補正。`keep_pitch:true` は手首屈曲を補償してピッチを維持。`pitch_deg` はツールピッチ（lift+elbow+wrist flex）を指定値へ、`dpitch_deg` は現在値からの変化量。変位 0 なら先端位置を保ったまま向きだけ変える。大きな変更は 1 パス 20° ずつ |
| `grip` | `percent`、`speed_percent_s`、`contact_preload_percent`、`require_contact` | 既存の開閉・接触候補検出 |
| `observe` | `checkpoint` | 各カメラから要求後の新しいフレームを取得し、状態と画像パスを返す |

下方向移動には確認した `tip_floor_z_m` が必要。
`move_by` は1要求80 mmまで、1セグメント24度まで、既定3回まで。
補正は目標を積み増さず、最初の目標への残差で行う。
`within_tolerance: false` は `review_required` となり、後続動作を実行しない。
到達許容誤差の既定値8 mmもモデル内の値であり、物体位置の精度保証ではない。

`keep_pitch` は既定 false。true では肩・肘・手首屈曲の合計角を操作開始時の値に
保ち、上下移動中のチューブの傾き変化を抑える。水平移動では旋回角が変わり得るため、
6自由度の姿勢固定ではない。既存の関節範囲・経路検査を通し、手首の可動域を
超える要求は姿勢固定を勝手に外さず拒否する。位置残差に加えて実測ピッチ誤差が
3度を超えた場合も `review_required`。`grasp_lift(keep_pitch=True, lift_m=.015)`
で試験上昇に使える。指定距離が現在の手首の可動域で可能か preview で確認する。
新しいカメラ位置での実機試験ではモデル上昇11.4 mm、ピッチ誤差1.05度で、
チューブの追従と把持を画像確認。完全なラック外への取り出しは未実施。
記録は `new_cameras_grasp_review.json`。関連APIテスト26件が通過。

相対 action clipping は従来どおり無効。
電流・実負荷・機器異常・メーカーの温度保護・関節範囲・確認済み経路の検査は
既存制御と共通。未解決の正方向 wrist-roll 抵抗（約 -96度）を通る要求は拒否する。
一時的なゲイン・速度設定は各セグメント後に復元する。
失敗時は STOP を保持し、後続動作を打ち切る。

## HTTP / CLI

| endpoint | 用途 |
|---|---|
| `GET /v1/state` | 実測状態。実行中は制御ループの最新サンプルと `age_s` |
| `GET /v1/capabilities` | 単位・対応操作・制約 |
| `POST /v1/preview` | `{"step": {...}}`。書き込みなし |
| `POST /v1/actions` | `{"idempotency_key": "...", "steps": [...]}` → ジョブ |
| `GET /v1/jobs/<id>` | 進捗、各操作の時間・結果・記録先 |
| `POST /v1/observe` | `{}`。新しい画像と状態 |
| `POST /v1/stop` | `{"reason": "..."}`。動作スレッドと独立した停止要求 |
| `POST /v1/resume` | `{}`。健全性と保持状態を読み直して STOP 解除 |

```bash
python api_client.py state
python api_client.py observe
python api_client.py preview --json '{"op":"move_by","dz":0.02}'
python api_client.py run --key retreat-001 --no-wait \
  --json '[{"op":"move_by","dz":0.02},{"op":"observe","checkpoint":true}]'
python api_client.py job --job-id <returned-id>
python api_client.py stop
```

Pythonクライアントは標準ライブラリのみ。サーバーは既存の LeRobot 環境を使用。
HTTP はループバックのみ、JSONのみを受け付け、ブラウザ Origin 付き要求は拒否。
RGB の受信時刻とカメラ間のずれを記録する。カメラ間のハードウェア同期はない。
古いフレーム、200 msを超えるカメラ間のずれ、画像取得失敗は成功扱いにしない。

## 実測深度

`observe` は `depth_overview` に全カメラの深度状況、`depth` に取得できた
実測深度を返す。`phase` の終端画像にも深度パスが含まれる。

| カメラ | 取得内容 |
|---|---|
| front / wrist | USB RGBのみ。深度センサーなし |
| realsense | D405 SDK、640×480のRGB・RGBに整列したステレオ深度、metres |
| record3d | iPhoneのUSB RGB＋深度。device_type=1がLiDAR、0はTrueDepth |

Record3DはアプリのUSB配信開始後に自動で観測へ加わる。未配信・切断・古い画像は
`camera_capabilities` に理由付きで記録し、正常な3台の観測を継続する。
200msのずれ検査は必須3台に適用。Record3Dは個別の受信時刻を持つ追加観測で、
他カメラとの同期を主張しない。
SDKは `depth_devices.json` の機器IDを使用し、API以外から同時に開かない。
Record3Dは `~/.local/share/so101-control/record3d-env` の専用子プロセス、
D405はAPIプロセスが所有する。Record3D SDK 1.4はNumPy 2でフレーム取得エラーが
起きたため、`requirements-record3d.txt` のNumPy 1.26.4で分離している。
接続だけでなく各フレームの `device_type` / `depth_source` でカメラ種別を確認する。

`depth[name]["path"]` はfloat32 `.npy`、単位m、0/非有限値は欠測。
`preview` は固定0.1〜2mの色表示（近い赤、遠い青〜紫、欠測黒）。
プレビューは縦横比を維持する。生の深度を補間して穴埋めしない。
Record3DのRGBと深度はモードにより解像度が異なり、
対応倍率を `depth_to_rgb_scale` に記録する。深度はカメラ座標であり、
変更後のカメラ→ロボット外部校正は未実施。透明フラスコの背景深度に注意する。
このカメラ追加に伴う再起動で保持目標・トルク・STOPが保たれたことを確認済み。

全カメラの深度状況を短い動画へ保存する（動作指令なし、LLM呼び出しなし）:

```bash
python depth_preview.py --output /tmp/depth-preview-new --seconds 6 --fps 2
```

出力先は新規ディレクトリ。`frames.json` に元の観測・受信時刻・深度種別を保存し、
`depth_preview.mp4` の時間間隔は実際の取得間隔を使う。動画の10fpsは表示用であり、
センサーやAPIの取得速度を示す値ではない。

## 検証

### Fast-FoundationStereo のオフライン比較

`fast_stereo.py` は保存済み左右画像を処理する。ロボット指令・カメラの直接起動は行わない。
環境は `~/.local/share/so101-control/ffs-env/bin/python`、公式ソースは
`/home/user/src/Fast-FoundationStereo`（commit `476f4249561f7c79ca707326954f9255643412a6`）。
研究用チェックポイント `20-30-48` を公式READMEの配布先から取得した。

```bash
~/.local/share/so101-control/ffs-env/bin/python fast_stereo.py \
  --demo --output /tmp/ffs-demo-new --scale 0.5 --iters 4 --runs 3
```

このPCはNVIDIA GPUなし。CPU実行で公式デモ480×270、max_disp=192、4反復を
3回処理し1.81〜1.83秒/組を確認した。これは推論時間で、起動・取得・保存は含まない。
結果: `evidence/fast_stereo_demo_20261020_02/result.json` と `comparison.jpg`。
実機のフラスコ画像や距離精度を検証した結果ではない。

D405入力の追加コードは `depth_devices.json` の `realsense_stereo: true` で有効になる。
**現在は未有効化・実機未検証**（2026-10-20試行時、D405がUSB一覧に存在しない）。
再接続後、STOP・保持目標・トルクを保ったAPI再起動で適用し、
`observe()["stereo_pairs"]["realsense"]` に左右PNG、校正値、同一framesetの
標準深度 `.npy` があることを確認する。その後:

```bash
~/.local/share/so101-control/ffs-env/bin/python fast_stereo.py \
  --observation /absolute/path/observation.json --output /tmp/ffs-d405-new
```

左右画像の歪み・平行化・順序を校正情報で確認し、未補正の場合は実行を拒否する。
出力は学習モデルによる `estimated_depth_m.npy`。既存の実測深度を置き換えない。
D405標準深度との数値比較は座標系が一致する場合だけ行う。
差分はセンサー間の一致度であり、正解距離に対する精度ではない。
CUDAが使える環境では同じスクリプトがGPUを選択する。CPUはeager実行。

```bash
uv run --no-project --python /home/user/miniforge3/envs/lerobot/bin/python \
  python -m unittest discover -s . -p 'test_*.py'
```

テストは実機に接続しない。既存の実制御ループを仮想バスで実行し、
設定復元、保持、STOP直後の目標送信抑止、局所IK、重複実行防止、
再起動時の扱い、APIの停止競合を検証する。
