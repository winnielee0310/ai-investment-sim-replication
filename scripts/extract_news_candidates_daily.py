"""v2（每日版）：依「台北日曆日」抽出每一天的財經新聞候選，含週末與休市日。

與 extract_news_candidates.py 的差別：不再把休市日新聞併入下一個交易日，
每一天只取當天台北時間 00:00–24:00 發布的新聞（test_4.md 3.7 的新版歸日規則）。
關鍵字評分沿用原腳本。

用法：python -I scripts/extract_news_candidates_daily.py <snapshot_dir> <out_dir> 2024-07-17 2024-08-09
輸出：<out_dir>/YYYY-MM-DD.csv（含新聞原文片段，不可外流，已列入 .gitignore）
"""
import csv
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_news_candidates import score, taipei_date  # noqa: E402

csv.field_size_limit(100_000_000)


def main(snapshot: Path, out_dir: Path, start: str, end: str):
    out_dir.mkdir(parents=True, exist_ok=True)
    d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
    days = [d0 + timedelta(days=i) for i in range((d1 - d0).days + 1)]
    per_day = {d: [] for d in days}
    seen = set()
    # 檔名日期是 UTC，往前多讀一天涵蓋台北日邊界
    for fd in [d0 - timedelta(days=1) + timedelta(days=i) for i in range(len(days) + 2)]:
        path = snapshot / "data" / "All" / f"{fd.isoformat()}.csv"
        if not path.exists():
            continue
        with path.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                td = taipei_date(row.get("publish_date", ""))
                if td not in per_day:
                    continue
                title = (row.get("title") or "").strip()
                content = (row.get("content") or "").strip()
                if not title or len(content) < 50:
                    continue
                key = title.replace(" ", "")
                if key in seen:
                    continue
                s = score(title, content)
                if s < 8:
                    continue
                seen.add(key)
                per_day[td].append({
                    "score": s,
                    "publish_taipei": (datetime.strptime(row["publish_date"], "%Y-%m-%d_%H:%M:%S")
                                       + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M"),
                    "source": row.get("source", ""), "title": title,
                    "uid": row.get("uid", ""), "url": row.get("url", ""), "content": content[:1500],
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
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4])
