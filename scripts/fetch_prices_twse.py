"""從臺灣證券交易所官方資料抓四檔標的日線與除息，存成 data/prices/。

- 證交所 STOCK_DAY 是當時的實際成交價（未還原），不用處理期後股票分割。
- 除息來自證交所 TWT49U（除權除息計算結果表），寫入 data/prices/dividends.csv。
- 舊期間（7/17–8/29）會和現有檔案比對，價格不一致就停止，不覆蓋。

用法：python scripts/fetch_prices_twse.py 2024-07-17 2024-11-29
"""
import json
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "prices"
CODES = ["2330", "0050", "00878", "2454"]
UA = {"User-Agent": "Mozilla/5.0"}


def get(url: str) -> dict:
    req = urllib.request.Request(url, headers=UA)
    for i in range(3):
        try:
            d = json.load(urllib.request.urlopen(req, timeout=60))
            time.sleep(3)  # 證交所有頻率限制
            return d
        except Exception:
            time.sleep(10 * (i + 1))
    raise RuntimeError(f"抓取失敗：{url}")


def roc(s: str) -> str:
    y, m, d = s.replace("年", "/").replace("月", "/").replace("日", "").split("/")
    return f"{int(y) + 1911:04d}-{int(m):02d}-{int(d):02d}"


def num(s: str) -> float:
    return float(s.replace(",", ""))


def months(d0: date, d1: date):
    y, m = d0.year, d0.month
    while (y, m) <= (d1.year, d1.month):
        yield y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def main(start: str, end: str):
    d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
    new = {}
    for code in CODES:
        rows = []
        for y, m in months(d0, d1):
            d = get(f"https://www.twse.com.tw/exchangeReport/STOCK_DAY?response=json&date={y}{m:02d}01&stockNo={code}")
            if d.get("stat") != "OK":
                raise RuntimeError(f"{code} {y}-{m}: {d.get('stat')}")
            for r in d["data"]:
                rows.append({"date": roc(r[0]), "open": num(r[3]), "high": num(r[4]), "low": num(r[5]),
                             "close": num(r[6]), "volume": int(num(r[1]))})
        df = pd.DataFrame(rows).set_index("date").sort_index()
        df = df[(df.index >= start) & (df.index <= end)]
        new[code] = df
        print(code, len(df), "天", df.index[0], "~", df.index[-1])

    # 交易日要四檔一致
    days = [set(df.index) for df in new.values()]
    if any(s != days[0] for s in days):
        raise RuntimeError("四檔交易日不一致")

    # 舊期間比對
    for code, df in new.items():
        old_p = OUT / f"{code}_prices.csv"
        if old_p.exists():
            old = pd.read_csv(old_p, index_col="date")
            both = old.index.intersection(df.index)
            diff = (old.loc[both, ["open", "close"]] - df.loc[both, ["open", "close"]]).abs().max().max()
            if len(both) != len(old) or diff > 0.011:
                raise RuntimeError(f"{code} 舊期間不一致：重疊 {len(both)}/{len(old)} 天，最大差 {diff}")
            print(code, f"舊期間 {len(both)} 天一致")

    d = get(f"https://www.twse.com.tw/exchangeReport/TWT49U?response=json&startDate={d0:%Y%m%d}&endDate={d1:%Y%m%d}")
    divs = [{"code": r[1], "ex_date": roc(r[0]), "cash_dividend": round(num(r[5]), 2)}
            for r in d.get("data", []) if r[1] in CODES and r[6] == "息"]
    others = [r for r in d.get("data", []) if r[1] in CODES and r[6] != "息"]
    if others:
        raise RuntimeError(f"有除權（非現金股利），帳本未支援：{others}")

    for code, df in new.items():
        df.to_csv(OUT / f"{code}_prices.csv")
    pd.DataFrame(divs, columns=["code", "ex_date", "cash_dividend"]).to_csv(OUT / "dividends.csv", index=False)
    print("除息：", divs)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
