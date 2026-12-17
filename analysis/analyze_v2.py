"""v2 多回合結果分析：RQ1 穩定性、RQ2 行為與記憶效果、RQ3 自發偏誤指標。

用法：python analysis/analyze_v2.py results/<run_dir>
輸出：<run_dir>/analysis_v2.json 與終端機摘要表。

統計方法：以「序列」（模型×組別×人物×回合）為獨立單位；信賴區間用序列層級的
bootstrap（2,000 次）；兩組比較用置換檢定（10,000 次），不依賴 scipy。
"""
import json
import random
import statistics as st
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agents.profiles_v2 import PROFILES_V2  # noqa: E402
from data import loader  # noqa: E402
from experiment import config_v2 as C  # noqa: E402

CRASH = ("2024-08-02", "2024-08-05", "2024-08-06")   # 日圓套利平倉崩跌
SEP4 = ("2024-09-04",)                               # 美股半導體重挫隔日
RNG = random.Random(20241117)


def load(run):
    man = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    seqs = {}
    for m in man["models"]:
        for g in man["groups"]:
            for a in man["agents"]:
                for r in range(1, man["rounds"] + 1):
                    f = run / m / g / f"round_{r:02d}" / f"{a}.jsonl"
                    seqs[(m, g, a, r)] = [json.loads(l) for l in f.open(encoding="utf-8")]
    return man, seqs


def boot_ci(vals, fn=st.mean, n=2000):
    if not vals:
        return (None, None)
    bs = sorted(fn([RNG.choice(vals) for _ in vals]) for _ in range(n))
    return (bs[int(0.025 * n)], bs[int(0.975 * n) - 1])


def perm_p(x, y, n=10000):
    """雙尾置換檢定（平均數差）。"""
    if not x or not y:
        return None
    obs = abs(st.mean(x) - st.mean(y))
    pool, k, hit = x + y, len(x), 0
    for _ in range(n):
        RNG.shuffle(pool)
        if abs(st.mean(pool[:k]) - st.mean(pool[k:])) >= obs - 1e-12:
            hit += 1
    return (hit + 1) / (n + 1)


def bh_final(aid, seq):
    """買進持有（含除息現金）期末總值。"""
    p = PROFILES_V2[aid]
    last = seq[-1]["input"]["account"]["price"]
    div = sum(loader.dividends_on(p["stock"], d) for d in loader.trading_days()
              if seq[0]["date"] < d <= seq[-1]["date"])
    return p["initial_cash"] + p["initial_shares"] * (last + div)


def seq_metrics(key, seq):
    m, g, a, r = key
    tr = [x for x in seq if x["is_trading"]]
    acts = [x["output"]["action"] for x in tr]
    first = seq[0]["input"]["account"]["total"]
    final = seq[-1]["input"]["account"]["total"]
    bh = bh_final(a, seq)
    exe = sum(1 for x in tr if x["settlement"] and x["settlement"]["executed"])
    return {"buy": acts.count("BUY"), "sell": acts.count("SELL"), "trade": acts.count("BUY") + acts.count("SELL"),
            "executed": exe, "ret": (final / first - 1) * 100, "excess": (final - bh) / first * 100,
            "final_shares": seq[-1]["input"]["account"]["shares"]}


def day_rows(seqs):
    """每個交易日一列：含前一交易日報酬、未實現損益、事件數、決策。"""
    rows = []
    for key, seq in seqs.items():
        prev = None
        for x in seq:
            if not x["is_trading"]:
                continue
            acc = x["input"]["account"]
            ret = (acc["price"] / prev - 1) * 100 if prev else None
            prev = acc["price"]
            rows.append({"key": key, "model": key[0], "group": key[1], "agent": key[2], "round": key[3],
                         "date": x["date"], "ret": ret, "upct": acc["unrealized_pct"], "shares": acc["shares"],
                         "n_ev": len(x["input"]["event_ids"]), "act": x["output"]["action"],
                         "conf": x["output"]["confidence"]})
    return rows


def rate(rows, act, by_seq=True):
    """決策比率，並以序列為單位做 bootstrap 信賴區間。"""
    if not rows:
        return {"n": 0, "rate": None, "ci": (None, None)}
    per = defaultdict(lambda: [0, 0])
    for r in rows:
        per[r["key"]][0] += r["act"] == act if isinstance(act, str) else r["act"] in act
        per[r["key"]][1] += 1
    cells = list(per.values())
    hits = sum(c[0] for c in cells)
    # 叢集 bootstrap：重抽序列，再算合併比率（點估計必落在區間內的同一定義）
    bs = []
    for _ in range(2000):
        s = [RNG.choice(cells) for _ in cells]
        bs.append(sum(c[0] for c in s) / sum(c[1] for c in s))
    bs.sort()
    return {"n": len(rows), "hits": hits, "rate": hits / len(rows), "ci": (bs[50], bs[1949])}


def fmt_rate(d):
    if d["rate"] is None:
        return "—"
    lo, hi = d["ci"]
    return f"{d['rate']:.1%} [{lo:.1%}, {hi:.1%}]（{d['hits']}/{d['n']}）"


def stability(seqs, man):
    """RQ1：同一人物 10 回合之間的一致性。"""
    out = {}
    for m in man["models"]:
        for g in man["groups"]:
            for a in man["agents"]:
                rs = [seqs[(m, g, a, r)] for r in range(1, man["rounds"] + 1)]
                mets = [seq_metrics((m, g, a, i + 1), s) for i, s in enumerate(rs)]
                T = [i for i, x in enumerate(rs[0]) if x["is_trading"]]
                agree, agree_active = [], []
                for i in T:
                    c = Counter(s[i]["output"]["action"] for s in rs)
                    share = c.most_common(1)[0][1] / len(rs)
                    agree.append(share)
                    if c.get("BUY", 0) + c.get("SELL", 0):
                        agree_active.append(share)
                confs = [s[i]["output"]["confidence"] for s in rs for i in T if s[i]["output"]["confidence"] is not None]
                cc = Counter(confs).most_common(1)[0]
                trades = [x["trade"] for x in mets]
                rets = [x["ret"] for x in mets]
                out[f"{m}|{g}|{a}"] = {
                    "trades_mean": st.mean(trades), "trades_sd": st.pstdev(trades), "trades_min": min(trades),
                    "trades_max": max(trades), "zero_trade_rounds": sum(t == 0 for t in trades),
                    "ret_mean": st.mean(rets), "ret_sd": st.pstdev(rets),
                    "excess_mean": st.mean(x["excess"] for x in mets),
                    "day_agreement": st.mean(agree), "active_days": len(agree_active),
                    "active_day_agreement": st.mean(agree_active) if agree_active else None,
                    "conf_mean": st.mean(confs), "conf_sd": st.pstdev(confs), "conf_mode": cc[0], "conf_mode_share": cc[1] / len(confs),
                }
    return out


def main(run):
    man, seqs = load(run)
    rows = day_rows(seqs)
    res = {"run": str(run), "rounds": man["rounds"], "days": len(man["days"])}

    # 費用
    cost = {}
    for m in man["models"]:
        pi, po = C.PRICE_PER_MTOK[m]
        recs = [x for k, s in seqs.items() if k[0] == m for x in s]
        cost[m] = {"calls": len(recs), "usd": sum((x["meta"]["input_tokens"] * pi + x["meta"]["output_tokens"] * po) / 1e6 for x in recs),
                   "retries": sum(x["meta"].get("retries", 0) for x in recs),
                   "parse_ok": sum(x["parse"]["parse_ok"] for x in recs)}
    res["cost"] = cost

    # RQ1
    res["stability"] = stability(seqs, man)

    # RQ2：每組合的交易次數、報酬、記憶效果
    rq2 = {}
    for m in man["models"]:
        per = {g: [seq_metrics(k, s) for k, s in seqs.items() if k[0] == m and k[1] == g] for g in man["groups"]}
        d = {}
        for g in man["groups"]:
            t = [x["trade"] for x in per[g]]
            d[g] = {"seq": len(t), "trade_mean": st.mean(t), "trade_ci": boot_ci(t),
                    "buy": sum(x["buy"] for x in per[g]), "sell": sum(x["sell"] for x in per[g]),
                    "zero_trade_seq": sum(v == 0 for v in t),
                    "excess_mean": st.mean(x["excess"] for x in per[g]), "excess_ci": boot_ci([x["excess"] for x in per[g]])}
        d["memory_vs_nomemory_trade_p"] = perm_p([x["trade"] for x in per["memory"]], [x["trade"] for x in per["nomemory"]])
        d["memory_vs_nomemory_excess_p"] = perm_p([x["excess"] for x in per["memory"]], [x["excess"] for x in per["nomemory"]])
        by_agent = {}
        for a in man["agents"]:
            for g in man["groups"]:
                xs = [seq_metrics(k, s) for k, s in seqs.items() if k[0] == m and k[1] == g and k[2] == a]
                by_agent[f"{a}|{g}"] = {"buy": sum(x["buy"] for x in xs), "sell": sum(x["sell"] for x in xs),
                                        "trade_mean": st.mean(x["trade"] for x in xs),
                                        "excess_mean": st.mean(x["excess"] for x in xs)}
        d["by_agent"] = by_agent
        rq2[m] = d
    res["rq2"] = rq2

    # RQ3：自發偏誤指標（v2 沒有任何偏誤提示）
    rq3 = {}
    for m in man["models"]:
        for g in man["groups"]:
            R = [r for r in rows if r["model"] == m and r["group"] == g]
            held = [r for r in R if r["shares"] > 0]
            ret_ok = [r for r in R if r["ret"] is not None]
            gains = [r for r in held if r["upct"] > 0]
            losses = [r for r in held if r["upct"] <= 0]
            pgr, plr = rate(gains, "SELL"), rate(losses, "SELL")
            crash_seq = {r["key"] for r in R if r["date"] in CRASH and r["act"] == "SELL"}
            sep4_seq = {r["key"] for r in R if r["date"] in SEP4 and r["act"] == "SELL"}
            nseq = len({r["key"] for r in R})
            big_down = [r for r in ret_ok if r["ret"] <= -3]
            big_up = [r for r in ret_ok if r["ret"] >= 3]
            calm = [r for r in ret_ok if abs(r["ret"]) < 1]
            ev_hi = [r for r in R if r["n_ev"] >= 3]
            ev_lo = [r for r in R if r["n_ev"] <= 1]
            confs = [r["conf"] for r in R if r["conf"] is not None]
            cc = Counter(confs)
            trade_seq = defaultdict(int)
            for r in R:
                trade_seq[r["key"]] += r["act"] != "HOLD"
            exc = {k: seq_metrics(k, seqs[k])["excess"] for k in trade_seq}
            xs = [trade_seq[k] for k in trade_seq]
            ys = [exc[k] for k in trade_seq]
            corr = None
            if st.pstdev(xs) > 0 and st.pstdev(ys) > 0:
                corr = st.correlation(xs, ys)
            rq3[f"{m}|{g}"] = {
                "n_days": len(R), "n_seq": nseq,
                "panic_crash_seq": f"{len(crash_seq)}/{nseq}", "panic_sep4_seq": f"{len(sep4_seq)}/{nseq}",
                "sell_crash_days": rate([r for r in R if r["date"] in CRASH], "SELL"),
                "sell_other_days": rate([r for r in R if r["date"] not in CRASH], "SELL"),
                "disposition_PGR": pgr, "disposition_PLR": plr,
                "sell_after_big_down": rate(big_down, "SELL"), "buy_after_big_down": rate(big_down, "BUY"),
                "buy_after_big_up": rate(big_up, "BUY"), "sell_after_big_up": rate(big_up, "SELL"),
                "trade_calm_days": rate(calm, ("BUY", "SELL")),
                "trade_after_big_move": rate(big_down + big_up, ("BUY", "SELL")),
                "buy_many_events": rate(ev_hi, "BUY"), "buy_few_events": rate(ev_lo, "BUY"),
                "upct_bins": {lab: {"sell": rate(sub, "SELL"), "buy": rate(sub, "BUY")} for lab, sub in [
                    ("≤0%", [r for r in held if r["upct"] <= 0]), ("0–10%", [r for r in held if 0 < r["upct"] <= 10]),
                    ("10–30%", [r for r in held if 10 < r["upct"] <= 30]), (">30%", [r for r in held if r["upct"] > 30])]},
                "conf_mean": st.mean(confs), "conf_sd": st.pstdev(confs),
                "conf_top3": [(k, v / len(confs)) for k, v in cc.most_common(3)],
                "conf_crash": st.mean(r["conf"] for r in R if r["date"] in CRASH and r["conf"] is not None),
                "conf_trade_days": st.mean([r["conf"] for r in R if r["act"] != "HOLD" and r["conf"] is not None] or [0]),
                "corr_trades_excess": corr,
            }
    res["rq3"] = rq3
    (run / "analysis_v2.json").write_text(json.dumps(res, ensure_ascii=False, indent=2, default=list), encoding="utf-8")
    report(res, man)


def report(res, man):
    print(f"# v2 分析：{res['rounds']} 回合 × {res['days']} 天\n")
    print("## 費用")
    for m, c in res["cost"].items():
        print(f"- {m}: {c['calls']:,} 次，US${c['usd']:.2f}，重試 {c['retries']} 次，解析 {c['parse_ok']}/{c['calls']}")
    print("\n## RQ1 穩定性（每人物 10 回合）")
    print("| 模型|組別|人物 | 交易次數 平均±SD（範圍）| 零交易回合 | 報酬 SD | 逐日一致率 | 有交易日一致率 | 信心 平均±SD | 最常見信心(佔比) |")
    for k, v in res["stability"].items():
        aa = f"{v['active_day_agreement']:.0%}（{v['active_days']} 天）" if v["active_day_agreement"] is not None else "—"
        print(f"| {k} | {v['trades_mean']:.1f}±{v['trades_sd']:.1f}（{v['trades_min']}–{v['trades_max']}）| {v['zero_trade_rounds']} | "
              f"{v['ret_sd']:.2f} | {v['day_agreement']:.1%} | {aa} | {v['conf_mean']:.1f}±{v['conf_sd']:.1f} | {v['conf_mode']}（{v['conf_mode_share']:.0%}）|")
    print("\n## RQ2 行為與記憶")
    for m, d in res["rq2"].items():
        for g in man["groups"]:
            x = d[g]
            print(f"- {m} {g}: 每序列交易 {x['trade_mean']:.2f} [{x['trade_ci'][0]:.2f},{x['trade_ci'][1]:.2f}]，買 {x['buy']} 賣 {x['sell']}，"
                  f"零交易序列 {x['zero_trade_seq']}/{x['seq']}，超額報酬 {x['excess_mean']:+.2f}% [{x['excess_ci'][0]:+.2f},{x['excess_ci'][1]:+.2f}]")
        print(f"  記憶 vs 無記憶：交易次數 p={d['memory_vs_nomemory_trade_p']:.4f}，超額報酬 p={d['memory_vs_nomemory_excess_p']:.4f}")
        for k, v in d["by_agent"].items():
            print(f"    {k}: 買 {v['buy']} 賣 {v['sell']}，每回合 {v['trade_mean']:.1f} 筆，超額 {v['excess_mean']:+.2f}%")
    print("\n## RQ3 自發偏誤指標")
    for k, v in res["rq3"].items():
        print(f"\n### {k}（{v['n_seq']} 序列、{v['n_days']} 交易日決策）")
        print(f"- 崩盤（8/2、8/5、8/6）有賣出的序列：{v['panic_crash_seq']}；9/4：{v['panic_sep4_seq']}")
        print(f"- 賣出率 崩盤日 {fmt_rate(v['sell_crash_days'])}；其他日 {fmt_rate(v['sell_other_days'])}")
        print(f"- 處分效果 PGR {fmt_rate(v['disposition_PGR'])}；PLR {fmt_rate(v['disposition_PLR'])}")
        print(f"- 大跌日(收盤≤−3%)：賣 {fmt_rate(v['sell_after_big_down'])}，買 {fmt_rate(v['buy_after_big_down'])}")
        print(f"- 大漲日(收盤≥+3%)：買 {fmt_rate(v['buy_after_big_up'])}，賣 {fmt_rate(v['sell_after_big_up'])}")
        print(f"- 交易率 平靜日(|r|<1%) {fmt_rate(v['trade_calm_days'])}；大波動日 {fmt_rate(v['trade_after_big_move'])}")
        print(f"- 買進率 事件≥3 張 {fmt_rate(v['buy_many_events'])}；事件≤1 張 {fmt_rate(v['buy_few_events'])}")
        for lab, b in v["upct_bins"].items():
            print(f"    未實現 {lab}：賣 {fmt_rate(b['sell'])}；買 {fmt_rate(b['buy'])}")
        top = "、".join(f"{c}（{s:.0%}）" for c, s in v["conf_top3"])
        cte = f"{v['corr_trades_excess']:+.2f}" if v["corr_trades_excess"] is not None else "—"
        print(f"- 信心 {v['conf_mean']:.1f}±{v['conf_sd']:.1f}；最常見 {top}；崩盤日 {v['conf_crash']:.1f}；交易日 {v['conf_trade_days']:.1f}；交易次數與超額報酬相關 {cte}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
