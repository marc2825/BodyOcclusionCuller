# UnderWhere

[![プレリリース](https://img.shields.io/github/v/release/marc2825/BodyOcclusionCuller?include_prereleases&sort=semver&label=%E3%83%97%E3%83%AC%E3%83%AA%E3%83%AA%E3%83%BC%E3%82%B9&color=yellow)](https://github.com/marc2825/BodyOcclusionCuller/releases)
[![License: Original License](https://img.shields.io/badge/License-Original%20License-orange.svg)](LICENSE)

[日本語](README.md) | [English](README_EN.md)

![UnderWhere のロゴと画面。左が衣装を着たアバター、右が判定結果を色分けした比較メッシュ（緑：隠す候補、青：残す面、黄：判断できなかった面）](docs/images/teaser.png)


> 開発版 1.8.1 では、開口部付近の追加検査、複数パーツの取り扱い、シェイプキーの保持、最新コピーの再検査を改善しました。[変更履歴](CHANGELOG.md)
>
> 1.8.0 はプレリリースです。Blender 5.2.3 LTS（Linux / WSL）で自動試験を実施しました。Windows での 1.8.0 の動作は未確認です。

指定したポーズで衣装に遮られる素体の面を調べ、隠す候補と実際に隠れる面を示す Blender Extension です。元の素体を保ったまま、マスク付きのコピーや面を削除して軽くしたコピーを作れます。

ピンクは手動の「隠す指定」です。共有頂点のため残る面は「確認」で選べます。衣装の形やウェイトは修正しません。コピーを作ってから指定を変えたときは、書き出し前に出力内容を確認してください。

## インストール

[GitHub Releases](https://github.com/marc2825/BodyOcclusionCuller/releases) から Extension の ZIP を入手し、Blender の **Preferences → Get Extensions → Install from Disk** で読み込みます。ZIP は展開しないでください。3D View で N キーを押し、UnderWhere タブを開きます。

## 使い方（概要）

画面は「準備」「確認」「書き出し」の 3 段階に分かれています。言葉は Blender の言語設定に合わせて日本語か英語で表示されます。

1. **準備**：衣装を選び、最後に素体（Body）を選んで「選択から設定」を押し、「調べる」を押します。
2. **確認**：調べ終わると、判定の色が表示されます。表示する場所は「素体の横」（比較メッシュ）か「素体の上」から選べます。緑は隠せる面、青は見える面、黄は判断できなかった面（要確認）です。「次にやること」に沿って、要確認の面を「残す」か「隠す」に決めます。
3. **書き出し**：「マスクで隠したコピーを作る」か「面を削除したコピーを作る」を押します。VRChat 向けに FBX で書き出す場合は後者を使います。

### 書き出し前の確認

- 「メッシュの健全性」で開口や交差を確認し、「問題領域」で原因の一致する隣接面を選択できます。袖口などは意図的な開口の場合があります。
- 「方式ごとの削減量」で面数と三角形数を比べます。既定は頂点単位です。面単位は共有頂点のある面も指定どおりに削除するため、見える肌まで消える場合があります。
- 「最新のコピーを再検査」を押し、「確認」→「独立再検査」で消失面と新たに見える面を調べます。最終確認には「光線を増やす」を使えます。
- 対応リグでは[固定ポーズの検査](docs/user/POSES.md)も試せます。自己遮蔽と固定ポーズは任意の検査で、出力を自動変更しません。

詳しくは[操作ガイド](docs/user/QUICKSTART_JA.md)を参照してください。English: [overview](docs/user/OVERVIEW_EN.md)

## 注意

判定は、検査したポーズでの有限個のサンプルに基づく候補であり、近似的な判定結果です。細い隙間、検査していないポーズやフレームの間、影・反射・物理演算については保証しません。出力したモデルは、実際に使うポーズで確認してください。

不具合の報告には **共有用レポートを書き出す**（Export shareable report）を使い、**完全な診断データを含める** をオフにしてください。既定のレポートはメッシュの形状やオブジェクト名を含みません。完全な診断データや購入したモデルは公開しないでください。

## 関連文書

- [操作ガイド](docs/user/QUICKSTART_JA.md)
- [English overview](docs/user/OVERVIEW_EN.md)
- [動作確認](docs/testing/VERIFICATION.md)
- [変更履歴](CHANGELOG.md)
- [ロードマップ](ROADMAP.md)

Teaser画像の使用モデル：[しなの](https://booth.pm/ja/items/6106863)（ポンデロニウム研究所）

※ **UnderWhere** はアドオンの正式名称、**BodyOcclusionCuller** はソースコードを公開するリポジトリ名です。

## 開発

開発用スクリプトには Python 3.11 以上、拡張機能には Blender 5.2.0 以上が必要です。Python の標準ライブラリと、Blender に同梱されたモジュールだけを使っています。

```bash
python3 scripts/extension/run_tests.py --blender /path/to/blender        # テスト
python3 scripts/extension/package_extension.py --blender /path/to/blender # ZIP の作成
blender -b --factory-startup --python scripts/extension/create_sample.py  # デモの生成
```

## ライセンス

[Original License](LICENSE)（独自の利用規約）。Copyright (c) 2026 marc2825

アドオンは無料で、仕事を含めて自由に使えます。このアドオンで作ったアバターや衣装は、販売を含めて自由に使えます。一方、アドオン自体（改変したものを含む）の再配布と販売はできません。入手先として紹介するときは、このリポジトリか [Releases](https://github.com/marc2825/BodyOcclusionCuller/releases) へのリンクにしてください。

[配布条件の確認状況](docs/testing/DISTRIBUTION.md) を公開しています。ライセンスの変更は未決定です。
