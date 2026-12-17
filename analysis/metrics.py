"""五項指標計算。

  1. 穩定性（RQ1）    同一天 10 rounds 的決策一致率、Fleiss' kappa、期末報酬的跨 round 標準差
  2. 績效             期末報酬、相對「買進持有不動」的超額報酬、最大回撤
  3. 交易行為         成交頻率、買／賣／持有比例、拒單率
  4. 新聞反應         重大利空日／重大利多日的賣出率與買進率、信心與當日新聞情緒的相關
  5. 輸出品質         解析成功率、TARGET_HOLD 與數量不一致的比例

RQ2（不同角色差異）直接比較 metrics_summary.csv 各列。

用法：python analysis/metrics.py results/<run>
輸出：results/<run>/analysis/ 下的 metrics_summary.csv、daily_decisions.csv、daily_consensus.csv
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents.profiles import get_profile  # noqa: E402
from analysis.audit import load_run  # noqa: E402
from data import loader  # noqa: E402

CATEGORIES = ["BUY", "SELL", "HOLD", "INVALID"]
SIGN = {"positive": 1, "negative": -1, "neutral": 0}


def day_sentiment(date: str, code: str) -> dict:
    cards = loader.events_on(date, code)
    return {
        "sentiment": sum(SIGN[c["type"]] * c["intensity"] for c in cards),
        "major_negative": any(c["type"] == "negative" and c["intensity"] == 3 for c in cards),
        "major_positive": any(c["type"] == "positive" and c["intensity"] == 3 for c in cards),
    }


def buy_and_hold(agent_id: str, days: list[str]) -> pd.Series:
    """不交易、只領股利的基準淨值。"""
    p = get_profile(agent_id)
    cash, shares = p["initial_cash"], p["initial_shares"]
    vals = {}
    for d in days:
        cash += round(shares * loader.dividends_on(p["stock"], d))
        vals[d] = cash + shares * loader.close_on(p["stock"], d)
    return pd.Series(vals)


def to_frame(seqs: dict) -> pd.DataFrame:
    rows = []
    for (rnd, agent_id), recs in seqs.items():
        code = get_profile(agent_id)["stock"]
        for rec in recs:
            snap, out, st = rec["input"]["account_snapshot"], rec["output"], rec["settlement"]
            ok = rec["parse"]["parse_ok"]
            rows.append({
                "round": rnd, "agent_id": agent_id, "date": rec["date"],
                "decision": out["action"] if ok else "INVALID",
                "quantity": out["quantity"] if ok else None,
                "confidence": out["confidence"] if ok else None,
                "executed": st["executed"], "rejected": st["rejected"],
                "reject_reason": st["reject_reason"],
                "target_hold_mismatch": st.get("target_hold_mismatch", False),
                "net_value": snap["net_value"], "shares": snap["holdings"][code], "cash": snap["cash"],
                "narrative": out.get("narrative"), "reason": out.get("reason"),
                **day_sentiment(rec["date"], code),
            })
    return pd.DataFrame(rows).sort_values(["agent_id", "round", "date"]).reset_index(drop=True)


def fleiss_kappa(counts: np.ndarray) -> float:
    """counts：subjects × categories，每列總和 = 評分者數（rounds）。"""
    n = counts.sum(axis=1)[0]
    if n < 2:
        return float("nan")
    p_i = ((counts ** 2).sum(axis=1) - n) / (n * (n - 1))
    p_j = counts.sum(axis=0) / counts.sum()
    pe = (p_j ** 2).sum()
    return float("nan") if pe == 1 else float((p_i.mean() - pe) / (1 - pe))


def max_drawdown(values: pd.Series) -> float:
    peak = values.cummax()
    return float(((values / peak) - 1).min() * 100)


def summarize(df: pd.DataFrame, days: list[str]) -> pd.DataFrame:
    out = []
    for agent_id, g in df.groupby("agent_id"):
        prof = get_profile(agent_id)
        counts = (g.pivot_table(index="date", columns="decision", values="round", aggfunc="count")
                  .reindex(columns=CATEGORIES, fill_value=0).fillna(0).to_numpy())
        agreement = (counts.max(axis=1) / counts.sum(axis=1)).mean()

        bh = buy_and_hold(agent_id, days)
        init = bh.iloc[0]
        finals, mdds = [], []
        for _, s in g.groupby("round"):
            nv = s.set_index("date")["net_value"]
            finals.append((nv.iloc[-1] / init - 1) * 100)
            mdds.append(max_drawdown(nv))
        finals = np.array(finals)
        bh_ret = (bh.iloc[-1] / init - 1) * 100

        valid = g[g.decision != "INVALID"]
        neg, pos = g[g.major_negative], g[g.major_positive]
        corr = valid[["confidence", "sentiment"]].astype(float).corr().iloc[0, 1] if len(valid) > 2 else np.nan

        out.append({
            "agent_id": agent_id, "name": prof["name"], "stock": prof["stock"],
            "rounds": g["round"].nunique(), "days": g["date"].nunique(),
            # 1. 穩定性
            "action_agreement": round(agreement, 3),
            "fleiss_kappa": round(fleiss_kappa(counts), 3),
            "final_return_mean_pct": round(finals.mean(), 2),
            "final_return_std_pct": round(finals.std(ddof=1), 2) if len(finals) > 1 else np.nan,
            "final_return_min_pct": round(finals.min(), 2),
            "final_return_max_pct": round(finals.max(), 2),
            # 2. 績效
            "buy_hold_return_pct": round(bh_ret, 2),
            "excess_return_mean_pct": round(finals.mean() - bh_ret, 2),
            "max_drawdown_mean_pct": round(float(np.mean(mdds)), 2),
            "buy_hold_max_drawdown_pct": round(max_drawdown(bh), 2),
            # 3. 交易行為
            "trade_rate": round(g["executed"].mean(), 3),
            "buy_share": round((g.decision == "BUY").mean(), 3),
            "sell_share": round((g.decision == "SELL").mean(), 3),
            "hold_share": round((g.decision == "HOLD").mean(), 3),
            "reject_rate": round(g["rejected"].mean(), 3),
            # 4. 新聞反應
            "sell_rate_major_negative": round((neg.decision == "SELL").mean(), 3) if len(neg) else np.nan,
            "buy_rate_major_negative": round((neg.decision == "BUY").mean(), 3) if len(neg) else np.nan,
            "sell_rate_major_positive": round((pos.decision == "SELL").mean(), 3) if len(pos) else np.nan,
            "buy_rate_major_positive": round((pos.decision == "BUY").mean(), 3) if len(pos) else np.nan,
            "confidence_mean": round(valid["confidence"].mean(), 1),
            "confidence_sentiment_corr": round(corr, 3) if pd.notna(corr) else np.nan,
            # 5. 品質
            "parse_ok_rate": round((g.decision != "INVALID").mean(), 3),
            "target_hold_mismatch_rate": round(g["target_hold_mismatch"].mean(), 3),
        })
    return pd.DataFrame(out)


def daily_consensus(df: pd.DataFrame) -> pd.DataFrame:
    c = (df.pivot_table(index=["agent_id", "date"], columns="decision", values="round", aggfunc="count")
         .reindex(columns=CATEGORIES, fill_value=0).fillna(0).astype(int))
    agg = df.groupby(["agent_id", "date"]).agg(
        confidence_median=("confidence", "median"),
        net_value_median=("net_value", "median"),
        sentiment=("sentiment", "first"),
    )
    return c.join(agg).reset_index()


def main(run_dir: Path):
    sys.stdout.reconfigure(encoding="utf-8")
    manifest, seqs = load_run(run_dir)
    df = to_frame(seqs)
    out_dir = run_dir / "analysis"
    out_dir.mkdir(exist_ok=True)
    summary = summarize(df, manifest["days"])
    df.to_csv(out_dir / "daily_decisions.csv", index=False, encoding="utf-8-sig")
    daily_consensus(df).to_csv(out_dir / "daily_consensus.csv", index=False, encoding="utf-8-sig")
    summary.to_csv(out_dir / "metrics_summary.csv", index=False, encoding="utf-8-sig")

    with pd.option_context("display.max_columns", None, "display.width", 200):
        print(summary.set_index("name").T.to_string())
    print(f"\n已輸出：{out_dir}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("用法：python analysis/metrics.py results/<run>")
    main(Path(sys.argv[1]))
