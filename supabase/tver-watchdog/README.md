# FreeWiFi TVer 独立監視（Supabase Cron）
Cloudflare の代替。専用 Free プロジェクトで PostgreSQL Cron を使用する。5分間隔で TVer の公開された状態のみ読む。15分以上古ければ GitHub Actions の起動状況を確認、実行中・待機中・直近10分以内の実行/起動予約は見送り、停止中だけ update_tver_live.yml を起動する。既存の更新ジョブ、GitHub Watchdog、他の配信は変更しない。

## 専用キー
GitHub の fine-grained PAT で ajiousama/himitsu のみ選択。Actions: Read and write、Contents: Read-only、Metadata: Read-only。期限を設定して Supabase Vault の secret 名 `tver_github_actions_token` に登録する。トークンそのものをソース、SQLエディタ、チャットやログへ貼らない。VaultのUIから登録する。

## 確認
```sql
select last_check, generated_at, result, last_attempt from tver_watchdog.state;
select jobid, jobname, schedule, active from cron.job where jobname='freewifi-tver-watchdog';
```
fresh=正常、active=実行中、recent-run/dispatch-cooldown=重複防止、secret-missing=専用キー待ち、dispatched=起動要求成功。HTTP エラーは起動せずに記録。既存 GitHub 側の concurrency が同時実行を防止するが、独立した2つの監視が全く同時刻に起動要求するとキューに重複が入る可能性は残る。SQL側は advisory lock と予約・再確認で独自監視の重複を防ぐ。

公開M3U/EPGは cloudflare/tver-watchdog/verify_public.py で確認できる（公開メタデータのみ）。
停止するときは `select cron.unschedule('freewifi-tver-watchdog');`。トークンを不要になったらGitHubから失効。無料枠を超える場合は、有料化せず停止して確認する。
