"""實驗 5 獨立稽核：不使用 engine/ledger.py，直接從股價、除息與紀錄重算。

檢查項目：
  1. 完整性：manifest 的每個（市況, 人物）都有完整日曆日紀錄
  2. 起始帳戶：持股數＝round(持股市值 ÷ 第一個交易日收盤價)、每股成本＝收盤價 × 成本比例、現金
  3. 資訊時間：prompt 內日期都 ≤ T（待成交指令的成交日除外）；事件卡發布日＝T；事件卡不是離線假標記
  4. 實驗設計不外洩：prompt 不含格位、成本比例等欄位；人物稿內文與 md 檔一致
  5. 帳本重算：逐日重算除息、T+1 開盤成交、手續費、證交稅、現金與持股，與紀錄比對
  6. 輸出品質：解析成功率、拒答次數、獨白／摘要字數落在範圍內的比例

用法：python analysis/audit_v5.py results/v5_<tag>_<時間>
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from experiment import config  # noqa: E402

PRICES = ROOT / "data" / "v5" / "prices"
EVENTS = ROOT / "data" / "v5" / "events_daily"
DATE_RE = re.compile(r"20\d\d-\d\d-\d\d")


def load_personas(persona_dir: str | None = None):
    sys.argv_backup = sys.argv
    from experiment.run_v5 import load_personas as lp  # 只用來讀 md，不用帳本
    # 實驗六等使用其他人物稿時，依 manifest 記錄的資料夾比對
    if persona_dir and persona_dir != "人物設定/人物設定":
        return lp(ROOT / persona_dir)
    return lp()


def main(run: Path):
    man = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    personas = load_personas(man.get("persona_dir"))
    px = {c: pd.read_csv(PRICES / f"{c}_prices.csv", dtype={"date": str}).set_index("date")
          for c in {p["stock"] for p in personas.values()} | {"2330"}}   # 2330 也當交易日曆（與 loader 相同）
    tdays = list(px["2330"].index)
    divs = pd.read_csv(PRICES / "dividends.csv", dtype={"code": str, "ex_date": str})
    cards = {}
    for f in EVENTS.glob("*.json"):
        for c in json.loads(f.read_text(encoding="utf-8")):
            cards[c["event_id"]] = c
    problems, stats = [], {"seq": 0, "days": 0, "trading": 0, "parse_ok": 0, "refusal": 0, "mono_ok": 0,
                           "sum_ok": 0, "orders": 0, "executed": 0, "rejected_orders": 0}
    mock_cards = sum(1 for c in cards.values() if c.get("label_model") == "mock")
    if mock_cards and not man["mock"]:
        problems.append(f"正式實驗卻有 {mock_cards} 張事件卡是離線假標記")

    def fee(a):
        return max(config.FEE_MIN, math.floor(a * config.FEE_RATE))

    for market, (d0, d1) in man["markets"].items():
        days = [d.strftime("%Y-%m-%d") for d in pd.date_range(d0, d1)]
        for pid in man["agents"]:
            f = run / man["model"] / market / f"{pid}.jsonl"
            if not f.exists():
                problems.append(f"缺 {market}/{pid}")
                continue
            recs = [json.loads(x) for x in f.open(encoding="utf-8")]
            stats["seq"] += 1
            p = personas[pid]
            code = p["stock"]
            if [r["date"] for r in recs] != days:
                problems.append(f"{market}/{pid} 日期不完整（{len(recs)}/{len(days)}）")
            first = next(d for d in days if d in tdays)
            c0 = px[code].loc[first, "close"]
            cash, shares, cost = p["initial_cash"], round(p["holding_value"] / c0), c0 * p["cost_ratio"]
            a0 = recs[0]["input"]["account"]
            if (a0["cash"], a0["shares"]) != (cash, shares) or abs(a0["avg_cost"] - cost) > 0.01:
                problems.append(f"{market}/{pid} 起始帳戶不符：{a0} vs cash {cash} shares {shares} cost {cost:.2f}")
            pending = None
            for r in recs:
                d, pr = r["date"], r["input"]["prompt"]
                stats["days"] += 1
                # 3. 資訊時間
                pend_dates = set(DATE_RE.findall(r["input"]["pending_order"]))
                future = [x for x in DATE_RE.findall(pr) if x > d and x not in pend_dates]
                if future:
                    problems.append(f"{market}/{pid} {d} prompt 出現未來日期 {future[:3]}")
                for eid in r["input"]["event_ids"]:
                    c = cards.get(eid)
                    if c is None or c["date"] != d or c["source_ref"]["publish_time_taipei"][:10] != d:
                        problems.append(f"{market}/{pid} {d} 事件卡 {eid} 日期不符")
                    if c and c["related_stock"] not in ("market", code):
                        problems.append(f"{market}/{pid} {d} 看到別檔的卡 {eid}")
                # 4. 設計不外洩
                for w in ("格位", "成本比例", "選股依據", "交付欄位"):
                    if w in pr:
                        problems.append(f"{market}/{pid} {d} prompt 含「{w}」")
                if p["profile_text"] not in pr:
                    problems.append(f"{market}/{pid} {d} 人物稿與 md 不一致")
                # 5. 帳本：當天開盤先除息、再成交前一日委託
                if d in tdays and d != first:
                    dps = divs[(divs.code == code) & (divs.ex_date == d)].cash_dividend.sum()
                    if dps and shares > 0:
                        cash += round(shares * dps)
                    if pending is not None:
                        prev_rec, act, q = pending
                        op = px[code].loc[d, "open"]
                        amt = round(q * op)
                        st = prev_rec["settlement"] or {}
                        if act == "BUY" and amt + fee(amt) <= cash:
                            cost = (cost * shares + amt) / (shares + q)
                            shares += q
                            cash -= amt + fee(amt)
                            ok = True
                        elif act == "SELL" and q <= shares:
                            cash += amt - fee(amt) - math.floor(amt * config.TAX_RATE.get(code, 0.003))
                            shares -= q
                            ok = True
                        else:
                            ok = False
                        stats["executed" if ok else "rejected_orders"] += 1
                        if st.get("executed") != ok or (ok and (st["cash_after"], st["holdings_after"][code]) != (cash, shares)):
                            problems.append(f"{market}/{pid} {d} 成交重算不符：{act} {q}，重算 cash {cash} shares {shares}，紀錄 {st}")
                        pending = None
                acc = r["input"]["account"]
                if (acc["cash"], acc["shares"]) != (cash, shares):
                    problems.append(f"{market}/{pid} {d} 帳戶快照不符：紀錄 {acc['cash']}/{acc['shares']}，重算 {cash}/{shares}")
                # 6. 輸出
                stats["parse_ok"] += r["parse"]["parse_ok"]
                stats["mono_ok"] += r["parse"]["monologue_in_range"]
                stats["sum_ok"] += r["parse"]["summary_in_range"]
                stats["refusal"] += r["meta"].get("stop_reason") == "refusal"
                if r["is_trading"]:
                    stats["trading"] += 1
                    o = r["output"]
                    if r["parse"]["parse_ok"] and o["action"] in ("BUY", "SELL") and o["quantity"]:
                        stats["orders"] += 1
                        nxt = tdays.index(d) + 1
                        if nxt < len(tdays):
                            pending = (r, o["action"], o["quantity"])
            # 期末最後一筆委託在期間後第一個交易日成交，不再影響期間內快照
    print(json.dumps({"run": str(run), "mock": man["mock"], **stats,
                      "parse_rate": round(stats["parse_ok"] / max(1, stats["days"]), 4),
                      "monologue_in_range": round(stats["mono_ok"] / max(1, stats["days"]), 4),
                      "summary_in_range": round(stats["sum_ok"] / max(1, stats["days"]), 4)},
                     ensure_ascii=False, indent=1))
    print("問題：", len(problems))
    for x in problems[:40]:
        print(" -", x)
    return not problems


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(Path(sys.argv[1])) else 1)
