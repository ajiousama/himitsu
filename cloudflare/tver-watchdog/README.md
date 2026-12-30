# FreeWiFi TVer 独立監視 (Cloudflare Workers Free)
対象は `ajiousama/himitsu` の main ブランチ、`update_tver_live.yml` だけです。既存の GitHub Watchdog・TVer更新処理は変更しません。

- Cron: 5分おき（288回/日）。
- GitHub API から `tver/live_status.json` の generated_at を確認。15分未満は終了。
- 古い場合のみ当該 workflow の実行状況を5種類の非完了状態で確認。開始直前にも再照合。直近10分以内の実行・起動予約があれば見送る。
- SQLite-backed Durable Object の単一インスタンスで外部監視を直列化し、リクエスト前に起動予約を永続化。通信失敗時の連投を避ける。
- 既存の GitHub workflow の concurrency が同時実行を防ぐ。GitHub cron／既存 Watchdog と外部監視との間に原子的な共通ロックはないため、厳密には同時刻にキューへ2件入る可能性は残る。監視自身の重複起動は防止する。GitHub側の既存処理は変更しない。
- 設定、ワークフロー状態、公開M3U/XMLTVのメタデータのみ。再生URLには一切アクセスしない。公開HTTPエンドポイント無効。
- 無料プランのみ。Workers Free と SQLite-backed Durable Objects の無料クォータ内で運用する。料金発生が必要なら中止。

## デプロイ
1. Cloudflare にログインし、Workers Free であることを確かめる。
2. GitHub で fine-grained personal access token を作成。Repository access は Only select repositories → ajiousama/himitsu、Repository permissions は Actions: Read and write、Contents: Read-only（Metadata: Read-only）。期限を設定。トークンはチャット・ソース・コマンド引数・ログに貼らない。
3. このフォルダを Wrangler でデプロイ (`npx wrangler deploy`)。トークンは `npx wrangler secret put GITHUB_TOKEN` の対話入力、または Worker の Settings → Variables and Secrets の Secret で登録。Cloudflare アカウントの認証も安全な入力で行う。
4. Cron 設定が `*/5 * * * *` でルーティングが無効なことを確認。
5. まず正常時に fresh、更新中に active と記録されることを確認。15分以上停止した実状況で dispatched、GitHubの workflow_dispatch 1件、次回 active/recent-run/dispatch-cooldown、公開M3UとEPG一致を確認。現用の配信を壊すためのテストや状態ファイルの偽造はしない。停止が自然発生するまでは模擬テストと区別して報告する。

## 検証
- `node --test test.mjs` （モックAPI、外部へのPOSTなし）
- `python verify_public.py` （公開ファイルのみ。番組の掲載状態／現在のEPG枠と照合。メタデータ更新タイミングによる一時的な不一致は再取得して確認）
- 既存 `python -m unittest -q tver.test_update_live` が開始前・終了時の掲載／消去規則を検証する。
- ログにトークンを出さない。必要なら GitHub でトークン失効／Cloudflare Cron を削除し停止する。
