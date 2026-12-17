"""v2 驗收：完整性、休市日規則、資訊時間、帳本重算、輸出格式。

用法：python analysis/audit_v2.py results/v2_xxx
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents.profiles_v2 import get_profile_v2  # noqa: E402
from data import loader  # noqa: E402
from engine.ledger import Ledger  # noqa: E402

EV = ROOT / "data" / "events_daily"
MEM_RANGE = re.compile(r"【過去 10 天的紀錄】（(\d\d)-(\d\d)（.）\s*至\s*(\d\d)-(\d\d)（.））")
ISO = re.compile(r"20\d\d-\d\d-\d\d")


def main(run: Path):
    sys.stdout.reconfigure(encoding="utf-8")
    man = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    days = man["days"]
    tdays = set(loader.trading_days())
    card_day = {}
    for d in days:
        for c in json.loads((EV / f"{d}.json").read_text(encoding="utf-8")):
            card_day[c["event_id"]] = d
    problems = {"完整性": [], "休市日": [], "資訊時間": [], "帳本": [], "格式": []}
    n_files = n_rec = 0
    for f in sorted(run.glob("*/*/round_*/*.jsonl")):
        n_files += 1
        recs = [json.loads(l) for l in f.open(encoding="utf-8")]
        n_rec += len(recs)
        tag = f.relative_to(run).as_posix()
        if [r["date"] for r in recs] != days:
            problems["完整性"].append(tag)
            continue
        prof = get_profile_v2(recs[0]["agent_id"])
        first_t = next(d for d in days if d in tdays)
        led = Ledger(prof, first_t)
        for r in recs:
            d = r["date"]
            # 休市日規則
            if not r["is_trading"]:
                if r["output"]["action"] is not None or r["settlement"] is not None:
                    problems["休市日"].append(f"{tag} {d} 休市卻有決策")
            # 資訊時間：事件卡屬於當天、prompt 不含未來日期（待成交的成交日除外）、記憶窗口
            for eid in r["input"]["event_ids"]:
                if card_day.get(eid) != d:
                    problems["資訊時間"].append(f"{tag} {d} 事件卡 {eid} 不屬於當天")
            p = r["input"]["prompt"].replace(r["input"]["pending_order"], "")
            fut = [x for x in ISO.findall(p) if x > d]
            if fut:
                problems["資訊時間"].append(f"{tag} {d} prompt 出現未來日期 {fut}")
            m = MEM_RANGE.search(p)
            if m:
                s = date(2024, int(m.group(1)), int(m.group(2)))
                e = date(2024, int(m.group(3)), int(m.group(4)))
                t = date.fromisoformat(d)
                if not (t - timedelta(days=10) <= s <= e < t):
                    problems["資訊時間"].append(f"{tag} {d} 記憶窗口 {s}~{e} 超出前 10 天")
            if r["group"] == "nomemory" and "過去 10 天的紀錄" in p:
                problems["資訊時間"].append(f"{tag} {d} 無記憶組出現記憶")
            # 帳本重算
            if d in tdays and d != first_t:
                led.begin_day(d)
            a = r["input"]["account"]
            if (led.cash, led.shares) != (a["cash"], a["shares"]) or abs(led.avg_cost - a["avg_cost"]) > 0.01:
                problems["帳本"].append(f"{tag} {d} 帳戶不一致：重算 {led.cash},{led.shares},{led.avg_cost:.2f} vs 紀錄 {a['cash']},{a['shares']},{a['avg_cost']}")
            if r["is_trading"]:
                imm = led.place_order(d, {**r["output"], **r["parse"]})
                s = r["settlement"]
                if imm is None and s is not None and s.get("executed"):
                    exp = float(loader.load_prices(prof["stock"]).loc[s["exec_date"], "open"])
                    if abs(exp - s["executed_price"]) > 1e-6:
                        problems["帳本"].append(f"{tag} {d} 成交價 {s['executed_price']} ≠ {s['exec_date']} 開盤 {exp}")
            if not r["parse"]["parse_ok"]:
                problems["格式"].append(f"{tag} {d} {r['parse']['parse_error']}")
    print(f"結果：{run}　序列 {n_files} 條、紀錄 {n_rec} 筆")
    for k, v in problems.items():
        print(f"{k}：{'通過' if not v else f'{len(v)} 項問題'}")
        for x in v[:8]:
            print("  -", x)
    return problems


if __name__ == "__main__":
    main(Path(sys.argv[1]))
