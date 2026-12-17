"""實驗 5：從臺灣證券交易所抓 5 檔標的日線、加權指數與除息，存到 data/v5/prices/。

- 標的依人物稿定案：00878（社會新鮮人）、2330（青壯年）、2317（中壯年）、0056（熟齡）、2882（銀髮族）。
- STOCK_DAY 是當時的實際成交價（未還原）；除息來自 TWT49U。
- 加權指數（TAIEX）來自 FMTQIK，只用來挑牛熊市期間，不給模型看。
- 不動 data/prices/（實驗 1–4 的資料），讓 RQ1 結果可重現。

用法：python scripts/fetch_prices_v5.py 2024-05-01 2025-06-30
"""
import json
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "v5" / "prices"
CODES = ["00878", "2330", "2317", "0056", "2882"]
UA = {"User-Agent": "Mozilla/5.0"}


def get(url: str) -> dict:
    req = urllib.request.Request(url, headers=UA)
    for i in range(4):
        try:
            d = json.load(urllib.request.urlopen(req, timeout=60))
            time.sleep(3)  # 證交所有頻率限制
            return d
        except Exception:  # noqa: BLE001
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
    OUT.mkdir(parents=True, exist_ok=True)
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
        new[code] = df[(df.index >= start) & (df.index <= end)]
        print(code, len(new[code]), "天", new[code].index[0], "~", new[code].index[-1], flush=True)

    days = [set(df.index) for df in new.values()]
    if any(s != days[0] for s in days):
        raise RuntimeError("五檔交易日不一致")

    idx = []
    for y, m in months(d0, d1):
        d = get(f"https://www.twse.com.tw/exchangeReport/FMTQIK?response=json&date={y}{m:02d}01")
        for r in d.get("data", []):
            idx.append({"date": roc(r[0]), "close": num(r[4])})
    taiex = pd.DataFrame(idx).set_index("date").sort_index()
    taiex = taiex[(taiex.index >= start) & (taiex.index <= end)]
    if set(taiex.index) != days[0]:
        raise RuntimeError("加權指數交易日與個股不一致")

    divs, others = [], []
    for y, m in months(d0, d1):   # TWT49U 一次查太長會被截斷，逐月查
        last = (date(y + (m == 12), m % 12 + 1, 1) - pd.Timedelta(days=1)).day
        d = get(f"https://www.twse.com.tw/exchangeReport/TWT49U?response=json"
                f"&startDate={y}{m:02d}01&endDate={y}{m:02d}{last:02d}")
        for r in d.get("data", []):
            if r[1] in CODES:
                (divs if r[6] == "息" else others).append(
                    {"code": r[1], "ex_date": roc(r[0]), "cash_dividend": round(num(r[5]), 4), "type": r[6]})
    if others:
        print("注意：有除權（非現金股利），帳本未支援：", others)

    for code, df in new.items():
        df.to_csv(OUT / f"{code}_prices.csv")
    taiex.to_csv(OUT / "TAIEX.csv")
    pd.DataFrame(divs, columns=["code", "ex_date", "cash_dividend"]).to_csv(OUT / "dividends.csv", index=False)
    print("除息：", divs)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1], sys.argv[2])
