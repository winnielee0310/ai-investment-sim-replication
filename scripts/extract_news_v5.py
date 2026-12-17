"""實驗 5：從 NewsTrends V2 快照抽出每個台北日曆日的候選新聞，分成「大盤」與「5 檔標的」。

歸日規則同 v2：每一天只取當天台北時間 00:00–24:00 發布的新聞（含週末與休市日）。
分類規則（預先固定，不看股價）：
- 標的新聞：標題含該標的名稱或代號（見 TICKERS）。一則新聞可同時屬於多檔。
- 大盤新聞：標題含 MARKET_TITLE 任一詞，且大盤關鍵字分數 ≥ 8。
- 內文少於 80 字、標題含 NOISE 詞者排除；同一標題（去空白）只保留最早一則。

用法：python -I scripts/extract_news_v5.py <snapshot_dir> 2025-02-21 2025-05-21
輸出：data/v5/_candidates/YYYY-MM-DD.csv（含新聞原文片段，不可外流，已列入 .gitignore）
"""
import csv
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

csv.field_size_limit(100_000_000)
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "v5" / "_candidates"

TICKERS = {
    "00878": [r"(?<!\d)00878(?!\d)", "國泰永續高股息"],
    "2330": [r"(?<!\d)2330(?!\d)", "台積電"],
    "2317": [r"(?<!\d)2317(?!\d)", "鴻海"],
    "0056": [r"(?<!\d)0056(?!\d)", "元大高股息"],
    "2882": [r"(?<!\d)2882(?!\d)", "國泰金"],
}
MARKET_TITLE = ["台股", "加權指數", "大盤", "外資", "三大法人", "美股", "道瓊", "那斯達克", "費半", "標普",
                "聯準會", "Fed", "關稅", "股市", "股災", "台指期"]
MARKET_KW = {
    "台股": 4, "加權指數": 4, "大盤": 3, "外資": 3, "三大法人": 3, "融資": 2, "台指期": 2,
    "美股": 3, "道瓊": 3, "那斯達克": 3, "標普": 2, "費半": 3, "聯準會": 3, "Fed": 3, "降息": 3, "升息": 2,
    "通膨": 2, "衰退": 2, "非農": 3, "關稅": 3, "川普": 2, "貿易戰": 3, "匯率": 2, "新台幣": 2,
    "半導體": 2, "AI": 1, "輝達": 2, "股市": 2, "崩跌": 2, "重挫": 2, "大漲": 2, "反彈": 2,
}
NOISE = ["抽獎", "星座", "運勢", "食譜", "演唱會", "棒球", "MLB", "NBA", "直播", "懶人包", "開箱", "廣編"]


def taipei_dt(publish_date: str):
    try:
        return datetime.strptime(publish_date, "%Y-%m-%d_%H:%M:%S") + timedelta(hours=8)
    except ValueError:
        return None


def market_score(title: str, content: str) -> int:
    s = 0
    for k, w in MARKET_KW.items():
        if k in title:
            s += w * 2
        elif k in content[:600]:
            s += w
    return s


def tickers_of(title: str) -> list[str]:
    return [c for c, pats in TICKERS.items() if any(re.search(p, title) for p in pats)]


def main(snapshot: Path, start: str, end: str):
    OUT.mkdir(parents=True, exist_ok=True)
    d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
    days = {d0 + timedelta(days=i) for i in range((d1 - d0).days + 1)}
    per_day = {d: {} for d in days}   # day -> key -> row（同一天同標題取最早）
    for i in range((d1 - d0).days + 3):   # 檔名日期是 UTC，往前多讀一天涵蓋台北日邊界
        path = snapshot / "data" / "All" / f"{(d0 - timedelta(days=1) + timedelta(days=i)).isoformat()}.csv"
        if not path.exists():
            continue
        with path.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                t = taipei_dt(row.get("publish_date", ""))
                if t is None or t.date() not in days:
                    continue
                title = (row.get("title") or "").strip()
                content = (row.get("content") or "").strip()
                if not title or len(content) < 80 or any(n in title for n in NOISE):
                    continue
                tk = tickers_of(title)
                ms = market_score(title, content)
                is_market = any(k in title for k in MARKET_TITLE) and ms >= 8
                if not tk and not is_market:
                    continue
                key = re.sub(r"\s", "", title)
                rec = {"publish_taipei": t.strftime("%Y-%m-%d %H:%M"), "tickers": " ".join(tk),
                       "is_market": int(is_market), "market_score": ms, "source": row.get("source", ""),
                       "title": title, "uid": row.get("uid", ""), "url": row.get("url", ""),
                       "content": content[:2000]}
                old = per_day[t.date()].get(key)
                if old is None or rec["publish_taipei"] < old["publish_taipei"]:
                    per_day[t.date()][key] = rec
    fields = ["publish_taipei", "tickers", "is_market", "market_score", "source", "title", "uid", "url", "content"]
    for d in sorted(per_day):
        rows = sorted(per_day[d].values(), key=lambda r: r["publish_taipei"])
        with (OUT / f"{d.isoformat()}.csv").open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
        cnt = {c: sum(c in r["tickers"].split() for r in rows) for c in TICKERS}
        print(d, "大盤", sum(r["is_market"] for r in rows), cnt, flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
