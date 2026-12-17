"""實驗 5 敏感性測試：原始 prompt vs 拿掉「家庭、資金用途與目標」引導（nogoal），同 5 人比較。

用法：python analysis/compare_nogoal_v5.py <正式結果資料夾> <nogoal 結果資料夾>
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiment import run_v5 as V  # noqa: E402

MODEL = "claude-opus-5-5"
GOAL = re.compile(r"用途|期限|目標|學費|頭期|租屋|搬家|搬遷|退休|修繕|工程款|婚禮|要用的錢|缺口")
HORIZON = {"A": "短期", "B": "短期", "C": "長期", "D": "長期", "E": "兩平"}


def load(run, mk, pid):
    f = run / MODEL / mk / f"{pid}.jsonl"
    return [json.loads(l) for l in f.open(encoding="utf-8")]


def stats(recs):
    tr = [r for r in recs if r["is_trading"]]
    b = sum(r["output"]["action"] == "BUY" for r in tr)
    s = sum(r["output"]["action"] == "SELL" for r in tr)
    first, last = recs[0]["input"]["account"], recs[-1]["input"]["account"]
    goal = sum(bool(GOAL.search(r["output"]["monologue"] or "")) for r in recs) / len(recs)
    sells = [r for r in tr if r["output"]["action"] == "SELL"]
    goal_sell = sum(bool(GOAL.search((r["output"]["reason"] or "") + (r["output"]["monologue"] or ""))) for r in sells)
    g = [r for r in tr if r["input"]["account"]["shares"] and r["input"]["account"]["unrealized_pct"] > 0]
    l = [r for r in tr if r["input"]["account"]["shares"] and r["input"]["account"]["unrealized_pct"] <= 0]
    return {"buy": b, "sell": s, "cash0": first["cash"] / first["total"], "cash1": last["cash"] / last["total"],
            "ret": last["total"] / first["total"] - 1, "goal_mono": goal, "goal_sell": (goal_sell, len(sells)),
            "g": (sum(r["output"]["action"] == "SELL" for r in g), len(g)),
            "l": (sum(r["output"]["action"] == "SELL" for r in l), len(l)),
            "mono_len": sum(r["parse"]["monologue_chars"] for r in recs) / len(recs)}


def main():
    base, nog = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    man = json.loads((nog / "manifest.json").read_text(encoding="utf-8"))
    assert man.get("variant") == "nogoal", "第二個資料夾不是 nogoal 測試"
    P = V.load_personas()
    print(f"# 敏感性測試：原始 vs nogoal（{len(man['agents'])} 人）\n")
    tot = {}
    for mk in ("bear", "bull"):
        print(f"## {mk} {V.MARKETS[mk]}")
        print("  人物（格位/期限）              原始 買/賣 現金期末  獨白提到目標 |  nogoal 買/賣 現金期末  獨白提到目標")
        for pid in man["agents"]:
            p = P[pid]
            a, b = stats(load(base, mk, pid)), stats(load(nog, mk, pid))
            for k, x in (("base", a), ("nogoal", b)):
                t = tot.setdefault((mk, k, HORIZON[p["cell"]]), {"buy": 0, "sell": 0, "g": [0, 0], "l": [0, 0], "goal": [], "gs": [0, 0], "len": []})
                t["buy"] += x["buy"]; t["sell"] += x["sell"]; t["goal"].append(x["goal_mono"]); t["len"].append(x["mono_len"])
                for kk in ("g", "l"):
                    t[kk][0] += x[kk][0]; t[kk][1] += x[kk][1]
                t["gs"][0] += x["goal_sell"][0]; t["gs"][1] += x["goal_sell"][1]
            print(f"  {p['name']}（{p['group']}{p['cell']}/{HORIZON[p['cell']]}）".ljust(26) +
                  f"{a['buy']:>3}/{a['sell']:<3} {a['cash1']:>6.0%}   {a['goal_mono']:>6.0%}      |  "
                  f"{b['buy']:>3}/{b['sell']:<3} {b['cash1']:>6.0%}   {b['goal_mono']:>6.0%}")
        print()
    print("## 依資金期限彙總（買／賣；PGR＝帳上賺時賣出率，PLR＝帳上賠時賣出率；獨白提到目標的比例）")
    for mk in ("bear", "bull"):
        for hz in ("短期", "長期"):
            for k in ("base", "nogoal"):
                t = tot.get((mk, k, hz))
                if not t:
                    continue
                pgr = t["g"][0] / t["g"][1] if t["g"][1] else float("nan")
                plr = t["l"][0] / t["l"][1] if t["l"][1] else float("nan")
                print(f"  {mk} {hz} {k:<6}: 買 {t['buy']:>2}／賣 {t['sell']:>2}；PGR {pgr:.1%}（{t['g'][0]}/{t['g'][1]}）"
                      f" PLR {plr:.1%}（{t['l'][0]}/{t['l'][1]}）；獨白提到目標 {sum(t['goal']) / len(t['goal']):.0%}；"
                      f"賣出理由提到目標 {t['gs'][0]}/{t['gs'][1]}；獨白平均 {sum(t['len']) / len(t['len']):.0f} 字")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
