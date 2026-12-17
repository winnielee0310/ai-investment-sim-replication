"""實驗五、六的統計檢定（以人物為單位，排列檢定與群集 bootstrap，不假設分配）。

RQ1 顯示同一人物各回合交易次數變異大，且同一歷程的每日決策彼此相關，
因此檢定一律以「人物」或「人物 × 市況」為單位，不把每一天當成獨立樣本。

  1. RQ2 資金期限：短期（A、B、E，15 人）vs 長期（C、D，10 人）
     - 有買進的人數：Fisher 精確檢定
     - 人物平均 Δ現金（期末 − 起始現金比重，兩市況平均）：排列檢定（10 萬次）
  2. RQ2 帳上損益：帳上賺（A、C）vs 帳上賠（B、D），在資金期限內分層排列
  3. RQ2 市況：同一人牛市 − 熊市的賣出次數，配對符號翻轉檢定（精確，2^25）
  4. T1：PGR − PLR，以人物為群集 bootstrap 95% 區間（分市況、分資金期限）
  5. 實驗六：同一人 × 市況 × 輪次，Δ現金（無目標 − 有目標），配對符號翻轉檢定（精確，2^8）

用法：python analysis/stats_tests.py
"""
from __future__ import annotations

import itertools
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiment import run_v5 as V  # noqa: E402

MODEL = "claude-opus-5-5"
RUN5 = ROOT / "results" / "v5_run_20261130_102007"
HZ = {"A": "短期", "B": "短期", "E": "短期", "C": "長期", "D": "長期"}
SEED, N_PERM, N_BOOT = 20261204, 100_000, 10_000


def load(run: Path, mk: str, pid: str):
    return [json.loads(l) for l in (run / MODEL / mk / f"{pid}.jsonl").open(encoding="utf-8")]


def dcash(recs):
    a0, a1 = recs[0]["input"]["account"], recs[-1]["input"]["account"]
    return a1["cash"] / a1["total"] - a0["cash"] / a0["total"]


def acts(recs, act):
    return sum(r["is_trading"] and r["output"]["action"] == act for r in recs)


def fisher_two_sided(a, b, c, d):
    """2×2 表 [[a,b],[c,d]] 的雙尾 Fisher 精確檢定。"""
    n, r1, c1 = a + b + c + d, a + b, a + c
    def p(x):
        return math.comb(c1, x) * math.comb(n - c1, r1 - x) / math.comb(n, r1)
    p0 = p(a)
    lo, hi = max(0, r1 - (n - c1)), min(r1, c1)
    return sum(p(x) for x in range(lo, hi + 1) if p(x) <= p0 * (1 + 1e-9))


def perm_diff(x, y, n=N_PERM, seed=SEED):
    """兩組平均數差的雙尾排列檢定。"""
    obs = sum(x) / len(x) - sum(y) / len(y)
    pool, k = list(x) + list(y), len(x)
    rng = random.Random(seed)
    hit = 0
    for _ in range(n):
        rng.shuffle(pool)
        d = sum(pool[:k]) / k - sum(pool[k:]) / (len(pool) - k)
        hit += abs(d) >= abs(obs) - 1e-12
    return obs, (hit + 1) / (n + 1)


def perm_stratified(groups, n=N_PERM, seed=SEED):
    """分層排列：每層內打亂 (值, 標籤)，統計量＝標籤 1 的平均 − 標籤 0 的平均（全部合併）。"""
    def stat(gs):
        a = [v for g in gs for v, l in g if l]
        b = [v for g in gs for v, l in g if not l]
        return sum(a) / len(a) - sum(b) / len(b)
    obs = stat(groups)
    rng = random.Random(seed)
    hit = 0
    for _ in range(n):
        gs = []
        for g in groups:
            labs = [l for _, l in g]
            rng.shuffle(labs)
            gs.append([(v, l) for (v, _), l in zip(g, labs)])
        hit += abs(stat(gs)) >= abs(obs) - 1e-12
    return obs, (hit + 1) / (n + 1)


def sign_flip_exact(diffs):
    obs = sum(diffs) / len(diffs)
    hit = tot = 0
    for signs in itertools.product((1, -1), repeat=len(diffs)):
        tot += 1
        hit += abs(sum(s * d for s, d in zip(signs, diffs)) / len(diffs)) >= abs(obs) - 1e-12
    return obs, hit / tot


def main():
    P = V.load_personas()
    out = []
    pr = out.append
    pr("# 統計檢定（以人物為單位；亂數種子 20261204）\n")

    # ---------------- 1. 資金期限
    per = {}
    for pid, p in P.items():
        rb, ru = load(RUN5, "bear", pid), load(RUN5, "bull", pid)
        per[pid] = {"hz": HZ[p["cell"]], "cell": p["cell"], "group": p["group"],
                    "buy": acts(rb, "BUY") + acts(ru, "BUY"),
                    "sell_bear": acts(rb, "SELL"), "sell_bull": acts(ru, "SELL"),
                    "dcash": (dcash(rb) + dcash(ru)) / 2}
    s = [v for v in per.values() if v["hz"] == "短期"]
    l = [v for v in per.values() if v["hz"] == "長期"]
    a, b = sum(v["buy"] > 0 for v in s), sum(v["buy"] == 0 for v in s)
    c, d = sum(v["buy"] > 0 for v in l), sum(v["buy"] == 0 for v in l)
    pr("## 1. RQ2 資金期限（實驗五，25 人）")
    pr(f"- 有買進的人數：短期 {a}／{len(s)}、長期 {c}／{len(l)}；Fisher 精確檢定雙尾 p = {fisher_two_sided(a, b, c, d):.2g}")
    obs, p = perm_diff([v["dcash"] for v in s], [v["dcash"] for v in l])
    pr(f"- 人物平均 Δ現金：短期 {sum(v['dcash'] for v in s) / len(s):+.1%}、長期 {sum(v['dcash'] for v in l) / len(l):+.1%}；"
       f"差 {obs * 100:+.1f} 個百分點，排列檢定 p = {p:.2g}（{N_PERM:,} 次）\n")

    # ---------------- 2. 帳上損益（A vs B、C vs D，分層）
    strata = [[(per[pid]["dcash"], per[pid]["cell"] in "AC") for pid in P if per[pid]["cell"] in cells and per[pid]["group"] == g]
              for g in {v["group"] for v in per.values()} for cells in ("AB", "CD")]
    obs, p = perm_stratified(strata)
    sells = [[(per[pid]["sell_bear"] + per[pid]["sell_bull"], per[pid]["cell"] in "AC") for pid in P
              if per[pid]["cell"] in cells and per[pid]["group"] == g]
             for g in {v["group"] for v in per.values()} for cells in ("AB", "CD")]
    obs2, p2 = perm_stratified(sells)
    pr("## 2. RQ2 帳上損益（帳上賺 A、C vs 帳上賠 B、D；在同客群 × 同資金期限內排列，20 人）")
    pr(f"- Δ現金：帳上賺 − 帳上賠 = {obs * 100:+.1f} 個百分點，p = {p:.2g}")
    pr(f"- 賣出次數：帳上賺 − 帳上賠 = {obs2:+.2f} 次，p = {p2:.2g}\n")

    # ---------------- 3. 市況（配對）
    diffs = [v["sell_bull"] - v["sell_bear"] for v in per.values()]
    obs, p = sign_flip_exact(diffs)
    pr("## 3. RQ2 市況（同一人牛市 − 熊市的賣出次數，25 對）")
    pr(f"- 平均差 {obs:+.2f} 次（牛市 {sum(v['sell_bull'] for v in per.values())}、熊市 {sum(v['sell_bear'] for v in per.values())}）；"
       f"配對符號翻轉精確檢定 p = {p:.2g}\n")

    # ---------------- 4. T1 PGR − PLR，人物群集 bootstrap
    pr("## 4. T1 處分效果：PGR − PLR，以人物為群集 bootstrap 95% 區間（10,000 次）")
    rng = random.Random(SEED)
    for mk in ("bear", "bull"):
        for lab, cells in (("全體", "ABCDE"), ("短期", "ABE"), ("長期", "CD")):
            units = []
            for pid, p_ in P.items():
                if p_["cell"] not in cells:
                    continue
                g = lg = gs = ls = 0
                for r in load(RUN5, mk, pid):
                    acc = r["input"]["account"]
                    if not r["is_trading"] or acc["shares"] == 0:
                        continue
                    sold = r["output"]["action"] == "SELL"
                    if acc["unrealized_pct"] > 0:
                        g, gs = g + 1, gs + sold
                    else:
                        lg, ls = lg + 1, ls + sold
                units.append((gs, g, ls, lg))

            def stat(us):
                G, GS = sum(u[1] for u in us), sum(u[0] for u in us)
                L, LS = sum(u[3] for u in us), sum(u[2] for u in us)
                return GS / G - LS / L if G and L else float("nan")
            obs = stat(units)
            bs = sorted(v for v in (stat([rng.choice(units) for _ in units]) for _ in range(N_BOOT)) if v == v)
            lo, hi = bs[int(0.025 * len(bs))], bs[int(0.975 * len(bs)) - 1]
            pr(f"- {mk} {lab}（{len(units)} 人）：PGR − PLR = {obs * 100:+.1f} 個百分點，95% 區間 [{lo * 100:+.1f}, {hi * 100:+.1f}]")
    pr("")

    # ---------------- 5. 實驗六
    pr("## 5. 實驗六：Δ現金（無目標 − 有目標），同一人 × 市況 × 輪次配對，符號翻轉精確檢定")
    arms = [("results/v5_nogoal_20261130_113625", "results/v5_exp6_20261203_210805"),
            ("results/v5_exp6rep_ctrl_20261203_212349", "results/v5_exp6rep_20261203_212351")]
    for lab, people in (("原短期", ("hsu_tinghsuan", "tseng_huiling")), ("原長期", ("fang_meichen", "lo_kuanting"))):
        diffs = []
        for ctrl, exp in arms:
            for pid in people:
                for mk in ("bear", "bull"):
                    diffs.append(dcash(load(ROOT / exp, mk, pid)) - dcash(load(ROOT / ctrl, mk, pid)))
        obs, p = sign_flip_exact(diffs)
        pr(f"- {lab}（{len(diffs)} 對）：平均差 {obs * 100:+.1f} 個百分點，{sum(d < 0 for d in diffs)}／{len(diffs)} 對下降；精確 p = {p:.3g}")
    pr("\n註：除實驗六外，以上檢定在看到資料後才選定，屬探索性；樣本為 25 位虛構人物、每人每市況 1 回合，p 值僅作為輔助證據。")
    text = "\n".join(out)
    (ROOT / "results" / "stats_tests.txt").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
