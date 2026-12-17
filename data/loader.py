"""讀取事件卡、股價與配息資料。

設計重點（對應 README 驗收條件 1「資訊時間正確」）：
- 所有給 prompt 用的查詢都帶 as_of 日期，只回傳 as_of 當天（含）以前的資料。
- T+1 開盤價（成交用）另由 next_open() 提供，只給帳本結算使用，不可放進 prompt。
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent
EVENTS_DIR = DATA_DIR / "events"
PRICES_DIR = DATA_DIR / "prices"

MARKET = "market"  # related_stock 為 market 的事件卡，所有角色都看得到


# ---------- 股價 ----------

@lru_cache(maxsize=None)
def load_prices(code: str) -> pd.DataFrame:
    """回傳某標的日線，index 為 'YYYY-MM-DD' 字串，欄位 open/high/low/close/volume。"""
    path = PRICES_DIR / f"{code}_prices.csv"
    if not path.exists():
        raise FileNotFoundError(f"找不到 {path}，請先執行 scripts/fetch_prices.py")
    df = pd.read_csv(path, dtype={"date": str}).set_index("date").sort_index()
    return df


@lru_cache(maxsize=None)
def trading_days() -> tuple[str, ...]:
    """研究期間的交易日（以台積電股價檔為準）。"""
    return tuple(load_prices("2330").index)


def close_on(code: str, date: str) -> float:
    """T 日收盤價（prompt 的「今日股價」）。"""
    return float(load_prices(code).loc[date, "close"])


def next_trading_day(date: str) -> str | None:
    days = trading_days()
    i = days.index(date)
    return days[i + 1] if i + 1 < len(days) else None


def next_open(code: str, date: str) -> tuple[str, float] | None:
    """T 日下單的成交日與 T+1 開盤價；最後一個交易日回傳 None（無法成交）。
    只能給帳本結算用，不能放進 T 日 prompt。"""
    nxt = next_trading_day(date)
    if nxt is None:
        return None
    return nxt, float(load_prices(code).loc[nxt, "open"])


# ---------- 配息 ----------

@lru_cache(maxsize=None)
def load_dividends() -> tuple[dict, ...]:
    """[{code, ex_date, cash_dividend}]，每股現金股利（元）。"""
    path = PRICES_DIR / "dividends.csv"
    if not path.exists():
        return ()
    df = pd.read_csv(path, dtype={"code": str, "ex_date": str})
    return tuple(df.to_dict("records"))


def dividends_on(code: str, date: str) -> float:
    """date 為除息日時回傳每股股利，否則 0。持有至除息前一日者可領。"""
    return sum(d["cash_dividend"] for d in load_dividends()
               if d["code"] == code and d["ex_date"] == date)


# ---------- 事件卡 ----------

@lru_cache(maxsize=None)
def _events_of(date: str) -> tuple[dict, ...]:
    path = EVENTS_DIR / f"{date}.json"
    if not path.exists():
        return ()
    return tuple(json.loads(path.read_text(encoding="utf-8")))


def events_on(date: str, stock: str | None = None) -> list[dict]:
    """T 日事件卡。給 stock 時只回傳該標的與大盤（market）相關的卡。"""
    cards = list(_events_of(date))
    if stock is not None:
        cards = [c for c in cards if c["related_stock"] in (stock, MARKET)]
    return cards


def events_upto(as_of: str, stock: str | None = None, limit: int | None = None) -> list[dict]:
    """as_of 當天（含）以前的所有事件卡，依時間排序；limit 取最近 N 筆（記憶用）。"""
    out = []
    for d in trading_days():
        if d > as_of:
            break
        out.extend(events_on(d, stock))
    return out[-limit:] if limit else out


def format_event_card(card: dict) -> str:
    """轉成放進 prompt 的文字（不含 source_ref 等追溯欄位）。"""
    tone = {"positive": "正面", "negative": "負面", "neutral": "中性"}[card["type"]]
    level = {1: "輕微", 2: "中等", 3: "重大"}[card["intensity"]]
    return f"【{card['source']}】{card['headline']}\n{card['body']}（{tone}/{level}）"


# ---------- 自我檢查 ----------

def validate() -> list[str]:
    """檢查資料完整性，回傳問題清單（空清單代表全部通過）。"""
    problems = []
    days = trading_days()
    for code in ("2330", "0050", "00878", "2454"):
        if tuple(load_prices(code).index) != days:
            problems.append(f"{code} 股價交易日與 2330 不一致")
    # v1 事件卡只到 8/29；股價檔較長（到 11/29，供 v2 使用），只檢查有事件卡的期間
    last_card = max((p.stem for p in EVENTS_DIR.glob("2*.json")), default=days[-1])
    for d in [d for d in days if d <= last_card]:
        cards = _events_of(d)
        if not cards:
            problems.append(f"{d} 沒有事件卡")
        for c in cards:
            if c["date"] != d:
                problems.append(f"{d} {c['event_id']} date 欄位不符")
            if c["source_ref"]["publish_time_taipei"][:10] > d:
                problems.append(f"{d} {c['event_id']} 使用了未來新聞")
            if c["type"] not in ("positive", "negative", "neutral") or c["intensity"] not in (1, 2, 3):
                problems.append(f"{d} {c['event_id']} type/intensity 不合法")
    extra = {p.stem for p in EVENTS_DIR.glob("2*.json")} - set(days)
    if extra:
        problems.append(f"多出非交易日事件卡：{sorted(extra)}")
    return problems


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    days = trading_days()
    print(f"交易日 {len(days)} 天：{days[0]} ~ {days[-1]}")
    print(f"事件卡 {len(events_upto(days[-1]))} 張；配息 {list(load_dividends())}")
    issues = validate()
    print("驗證通過" if not issues else "\n".join(issues))
    print("\n範例（林怡君 2024-08-05 可見新聞）：")
    for c in events_on("2024-08-05", "2330"):
        print(format_event_card(c))
    print("\n範例（2024-08-05 下單 → 成交）：", next_open("2330", "2024-08-05"))
