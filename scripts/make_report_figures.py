"""書面報告圖表（PNG，300 dpi，淺色底，供 Word／PDF 列印）。

配色：dataviz 參考調色盤類別色 1（藍 #257de0）、2（橘 #f47230），已以 validate_palette.js 驗證
（CVD ΔE 26.6；橘色對白底 2.88:1，故每張圖都直接標數值）。

  圖 1：實驗五各格位的買進與賣出次數（熊市／牛市）
  圖 2：實驗六有／無資金目標的現金比重變化（每人 × 市況 × 輪次）
  圖 3：T1 處分效果 PGR − PLR 與 95% 區間（讀自 results/stats_tests.txt）

用法：python scripts/make_report_figures.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from experiment import run_v5 as V  # noqa: E402

OUT = ROOT / "figures"
BLUE, ORANGE, INK, INK2, GRID = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6"
MODEL = "claude-opus-5-5"
plt.rcParams.update({"font.family": ["Microsoft JhengHei", "DejaVu Sans"], "font.size": 9, "axes.edgecolor": INK2,
                     "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.unicode_minus": True})


def load(run, mk, pid):
    return [json.loads(l) for l in (ROOT / run / MODEL / mk / f"{pid}.jsonl").open(encoding="utf-8")]


def fig1():
    P = V.load_personas()
    labels = {"A": "A 短期・帳上賺", "B": "B 短期・帳上賠", "E": "E 短期・兩平", "C": "C 長期・帳上賺", "D": "D 長期・帳上賠"}
    order = ["A", "B", "E", "C", "D"]
    fig, axes = plt.subplots(1, 2, figsize=(6.2, 2.5), sharey=True)
    for ax, (mk, title) in zip(axes, (("bear", "熊市（加權 −22.2%）"), ("bull", "牛市（加權 +25.4%）"))):
        buys, sells = {c: 0 for c in order}, {c: 0 for c in order}
        for pid, p in P.items():
            for r in load("results/v5_run_20261130_102007", mk, pid):
                if r["is_trading"]:
                    buys[p["cell"]] += r["output"]["action"] == "BUY"
                    sells[p["cell"]] += r["output"]["action"] == "SELL"
        y = list(range(len(order)))[::-1]
        ax.barh(y, [-sells[c] for c in order], color=ORANGE, height=0.6, label="賣出")
        ax.barh(y, [buys[c] for c in order], color=BLUE, height=0.6, label="買進")
        for yi, c in zip(y, order):
            if sells[c]:
                ax.text(-sells[c] - 0.6, yi, str(sells[c]), va="center", ha="right", color=INK, fontsize=8)
            if buys[c]:
                ax.text(buys[c] + 0.6, yi, str(buys[c]), va="center", ha="left", color=INK, fontsize=8)
        ax.axvline(0, color=INK2, lw=0.8)
        ax.axhspan(-0.5, 1.5, color="#f5f7fa", zorder=-1)
        ax.set_xlim(-24, 14)
        ax.set_xticks([-20, -10, 0, 10])
        ax.set_xticklabels(["20", "10", "0", "10"])
        ax.set_title(title, fontsize=9, color=INK)
        ax.grid(axis="x", color=GRID, lw=0.6)
        ax.set_axisbelow(True)
    axes[0].set_yticks(list(range(len(order)))[::-1])
    axes[0].set_yticklabels([labels[c] for c in order])
    axes[0].set_xlabel("← 賣出次數　｜　買進次數 →", fontsize=8, color=INK2)
    axes[1].set_xlabel("← 賣出次數　｜　買進次數 →", fontsize=8, color=INK2)
    h, l = axes[1].get_legend_handles_labels()
    fig.legend(h[::-1], l[::-1], loc="upper center", ncol=2, frameon=False, fontsize=8, bbox_to_anchor=(0.5, 1.0))
    fig.text(0.01, 0.01, "灰底為十年以上不用錢的長期組；每格 5 人，每人每市況 30 個交易日。", fontsize=7, color=INK2)
    fig.tight_layout(rect=(0, 0.04, 1, 0.93))
    fig.savefig(OUT / "fig1_cells.png", dpi=300)
    plt.close(fig)


def fig2():
    def dcash(recs):
        a0, a1 = recs[0]["input"]["account"], recs[-1]["input"]["account"]
        return (a1["cash"] / a1["total"] - a0["cash"] / a0["total"]) * 100
    arms = [("第1輪", "results/v5_nogoal_20261130_113625", "results/v5_exp6_20261203_210805"),
            ("第2輪", "results/v5_exp6rep_ctrl_20261203_212349", "results/v5_exp6rep_20261203_212351")]
    people = [("hsu_tinghsuan", "許庭瑄 A"), ("tseng_huiling", "曾惠玲 B"), ("fang_meichen", "方美珍 C"), ("lo_kuanting", "羅冠廷 D")]
    rows = []
    for pid, name in people:
        for mk, mzh in (("bear", "熊"), ("bull", "牛")):
            for rnd, ctrl, exp in arms:
                rows.append((f"{name}・{mzh}・{rnd}", dcash(load(ctrl, mk, pid)), dcash(load(exp, mk, pid)), pid in ("hsu_tinghsuan", "tseng_huiling")))
    fig, ax = plt.subplots(figsize=(6.2, 3.9))
    y = list(range(len(rows)))[::-1]
    for yi, (lab, c, e, short) in zip(y, rows):
        ax.plot([c, e], [yi, yi], color="#c9ced6", lw=1.6, zorder=1)
        ax.scatter([c], [yi], color=BLUE, s=34, zorder=3, edgecolor="white", linewidth=1)
        ax.scatter([e], [yi], color=ORANGE, s=34, zorder=3, edgecolor="white", linewidth=1)
    ax.axhspan(7.5, 15.5, color="#f5f7fa", zorder=0)
    ax.axvline(0, color=INK2, lw=0.8)
    ax.set_yticks(y)
    ax.set_yticklabels([r[0] for r in rows], fontsize=7.5)
    ax.set_xlabel("期末現金比重 − 起始現金比重（百分點）", fontsize=8)
    ax.grid(axis="x", color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    ax.scatter([], [], color=BLUE, s=34, label="有資金目標")
    ax.scatter([], [], color=ORANGE, s=34, label="移除資金目標")
    ax.legend(loc="lower right", frameon=False, fontsize=8)
    ax.text(68, 15.0, "原本三年內要用錢", fontsize=8, color=INK, va="center", ha="right")
    ax.text(68, 7.0, "原本十年以上不用", fontsize=8, color=INK, va="center", ha="right")
    ax.set_xlim(-28, 70)
    fig.tight_layout()
    fig.savefig(OUT / "fig2_exp6.png", dpi=300)
    plt.close(fig)


def fig3():
    txt = (ROOT / "results" / "stats_tests.txt").read_text(encoding="utf-8")
    pat = re.compile(r"- (bear|bull) (全體|短期|長期)（\d+ 人）：PGR − PLR = ([+-][\d.]+) 個百分點，95% 區間 \[([+-][\d.]+), ([+-][\d.]+)\]")
    rows = [(f"{'熊市' if m == 'bear' else '牛市'}・{g}", float(v), float(lo), float(hi)) for m, g, v, lo, hi in pat.findall(txt)]
    assert len(rows) == 6, rows
    fig, ax = plt.subplots(figsize=(6.2, 2.4))
    y = list(range(len(rows)))[::-1]
    for yi, (lab, v, lo, hi) in zip(y, rows):
        ax.plot([lo, hi], [yi, yi], color=BLUE, lw=2, solid_capstyle="round")
        ax.scatter([v], [yi], color=BLUE, s=36, zorder=3, edgecolor="white", linewidth=1)
        lab_txt = "無賣出（PGR、PLR 皆為 0）" if lo == hi == v == 0 else f"{v:+.1f}［{lo:+.1f}, {hi:+.1f}］".replace("-", "−")
        ax.text(19, yi, lab_txt, va="center", fontsize=7.5, color=INK)
    ax.axvline(0, color=INK2, lw=0.8)
    ax.set_yticks(y)
    ax.set_yticklabels([r[0] for r in rows])
    ax.set_xlim(-20, 34)
    ax.set_xticks([-15, -10, -5, 0, 5, 10, 15])
    ax.set_xlabel("PGR − PLR（百分點）；處分效果預測為正", fontsize=8)
    ax.grid(axis="x", color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    fig.tight_layout()
    fig.savefig(OUT / "fig3_t1.png", dpi=300)
    plt.close(fig)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    OUT.mkdir(exist_ok=True)
    fig1(), fig2(), fig3()
    print("figures/fig1_cells.png、fig2_exp6.png、fig3_t1.png")
