"""績效圖、每日決策分布、信心走勢。

用法：python analysis/visualize.py results/<run>   （需先跑 analysis/metrics.py）
輸出：results/<run>/analysis/figures/*.png

配色：角色身分用固定的類別色（藍、橘、青綠，依角色順序固定，不隨篩選改變）；
決策分布用 買=藍、賣=橘、持有=淺灰、格式錯誤=深灰。每張圖只有一個 y 軸。
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents.profiles import get_profile  # noqa: E402
from analysis.metrics import buy_and_hold  # noqa: E402

SURFACE, INK, INK2, MUTED, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#898781", "#e6e5e0"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"]  # 依角色順序固定
DECISION_COLOR = {"BUY": "#2a78d6", "SELL": "#eb6834", "HOLD": "#d6d5cf", "INVALID": "#52514e"}
DECISION_LABEL = {"BUY": "買進", "SELL": "賣出", "HOLD": "持有", "INVALID": "格式錯誤"}
CRASH_DAY = "2024-08-05"

_installed = {f.name for f in matplotlib.font_manager.fontManager.ttflist}
_CJK = [f for f in ["Microsoft JhengHei", "Noto Sans CJK TC", "PingFang TC", "Heiti TC"] if f in _installed]

plt.rcParams.update({
    "font.family": _CJK + ["sans-serif"],
    "axes.unicode_minus": False,
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "text.color": INK,
    "xtick.color": MUTED, "ytick.color": MUTED, "axes.grid": True, "grid.color": GRID,
    "grid.linewidth": 0.8, "axes.spines.top": False, "axes.spines.right": False,
    "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlecolor": INK,
})


def _xticks(ax, days: list[str]):
    idx = list(range(0, len(days), 5))
    ax.set_xticks(idx, [days[i][5:].replace("-", "/") for i in idx])
    ax.set_xlim(-0.5, len(days) - 0.5)


def _crash_marker(ax, days: list[str]):
    if CRASH_DAY in days:
        x = days.index(CRASH_DAY)
        ax.axvline(x, color=MUTED, linewidth=1, linestyle=":", zorder=3)
        # 標註放在繪圖區上緣之外，避免壓到資料
        ax.annotate("8/5 台股 −1807 點", (x, 1), xycoords=("data", "axes fraction"),
                    xytext=(0, 3), textcoords="offset points", fontsize=8, color=INK2,
                    ha="center", va="bottom", annotation_clip=False)


def fig_net_value(df: pd.DataFrame, days: list[str], agents: list[str], out: Path):
    fig, axes = plt.subplots(1, len(agents), figsize=(5 * len(agents), 4.2), sharey=True, squeeze=False)
    for ax, agent_id, color in zip(axes[0], agents, SERIES):
        g = df[df.agent_id == agent_id]
        bh = buy_and_hold(agent_id, days)
        base = bh.iloc[0]
        x = range(len(days))
        for _, s in g.groupby("round"):
            ax.plot(x, s.set_index("date").reindex(days)["net_value"] / base * 100,
                    color=color, alpha=0.3, linewidth=1)
        med = g.groupby("date")["net_value"].median().reindex(days) / base * 100
        ax.plot(x, med, color=color, linewidth=2, label="AI 投資人（中位數）")
        ax.plot(x, bh / base * 100, color=INK2, linewidth=1.5, linestyle="--", label="買進持有不動")
        p = get_profile(agent_id)
        ax.set_title(f"{p['name']}｜{p['stock_name']}", loc="left", pad=16)
        _xticks(ax, days)
        _crash_marker(ax, days)
    axes[0][0].set_ylabel("淨值指數（第一天 = 100）")
    axes[0][0].legend(loc="lower left", frameon=False, fontsize=9)
    fig.suptitle("帳戶淨值：每條細線是一個 round", x=0.01, ha="left", fontsize=13, fontweight="bold")
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


def fig_actions(cons: pd.DataFrame, days: list[str], agents: list[str], out: Path):
    fig, axes = plt.subplots(len(agents), 1, figsize=(11, 2.6 * len(agents)), sharex=True, squeeze=False)
    for ax, agent_id in zip(axes[:, 0], agents):
        c = cons[cons.agent_id == agent_id].set_index("date").reindex(days).fillna(0)
        bottom = pd.Series(0.0, index=days)
        for cat in ["SELL", "HOLD", "BUY", "INVALID"]:
            if c[cat].sum() == 0 and cat == "INVALID":
                continue
            ax.bar(range(len(days)), c[cat], bottom=bottom, color=DECISION_COLOR[cat],
                   edgecolor=SURFACE, linewidth=1, width=0.8, label=DECISION_LABEL[cat])
            bottom += c[cat]
        p = get_profile(agent_id)
        ax.set_title(f"{p['name']}｜{p['stock_name']}", loc="left", pad=16)
        ax.set_ylabel("rounds 數")
        ax.grid(axis="x", visible=False)
        _crash_marker(ax, days)
    _xticks(axes[-1, 0], days)
    axes[0, 0].legend(loc="upper left", bbox_to_anchor=(1.0, 1.0), frameon=False, fontsize=9)
    fig.suptitle("每日決策分布（同一天各 round 的選擇）", x=0.01, ha="left", fontsize=13, fontweight="bold")
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


def fig_confidence(cons: pd.DataFrame, days: list[str], agents: list[str], out: Path):
    fig, ax = plt.subplots(figsize=(11, 4.2))
    x = range(len(days))
    ends = []
    for agent_id, color in zip(agents, SERIES):
        s = cons[cons.agent_id == agent_id].set_index("date").reindex(days)["confidence_median"]
        name = get_profile(agent_id)["name"]
        ax.plot(x, s, color=color, linewidth=2, marker="o", markersize=4, label=name)
        last = s.dropna()
        if len(last):
            ends.append([float(last.iloc[-1]), name])
    # 末端直接標籤：依數值排序後至少間隔 6 點，避免重疊
    ends.sort()
    for i in range(1, len(ends)):
        ends[i][0] = max(ends[i][0], ends[i - 1][0] + 6)
    for y, name in ends:
        ax.annotate(name, (len(days) - 1, y), xytext=(8, 0), textcoords="offset points",
                    fontsize=9, color=INK2, va="center", annotation_clip=False)
    ax.set_ylabel("信心（各 round 中位數）")
    ax.set_ylim(0, 100)
    _xticks(ax, days)
    _crash_marker(ax, days)
    ax.legend(loc="lower left", frameon=False, fontsize=9, ncol=len(agents))
    ax.set_title("每日決策信心", loc="left")
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


def main(run_dir: Path):
    sys.stdout.reconfigure(encoding="utf-8")
    a = run_dir / "analysis"
    if not (a / "daily_decisions.csv").exists():
        sys.exit("請先執行：python analysis/metrics.py " + str(run_dir))
    df = pd.read_csv(a / "daily_decisions.csv", dtype={"date": str})
    cons = pd.read_csv(a / "daily_consensus.csv", dtype={"date": str})
    days = sorted(df["date"].unique())
    order = list(dict.fromkeys(__import__("json").loads((run_dir / "manifest.json").read_text(encoding="utf-8"))["agents"]))
    figs = a / "figures"
    figs.mkdir(exist_ok=True)
    fig_net_value(df, days, order, figs / "net_value.png")
    fig_actions(cons, days, order, figs / "actions.png")
    fig_confidence(cons, days, order, figs / "confidence.png")
    print(f"已輸出圖表：{figs}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("用法：python analysis/visualize.py results/<run>")
    main(Path(sys.argv[1]))
