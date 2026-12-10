import time

import pandas as pd
import yfinance as yf

BATCH_SIZE = 200
SLEEP_BETWEEN_BATCHES = 2  # 秒。レート制限回避のための待機
THRESHOLD = 100_000_000  # 1億円

universe = pd.read_csv("universe.csv", dtype={"コード": str})
tickers = universe["ticker"].tolist()

batches = [tickers[i:i + BATCH_SIZE] for i in range(0, len(tickers), BATCH_SIZE)]

results = []
failed_tickers = []

for i, batch in enumerate(batches, start=1):
    print(f"バッチ {i}/{len(batches)}（{len(batch)}銘柄）取得中...")
    try:
        data = yf.download(batch, period="1mo", progress=False, threads=True)
    except Exception as e:
        print(f"  バッチ全体が失敗: {e}")
        failed_tickers.extend(batch)
        continue

    close = data["Close"]
    volume = data["Volume"]
    turnover = close * volume

    # 銘柄ごとに、値のある直近10日で計算する（当日分が未反映の小型株や、Yahooが最終行を終値NaNで返す日でも取得失敗にしないため）
    # ただし最後の値が最新の2営業日より古い銘柄は、データが止まっている（上場廃止・売買停止の可能性）として取得失敗のままにする
    recent = {t: s.dropna().tail(10) for t, s in turnover.items()}
    usable = {t: s for t, s in recent.items() if len(s) == 10 and s.index[-1] >= turnover.index[-2]}
    turnover_mean_10d = pd.Series({t: s.mean() for t, s in usable.items()}, index=turnover.columns)
    turnover_median_10d = pd.Series({t: s.median() for t, s in usable.items()}, index=turnover.columns)

    batch_result = pd.DataFrame({
        "10日平均売買代金": turnover_mean_10d,
        "10日中央値売買代金": turnover_median_10d,
    })

    ok = batch_result.dropna(how="all")
    ng = batch_result[batch_result.isna().all(axis=1)].index.tolist()
    failed_tickers.extend(ng)

    results.append(ok)

    if i < len(batches):
        time.sleep(SLEEP_BETWEEN_BATCHES)

result = pd.concat(results)
result["除外"] = result["10日中央値売買代金"] < THRESHOLD
result = result.merge(
    universe[["ticker", "銘柄名", "市場・商品区分", "33業種区分"]],
    left_index=True, right_on="ticker",
).set_index("ticker")

result.to_csv("screening_result.csv", encoding="utf-8-sig")

print(f"\n取得成功: {len(result)}銘柄 / 全{len(tickers)}銘柄")
print(f"取得失敗: {len(failed_tickers)}銘柄")
print(f"除外（流動性基準未達）: {result['除外'].sum()}銘柄")
print("結果を screening_result.csv に保存しました")

# 失敗が0件の月も書き出し、前回の内容が残らないようにする
with open("failed_tickers.txt", "w") as f:
    f.write("\n".join(failed_tickers))
print("取得失敗銘柄を failed_tickers.txt に保存しました")
