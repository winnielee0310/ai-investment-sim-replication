"""從 NewsTrends 快照抽出每個交易日的財經新聞候選，供人工或 AI 挑選做事件卡。

資訊時間規則：
- 快照的 publish_date 為 UTC（例：台股 09:00 開盤新聞記錄為 01:xx）。
- 交易日 T 的新聞窗口 = (前一交易日 台北 24:00, T 日 台北 24:00]，
  週末與休市日新聞併入下一個交易日。決策於 T 日收盤後做出、T+1 開盤成交，
  因此 T 日台北時間當天的新聞皆屬可見資訊，不會偷看未來。

用法：python -I scripts/extract_news_candidates.py <snapshot_dir> <out_dir>
"""
import csv
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

csv.field_size_limit(100_000_000)

# 2024/07/17 ~ 2024/08/29 台股交易日，共 30 天（07/24、07/25 凱米颱風休市）
TRADING_DAYS = [
    "2024-07-17", "2024-07-18", "2024-07-19", "2024-07-22", "2024-07-23",
    "2024-07-26", "2024-07-29", "2024-07-30", "2024-07-31",
    "2024-08-01", "2024-08-02", "2024-08-05", "2024-08-06", "2024-08-07",
    "2024-08-08", "2024-08-09", "2024-08-12", "2024-08-13", "2024-08-14",
    "2024-08-15", "2024-08-16", "2024-08-19", "2024-08-20", "2024-08-21",
    "2024-08-22", "2024-08-23", "2024-08-26", "2024-08-27", "2024-08-28",
    "2024-08-29",
]
FIRST_WINDOW_START = "2024-07-16"  # 第一個交易日的窗口起點（台北日）

# 關鍵字權重：標的 > 大盤 > 總經/國際
KEYWORDS = {
    "台積電": 5, "2330": 5, "0050": 5, "元大台灣50": 5, "00878": 5, "國泰永續高股息": 5,
    "聯發科": 4, "高股息": 3, "ETF": 2,
    "台股": 4, "加權指數": 4, "大盤": 3, "外資": 3, "三大法人": 3, "櫃買": 2, "融資": 2,
    "半導體": 3, "AI": 1, "輝達": 3, "NVIDIA": 3, "費半": 3, "晶片": 2,
    "美股": 3, "道瓊": 3, "那斯達克": 3, "標普": 2, "聯準會": 3, "Fed": 3, "降息": 3,
    "非農": 3, "就業": 1, "衰退": 2, "日圓": 2, "日銀": 3, "升息": 2, "日經": 3,
    "川普": 1, "關稅": 2, "股市": 2, "崩跌": 2, "重挫": 2, "大漲": 2, "反彈": 2,
}
NOISE = ["奧運", "抽獎", "星座", "運勢", "颱風假", "食譜", "演唱會", "棒球", "MLB"]


def taipei_date(publish_date: str):
    try:
        utc = datetime.strptime(publish_date, "%Y-%m-%d_%H:%M:%S")
    except ValueError:
        return None
    return (utc + timedelta(hours=8)).date()


def score(title: str, content: str) -> int:
    s = 0
    for k, w in KEYWORDS.items():
        if k in title:
            s += w * 2
        elif k in content[:600]:
            s += w
    if any(n in title for n in NOISE):
        s -= 10
    return s


def main(snapshot: Path, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    days = [date.fromisoformat(d) for d in TRADING_DAYS]
    start = date.fromisoformat(FIRST_WINDOW_START)
    # 讀取範圍：檔名日期 (UTC) 往前多讀一天以涵蓋台北日邊界
    span = [start - timedelta(days=1) + timedelta(days=i)
            for i in range((days[-1] - start).days + 3)]

    def bucket(tpe_date):
        prev = start
        for d in days:
            if prev < tpe_date <= d or (d == days[0] and tpe_date == start):
                return d
            prev = d
        return None

    seen_titles = set()
    per_day = {d: [] for d in days}
    for fd in span:
        path = snapshot / "data" / "All" / f"{fd.isoformat()}.csv"
        if not path.exists():
            continue
        with path.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                td = taipei_date(row.get("publish_date", ""))
                if td is None:
                    continue
                d = bucket(td)
                if d is None:
                    continue
                title = (row.get("title") or "").strip()
                content = (row.get("content") or "").strip()
                if not title or len(content) < 50:
                    continue
                key = title.replace(" ", "")
                if key in seen_titles:
                    continue
                s = score(title, content)
                if s < 8:
                    continue
                seen_titles.add(key)
                per_day[d].append({
                    "score": s,
                    "publish_taipei": (datetime.strptime(row["publish_date"], "%Y-%m-%d_%H:%M:%S")
                                       + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M"),
                    "source": row.get("source", ""),
                    "title": title,
                    "uid": row.get("uid", ""),
                    "url": row.get("url", ""),
                    "content": content[:1500],
                })

    fields = ["score", "publish_taipei", "source", "title", "uid", "url", "content"]
    for d, rows in per_day.items():
        rows.sort(key=lambda r: (-r["score"], r["publish_taipei"]))
        with (out_dir / f"{d.isoformat()}.csv").open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
        print(d, len(rows))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
