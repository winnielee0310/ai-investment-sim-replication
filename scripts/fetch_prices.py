"""用 yfinance 抓四檔標的 2024-07-17 ~ 2024-08-29 日線，存成 data/prices/<代號>_prices.csv。

- 使用「未還原」原始成交價（auto_adjust=False），與當時新聞報導的股價一致；
  配息另存 data/prices/dividends.csv，由帳本在除息日處理。
- yfinance 的 end 不含當天，所以 end 設 2024-08-30。
- 抓完會比對 scripts/extract_news_candidates.py 的 30 個交易日，缺漏或多出都會報錯。

用法：python scripts/fetch_prices.py
"""
import sys
from pathlib import Path

import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "prices"
sys.path.insert(0, str(ROOT / "scripts"))
from extract_news_candidates import TRADING_DAYS  # noqa: E402

TICKERS = {"2330": "2330.TW", "0050": "0050.TW", "00878": "00878.TW", "2454": "2454.TW"}
START, END = "2024-07-17", "2024-08-30"
# 研究期間之後的股票分割：代號 -> (生效日, 倍數)。Yahoo 已回溯調整價格但未記錄分割。
KNOWN_SPLITS = {"0050": ("2025-06-18", 4.0)}
# 抽查值：當時新聞報導的收盤價，用來確認價格是未調整的原始價
SPOT_CHECKS = {("2330", "2024-07-17"): 1030.0, ("2330", "2024-08-05"): 815.0,
               ("2330", "2024-08-29"): 943.0}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    dividends = []
    ok = True
    for code, ticker in TICKERS.items():
        df = yf.Ticker(ticker).history(start=START, end=END, auto_adjust=False, actions=True)
        if df.empty:
            print(f"ERROR {ticker}: 沒有資料")
            ok = False
            continue
        # Yahoo 會把「之後」發生的分割回溯調整到歷史價（例：0050 於 2025-06 一拆四），
        # 這裡還原成當時實際成交價，讓價格與新聞、角色成本一致。
        # 注意：Yahoo 的 splits 欄位可能漏記（0050 就沒有），所以另用 KNOWN_SPLITS 補。
        splits = yf.Ticker(ticker).splits
        factor = 1.0
        if len(splits):
            later = splits[splits.index.tz_localize(None) >= pd.Timestamp(END)]
            factor = float(later.prod()) if len(later) else 1.0
        if factor == 1.0 and code in KNOWN_SPLITS:
            factor = KNOWN_SPLITS[code][1]
        if factor != 1.0:
            df[["Open", "High", "Low", "Close", "Dividends"]] *= factor
            df["Volume"] = (df["Volume"] / factor).round().astype("int64")
            print(f"NOTE {ticker}: 還原期後股票分割 x{factor:g}")
        df.index = df.index.tz_localize(None).strftime("%Y-%m-%d")
        for d, v in df["Dividends"].items():
            if v:
                dividends.append({"code": code, "ex_date": d, "cash_dividend": float(v)})
        out = df[["Open", "High", "Low", "Close", "Volume"]].copy()
        out.columns = ["open", "high", "low", "close", "volume"]
        out[["open", "high", "low", "close"]] = out[["open", "high", "low", "close"]].round(2)
        out.index.name = "date"
        out.to_csv(OUT / f"{code}_prices.csv")

        got = list(out.index)
        missing = sorted(set(TRADING_DAYS) - set(got))
        extra = sorted(set(got) - set(TRADING_DAYS))
        for (c, d), want in SPOT_CHECKS.items():
            if c == code and abs(out.loc[d, "close"] - want) > 0.01:
                print(f"ERROR {code} {d}: 收盤 {out.loc[d, 'close']} ≠ 新聞 {want}")
                ok = False
        status = "OK" if not missing and not extra else "MISMATCH"
        if status != "OK":
            ok = False
        print(f"{status} {code}: {len(got)} 天 缺:{missing} 多:{extra} "
              f"首日收盤 {out['close'].iloc[0]} 末日收盤 {out['close'].iloc[-1]}")

    pd.DataFrame(dividends, columns=["code", "ex_date", "cash_dividend"]).to_csv(
        OUT / "dividends.csv", index=False)
    print("配息:", dividends)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
