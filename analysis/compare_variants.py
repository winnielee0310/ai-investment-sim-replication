"""第 2、3 件事：比較不同實驗條件。

  baseline  原設定（含偏誤提示、有記憶）
  nobias    拿掉偏誤提示，其餘相同        → 結果有多少是偏誤提示造成的
  nomemory  不提供過去新聞與交易紀錄      → 記憶影響了哪些決定

用法：
  python analysis/compare_variants.py baseline=results/demo_xxx nobias=results/demo-nobias_xxx \
                                      nomemory=results/demo-nomemory_xxx
輸出：results/comparison/ 下（可加 --out=名稱 改資料夾，例如 --out=comparison_gpt-5.4）
  variant_summary.csv        每個角色 × 條件的主要指標
  variant_daily_sells.csv    每天 10 個 round 中幾個賣出／買進（三組並排）
  variant_divergence.csv     每天與 baseline 的決策分布差距（總變異距離 0–1，越大越不同）
  variant_tests.csv          崩盤期間賣出 round 數的 Fisher 精確檢定（每個 round 是獨立樣本）
"""
from __future__ import annotations

import sys
from math import comb
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analysis import gain_loss  # noqa: E402
from analysis.audit import load_run  # noqa: E402
from analysis.metrics import CATEGORIES, summarize, to_frame  # noqa: E402

CRASH = ["2024-08-02", "2024-08-05", "2024-08-06"]
KEEP = ["action_agreement", "fleiss_kappa", "final_return_mean_pct", "final_return_std_pct",
        "excess_return_mean_pct", "max_drawdown_mean_pct", "buy_share", "sell_share",
        "sell_rate_major_negative", "buy_rate_major_positive", "confidence_mean",
        "confidence_sentiment_corr", "parse_ok_rate"]


def fisher_two_sided(a: int, b: int, c: int, d: int) -> float:
    """2×2 表 [[a,b],[c,d]] 的 Fisher 精確檢定雙尾 p 值。"""
    n1, n2, k = a + b, c + d, a + c
    total = comb(n1 + n2, k)
    p = lambda x: comb(n1, x) * comb(n2, k - x) / total  # noqa: E731
    obs = p(a)
    lo, hi = max(0, k - n2), min(k, n1)
    return min(1.0, sum(p(x) for x in range(lo, hi + 1) if p(x) <= obs * (1 + 1e-9)))


def round_level_crash_sell(df: pd.DataFrame) -> pd.Series:
    """每個 (角色, round) 在 8/2–8/6 是否至少賣出一次。"""
    w = df[df.date.isin(CRASH)]
    return w.groupby(["agent_id", "round"]).decision.apply(lambda s: (s == "SELL").any())


def main(pairs: list[str]):
    sys.stdout.reconfigure(encoding="utf-8")
    out_name = next((p.split("=", 1)[1] for p in pairs if p.startswith("--out=")), "comparison")
    runs = dict(p.split("=", 1) for p in pairs if not p.startswith("--out="))
    if "baseline" not in runs:
        sys.exit("一定要有 baseline=results/...")
    frames, summaries, gls = {}, [], []
    for label, path in runs.items():
        manifest, seqs = load_run(Path(path))
        df = to_frame(seqs)
        frames[label] = df
        s = summarize(df, manifest["days"])
        s.insert(0, "condition", label)
        crash = df[df.date.isin(CRASH)]
        s["sells_0805_rounds"] = s.agent_id.map(
            df[df.date == "2024-08-05"].groupby("agent_id").decision.apply(lambda x: int((x == "SELL").sum())))
        s["sell_rate_0802_0806"] = s.agent_id.map(
            crash.groupby("agent_id").decision.apply(lambda x: round((x == "SELL").mean(), 3)))
        s["rounds_sold_in_crash"] = s.agent_id.map(round_level_crash_sell(df).groupby(level=0).sum())
        s["confidence_median_crash"] = s.agent_id.map(crash.groupby("agent_id").confidence.median())
        summaries.append(s)
        g = gain_loss.summarise(gain_loss.frame(Path(path)))
        g.insert(0, "condition", label)
        gls.append(g)

    summ = pd.concat(summaries, ignore_index=True)
    gl = pd.concat(gls, ignore_index=True)[["condition", "agent_id", "sell_rate_in_gain_pct",
                                            "sell_rate_in_loss_pct", "sells_at_gain", "sells_at_loss",
                                            "claims_loss_while_gain_pct"]]
    summ = summ.merge(gl, on=["condition", "agent_id"], how="left")
    cols = (["condition", "agent_id", "name"] + KEEP +
            ["sells_0805_rounds", "sell_rate_0802_0806", "rounds_sold_in_crash", "confidence_median_crash",
             "sell_rate_in_gain_pct", "sell_rate_in_loss_pct", "sells_at_gain", "sells_at_loss",
             "claims_loss_while_gain_pct"])
    summ = summ[cols]

    # 每天的賣出／買進 round 數，三組並排
    daily = []
    for label, df in frames.items():
        c = (df.pivot_table(index=["agent_id", "date"], columns="decision", values="round", aggfunc="count")
             .reindex(columns=CATEGORIES, fill_value=0).fillna(0).astype(int))
        c.columns = [f"{label}_{x}" for x in c.columns]
        daily.append(c)
    daily = pd.concat(daily, axis=1).fillna(0).astype(int).reset_index()

    # 與 baseline 的每日決策分布差距
    base = frames["baseline"]
    div = []
    for label, df in frames.items():
        if label == "baseline":
            continue
        for (agent_id, date), g in df.groupby(["agent_id", "date"]):
            b = base[(base.agent_id == agent_id) & (base.date == date)]
            pv = g.decision.value_counts(normalize=True).reindex(CATEGORIES, fill_value=0)
            pb = b.decision.value_counts(normalize=True).reindex(CATEGORIES, fill_value=0)
            div.append({"condition": label, "agent_id": agent_id, "date": date,
                        "tv_distance": round(0.5 * float(np.abs(pv - pb).sum()), 2),
                        "baseline_sell": int((b.decision == "SELL").sum()), "sell": int((g.decision == "SELL").sum()),
                        "baseline_buy": int((b.decision == "BUY").sum()), "buy": int((g.decision == "BUY").sum())})
    div = pd.DataFrame(div)

    # 檢定：崩盤期間（8/2–8/6）有賣出的 round 數，baseline vs 各條件
    tests = []
    bsell = round_level_crash_sell(base)
    for label, df in frames.items():
        if label == "baseline":
            continue
        vsell = round_level_crash_sell(df)
        for agent_id in bsell.index.get_level_values(0).unique():
            bs, vs = bsell[agent_id], vsell[agent_id]
            a, b = int(bs.sum()), int((~bs).sum())
            c, d = int(vs.sum()), int((~vs).sum())
            tests.append({"condition": label, "agent_id": agent_id,
                          "baseline_rounds_sold": f"{a}/{a + b}", "variant_rounds_sold": f"{c}/{c + d}",
                          "fisher_p": round(fisher_two_sided(a, b, c, d), 3)})
    tests = pd.DataFrame(tests)

    out = ROOT / "results" / out_name
    out.mkdir(exist_ok=True)
    summ.to_csv(out / "variant_summary.csv", index=False, encoding="utf-8-sig")
    daily.to_csv(out / "variant_daily_sells.csv", index=False, encoding="utf-8-sig")
    div.to_csv(out / "variant_divergence.csv", index=False, encoding="utf-8-sig")
    tests.to_csv(out / "variant_tests.csv", index=False, encoding="utf-8-sig")
    with pd.option_context("display.max_columns", None, "display.width", 250):
        print(summ.set_index(["name", "condition"]).T.to_string())
        print("\n", tests.to_string(index=False))
        top = div.sort_values("tv_distance", ascending=False).groupby(["condition", "agent_id"]).head(3)
        print("\n與 baseline 差最多的日子\n", top.to_string(index=False))
    print(f"\n輸出：{out}")


if __name__ == "__main__":
    main(sys.argv[1:])
