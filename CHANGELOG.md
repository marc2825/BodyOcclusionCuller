# 変更履歴

## 1.8.1

**プレリリース**　Blender の「ディスクからインストール」で `underwhere-1.8.1.zip` を選びます。`underwhere_demo.blend` は合成形状のサンプルです。[操作ガイド](https://github.com/marc2825/BodyOcclusionCuller/blob/v1.8.1/docs/user/QUICKSTART_JA.md)

- カスタム法線の長さがゼロの箇所と、再符号化で方向が 0.1° を超えて 1° 以内で変わった箇所を警告します。大きなずれや、元は有効だった法線の消失ではコピー作成を中止します。
- 複数フレームでの「残す」「隠す」を軽くしました。書き出し用コピーを作る前には指定フレームをすべて検査し、画面から中止できます。
- 標準の Smooth by Angle を使えるようにし、シェーダーノードの移動やモディファイアの折りたたみで再解析が必要になる問題を修正しました。
- 再検査では手動の「不透明」の指定を含む結果と外した結果を分けます。「光線を増やす」では開口の狙い点も増やします。重複した継ぎ目の辺は開口の計算時だけまとめます。

- 素体パーツ間のメッシュ共有を解析前に検出し、旧名称で保存したパーツ一覧を復元します。解析後に追加した独立辺も変更として検出します。
- Basis とメッシュの座標が異なる場合でも削除コピーで各キーを照合し、頂点方式の作業用グループを取り除きます。
- 開口部があるとき、別の方向からも検査し、頂点方式で残りやすい境界の候補面を細かく調べます。独立再検査では細分化された縁や検査上限を扱い、レンダーに出ないコピーを拒否します。
- 自己遮蔽の試行では軽く湾曲した四角形を検査できます。折り返しや縮退のある形状は引き続き除外し、試行結果を自動出力に使いません。
- フレーム走査後の未確定の編集、複数オブジェクト編集、代表例からの比較表示の復帰を修正しました。メッシュの健全性検査を中断できます。
- 診断データと集計の同時指定を拒否し、デモ生成、ZIP 内容照合、GUI 自動試験を強化しました。

### English

Install `underwhere-1.8.1.zip` from disk. [User guide](https://github.com/marc2825/BodyOcclusionCuller/blob/v1.8.1/docs/user/OVERVIEW_EN.md)

1.8.1 supports the built-in Smooth by Angle setup, reports small normal changes, and separates recheck results with and without manual opacity assumptions. Multi-frame output checks can be cancelled. This patch preserves distinct Basis coordinates, restores multi-part settings, checks open rims and boundary faces more closely, and invalidates edited copy checks. Recheck the latest copy before export. Finite samples can still miss visible skin.

## 1.8.0

1.2.0 以降の改善をまとめたプレリリースです。Blender の **プリファレンス → エクステンションを入手 → ディスクからインストール** で `underwhere-1.8.0.zip` を選んでください。`underwhere_demo.blend` は操作を試せるサンプルです。

### 主な変更

- 大規模メッシュの出力計画と複数フレームのマスク検査を高速化しました。頂点の共有で残った「隠す」指定を選択でき、古い出力コピーには警告が出ます。
- 削除コピーのカスタム法線を元のコーナーに対応させ、UV、シェイプキー、ウェイトなどの保持を照合します。
- 「メッシュの健全性」で開口や交差などを調べ、「問題領域」で同じ原因の隣接面をまとめて選択・指定できます。
- 新規出力では「頂点単位」と「面単位」の削減量を比較できます。既定の頂点方式を維持しました。面単位は指定した面をすべて削除したコピーを作ります。
- 「独立再検査」で出力予定や最新のコピーを別の光線で調べ、消失した面や新たに見える面へ移動できます。光線を増やす設定と中断に対応しています。
- 対応するリグでは、複製上で固定10姿勢を標準・強めの2段階で検査できます。自己遮蔽は試行表示に限定しました。どちらも出力は自動変更しません。

**書き出し前に**　細い隙間や未検査の姿勢では見える肌が消えることがあります。特に面単位を選んだ場合は「最新のコピーを再検査」を実行し、実際のポーズと視点でも確認してください。有限本の光線では安全を保証できません。

[操作ガイド](https://github.com/marc2825/BodyOcclusionCuller/blob/v1.8.0/docs/user/QUICKSTART_JA.md) · [固定ポーズの対応条件](https://github.com/marc2825/BodyOcclusionCuller/blob/v1.8.0/docs/user/POSES.md)

### English

Install `underwhere-1.8.0.zip` with **Install from Disk**. This prerelease combines the changes since 1.2.0. It speeds up output planning, checks data on deleted copies, groups problem faces, and provides an independent recheck of planned and completed output. The default vertex method remains available alongside optional direct face removal. Fixed poses and self-occlusion previews are experimental and leave output decisions unchanged.

**Before export**, recheck the latest copy and inspect actual poses. Narrow gaps can reveal missing skin, especially with direct face removal. [User guide](https://github.com/marc2825/BodyOcclusionCuller/blob/v1.8.0/docs/user/OVERVIEW_EN.md)

## 1.2.0 — 2026/11/24

画面を作り直しました。

- サイドバーを「準備」「確認」「書き出し」の 3 段階に分け、今の段階の内容だけを表示します。調べ終わると「確認」に進み、比較メッシュも自動で表示します。
- 画面の言葉を日本語と英語で用意し、Blender の言語設定に合わせて切り替えます。用語も整理しました（素体・衣装、隠せる・見える・要確認、残す・隠す）。
- 一番上に、今の状態と次にやることを文章で表示します。エラーは、起きたことと直し方を表示します。
- 「確認」に「次にやること」を追加しました。注意が必要な点、素材が原因の要確認の面、残っている要確認の面を、その場で対処できるボタンと一緒に並べます。
- 「残す」「隠す」の指定を .blend ファイルに保存し、素体の面が変わっていなければ、調べ直しや開き直しのあとも引き継ぎます。
- 書き出したあとに、コピーを選択するボタンと FBX の書き出し方を表示します。
- 判定の色を表示する場所を、「素体の横」（比較メッシュ）と「素体の上」から選べるようにしました。素体の上では、衣装を透かして見ることもできます。シーンには何も追加しません。

## 1.1.2 — 2026/11/21

- 比較メッシュで面を削除・追加・並べ替えると、Keep / Hide が別の面に適用されることがある問題を直しました（#3）。面の対応は元の面番号で引き、面や頂点の数が変わっていれば受け付けません。
- 配布先とライセンスの方針を ROADMAP に明記しました。

## 1.1.1 — 2026/11/19

実アバター検証で見つかった問題（#1）を直しました。

- 中身が空のアニメーション情報（FBX 由来）だけで、素材を「アニメーション付き」と判定していた問題を直しました。Materials に内訳（action / drivers / NLA）を表示します。
- ワールドで 10 m を超える Body（単位の取り違えで 100 倍になったものなど）は、人の大きさに正規化して検査します。Preflight と結果に Body の大きさを表示します。
- オブジェクトのスケールが 0.0001 などの FBX を、`SINGULAR_TRANSFORM` で拒否しないようにしました。
- 結果が古くなったときに、理由と **Analyze Again** ボタンを表示します。
- 候補がないときは理由の内訳を、素材が原因の Review には該当する素材と **Opaque** の切り替えを、結果に表示します。

## 1.1.0 — 2026/11/18

最初の公開リリースです。1.0.0 からの主な変更：

- Keep / Hide / Clear の後も、比較メッシュで続けて選べます。Box / Lasso / Brush で比較メッシュを自動表示し、**Done** で終わります。
- 自分で Keep / Hide した面を色分けし、凡例から色ごとに表示を切り替えられます。
- 複数のオブジェクトに分かれた Body に対応しました（Generate のみ）。
- **Poses** 表示：複数フレームで各面が隠れていた割合を色で示します。
- Fix faces のパネルとエラーメッセージを整理しました。
- ライセンスを Original License に変更しました（作ったものは自由、アドオン自体の再配布・販売は不可）。

## 1.0.0 — 2026/11/16

最初の公開版です。

- **Generate**：衣装に隠れた身体の面の候補を探し、非表示用のマスクを作ります。
- **Audit**：既存のマスクが見える面を隠していないか調べ、修正したマスクを作ります。判断できなかった面を戻すかどうかを選べます。
- **Preflight**：解析の前に、入力・素材・モディファイアを確認します。
- 判定結果は Candidate / Keep / Review の 3 種類です。Review の面は自動では隠しません。
- 色分けした比較メッシュで、判定結果や既存マスクとの違い（Before / After）を確認できます。
- Box・Lasso・Brush の範囲選択で、Review の面にまとめて Keep / Hide をかけられます。面ごとに理由と対処の目安を表示します。
- 現在のフレームに加えて、指定したフレーム（最大 32）も検査できます。
- 衣装の Solidify、Body の Armature とシェイプキーに対応しています。
- 出力は、Mask 付きのコピー（Apply to New Copy）か、面を削除したコピー（Create Deleted Copy）です。元の Body は変更しません。
- 共有用のレポートには、メッシュの形状やオブジェクト名を含めません。
