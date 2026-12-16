# 配布ファイルとライセンスの確認

[Issue #4](https://github.com/marc2825/BodyOcclusionCuller/issues/4) の技術調査。現行の [LICENSE](../../LICENSE) と配布済みの許諾は変更していません。ライセンスの選択は権利者の判断を要します。

## 配布済みの内容

[1.8.0 のリリース](https://github.com/marc2825/BodyOcclusionCuller/releases/tag/v1.8.0) から ZIP を取得し、SHA-256 が `a3461292ade594c813a94c5a88668ad8c7c6bba56cba541fc94e74b755d16c06` であることを照合しました。ZIP 内の LICENSE はルートの LICENSE と同一で、マニフェストは `SPDX:LicenseRef-UnderWhere` です。

Python 29 ファイルについて、関数内も含めて `ast.Import` と `ast.ImportFrom` を調べました。ファイル名の末尾の `.py` は省略しています。

| 区分 | ファイル |
|---|---|
| Blender 関連モジュールを直接 import する 19 本 | analysis、blender_adapter、health、health_ui、i18n、inspection_job、occlusion、occlusion_ui、output_ui、overlay、poses、poses_ui、preservation、recheck_ui、regions_ui、selection、sightlines、ui、workflow |
| 登録処理や他のモジュールを通じて Blender を使う 2 本 | __init__、recheck |
| 直接 import がないデータ処理・定数等 8 本 | regions、core 内の __init__、contracts、reports、texts_ja、vendor 内の __init__、angular_cover、surface_cover |

直接参照の対象は `bpy`、`bpy_extras`、`bmesh`、`mathutils`、`gpu`、`gpu_extras` です。開発版 1.8.1 では `timeline` が直接参照に加わります。この分類だけでは法的に独立したプログラムかどうかは決まりません。

## 配布先ごとの確認事項

- [GitHub Releases](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases) では作者が ZIP を配布します。[Blender 公式 FAQ](https://www.blender.org/support/faq/) は、Blender Python API を呼ぶスクリプトを公開・共有する場合の GPL 提供について説明しています。GitHub での直接配布でも現行の再配布禁止との整合が未解決です。ZIP のビルドや検証に通っても、この問題は残ります。
- [Blender Extensions](https://extensions.blender.org/about/) の掲載条件は [公式マニュアルのライセンス節](https://projects.blender.org/blender/blender-manual/src/branch/main/manual/advanced/extensions/licenses.rst?display=source) でアドオンに GPL-3.0-or-later を指定しています。現行の独自ライセンスのままでは掲載対象にできません。申請時には [利用規約](https://extensions.blender.org/terms-of-service/) の最新版と同梱素材の条件も再確認してください。

## 権利者が判断する事項

第一候補はアドオンの Python 一式を GPL-3.0-or-later で提供する案です。採用する場合は再配布禁止を対象コードから外し、寄稿の権利を確認してから、ルートと ZIP の LICENSE、マニフェスト、日英 README、操作ガイド、配布ページの表示をそろえます。独自条件を残す場合は構成や配布方法の適合性を別途確認する必要があります。過去の版に付与した許諾の扱いは版ごとに明記し、新版の表示で過去の許諾が消えることを前提にしません。

[同梱物の説明](../../addon/underwhere/THIRD_PARTY_NOTICES.md) にあるサンプリングコードは作者作成です。デモは合成形状から生成し、ZIP と別に配布しています。ロゴ・紹介画像・テスト用素材・文書はソフトウェアと区分して権利関係と利用条件を確認します。第三者のモデルやテクスチャは配布物に含めません。

これは実装と配布形態の確認です。個別の法的判断は未確定です。
