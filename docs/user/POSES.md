# 固定ポーズの検査 / Fixed pose checks

## 日本語

「隠す」を決めた後、腕を上げたり、しゃがんだりしたときにも衣装がその面を覆うかを追加で調べます。対象は**選択中の出力方式で実際に隠れる面**です。既存の判定、指定したフレームの集計、出力内容は変わりません。合成リグで検証した実験的な機能です。

### 操作

1. 「隠せる面を探す」で通常どおり解析します。手動の指定や出力方式を決め、オブジェクトモードに戻ります。
2. 「確認」→「固定ポーズの検査」を開き、「空欄を自動入力」を押します。名前から一つに絞れた候補だけが空欄に入ります。**背骨、左右の上腕・前腕・もも・すね**の9個を確認し、空欄や違うボーンは「ボーンの対応」で選び直します。左右はアバターから見た向きです。
3. まず「標準」で腕上げなど1ポーズを試します。必要に応じて「強め」や「10ポーズすべて」を選び、「固定ポーズを調べる」を押します。検査は Esc または「中止」で止められます。
4. 気になる行で「ポーズを表示」を押すと、その姿勢の素体を元の素体の横に表示します。衣装は検査に使いますが、横の表示は素体だけです。表示を閉じるには「通常の比較に戻す」を押します。
5. 「見える面を選ぶ」「要確認を選ぶ」は元の素体上で該当面を選びます。必要に応じて「残す」を指定し、再度検査します。通常の判定で「隠せる」になった面を手動で変えるには「要確認の面だけ変える」をオフにします。出力済みのコピーを変更したい場合は作り直します。

| 横に表示した色 | 読み方 |
|---|---|
| 青 | 衣装を抜けた光線がありました。肌が消える可能性があります。実際の視点からも確認してください。 |
| 黄 | 交差、素材、標本の不足などのため、遮蔽を判断できませんでした。 |
| 緑 | このポーズで検査した標本は衣装に遮られました。 |
| 灰色 | 出力に残る面です。追加検査の対象外です。 |

### 適用範囲

- TまたはAのレストポーズで、単純な人型リグを想定しています。左右の腕は背骨の子孫、前腕は同じ側の上腕の子孫、すねは同じ側のももの子孫にします。ももは背骨と別の枝にある必要があります。肩・脚の付け根から体の軸を求め、ボーンごとのロールを考慮します。
- 全素体パーツと全衣装には、同じローカルのアーマチュアを指す有効な Armature モディファイアが各1個だけ必要です。反転や非均一スケールのないリグで、通常の変形ボーンと頂点グループを使います。
- 既存マスクの検査、制約やIK、ドライバー、アニメーション付きシェイプキー、Bendy Bonesの複数セグメント、エンベロープ、アーマチュアの変形範囲を制限する頂点グループ、ボーンへの親子付けには対応していません。対応しない構成では実際の動きをフレーム指定で確認してください。
- 現在のオブジェクトの位置と固定のシェイプキー値を使い、一時コピーをレストから動かします。元の Action や NLA の動きは追加ポーズに重ねません。指定したフレームの既存検査とは別に、現在の入力を基準に各ポーズを1回ずつ検査します。
- ポーズ間の動き、物理、接地やバランス、実際のVRChatでの変形は検査しません。「強め」は大きく曲げる負荷試験です。問題が0件でも、書き出す前に使う動作と視点で見た目を確認してください。

## English

Use **Review → Fixed pose checks** after deciding which faces to hide. This experimental check samples the faces that the selected output method will actually remove, including manual choices. The original verdicts, frame statistics and output plan are unchanged. Tests so far use generated rigs.

1. Analyze with **Find hideable faces** and return to Object Mode.
2. Click **Fill missing names**. Review all nine slots under **Bone map**. Choose the spine and the upper arms, forearms, thighs and shins. Left and right are from the avatar's point of view. Only empty slots with a single name match are filled.
3. Start with **Moderate** and a single pose. Choose **Stress** for larger joint rotations or **All ten poses** for a full set. Click **Test fixed poses**. Esc or **Cancel** stops the test.
4. **Show pose** displays the posed Body next to the original. The test checks the clothing but the preview shows only the Body. Blue marks a ray that missed the clothing. Yellow marks an uncertain result such as contact. Green means all tested samples were covered. Grey faces remain in the output and were skipped. Use **Restore comparison** to return to the ordinary view.
5. **Select visible** and **Select unsure** select the corresponding faces on the original Body. Choose **Keep** where needed. Turn off **Only change unsure faces** to change faces originally marked Hideable. Run the test again after editing. Create a new output copy if its contents changed.

Use a simple T or A rest pose. The upper arms must descend from the spine, with forearms under the corresponding upper arms. The thighs must branch independently of the spine, with shins under the corresponding thighs. Body axes come from shoulder and hip positions and the test accounts for individual bone roll.

All Body parts and clothing must use one enabled Armature modifier each, with the same local rig, uniform unmirrored rig scale and ordinary vertex-group deformation. Use listed frames for existing masks and complex rigs. Unsupported setups include constraints, IK, drivers, animated shape keys, segmented bendy bones, envelopes, a restricted modifier vertex group and bone parenting.

Each test starts from rest on temporary copies with the current object placement and static shape keys. The original Action and NLA remain intact. The additional checks use the current setup once per pose, independently of the frames you already inspected. A test covers only finite samples. It does not simulate transitions, foot contact, balance, physics or VRChat. Check the actual motions and viewpoints before export even when there are no findings.

## 姿勢の目安 / Pose reference

角度は度数です。各列に標準と強めの値を示します。脚の方向は下向きが0°で、前方が正です。
Angles are in degrees. Leg directions are measured from straight down, positive toward the front.

| ポーズ / Pose | 標準 / Moderate | 強め / Stress |
|---|---|---|
| 腕上げ / Arms up, above horizontal | 35° | 75° |
| 腕を前に伸ばす / Reach from the side toward the front | 70° | 90° |
| 肘・膝を曲げる / Elbow and knee flexion | 75° / 50° | 115° / 105° |
| しゃがむ / Squat, thigh and shin | 45° / −35° | 75° / −55° |
| 座る / Seated, thigh and shin | 80° / 0° | 95° / 0° |
| 脚上げ・左右別 / Leg raise, left and right separately | 55° | 85° |
| 体幹のひねり・左右別 / Turn left and right separately | 25° | 45° |
| 右腕・左脚・左ひねり / Right reach, left step and left turn | 80° / 45° / 25° | 105° / 80° / 45° |
