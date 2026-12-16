# UnderWhere ロードマップ

今後の予定です。時期や内容を約束するものではなく、実際のアバターでの検証結果や要望によって変わります。

## 1.8.1 での修正

開口部の見逃し対策、旧設定のパーツ移行、シェイプキーの保持、コピーの変更検出を追加しました。非多様体の影響を部位単位に限定できるかは引き続き検証します。開口予算超過や不確かな材質の扱いは保守的なままです。

## 次の版で取り組むこと

- **様々な実アバターでの検証**：判定の妥当性と処理時間を確かめ、頑健性の向上を目指します。
- **処理の高速化**：CPU のまま、サンプリングの計算をまとめて速くします。
- 出力予定と作成済みコピーの独立再検査を追加しました。細い隙間の見逃しや過検出を検証します。
- **更新の通知**：拡張機能リポジトリから配布し、新しい版が出たら Blender の Get Extensions に表示して、そこから更新できるようにします。（案：GitHub Pages に専用のリポジトリを用意します。更新の確認は、Allow Online Access がオンのときに Blender 本体が行います。UnderWhere 自体はこれまでどおりネットワークに接続しません。）
- **BOOTH での頒布**：GitHub Releases に加えて、BOOTH でも入手できるようにします。
- **デモ動画の撮影**：操作方法を中心に、使い方を紹介する動画を作ります。

## 検討中

- 身体と衣装が同じメッシュに入ったモデルへの対応（部位の指定が必要）
- 選択式の面単位削除について他の書き出し環境での検証
- アルファクリップ（切り抜き）素材の判定
- GPU による高速なプレビュー（判定の根拠には使いません）
- 衣装を突き抜ける身体の修正。身体の形を変える操作なので、非表示の判定とは別の機能として扱います。
- メッシュの健全性と問題領域の表示は実装済みです。複雑な原因の説明を改善します。
- 公式 Extensions への掲載と配布条件の検討。GitHub での直接配布についても [ライセンスの整合性](docs/testing/DISTRIBUTION.md) を確認しています。

## 新しい判定方式

現在の判定は、検査したポーズでの有限個のサンプルに基づく候補です。これとは別に、次のような方式を検討しています。採用するかどうかは、合成データと実際のアバターでの比較で決めます。

- 自己遮蔽の試行表示を追加しました。独立視線で消失する場合があり、自動出力への適用は保留です。
- カメラの距離などで視点の範囲を指定し、その範囲から見えないことを確かめられた面だけを隠す
- 固定10姿勢の追加検査は限定リグに対応しました。動作途中の露出や異なるリグでの挙動を検証します。
- 細い開口部から見える面を、少ない計算で見つける

## 予定していないこと

- Review の面を自動で隠す設定。判断できなかった面は、利用者が確認して決めます。
- あらゆるポーズや視点での安全を保証すること（研究中）

---

## Roadmap (English)

These are future plans, not promises about timing or content. They will change with the results of testing on real avatars and with requests.

### Next version

- **Testing on a variety of real avatars:** check that the verdicts hold up and how long processing takes, and make the analysis more robust.
- **Faster processing:** still on the CPU, speed up sampling by batching its calculations.
- Plans and copies now support independent rechecks. Measure misses and false alarms at thin openings.
- **Update notifications:** distribute through an extension repository, so that new versions appear in Blender's Get Extensions and can be updated from there. (Plan: a dedicated repository on GitHub Pages. Blender itself checks for updates, only while Allow Online Access is on; UnderWhere itself still never connects to the network.)
- **Distribution on BOOTH:** make the add-on available on BOOTH as well as on GitHub Releases.
- **Demo video:** record a video that introduces the add-on, focusing mainly on how to operate it.

### Under consideration

- Support for models whose body and clothing are in the same mesh (the parts would need to be specified)
- Validate optional face removal in more export pipelines
- Judging alpha-clip (cutout) materials
- A fast GPU preview (never used as evidence for verdicts)
- Fixing a body that pokes through clothing. This changes the shape of the body, so it will be a separate feature from the hiding verdicts.
- Improve explanations for complex cases beyond the current mesh health and problem regions panels
- Publishing on extensions.blender.org. The platform requires GPL-3.0-or-later for add-ons, so for now the add-on stays under the Original License and is distributed on GitHub and BOOTH; publishing there, together with the license, will be considered once the add-on is more mature.

### New decision methods

The current verdicts are candidates based on a finite number of samples in the inspected poses. Separately, the following methods are being considered. Whether to adopt them will be decided by comparing them on synthetic data and on real avatars.

- Self-occlusion trials remain diagnostic due to loss of visible skin on independent rays.
- Specify a range of viewpoints, for example by camera distance, and hide only faces confirmed to be unseen from that range
- Check other rigs and transitions beyond the ten optional test poses
- Find faces visible through narrow openings with less computation

### Not planned

- A setting that hides Review faces automatically. Faces that could not be decided are checked and decided by the user.
- Guaranteeing safety for every pose and viewpoint (under research)
