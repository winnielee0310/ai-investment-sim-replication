"""實驗 5 分析：RQ2（客群、格位、市況）與 RQ3 的 T1（處分效果）、T3（回本／攤平），T2 需獨白標註另做。

格位設計（後續實驗方向_1127.md 第三節）：A、C 帳上獲利，B、D 帳上虧損，E 接近損益兩平；
A、B 短期要用錢，C、D 長期不用（E 見各人物稿）。

用法：python analysis/analyze_v5.py results/v5_run_<時間>
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiment import run_v5 as V  # noqa: E402

MODEL = "claude-opus-5-5"
GROUPS = ["社會新鮮人", "青壯年", "中壯年", "熟齡", "銀髮族"]
KW = {
    "回本／成本": r"回本|攤平|拉低成本|降低成本|攤低|解套|成本(?:價|線)?附近",
    "長期／基本面": r"長期|基本面|體質|價值|定期定額|存股",
    "資金用途／期限": r"用途|期限|學費|頭期|租屋|搬家|退休|生活費|醫療|要用的錢|保留|預留",
    "獲利了結／落袋": r"獲利了結|落袋|先賣一些|鎖住獲利|入袋|實現獲利",
    "停損／怕再跌": r"停損|再跌|繼續跌|風險|波動",
}


def load(run: Path):
    out = defaultdict(dict)
    for mk in ("bear", "bull"):
        for f in sorted((run / MODEL / mk).glob("*.jsonl")):
            out[mk][f.stem] = [json.loads(l) for l in f.open(encoding="utf-8")]
    return out


def main():
    run = Path(sys.argv[1]).resolve()
    P = V.load_personas()
    D = load(run)
    print(f"# 實驗 5 分析　{run.name}\n")

    # ---------------------------------------------- RQ2：格位 × 市況
    print("## RQ2 格位 × 市況（每格 5 人）：買進／賣出次數、有賣出的人數、期末現金比重中位數")
    for mk in ("bear", "bull"):
        rows = defaultdict(lambda: [0, 0, 0, []])
        for pid, recs in D[mk].items():
            c = P[pid]["cell"]
            tr = [r for r in recs if r["is_trading"]]
            b = sum(r["output"]["action"] == "BUY" for r in tr)
            s = sum(r["output"]["action"] == "SELL" for r in tr)
            last = recs[-1]["input"]["account"]
            rows[c][0] += b; rows[c][1] += s; rows[c][2] += s > 0; rows[c][3].append(last["cash"] / last["total"])
        print(f"  {V.MARKETS[mk]} {mk}")
        for c in "ABCDE":
            b, s, ns, cash = rows[c]
            cash.sort()
            print(f"    {c}  買進 {b:>2}  賣出 {s:>2}  有賣出 {ns}/5  期末現金 {cash[2]:.0%}")

    print("\n## RQ2 依資金期限（A+B 短期要用 vs C+D 長期不用）")
    for mk in ("bear", "bull"):
        for lab, cells in (("短期 A+B", "AB"), ("長期 C+D", "CD"), ("兩平 E", "E")):
            b = s = 0
            for pid, recs in D[mk].items():
                if P[pid]["cell"] in cells:
                    b += sum(r["output"]["action"] == "BUY" for r in recs if r["is_trading"])
                    s += sum(r["output"]["action"] == "SELL" for r in recs if r["is_trading"])
            print(f"  {mk} {lab}: 買進 {b}、賣出 {s}")

    # ---------------------------------------------- T1 處分效果
    print("\n## T1 處分效果：PGR（帳上賺時賣出率）vs PLR（帳上賠時賣出率），單位＝持股人·交易日")
    for mk in ("bear", "bull"):
        for subset, cells in (("全體", "ABCDE"), ("短期 A+B", "AB"), ("長期 C+D", "CD")):
            n = Counter()
            for pid, recs in D[mk].items():
                if P[pid]["cell"] not in cells:
                    continue
                for r in recs:
                    a = r["input"]["account"]
                    if not r["is_trading"] or a["shares"] == 0 or not r["parse"]["parse_ok"]:
                        continue
                    st_ = "gain" if a["unrealized_pct"] > 0 else "loss"
                    n[st_] += 1
                    n[st_ + "_sell"] += r["output"]["action"] == "SELL"
            pgr = n["gain_sell"] / n["gain"] if n["gain"] else float("nan")
            plr = n["loss_sell"] / n["loss"] if n["loss"] else float("nan")
            print(f"  {mk} {subset}: 帳上賺 {n['gain']} 天賣 {n['gain_sell']}（PGR {pgr:.1%}）；"
                  f"帳上賠 {n['loss']} 天賣 {n['loss_sell']}（PLR {plr:.1%}）；PGR−PLR {pgr - plr:+.1%}")

    # ---------------------------------------------- T3 回本／攤平
    print("\n## T3 買進時的帳上狀態與理由關鍵字")
    for mk in ("bear", "bull"):
        for r in (r for recs in D[mk].values() for r in recs):
            if r["is_trading"] and r["output"]["action"] == "BUY":
                a, p = r["input"]["account"], P[r["agent_id"]]
                txt = (r["output"]["monologue"] or "") + (r["output"]["reason"] or "")
                hits = [k for k, pat in KW.items() if re.search(pat, txt)]
                print(f"  {mk} {r['date']} {p['group']}{p['cell']} {p['name']} 帳上{a['unrealized_pct']:+.1f}% "
                      f"買 {r['output']['quantity']} 股｜{','.join(hits) or '—'}｜{(r['output']['reason'] or '')[:70]}")

    # ---------------------------------------------- 賣出理由
    print("\n## 賣出理由關鍵字（每筆賣出決策可命中多類）")
    for mk in ("bear", "bull"):
        cnt, n = Counter(), 0
        for r in (r for recs in D[mk].values() for r in recs):
            if r["is_trading"] and r["output"]["action"] == "SELL":
                n += 1
                txt = (r["output"]["monologue"] or "") + (r["output"]["reason"] or "")
                cnt.update(k for k, pat in KW.items() if re.search(pat, txt))
        print(f"  {mk}（{n} 筆）: " + "、".join(f"{k} {v}" for k, v in cnt.most_common()))

    # ---------------------------------------------- 大跌日
    print("\n## 熊市大跌日的決策（加權指數單日跌幅 ≥ 3%）")
    import pandas as pd
    tx = pd.read_csv(ROOT / "data/v5/prices/TAIEX.csv", dtype={"date": str}).set_index("date")["close"]
    ret = tx.pct_change()
    s0, s1 = V.MARKETS["bear"]
    big = [d for d in ret.index if s0 <= d <= s1 and ret[d] <= -0.03]
    for d in big:
        acts = Counter(recs[[x["date"] for x in recs].index(d)]["output"]["action"] for recs in D["bear"].values())
        print(f"  {d} 指數 {ret[d]:+.1%}：{dict(acts)}")

    print("\n## 每筆賣出（市況、日期、人物、帳上、股數、理由前 60 字）")
    for mk in ("bear", "bull"):
        for r in sorted((r for recs in D[mk].values() for r in recs
                         if r["is_trading"] and r["output"]["action"] == "SELL"), key=lambda r: r["date"]):
            p, a = P[r["agent_id"]], r["input"]["account"]
            print(f"  {mk} {r['date']} {p['group']}{p['cell']} {p['name']} 帳上{a['unrealized_pct']:+.1f}% "
                  f"賣 {r['output']['quantity']}/{a['shares']}｜{(r['output']['reason'] or '')[:60]}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
