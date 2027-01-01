---
title: "[Planning] AI開発組織で実装と検証を分けた理由"
ref: asf-independent-review
excerpt: "Autonomous Software FactoryでClaudeが実装を担い、Codexが独立して検証する理由を、初期のレビュー事例をもとに説明する。"
published: true
lang: ja
permalink: /ja/:categories/:title/
categories:
  - Autonomous-Software-Factory
  - Planning
tags:
  - Autonomous Software Factory
  - Claude
  - Codex
  - ChatGPT
  - GitHub App
  - Code Review
depth:
  - title: "Autonomous Software Factory"
    url: /ja/autonomous-software-factory/
  - title: "Planning"
    url: /ja/autonomous-software-factory/planning/
---

# 概要

Autonomous Software FactoryでClaudeが実装を担い、Codexが独立して検証する理由を、初期のレビュー事例をもとに説明する。

最初の調査で設計しかないと判断した機能には、すでにテストまであった。デフォルトブランチしか調べなかったため、別のブランチにあるコードを見落としていた。

初期のドキュメントをレビューしたときには、検証する側も似たようなミスをした。選択肢の名前だけを見て記載がないと判断した内容が、詳細説明には書いてあった。

前者では調査結果を改める根拠がコードにあり、後者では指摘を撤回する根拠がドキュメントにあった。実装と検証を分けたのも、互いの結論が妥当かどうかを元の資料に当たって判断できるようにするためだ。

# 最初の開発対象はプロジェクト自体

[Autonomous Software Factory](https://github.com/binaryloader/autonomous-software-factory/blob/main/README.md)の目標は、要件と運用方針に沿ってソフトウェアを企画し、実装から検証までを担うAI開発組織を作ることだ。開発の過程を記録し、公開するところまでこの組織に任せる。

最初に手がけるのはAutonomous Software Factoryそのものだ。要件を一つ選んで開発記録をたどれば、どのコードをなぜ変えたのかがわかるようにしたい。その変更を承認した根拠もたどれるようにする。

| 役割 | 目標 | 現状 |
|---|---|---|
| 運営方針の決定 | 目標と優先順位を決め、どこまで作業を許可するかを定める。 | 承認できる範囲と公開の基準を定めた。 |
| 設計と実装 | Claudeが要件分析から設計、実装、テスト、統合までを主導する。 | 既存の実装を調べ、ツールを開発して統合する。ドキュメントの事実関係も確認する。 |
| 独立した検証 | Codexが設計と実装を独立した立場で検証する。 | コードとドキュメントをレビューし、技術文書を執筆する。 |
| コンテンツの編集 | ブログとInstagramのコンテンツの企画と編集をChatGPTに任せる予定だ。 | 公式の連携方法を調べている間はCodex CLIで執筆する。 |

Codexが[記事を書くとき](https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/adr/ADR-005-authorship.md)は、執筆とレビューでセッションを分ける。Claudeが事実と出典をそろえ、Codex CLIが原稿を書く。Claudeが原稿を出典と照らし合わせる。独立したレビューは執筆に加わっていない別のCodexセッションが担当する。

# レビューで判断が変わった根拠

[公開版の引き継ぎ文書の第3節](https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/handoff/master-handoff.md)では、Claudeが実装を終えても、その変更を承認するかどうかは別途判断することにした。ClaudeとCodexがそれぞれ根拠を確かめ、結論が異なる場合はどこでなぜ意見が分かれたのかを記録する。[第1回の議事録](https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/meetings/ASF-2026-002-engineering-council-1.md)には、調査報告の草案やドキュメント、ツールの変更をこの方針に沿ってレビューした経緯が残っている。

## 1. 別のブランチにあった実装とテスト

最初に再利用できるコードを探したときは、デフォルトブランチしか調べなかった。調査報告の草案では、Spec Kitのエクスポート機能と拡張機能を設計段階に分類していた。その判断のまま進めていたら、すでにある機能を作り直すところだった。

Codexは別のブランチで両方の機能の実装とテストを見つけ、草案を差し戻した。Claudeもそのブランチでコードを直接確認し、再利用に関する判断が誤っていたと認めた。デフォルトブランチにまだマージしていない機能を未実装として扱っていたのが原因だった。

## 2. 詳細説明を読んで撤回した指摘

初期のドキュメントは、執筆に加わっていない別のCodexセッションがレビューした。指摘8件のうち7件を反映し、ブランチ保護の方針やAPI認証の原則などを修正した。

残る1件は、Issueとプルリクエスト（PR）を何語で書くかに関する指摘だった。最初のレビューでは選択肢の名前しか読んでいなかった。詳細説明まで読むと、IssueとPRに使う言語がすでに明記されていた。今回は記述をそのまま残し、レビューの指摘を撤回した。

## 3. 4回目のレビューで持ち越した作業

GitHub Appの登録ツールは、Appを登録する前にレビューした。これとは別に、ツールの変更について独立したレビューを4回行った。最初の3回はいずれも修正を求めた。変更行に新たに付いたインラインコメントは、1回目が9件、2回目が4件、3回目が2件だった。

4回目のレビューでは、キーチェーンに鍵を保存した直後に検証に失敗するケースも利用ガイドに追記する案が出た。追記は後続の作業に回した。文書の言語に関する指摘を撤回したときとは違い、今回はまだ直す箇所が残っていた。そのため、作業を持ち越した時点では修正済みとしなかった。

# GitHub Appの名前からわかること

[GitHubでPRを作成する際](https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/adr/ADR-001-review-and-merge.md)は、最初のプッシュの前にPRを作成するAppとレビューするAppを決める。PRを作成したりコミットをプッシュしたりしたAppは、そのPRを承認しない。レビューを担当するAppはそのブランチにプッシュしない。

GitHubに表示される名前から、どのAppがレビューを提出したかはわかる。一つの実行環境から両方のAppの鍵を使える場合、名前が違ってもレビューが独立していたかどうかはわからない。

そこで作成とレビューを別々のセッションに任せ、レビューの原文と提出記録を保存する。互いに相手のAppの鍵を使えないように、実行環境も分けることにした。

# M0で作ったツールとこれからの検証

現在は既存の実装を調べ、要件と照らし合わせるM0の段階にある。これまでにGitHubでの作業を支援するツールを三つ作った。

- GitHub App登録ツールでClaudeとCodexが使うAppを登録し、インストール状況を確認する。
- 投稿ツールは、文章や作業ブランチをGitHubに公開する前に、内容が公開可能な範囲に収まっているかを確認する。
- 書式チェッカーは、PRのレビュー項目やレビューの要約、インラインコメント、スレッドへの返信が所定の書式に沿っているかを確認する。

IssueとPRに使う言語についての指摘が妥当だったかどうかは、書式を調べてもわからない。判断するには選択肢の詳細説明まで読む必要がある。

作業の自動割り当てと分散実行はまだ実装していない。要件の入力から分散実行を経てコンテンツを公開するまでの一連の流れも、まだ検証できていない。

# 参考

- <https://github.com/binaryloader/autonomous-software-factory/blob/main/README.md>
- <https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/adr/ADR-001-review-and-merge.md>
- <https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/adr/ADR-005-authorship.md>
- <https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/handoff/master-handoff.md>
- <https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/meetings/ASF-2026-002-engineering-council-1.md>
