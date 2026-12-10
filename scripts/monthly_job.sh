#!/bin/bash
# 日次ジョブ（daily_job.sh）の最後に呼ばれる月次ジョブ: JPXの上場銘柄一覧が更新されていれば、
# 銘柄マスタ更新 → 流動性フィルタ → 補完 → monthly_log.mdへの記録 → git commit & push → Discordへ通知
# 一覧が更新されていない日は何もせずに終わる。環境変数（HOME・PATH・LANG）とgit pullは日次ジョブで済んでいる
set -euo pipefail

cd "$(dirname "$0")/.."

# 失敗時にDiscordへ通知する（通知自体が失敗してもジョブの結果は変えない）
notify_failure() {
    uv run python notify.py failure --job 月次 --message "monthly_job.sh の${1}行目で失敗（exit code ${2}）" || true
}
trap 'code=$?; notify_failure $LINENO $code' ERR

echo "===== $(date '+%Y-%m-%d %H:%M:%S') 月次ジョブ開始 ====="

# JPXの一覧が手元より新しくなければ終わる（JPXにアクセスできない日も、翌営業日に再挑戦する）
if ! uv run python jpx.py --is-newer; then
    echo "JPX一覧の更新なし"
    exit 0
fi

# Mac miniで開発中（未commitの変更がある）なら実行しない
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    uv run python notify.py failure --job 月次 \
        --message "未commitの変更があるため月次更新をスキップしました（翌営業日に再挑戦します）" || true
    exit 0
fi
BASE_REF=$(git rev-parse HEAD)

uv run python fetch_universe.py
uv run python screening.py
# 結果が大きく外れたら（取得失敗が多すぎる、通過数が急変した）元に戻し、commitせずに通知する
if ! uv run python monthly_log.py --check --base "$BASE_REF"; then
    git restore universe.csv data_j.xlsx screening_result.csv failed_tickers.txt
    uv run python notify.py failure --job 月次 \
        --message "流動性フィルタの結果が前回から大きく外れたため、月次更新を取り消しました" || true
    exit 0
fi
uv run python backfill_history.py
uv run python monthly_log.py --base "$BASE_REF"

git add universe.csv data_j.xlsx screening_result.csv failed_tickers.txt daily_ohlcv.csv monthly_log.md
git commit -m "monthly update $(date '+%Y-%m-%d')"
git push origin develop

uv run python notify.py monthly --base "$BASE_REF" || echo "Discord通知に失敗しました"

echo "===== $(date '+%Y-%m-%d %H:%M:%S') 月次ジョブ終了 ====="
