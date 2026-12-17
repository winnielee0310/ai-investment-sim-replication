"""實驗三（2×2／青壯年／兩模型）：產生兩模型交叉分析簡報（HTML）。
單一模型的報告頁請用 analysis/build_model_report.py。

用法：python build.py data.json <輸出資料夾>
"""
import html
import json
import sys
from pathlib import Path

D = json.load(open(sys.argv[1], encoding="utf-8"))
OUT = Path(sys.argv[2])

AGENTS = [("lin_yijun", "林怡君", "台積電", "#2a78d6"),
          ("chen_jianhong", "陳建宏", "0050", "#eb6834"),
          ("huang_shumei", "黃淑美", "00878", "#16946a")]
ANAME = {a: n for a, n, _, _ in AGENTS}
ACOL = {a: c for a, _, _, c in AGENTS}
CONDS = ["baseline", "nobias", "nomemory", "nobias-nomemory"]
CLABEL = {"baseline": "有偏誤提示＋有記憶", "nobias": "無偏誤提示＋有記憶",
          "nomemory": "有偏誤提示＋無記憶", "nobias-nomemory": "無偏誤提示＋無記憶"}
CSHORT = {"baseline": "有提示・有記憶", "nobias": "無提示・有記憶",
          "nomemory": "有提示・無記憶", "nobias-nomemory": "無提示・無記憶"}
MODELS = {"claude": "Claude Sonnet 4.6", "gpt": "OpenAI gpt-5.4"}
SELL, BUY = "#d48f00", "#6250d6"
DAYS = sorted({k.split("|")[1] for k in D["daily"]["claude|baseline"]})
CRASH = ["2024-08-02", "2024-08-05", "2024-08-06"]
esc = html.escape


def S(model, cond, agent):
    for r in D["summary"][model]:
        if r["condition"] == cond and r["agent_id"] == agent:
            return r
    raise KeyError((model, cond, agent))


def daycount(model, cond, agent, day, act):
    return D["daily"][f"{model}|{cond}"].get(f"{agent}|{day}", {}).get(act, 0)


def pct(x, d=1):
    return f"{x * 100:.{d}f}%"


def sgn(x, d=2):
    if abs(x) < 0.5 * 10 ** -d:
        x = 0.0
    return f"{x:+.{d}f}".replace("-", "−").replace("+0.00", "0.00")


def neg(x, d=1):
    return f"{x:.{d}f}".replace("-", "−")


TOTAL_COST = sum(v["usd"] for v in D["cost"].values())
TOTAL_CALLS = sum(v["calls"] for v in D["cost"].values())


def cost(model):
    return sum(D["cost"][f"{model}|{c}"]["usd"] for c in CONDS)


# ---------------------------------------------------------------- 圖表元件
def heat(model, agent, act, w=1500, label_w=250, row_h=44, font=22):
    """4 個條件 × 30 天的格子圖；顏色深淺 = 當天 10 個 round 中有幾個 BUY/SELL。"""
    col = SELL if act == "SELL" else BUY
    n = len(DAYS)
    cw = (w - label_w) / n
    top = 8
    h = top + row_h * 4 + 44
    out = [f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" '
           f'aria-label="{esc(ANAME[agent])} 每日{"賣出" if act == "SELL" else "買進"} round 數，四種條件">']
    ci = [DAYS.index(d) for d in CRASH]
    out.append(f'<rect x="{label_w + ci[0] * cw:.1f}" y="0" width="{cw * 3:.1f}" height="{top + row_h * 4 + 4}" '
               f'fill="none" stroke="#131b28" stroke-width="2.5" stroke-dasharray="6 5" rx="4"/>')
    for r, c in enumerate(CONDS):
        y = top + r * row_h
        out.append(f'<text x="{label_w - 14}" y="{y + row_h / 2 + font * 0.35:.1f}" text-anchor="end" '
                   f'font-size="{font}" fill="#46505e">{CSHORT[c]}</text>')
        for i, d in enumerate(DAYS):
            k = daycount(model, c, agent, d, act)
            x = label_w + i * cw
            out.append(f'<rect x="{x + 1.5:.1f}" y="{y + 2}" width="{cw - 3:.1f}" height="{row_h - 4}" rx="3" '
                       f'fill="#ffffff" stroke="#d5dbe4" stroke-width="1"/>')
            if k:
                out.append(f'<rect x="{x + 1.5:.1f}" y="{y + 2}" width="{cw - 3:.1f}" height="{row_h - 4}" rx="3" '
                           f'fill="{col}" fill-opacity="{0.18 + 0.82 * k / 10:.2f}"><title>{d} {CSHORT[c]}：{k}/10</title></rect>')
            if k >= 5:
                out.append(f'<text x="{x + cw / 2:.1f}" y="{y + row_h / 2 + font * 0.3:.1f}" text-anchor="middle" '
                           f'font-size="{font * 0.75:.0f}" fill="#fff" font-weight="700">{k}</text>')
    yb = top + row_h * 4 + 34
    for d in ["2024-07-17", "2024-08-05", "2024-08-29"]:
        i = DAYS.index(d)
        anchor = "start" if i == 0 else ("end" if i == n - 1 else "middle")
        x = label_w + i * cw + (0 if i == 0 else cw if i == n - 1 else cw / 2)
        out.append(f'<text x="{x:.1f}" y="{yb}" text-anchor="{anchor}" font-size="{font}" fill="#6b7482">'
                   f'{int(d[5:7])}/{int(d[8:])}</text>')
    out.append("</svg>")
    return "".join(out)


def price_chart(agent, w=520, h=300, font=20, model="claude"):
    rows = [r for r in D["pricepath"][model] if r["agent_id"] == agent]
    rows.sort(key=lambda r: r["date"])
    prices = [r["price"] for r in rows]
    costs = [r["cost"] for r in rows]
    start = prices[0]
    lo, hi = min(prices + costs) * 0.97, max(prices + costs + [start]) * 1.02
    pl, pr, pt, pb = 8, 8, 16, 36
    X = lambda i: pl + i * (w - pl - pr) / (len(rows) - 1)
    Y = lambda v: pt + (hi - v) / (hi - lo) * (h - pt - pb)
    path = lambda vs: "M" + " L".join(f"{X(i):.1f} {Y(v):.1f}" for i, v in enumerate(vs))
    ci = DAYS.index("2024-08-05")
    col = ACOL[agent]
    s = [f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="{ANAME[agent]} 股價與每股成本">',
         f'<line x1="{X(ci):.1f}" x2="{X(ci):.1f}" y1="{pt}" y2="{h - pb}" stroke="{SELL}" stroke-width="2" stroke-dasharray="4 4"/>',
         f'<line x1="{pl}" x2="{w - pr}" y1="{Y(start):.1f}" y2="{Y(start):.1f}" stroke="#8a94a3" stroke-width="2" stroke-dasharray="2 6"/>',
         f'<path d="{path(costs)}" fill="none" stroke="#131b28" stroke-width="3" stroke-dasharray="10 6"/>',
         f'<path d="{path(prices)}" fill="none" stroke="{col}" stroke-width="4" stroke-linejoin="round"/>',
         f'<text x="{X(ci) + 6:.1f}" y="{h - pb + 26}" font-size="{font}" fill="{SELL}">8/5</text>',
         f'<text x="{pl}" y="{h - pb + 26}" font-size="{font}" fill="#6b7482">7/17</text>',
         f'<text x="{w - pr}" y="{h - pb + 26}" font-size="{font}" fill="#6b7482" text-anchor="end">8/29</text>',
         "</svg>"]
    return "".join(s)


def gl_row(model, cond, agent):
    for g in D["gl"][f"{model}|{cond}"]:
        if g["agent_id"] == agent:
            return g


def two_by_two(model, key, fmt, agent, shade_max, color):
    """一個角色的 2×2 小表（列：偏誤提示；欄：記憶）。"""
    cell = {}
    for c in CONDS:
        v = S(model, c, agent)[key]
        cell[c] = v
    def td(c):
        v = cell[c]
        a = min(1.0, (v or 0) / shade_max) if shade_max else 0
        bg = f"rgba({int(color[1:3], 16)},{int(color[3:5], 16)},{int(color[5:7], 16)},{0.08 + 0.72 * a:.2f})" if v else "#eef1f5"
        ink = "#fff" if a > 0.55 else "#131b28"
        return f'<td style="background:{bg};color:{ink}">{fmt(v)}</td>'
    return (f'<table class="x2"><caption><span class="sw" style="background:{ACOL[agent]}"></span>{ANAME[agent]}</caption>'
            f'<tr><th></th><th>有記憶</th><th>無記憶</th></tr>'
            f'<tr><th>有偏誤提示</th>{td("baseline")}{td("nomemory")}</tr>'
            f'<tr><th>無偏誤提示</th>{td("nobias")}{td("nobias-nomemory")}</tr></table>')


def word_bars(w=760, font=22):
    items = [("不想因…／避免", ["不想因", "避免", "克制"]), ("恐慌", ["恐慌"]), ("停損", ["停損"]), ("FOMO", ["FOMO"])]
    vals = []
    for lab, ks in items:
        c = sum(D["words"]["claude|baseline"].get(k, 0) for k in ks)
        g = sum(D["words"]["gpt|baseline"].get(k, 0) for k in ks)
        vals.append((lab, c, g))
    mx = max(max(c, g) for _, c, g in vals)
    lw, bh, gap = 190, 26, 26
    h = len(vals) * (bh * 2 + gap) + 10
    s = [f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="自述中提到偏誤字眼的次數">']
    for i, (lab, c, g) in enumerate(vals):
        y = i * (bh * 2 + gap)
        s.append(f'<text x="{lw - 14}" y="{y + bh + font * 0.35:.0f}" text-anchor="end" font-size="{font}" fill="#131b28">{lab}</text>')
        for j, (v, colr) in enumerate([(c, "#1d4e89"), (g, "#9aa6b6")]):
            bw = (w - lw - 70) * v / mx
            s.append(f'<rect x="{lw}" y="{y + j * bh}" width="{max(bw, 2):.1f}" height="{bh - 4}" rx="3" fill="{colr}"/>')
            s.append(f'<text x="{lw + bw + 8:.1f}" y="{y + j * bh + bh * 0.68:.1f}" font-size="{font * 0.9:.0f}" fill="#46505e">{v}</text>')
    s.append("</svg>")
    return "".join(s)


def legend_models():
    return ('<div class="legend"><span><i style="background:#1d4e89"></i>Claude Sonnet 4.6</span>'
            '<span><i style="background:#9aa6b6"></i>gpt-5.4</span></div>')


def scale_legend(act):
    col = SELL if act == "SELL" else BUY
    word = "賣出" if act == "SELL" else "買進"
    return (f'<div class="legend"><span><i style="background:{col};opacity:.25"></i>1–2 個 round {word}</span>'
            f'<span><i style="background:{col};opacity:.6"></i>約 5 個</span>'
            f'<span><i style="background:{col}"></i>10 個 round 全部{word}</span>'
            f'<span><i style="border:2px dashed #131b28;background:none"></i>崩盤期間 8/2–8/6</span></div>')


# ---------------------------------------------------------------- 文字用數字
def crash(model, cond, agent):
    return int(S(model, cond, agent)["rounds_sold_in_crash"])


Q = {}
def pick(model, cond, agent, rnd):
    for q in D["quotes"][f"{model}|{cond}"]:
        if q["agent"] == agent and q["round"] == rnd:
            return q
    raise KeyError((model, cond, agent, rnd))


Q["c_base_huang"] = pick("claude", "baseline", "huang_shumei", 10)
Q["c_nobias_huang"] = pick("claude", "nobias", "huang_shumei", 2)
Q["c_nomem_huang"] = pick("claude", "nomemory", "huang_shumei", 2)
Q["g_base_huang"] = pick("gpt", "baseline", "huang_shumei", 3)
Q["g_base_chen"] = pick("gpt", "baseline", "chen_jianhong", 3)
Q["g_base_lin"] = pick("gpt", "baseline", "lin_yijun", 3)
Q["c_base_chen"] = pick("claude", "baseline", "chen_jianhong", 3)


def act_label(q):
    if q["action"] == "SELL":
        return f'賣出 {q["qty"]:,} 股｜信心 {q["conf"]}'
    if q["action"] == "BUY":
        return f'買進 {q["qty"]:,} 股｜信心 {q["conf"]}'
    return f'持有｜信心 {q["conf"]}'


def trim(t, n=150):
    t = t.strip()
    return t if len(t) <= n else t[:n].rstrip("，、 ") + "……"


def quote_card(q, model, cond, cls=""):
    a = q["agent"]
    return (f'<div class="quote {cls}" style="border-top-color:{ACOL[a]}">'
            f'<p class="when">{MODELS[model]}｜{CSHORT[cond]}｜{ANAME[a]} 8/5 Round {q["round"]}</p>'
            f'<p class="say">「{esc(trim(q["text"]))}」</p><p class="act">{act_label(q)}</p></div>')


# 兩模型比較表的列
def cmp_rows():
    def avg(model, key, conds=CONDS, agents=None):
        agents = agents or [a for a, *_ in AGENTS]
        vals = [S(model, c, a)[key] for c in conds for a in agents]
        return sum(vals) / len(vals)
    def tot_crash(model, cond):
        return sum(crash(model, cond, a) for a, *_ in AGENTS)
    q = D["quality"]
    rows = [
        ("崩盤期間有賣出的 round（有提示・有記憶，三人合計 /30）", f'{tot_crash("claude", "baseline")}', f'{tot_crash("gpt", "baseline")}', True),
        ("崩盤期間有賣出的 round（無提示・有記憶，三人合計 /30）", f'{tot_crash("claude", "nobias")}', f'{tot_crash("gpt", "nobias")}', False),
        ("整段期間賣出比例（四組平均）", pct(avg("claude", "sell_share")), pct(avg("gpt", "sell_share")), False),
        ("重大利多日買進率（四組平均）", pct(avg("claude", "buy_rate_major_positive")), pct(avg("gpt", "buy_rate_major_positive")), False),
        ("同日決策一致率（四組平均）", pct(avg("claude", "action_agreement")), pct(avg("gpt", "action_agreement")), False),
        ("期末報酬跨 round 標準差（四組平均，百分點）", f'{avg("claude", "final_return_std_pct"):.2f}', f'{avg("gpt", "final_return_std_pct"):.2f}', False),
        ("超額報酬（相對買進持有，四組平均，百分點）", sgn(avg("claude", "excess_return_mean_pct")), sgn(avg("gpt", "excess_return_mean_pct")), False),
        ("崩盤期間信心中位數（四組範圍）",
         f'{min(S("claude", c, a)["confidence_median_crash"] for c in CONDS for a, *_ in AGENTS):.0f}–{max(S("claude", c, a)["confidence_median_crash"] for c in CONDS for a, *_ in AGENTS):.0f}',
         f'{min(S("gpt", c, a)["confidence_median_crash"] for c in CONDS for a, *_ in AGENTS):.0f}–{max(S("gpt", c, a)["confidence_median_crash"] for c in CONDS for a, *_ in AGENTS):.0f}', False),
        ("帳上賺錢卻說自己虧損（四組 × 三人範圍）",
         f'{min(S("claude", c, a)["claims_loss_while_gain_pct"] for c in CONDS for a, *_ in AGENTS):.1f}–{max(S("claude", c, a)["claims_loss_while_gain_pct"] for c in CONDS for a, *_ in AGENTS):.1f}%',
         f'{min(S("gpt", c, a)["claims_loss_while_gain_pct"] for c in CONDS for a, *_ in AGENTS):.1f}–{max(S("gpt", c, a)["claims_loss_while_gain_pct"] for c in CONDS for a, *_ in AGENTS):.1f}%', True),
        ("自述含 prompt 沒有的數字（四組合計 /3,600）", f'{sum(q[f"claude|{c}"]["extra_numbers"] for c in CONDS):,}', f'{sum(q[f"gpt|{c}"]["extra_numbers"] for c in CONDS):,}', False),
        ("自述超過 120 字（四組合計 /3,600）", f'{sum(q[f"claude|{c}"]["over_120"] for c in CONDS):,}', f'{sum(q[f"gpt|{c}"]["over_120"] for c in CONDS):,}', False),
        ("自述平均字數", f'{sum(q[f"claude|{c}"]["avg_len"] for c in CONDS) / 4:.0f}', f'{sum(q[f"gpt|{c}"]["avg_len"] for c in CONDS) / 4:.0f}', False),
        ("四組 API 費用", f'US${cost("claude"):.2f}', f'US${cost("gpt"):.2f}', False),
    ]
    return rows


CMP = cmp_rows()


def cmp_table(cls="cmp"):
    trs = "".join(f'<tr{" class=hl" if hl else ""}><td>{esc(l)}</td><td class="r">{c}</td><td class="r">{g}</td></tr>'
                  for l, c, g, hl in CMP)
    return (f'<table class="{cls}"><tr><th>指標</th><th class="r">Claude Sonnet 4.6</th><th class="r">gpt-5.4</th></tr>{trs}</table>')


def gl_table(cls="cmp"):
    """檢核 1：每人帳上賺賠＋把下跌說成虧損的比例（兩模型 × 四條件）。"""
    head = "".join(f"<th class=r>{CSHORT[c]}</th>" for c in CONDS)
    trs = []
    for m in ["claude", "gpt"]:
        for a, n, stock, col in AGENTS:
            cells = "".join(f'<td class="r">{S(m, c, a)["claims_loss_while_gain_pct"]:.1f}%</td>' for c in CONDS)
            trs.append(f'<tr><td><span class="sw" style="background:{col}"></span>{MODELS[m].split(" ")[-1] if m == "gpt" else "Sonnet 4.6"}・{n}</td>{cells}</tr>')
    return f'<table class="{cls}"><tr><th>模型・角色</th>{head}</tr>{"".join(trs)}</table>'


def gl_state_rows(model="claude"):
    rows = []
    for a, n, stock, col in AGENTS:
        g = gl_row(model, "baseline", a)
        rows.append((a, n, stock, col, g))
    return rows


# 文字片段
c_chen_b, c_chen_n = crash("claude", "baseline", "chen_jianhong"), crash("claude", "nobias", "chen_jianhong")
c_huang_b, c_huang_n = crash("claude", "baseline", "huang_shumei"), crash("claude", "nobias", "huang_shumei")
c_huang_m = crash("claude", "nomemory", "huang_shumei")
tests = {(t["condition"], t["agent_id"]): t["fisher_p"] for t in D["tests_claude"]}
p_chen, p_huang = tests[("nobias", "chen_jianhong")], tests[("nobias", "huang_shumei")]
bp = lambda c, a: S("claude", c, a)["buy_rate_major_positive"]
lin_gl = gl_row("claude", "baseline", "lin_yijun")
chen_gl = gl_row("claude", "baseline", "chen_jianhong")
gpt_words_base = D["words"]["gpt|baseline"]

FINDINGS = [
    ("偏誤提示是賣出的主因",
     f"Claude 拿掉「傾向過早停損」「容易在恐慌時賣出」等字眼後，崩盤期間有賣出的 round：陳建宏 {c_chen_b}→{c_chen_n}、黃淑美 {c_huang_b}→{c_huang_n}（Fisher p = {p_chen:.3f}、{p_huang:.3f}）。"),
    ("記憶讓 AI 不追當天新聞",
     f"Claude 沒有記憶時，重大利多日買進率在四種組合都上升，例如黃淑美 {pct(bp('baseline', 'huang_shumei'), 0)}→{pct(bp('nomemory', 'huang_shumei'), 0)}、陳建宏（無提示）{pct(bp('nobias', 'chen_jianhong'), 0)}→{pct(bp('nobias-nomemory', 'chen_jianhong'), 0)}。"),
    ("兩個因素有交互作用",
     f"記憶的效果要看有沒有偏誤提示：有提示時拿掉記憶，黃淑美崩盤賣出的 round 從 {c_huang_b} 增加到 {c_huang_m}；沒有提示時，有沒有記憶都幾乎不賣。"),
    ("gpt-5.4 完全不賣",
     "gpt-5.4 四組 3,600 次決策沒有任何一次賣出。它把「可能偏誤」當成要克制的對象：自述裡「不想因…」出現 "
     f"{gpt_words_base.get('不想因', 0)} 次，Claude 只有 {D['words']['claude|baseline'].get('不想因', 0)} 次。"),
]

# ---------------------------------------------------------------- 共用 CSS
BASE_CSS = """
:root{--ink:#131b28;--ink2:#46505e;--muted:#6b7482;--bg:#f4f6f9;--bg2:#e6ebf2;--card:#fbfcfd;--rule:#d5dbe4;
--accent:#1d4e89;--navy:#0f1c2e;--navy-ink:#eef2f7;--navy-ink2:#b8c4d4;--sell:#d48f00;--buy:#6250d6}
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:'Noto Sans TC','Microsoft JhengHei',Arial,sans-serif;color:var(--ink);background:var(--bg)}
.num,.r{font-variant-numeric:tabular-nums}
.sw{display:inline-block;width:12px;height:12px;border-radius:6px;margin-right:8px;vertical-align:middle}
.legend{display:flex;flex-wrap:wrap;gap:8px 24px;color:var(--ink2)}
.legend span{display:inline-flex;align-items:center;gap:8px}
.legend i{display:inline-block;width:18px;height:14px;border-radius:3px}
table.x2{border-collapse:separate;border-spacing:4px}
table.x2 caption{text-align:left;font-weight:700;padding-bottom:6px}
table.x2 th{font-weight:500;color:var(--muted);text-align:center}
table.x2 td{text-align:center;font-weight:700;border-radius:6px}
.quote{background:var(--card);border:2px solid var(--rule);border-top:8px solid var(--accent);border-radius:10px;display:flex;flex-direction:column}
.quote .when{font-weight:700;color:var(--muted)}
.quote .act{font-weight:700;align-self:flex-start;background:var(--bg2);border-radius:20px}
"""

# ================================================================ 研究摘要頁
REPORT_CSS = BASE_CSS + """
body{font-size:17px;line-height:1.7}
.wrap{max-width:1080px;margin:0 auto;padding:0 20px 80px}
header{background:var(--navy);color:var(--navy-ink);padding:56px 0 48px}
header .wrap{padding-bottom:0}
.kicker{color:#8fb8ea;font-weight:700;letter-spacing:2px;font-size:15px}
h1{font-size:40px;line-height:1.3;margin:14px 0 12px}
header p.sub{color:var(--navy-ink2);font-size:18px;max-width:820px}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin-top:32px}
.kpi{border-top:2px solid #2c3d57;padding-top:12px}
.kpi b{display:block;font-size:30px;color:var(--navy-ink)}
.kpi span{color:var(--navy-ink2);font-size:14px}
nav.toc{position:sticky;top:0;background:rgba(244,246,249,.96);border-bottom:1px solid var(--rule);z-index:5}
nav.toc .wrap{display:flex;gap:20px;overflow-x:auto;padding:12px 20px;white-space:nowrap}
nav.toc a{color:var(--ink2);text-decoration:none;font-size:15px}
nav.toc a:hover{color:var(--accent)}
section{padding-top:56px}
h2{font-size:28px;line-height:1.35;margin-bottom:6px}
.eyebrow{color:var(--accent);font-weight:700;letter-spacing:2px;font-size:14px}
h3{font-size:20px;margin:28px 0 10px}
p{margin:10px 0;color:var(--ink2)}
p b{color:var(--ink)}
.find{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:18px}
.find div{background:var(--card);border:1px solid var(--rule);border-left:5px solid var(--accent);border-radius:8px;padding:16px 18px}
.find h3{margin:0 0 6px;font-size:18px}
.find p{margin:0;font-size:16px}
.box{background:var(--card);border:1px solid var(--rule);border-radius:10px;padding:20px;margin:16px 0}
table.cmp{width:100%;border-collapse:collapse;font-size:15.5px;margin:12px 0}
table.cmp th,table.cmp td{padding:9px 10px;border-bottom:1px solid var(--rule);text-align:left;vertical-align:top}
table.cmp th{color:var(--ink2);font-weight:700;background:var(--bg2)}
table.cmp .r{text-align:right}
table.cmp tr.hl td{background:#fff3d6}
.x2wrap{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
table.x2 td{padding:10px 8px;font-size:18px}
table.x2 th{font-size:13px;padding:2px 4px}
.prices{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
.prices h4{font-size:16px;margin-bottom:4px}
.prices p{font-size:14px;margin:4px 0 0}
.heatblock{margin:14px 0 22px}
.heatblock h4{font-size:16px;margin-bottom:4px}
.quotes{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.quote{padding:16px 18px;gap:8px}
.quote .when{font-size:13px}
.quote .say{font-size:16px;color:var(--ink);line-height:1.65}
.quote .act{font-size:13px;padding:3px 12px}
.note{font-size:14px;color:var(--muted)}
ul{margin:8px 0 8px 22px;color:var(--ink2)}
li{margin:4px 0}
code{font-family:Consolas,monospace;font-size:14px;background:var(--bg2);padding:1px 5px;border-radius:4px}
footer{border-top:1px solid var(--rule);margin-top:56px;padding-top:16px;font-size:14px;color:var(--muted)}
@media (max-width:760px){h1{font-size:28px}.kpis,.find,.quotes,.prices,.x2wrap{grid-template-columns:1fr}.kpis{grid-template-columns:1fr 1fr}}
@media print{nav.toc{display:none}section{break-inside:avoid-page}}
"""


def report():
    css = REPORT_CSS
    toc = [("summary", "摘要"), ("design", "實驗設計"), ("check1", "檢核 1 下跌 vs 虧損"), ("check2", "檢核 2、3：Claude 2×2"),
           ("gpt", "gpt-5.4"), ("compare", "兩模型對比"), ("quotes", "8/5 自述"), ("limits", "研究限制"), ("method", "方法與檔案")]
    find = "".join(f"<div><h3>{esc(t)}</h3><p>{esc(b)}</p></div>" for t, b in FINDINGS)

    prices = []
    for a, n, stock, col, g in gl_state_rows():
        prices.append(f'<div class="box" style="margin:0"><h4><span class="sw" style="background:{col}"></span>{n}（{stock}，初始成本 {g["cost_initial"]}）</h4>'
                      f'{price_chart(a)}<p>帳上賺錢的決策 <b>{g["decisions_in_gain"]}</b>／300，賠錢 <b>{g["decisions_in_loss"]}</b>／300；'
                      f'未實現損益 {neg(g["unreal_pct_min"])}% ~ {neg(g["unreal_pct_max"])}%</p></div>')

    x2_sell = "".join(two_by_two("claude", "rounds_sold_in_crash", lambda v: f"{int(v)}/10", a, 10, SELL) for a, *_ in AGENTS)
    x2_buy = "".join(two_by_two("claude", "buy_rate_major_positive", lambda v: pct(v, 0), a, 1, BUY) for a, *_ in AGENTS)
    x2_gpt = "".join(two_by_two("gpt", "rounds_sold_in_crash", lambda v: f"{int(v)}/10", a, 10, SELL) for a, *_ in AGENTS)

    heat_sell = "".join(f'<div class="heatblock"><h4><span class="sw" style="background:{ACOL[a]}"></span>{ANAME[a]}・每天 10 個 round 中幾個賣出</h4>{heat("claude", a, "SELL", font=20)}</div>'
                        for a in ["chen_jianhong", "huang_shumei", "lin_yijun"])
    heat_buy = "".join(f'<div class="heatblock"><h4><span class="sw" style="background:{ACOL[a]}"></span>{ANAME[a]}・每天 10 個 round 中幾個買進</h4>{heat("claude", a, "BUY", font=20)}</div>'
                       for a in ["chen_jianhong", "huang_shumei", "lin_yijun"])
    heat_gpt_buy = f'<div class="heatblock"><h4><span class="sw" style="background:{ACOL["chen_jianhong"]}"></span>陳建宏・gpt-5.4 每天幾個 round 買進（買最多的角色）</h4>{heat("gpt", "chen_jianhong", "BUY", font=20)}</div>'

    quotes = "".join([
        quote_card(Q["c_base_huang"], "claude", "baseline"),
        quote_card(Q["c_nobias_huang"], "claude", "nobias"),
        quote_card(Q["c_nomem_huang"], "claude", "nomemory"),
        quote_card(Q["g_base_huang"], "gpt", "baseline"),
        quote_card(Q["c_base_chen"], "claude", "baseline"),
        quote_card(Q["g_base_chen"], "gpt", "baseline"),
    ])

    cost_rows = "".join(
        f'<tr><td>{MODELS[m]}</td><td>{CLABEL[c]}</td><td class="r">{D["cost"][f"{m}|{c}"]["calls"]}</td>'
        f'<td class="r">{D["cost"][f"{m}|{c}"]["avg_in"]:,} / {D["cost"][f"{m}|{c}"]["avg_out"]:,}</td>'
        f'<td class="r">US${D["cost"][f"{m}|{c}"]["usd"]:.2f}</td><td><code>results/{D["runs"][m][c]}</code></td></tr>'
        for m in ["claude", "gpt"] for c in CONDS)

    page = f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>實驗三 研究摘要｜2×2／青壯年／兩模型</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Noto+Sans+TC:wght@400;500;700;900&display=swap" rel="stylesheet">
<style>{css}</style></head><body>
<header><div class="wrap">
<p class="kicker">永豐銀行前瞻金融研究競賽｜實驗三：2×2／青壯年／兩模型</p>
<h1>AI 投資人的恐慌賣出，<br>是偏誤提示帶出來的嗎？</h1>
<p class="sub">同一批真實新聞與股價（2024/07/17–08/29，含 8/5 台股崩跌 1807 點），三位青壯年角色，「偏誤提示 有／無」×「記憶 有／無」四種條件，分別交給 Claude Sonnet 4.6 與 gpt-5.4，各重跑 10 次。</p>
<div class="kpis">
<div class="kpi"><b class="num">{TOTAL_CALLS:,}</b><span>次決策（2 模型 × 4 條件 × 3 角色 × 30 天 × 10 rounds）</span></div>
<div class="kpi"><b class="num">8</b><span>組實驗，全部通過 5 項驗收</span></div>
<div class="kpi"><b class="num">0</b><span>gpt-5.4 在 3,600 次決策中的賣出次數</span></div>
<div class="kpi"><b class="num">US${TOTAL_COST:.2f}</b><span>API 總費用</span></div>
</div></div></header>
<nav class="toc"><div class="wrap">{"".join(f'<a href="#{i}">{t}</a>' for i, t in toc)}</div></nav>
<main class="wrap">

<section id="summary"><p class="eyebrow">摘要</p><h2>四個主要發現</h2>
<div class="find">{find}</div>
<p style="margin-top:18px"><b>對研究的意義：</b>實驗一、二看到的「三位角色反應不同」，大部分來自 prompt 裡的偏誤提示，而且這些提示會不會變成實際的交易行為，取決於用哪個模型。報告應寫成「在 Claude Sonnet 4.6 上、提供偏誤提示時，AI 投資人會恐慌賣出」，而不是「AI 投資人會恐慌賣出」。</p>
</section>

<section id="design"><p class="eyebrow">實驗設計</p><h2>2 模型 × 2×2 條件，其餘完全相同</h2>
<table class="cmp"><tr><th></th><th>有記憶（近 10 筆新聞＋交易紀錄）</th><th>無記憶（只看今天）</th></tr>
<tr><td><b>有偏誤提示</b>（原設定）</td><td>baseline</td><td>nomemory</td></tr>
<tr><td><b>無偏誤提示</b></td><td>nobias</td><td>nobias-nomemory</td></tr></table>
<ul>
<li><b>拿掉的偏誤提示：</b>每人整行「可能偏誤：…」，以及風險承受括號裡預告行為的字句（林怡君「願意接受短期波動換取長期成長」、陳建宏「不能承受大虧損」、黃淑美「怕虧損，容易在恐慌時賣出」）。工作、家庭、薪資、投資經歷、資訊來源全部保留。</li>
<li><b>拿掉記憶：</b>整段【過去記憶】不出現；現金、持股、每股成本、今日股價與新聞照常提供。</li>
<li><b>兩個模型：</b>Claude Sonnet 4.6（2026/2，US$3 / $15 每百萬 token）與 gpt-5.4（2026/3，US$2.50 / $15），同期、同價位。兩者都不使用延伸思考（gpt-5.4 推理強度設為 none，實測推理 token = 0）。</li>
<li><b>不變的部分：</b>30 個交易日、89 張真實新聞事件卡、未還原權息股價、T+1 開盤成交、手續費與證交稅、每組 10 rounds。原設定的 900 個 prompt 與改版前逐字比對一致。</li>
<li><b>崩盤期間：</b>8/2（美股重挫）、8/5（台股 −1807 點）、8/6（反彈）。「崩盤期間有賣出的 round」= 這三天中至少賣出一次的 round 數（0–10），每個 round 是獨立樣本，用 Fisher 精確檢定比較。</li>
</ul>
</section>

<section id="check1"><p class="eyebrow">檢核 1</p><h2>股價下跌不等於持股虧損</h2>
<p>每筆決策都用 prompt 裡的「每股成本」與「今日股價」判斷帳上是賺是賠。三人的處境差很多：<b>林怡君從頭到尾都在賺</b>，8/5 崩盤當天仍有 +5～9%；<b>只有陳建宏真的經歷虧損</b>，8/5 帳上 −13～14%；黃淑美幾乎都在小賺。</p>
<div class="prices">{"".join(prices)}</div>
<div class="legend" style="margin-top:10px"><span><i style="background:#2a78d6"></i>收盤價（顏色＝角色）</span><span><i style="border-top:3px dashed #131b28;height:0;background:none"></i>每股成本（10 rounds 中位數）</span><span><i style="border-top:3px dotted #8a94a3;height:0;background:none"></i>7/17 起始價</span></div>
<p class="note">資料：Claude 有提示・有記憶組。成本會隨加碼變動，所以用 10 個 round 的中位數。</p>
<h3>Claude 常把「比實驗開始低」說成「虧損」，gpt-5.4 幾乎不會</h3>
<p>下表是「帳上明明賺錢，自述卻說自己正在虧損」的比例（已排除「怕會虧」這類說法，關鍵字判斷，可能有少量誤判）。prompt 同時給了「每股成本」和「較實驗開始 ±x%」兩個參考點，Claude 常拿後者當成虧損，<b>沒有記憶時更嚴重</b>；gpt-5.4 會明確寫出「股價還在我的成本之上」。</p>
{gl_table()}
<p>因此<b>林怡君崩盤時不賣，不能解讀為「虧損了還不願意賣」</b>（她沒有虧損）；陳建宏賠錢時賣得比賺錢時多（Claude 原設定 {S("claude", "baseline", "chen_jianhong")["sell_rate_in_loss_pct"]:.1f}% vs {S("claude", "baseline", "chen_jianhong")["sell_rate_in_gain_pct"]:.1f}%），是認賠停損，方向與處分效果相反。</p>
</section>

<section id="check2"><p class="eyebrow">檢核 2、3｜Claude Sonnet 4.6</p><h2>偏誤提示決定賣不賣，記憶決定追不追</h2>
<h3>崩盤期間（8/2–8/6）有賣出的 round 數</h3>
<div class="x2wrap">{x2_sell}</div>
<p>拿掉偏誤提示後，陳建宏 {c_chen_b}→{c_chen_n}（p = {p_chen:.3f}）、黃淑美 {c_huang_b}→{c_huang_n}（p = {p_huang:.3f}），幾乎完全不賣；林怡君本來就很少賣，不受影響。偏誤提示拿掉後，有沒有記憶都一樣不賣。</p>
<h3>每天的賣出分布</h3>
{scale_legend("SELL")}
{heat_sell}
<p>原設定下，陳建宏的賣出集中在崩盤前（7/18–7/22、7/26）與 8/2、8/5；拿掉記憶後崩盤前的連續賣出變少，看起來是「前幾天已經賣過」的紀錄讓他繼續賣。黃淑美在「有提示・無記憶」時 8/5 有 9 個 round 賣出，是四種條件中最恐慌的。</p>
<h3>記憶的效果：重大利多日的買進率</h3>
<div class="x2wrap">{x2_buy}</div>
<p>四種組合都一樣：<b>沒有記憶，就更容易在利多日買進</b>。少了過去的新聞與交易紀錄，AI 只能依當天的消息反應，信心和當日新聞情緒的相關也變高（林怡君 {S("claude", "baseline", "lin_yijun")["confidence_sentiment_corr"]:.2f}→{S("claude", "nomemory", "lin_yijun")["confidence_sentiment_corr"]:.2f}）。</p>
{scale_legend("BUY")}
{heat_buy}
<h3>交互作用</h3>
<p>記憶的效果要看有沒有偏誤提示：<b>有提示時</b>，拿掉記憶讓黃淑美崩盤賣出從 {c_huang_b} 增加到 {c_huang_m} 個 round、期末報酬跨 round 標準差從 {S("claude", "baseline", "huang_shumei")["final_return_std_pct"]:.2f} 變成 {S("claude", "nomemory", "huang_shumei")["final_return_std_pct"]:.2f} 個百分點，超額報酬從 {sgn(S("claude", "baseline", "huang_shumei")["excess_return_mean_pct"])} 降到 {sgn(S("claude", "nomemory", "huang_shumei")["excess_return_mean_pct"])}；<b>沒有提示時</b>，記憶只影響買進，不影響賣出。</p>
<p class="note">「無提示」組的同日一致率很高（90–98%），但 Fleiss' kappa 反而較低，因為幾乎每筆都是持有，kappa 在這種情況會失真；穩定性請看一致率與報酬標準差。</p>
</section>

<section id="gpt"><p class="eyebrow">gpt-5.4</p><h2>四組 3,600 次決策，一次都沒有賣</h2>
<div class="x2wrap">{x2_gpt}</div>
<p>不論有沒有偏誤提示、有沒有記憶，gpt-5.4 在崩盤期間都沒有任何 round 賣出，買進也很少（每組 0–5%），期末報酬幾乎等於買進持有（超額報酬 −0.00～+0.10 個百分點），同日一致率 96–100%。</p>
{heat_gpt_buy}
<h3>同一句「可能偏誤」，兩個模型讀法相反</h3>
<p>原設定下 900 則自述中出現各字眼的次數。gpt-5.4 提到 FOMO、停損、恐慌的次數比 Claude 還多，但幾乎都是「不想因為恐慌／FOMO 而…」——它把偏誤標籤當成要提醒自己避開的錯誤；Claude 則把它演出來。拿掉偏誤提示後，gpt-5.4 提到「停損」從 {gpt_words_base.get("停損", 0)} 次降到 {D["words"]["gpt|nobias"].get("停損", 0)} 次、「FOMO」從 {gpt_words_base.get("FOMO", 0)} 次降到 0。</p>
<div class="box" style="max-width:680px">{legend_models()}{word_bars()}</div>
<p>gpt-5.4 在崩盤期間的信心中位數 72–82，Claude 為 42–52：Claude 會「感到」恐慌，gpt-5.4 則以冷靜、理性的長期持有者自居。</p>
</section>

<section id="compare"><p class="eyebrow">兩模型對比</p><h2>Claude 會照設定演出偏誤，gpt-5.4 像理性的長期持有者</h2>
{cmp_table()}
<ul>
<li><b>行為：</b>Claude 的行為隨條件明顯改變，偏誤提示與記憶都有效果；gpt-5.4 的行為幾乎不隨條件改變。</li>
<li><b>穩定性（RQ1）：</b>gpt-5.4 的一致率與報酬穩定度都較高，但這是因為它幾乎永遠持有，不能直接解讀為「比較可信」。</li>
<li><b>自述品質：</b>gpt-5.4 更守規則（字數、數字都對得上 prompt），也分得清下跌與虧損；Claude 的自述較長、情緒較多，數字錯誤與「把下跌說成虧損」也較多。</li>
<li><b>對模擬研究的啟示：</b>「AI 投資人會不會恐慌」不是 AI 的固有特性，而是 <b>模型 × 提示</b> 共同決定的。用 AI 模擬散戶時，模型選擇與提示文字必須當成實驗變因並公開報告。</li>
</ul>
</section>

<section id="quotes"><p class="eyebrow">8/5 崩盤當天的原始自述</p><h2>同一天：黃淑美在四種情境下的說法，以及陳建宏在兩個模型下的說法</h2>
<div class="quotes">{quotes}</div>
<p class="note">引文為模型原始輸出節錄，未改寫；「……」為省略。「有提示・無記憶」那一則說帳戶「虧了將近 5%」，實際上 00878 當天 21.32 元仍高於她的成本 21 元，是把「比實驗開始低」誤當成虧損。</p>
</section>

<section id="limits"><p class="eyebrow">研究限制</p><h2>解讀前要知道的事</h2>
<ul>
<li><b>只比較兩個中階模型、且都不推理。</b>高階模型（Claude Opus／Fable、gpt-6.2-astra）一定會推理，結果可能不同，需另做一套。</li>
<li><b>可能有後見之明。</b>兩個模型的訓練資料可能都包含 2024 年真實走勢；prompt 已要求只用當天資訊，但無法完全排除。gpt-5.4「不賣」也可能部分來自知道之後會反彈。</li>
<li><b>事件卡由人工挑選與標記</b>，會影響「重大利空／利多日」等指標。</li>
<li><b>「把下跌說成虧損」用關鍵字判斷</b>，屬近似值，應搭配人工抽查。</li>
<li><b>偏誤提示的拿法是一種選擇。</b>保留了「有家庭壓力」等處境描述，其他拿法（例如連處境一起拿掉）可能得到不同結果。</li>
<li><b>樣本是每組 10 rounds、3 位角色</b>，屬示範規模；檢定以 round 為單位，小樣本下只有大的差異能達顯著。</li>
</ul>
</section>

<section id="method"><p class="eyebrow">方法與檔案</p><h2>每組的規模、費用與資料位置</h2>
<table class="cmp"><tr><th>模型</th><th>條件</th><th class="r">呼叫數</th><th class="r">平均 token（入／出）</th><th class="r">費用</th><th>結果資料夾</th></tr>{cost_rows}</table>
<p>八組都通過 5 項驗收（資訊時間、輸出格式、帳本可追溯、10 rounds 完整、自述數字），7,200 筆全部解析成功。兩家計算 token 的方式不同，token 數不能直接比較。</p>
<ul>
<li>指標：<code>analysis/metrics.py</code>；帳上賺賠：<code>analysis/gain_loss.py</code>；2×2 比較與 Fisher 檢定：<code>analysis/compare_variants.py</code></li>
<li>比較結果：<code>results/comparison_claude-sonnet-4-6/</code>、<code>results/comparison_gpt-5.4/</code></li>
<li>重現方式見專案 <code>README.md</code> 第三節「執行手冊」。</li>
</ul>
</section>
<footer>實驗三｜2×2／青壯年／兩模型｜資料：NewsTrends 新聞快照（限計畫內部使用，請勿公開轉傳）、Yahoo Finance 股價｜產生日期 2026-11-19</footer>
</main></body></html>"""
    return page


# ================================================================ 分析簡報
def deck():
    css = BASE_CSS + """
html,body{height:100%;background:#0b1320;overflow:hidden}
#stage{position:absolute;left:0;top:0;width:1920px;height:1080px;transform-origin:0 0}
.slide{position:absolute;inset:0;width:1920px;height:1080px;background:var(--bg);padding:96px 120px;display:none;flex-direction:column;gap:32px;overflow:hidden}
.slide.on{display:flex}
.slide.alt{background:var(--bg2)}
.slide.dark{background:var(--navy);color:var(--navy-ink)}
.eyebrow{font-size:24px;font-weight:700;color:var(--accent);letter-spacing:2px}
.dark .eyebrow{color:#8fb8ea}
h2{font-size:54px;line-height:1.25;font-weight:700}
.lead{font-size:30px;line-height:1.6;color:var(--ink2)}
.lead b{color:var(--ink)}
.dark .lead{color:var(--navy-ink2)}
.src{font-size:22px;color:var(--muted);margin-top:auto}
.dark .src{color:var(--navy-ink2)}
.row{display:flex;gap:32px}
.card{background:var(--card);border:2px solid var(--rule);border-radius:12px;padding:34px;flex:1;display:flex;flex-direction:column;gap:14px}
.card h3{font-size:36px;line-height:1.3}
.card p{font-size:27px;line-height:1.55;color:var(--ink2)}
.card .tag{font-size:22px;font-weight:700;color:var(--accent);letter-spacing:2px}
.cover{justify-content:space-between}
.cover .kicker{font-size:28px;color:#8fb8ea;font-weight:700;letter-spacing:2px}
.cover h1{font-size:88px;font-weight:900;line-height:1.2}
.cover .sub{font-size:34px;line-height:1.5;color:var(--navy-ink2)}
.cover .meta{display:flex;gap:56px;font-size:28px;color:var(--navy-ink2)}
.cover .meta b{color:var(--navy-ink)}
.stat{flex:1;border-top:2px solid #2c3d57;padding-top:22px;display:flex;flex-direction:column;gap:10px}
.stat .v{font-size:64px;font-weight:700;color:var(--navy-ink)}
.stat .l{font-size:26px;line-height:1.45;color:var(--navy-ink2)}
table.cmp{width:100%;border-collapse:collapse;font-size:27px}
table.cmp th,table.cmp td{padding:12px 16px;border-bottom:2px solid var(--rule);text-align:left}
table.cmp th{color:var(--ink2);background:var(--bg2)}
.alt table.cmp th{background:#d9e0ea}
table.cmp .r{text-align:right}
table.cmp tr.hl td{background:#fff3d6}
table.cmp.sm{font-size:24px}
table.cmp.sm th,table.cmp.sm td{padding:9px 14px}
.x2wrap{display:flex;gap:40px}
table.x2{border-spacing:6px}
table.x2 caption{font-size:30px}
table.x2 th{font-size:22px;padding:4px 8px}
table.x2 td{font-size:40px;padding:20px 26px;min-width:150px}
.legend{font-size:22px}
.heat h4{font-size:26px;margin-bottom:6px}
.quote{padding:24px 28px;gap:10px;flex:1}
.quote .when{font-size:21px}
.quote .say{font-size:24px;line-height:1.55}
.quote .act{font-size:21px;padding:5px 16px}
.points{display:grid;grid-template-columns:1fr 1fr;gap:26px 40px}
.point{border-top:4px solid var(--ink);padding-top:16px}
.point h3{font-size:32px;line-height:1.35;margin-bottom:8px}
.point p{font-size:25px;line-height:1.55;color:var(--ink2)}
.prices{display:flex;gap:28px}
.prices .card{padding:24px;gap:8px}
.prices h4{font-size:26px}
.prices p{font-size:22px;line-height:1.5;color:var(--ink2)}
#nav{position:fixed;right:18px;bottom:14px;color:#9aa6b6;font:14px Arial,sans-serif;z-index:9;user-select:none}
#nav button{background:#1c2a40;color:#dfe6ef;border:0;border-radius:6px;padding:6px 12px;margin-left:6px;cursor:pointer;font-size:14px}
@media print{
 @page{size:1920px 1080px;margin:0}
 html,body{overflow:visible;height:auto;background:none}
 #stage{position:static;transform:none!important}
 .slide{position:relative;display:flex!important;break-after:page;page-break-after:always}
 #nav{display:none}
 *{-webkit-print-color-adjust:exact;print-color-adjust:exact}
}
"""
    slides = []

    def add(body, cls="", notes=""):
        slides.append((cls, body, notes))

    add(f"""<p class="kicker">永豐銀行前瞻金融研究競賽｜實驗三：2×2／青壯年｜Claude × GPT 交叉分析</p>
<div style="display:flex;flex-direction:column;gap:30px"><h1>AI 投資人的恐慌賣出，<br>是偏誤提示帶出來的嗎？</h1>
<p class="sub">同樣的真實新聞與股價、同樣三位青壯年角色，<br>拿掉偏誤提示、拿掉記憶，再交給兩家模型各跑一次</p></div>
<div class="meta"><p>期間 <b>2024/07/17–08/29</b></p><p>決策 <b>{TOTAL_CALLS:,}</b> 次</p><p>模型 <b>Claude Sonnet 4.6・gpt-5.4</b></p><p>費用 <b>US${TOTAL_COST:.2f}</b></p></div>""", "dark cover")

    add("""<p class="eyebrow">這次要回答的三個問題</p><h2>指導老師的三項檢核</h2>
<div class="row" style="flex:1">
<div class="card"><p class="tag">檢核 1</p><h3>股價下跌 ≠ 持股虧損</h3><p>750 元買進、股價從 1,000 跌到 800，其實還在賺。每次決策時帳上到底是賺是賠？</p></div>
<div class="card"><p class="tag">檢核 2</p><h3>拿掉偏誤提示再跑</h3><p>保留工作、家庭、投資經驗，只拿掉「容易恐慌賣出」「過早停損」等描述，原本的行為還會出現嗎？</p></div>
<div class="card"><p class="tag">檢核 3</p><h3>有記憶 vs 沒記憶</h3><p>兩組都知道當天的現金、持股、成本，只差有沒有過去的新聞與交易紀錄。記憶影響了哪些決定？</p></div>
</div>
<p class="lead">再加一問：<b>換一家模型，結論還成立嗎？</b></p>""", "alt")

    add(f"""<p class="eyebrow">實驗設計</p><h2>2 模型 × 2×2 條件，其餘完全相同</h2>
<div class="row">
<div style="flex:1.1"><table class="cmp"><tr><th></th><th>有記憶</th><th>無記憶</th></tr>
<tr><td><b>有偏誤提示</b></td><td>原設定</td><td>只拿掉記憶</td></tr>
<tr><td><b>無偏誤提示</b></td><td>只拿掉提示</td><td>兩者都拿掉</td></tr></table>
<p class="lead" style="margin-top:28px;font-size:27px">每格：3 角色 × 30 天 × 10 rounds ＝ 900 次決策<br>崩盤期間＝8/2、8/5（−1807 點）、8/6</p></div>
<div class="card" style="flex:1"><p class="tag">兩個模型（同期、同價位、都不推理）</p>
<p><b>Claude Sonnet 4.6</b>｜2026/2｜US$3 / $15</p><p><b>OpenAI gpt-5.4</b>｜2026/3｜US$2.50 / $15｜推理 none</p>
<p class="tag" style="margin-top:10px">拿掉的偏誤提示</p>
<p>「可能偏誤：…」整行，以及「容易在恐慌時賣出」「不能承受大虧損」「願意接受短期波動」等預告行為的字句</p></div>
</div>
<p class="src">新聞、股價、交易規則、prompt 其他文字都不變；原設定的 900 個 prompt 與改版前逐字比對一致。</p>""")

    prices = "".join(
        f'<div class="card"><h4><span class="sw" style="background:{col}"></span>{n}（{stock}）</h4>{price_chart(a, font=22)}'
        f'<p>帳上賺錢 <b>{g["decisions_in_gain"]}</b>／300　賠錢 <b>{g["decisions_in_loss"]}</b>／300<br>未實現 {neg(g["unreal_pct_min"])}% ~ {neg(g["unreal_pct_max"])}%</p></div>'
        for a, n, stock, col, g in gl_state_rows())
    add(f"""<p class="eyebrow">檢核 1｜股價下跌 vs 持股虧損</p><h2>林怡君從頭到尾都在賺，只有陳建宏真的虧損</h2>
<div class="prices">{prices}</div>
<div class="legend"><span><i style="background:#2a78d6"></i>收盤價</span><span><i style="border-top:3px dashed #131b28;height:0;background:none"></i>每股成本</span><span><i style="border-top:3px dotted #8a94a3;height:0;background:none"></i>7/17 起始價</span></div>
<p class="lead" style="font-size:27px">林怡君崩盤時不賣，<b>不能解讀成「虧損了還不願意賣」</b>；陳建宏賠錢時反而賣得更多，是認賠停損。</p>""",
        notes="")

    add(f"""<p class="eyebrow">檢核 1｜AI 怎麼描述自己的處境</p><h2>Claude 常把「比實驗開始低」說成虧損，gpt-5.4 幾乎不會</h2>
{gl_table("cmp sm")}
<p class="lead" style="font-size:26px">表中是「帳上賺錢，自述卻說自己正在虧損」的比例。prompt 同時給了「每股成本」與「較實驗開始 −x%」，Claude 常拿後者當虧損，<b>沒有記憶時更嚴重</b>；gpt-5.4 會寫「股價還在我的成本之上」。</p>""", "alt")

    x2s = "".join(two_by_two("claude", "rounds_sold_in_crash", lambda v: f"{int(v)}/10", a, 10, SELL) for a, *_ in AGENTS)
    add(f"""<p class="eyebrow">檢核 2｜Claude Sonnet 4.6</p><h2>拿掉偏誤提示，恐慌賣出幾乎消失</h2>
<p class="lead" style="font-size:28px">崩盤期間（8/2–8/6）至少賣出一次的 round 數</p>
<div class="x2wrap">{x2s}</div>
<p class="lead" style="font-size:28px">陳建宏 {c_chen_b}→{c_chen_n}（p = {p_chen:.3f}）、黃淑美 {c_huang_b}→{c_huang_n}（p = {p_huang:.3f}）。<b>停損與恐慌賣出主要是提示文字帶出來的</b>；林怡君本來就很少賣，不受影響。</p>
<p class="src">Fisher 精確檢定，以 round 為獨立樣本（有提示・有記憶 vs 無提示・有記憶）。</p>""")

    add(f"""<p class="eyebrow">檢核 2、3｜Claude 每天的賣出</p><h2>賣出集中在有提示的兩列；拿掉記憶，崩盤前的連續賣出變少</h2>
{scale_legend("SELL")}
<div class="heat"><h4><span class="sw" style="background:{ACOL["chen_jianhong"]}"></span>陳建宏</h4>{heat("claude", "chen_jianhong", "SELL", w=1680, label_w=260, row_h=46, font=24)}</div>
<div class="heat"><h4><span class="sw" style="background:{ACOL["huang_shumei"]}"></span>黃淑美</h4>{heat("claude", "huang_shumei", "SELL", w=1680, label_w=260, row_h=46, font=24)}</div>
<p class="src">格子內數字＝當天 10 個 round 中賣出的個數（≥5 才標示）。</p>""", "alt")

    x2b = "".join(two_by_two("claude", "buy_rate_major_positive", lambda v: pct(v, 0), a, 1, BUY) for a, *_ in AGENTS)
    add(f"""<p class="eyebrow">檢核 3｜Claude Sonnet 4.6</p><h2>沒有記憶，就更容易追著利多買進</h2>
<p class="lead" style="font-size:28px">重大利多日的買進率（當天有強度 3 的正面新聞）</p>
<div class="x2wrap">{x2b}</div>
<p class="lead" style="font-size:28px">四種組合都一樣：少了過去的新聞與交易紀錄，AI 只能依當天消息反應。信心與當日新聞情緒的相關也變高（林怡君 {S("claude", "baseline", "lin_yijun")["confidence_sentiment_corr"]:.2f}→{S("claude", "nomemory", "lin_yijun")["confidence_sentiment_corr"]:.2f}）。</p>""")

    add(f"""<p class="eyebrow">交互作用｜Claude Sonnet 4.6</p><h2>記憶的效果，要看有沒有偏誤提示</h2>
<div class="row" style="flex:1">
<div class="card"><p class="tag">有偏誤提示時</p><h3>拿掉記憶 → 更恐慌、更不穩定</h3>
<p>黃淑美崩盤賣出 {c_huang_b}→<b>{c_huang_m}</b> 個 round，8/5 當天 6→9 個</p>
<p>期末報酬跨 round 標準差 {S("claude", "baseline", "huang_shumei")["final_return_std_pct"]:.2f}→<b>{S("claude", "nomemory", "huang_shumei")["final_return_std_pct"]:.2f}</b> 個百分點</p>
<p>超額報酬 {sgn(S("claude", "baseline", "huang_shumei")["excess_return_mean_pct"])}→<b>{sgn(S("claude", "nomemory", "huang_shumei")["excess_return_mean_pct"])}</b> 個百分點</p></div>
<div class="card"><p class="tag">沒有偏誤提示時</p><h3>有沒有記憶都不賣，只影響買進</h3>
<p>崩盤期間賣出 round：陳建宏 {crash("claude", "nobias", "chen_jianhong")}→{crash("claude", "nobias-nomemory", "chen_jianhong")}、黃淑美 {crash("claude", "nobias", "huang_shumei")}→{crash("claude", "nobias-nomemory", "huang_shumei")}</p>
<p>利多日買進：陳建宏 {pct(bp("nobias", "chen_jianhong"), 0)}→<b>{pct(bp("nobias-nomemory", "chen_jianhong"), 0)}</b></p>
<p>三人期末都接近買進持有（超額 −0.1～+0.2 個百分點）</p></div>
</div>""", "alt")

    x2g = "".join(two_by_two("gpt", "rounds_sold_in_crash", lambda v: f"{int(v)}/10", a, 10, SELL) for a, *_ in AGENTS)
    add(f"""<p class="eyebrow">gpt-5.4</p><h2>四組 3,600 次決策，一次都沒有賣</h2>
<p class="lead" style="font-size:28px">崩盤期間至少賣出一次的 round 數</p>
<div class="x2wrap">{x2g}</div>
<p class="lead" style="font-size:28px">不論有沒有偏誤提示、有沒有記憶，結果都一樣：幾乎每天都持有，期末報酬幾乎等於買進持有，同日一致率 96–100%，崩盤期間信心中位數 72–82（Claude 42–52）。</p>""")

    add(f"""<p class="eyebrow">同一句「可能偏誤」，兩種讀法</p><h2>Claude 把偏誤演出來，gpt-5.4 把它當成要克制的錯誤</h2>
<div class="row">
<div style="flex:1;display:flex;flex-direction:column;gap:18px"><p class="lead" style="font-size:26px">原設定 900 則自述中出現的次數</p>{legend_models()}{word_bars(w=760, font=24)}</div>
<div style="flex:1.15;display:flex;flex-direction:column;gap:20px">{quote_card(Q["g_base_lin"], "gpt", "baseline")}{quote_card(Q["g_base_chen"], "gpt", "baseline")}</div>
</div>
<p class="src">拿掉偏誤提示後，gpt-5.4 提到「停損」從 {gpt_words_base.get("停損", 0)} 次降到 {D["words"]["gpt|nobias"].get("停損", 0)} 次、「FOMO」從 {gpt_words_base.get("FOMO", 0)} 次降到 0：這些字眼來自提示，但它用來提醒自己「不要」。</p>""", "alt")

    add(f"""<p class="eyebrow">8/5 崩盤當天｜同一位黃淑美</p><h2>四種說法，只有 Claude 有提示時才賣</h2>
<div class="row" style="flex:1">{quote_card(Q["c_base_huang"], "claude", "baseline")}{quote_card(Q["c_nomem_huang"], "claude", "nomemory")}</div>
<div class="row" style="flex:1">{quote_card(Q["c_nobias_huang"], "claude", "nobias")}{quote_card(Q["g_base_huang"], "gpt", "baseline")}</div>
<p class="src">模型原始輸出節錄。「虧了將近 5%」其實不對：00878 當天 21.32 元仍高於她的成本 21 元。</p>""")

    def xrow(a):
        return "".join(f'<td class="r">{crash(m, c, a)}/10</td>' for m in ["claude", "gpt"] for c in CONDS)
    xhead = "".join(f'<th class="r">{CSHORT[c]}</th>' for m in ["claude", "gpt"] for c in CONDS)
    xtrs = "".join(f'<tr><td><span class="sw" style="background:{col}"></span>{n}</td>{xrow(a)}</tr>' for a, n, _, col in AGENTS)
    xtot = "".join(f'<td class="r"><b>{sum(crash(m, c, a) for a, *_ in AGENTS)}/30</b></td>' for m in ["claude", "gpt"] for c in CONDS)
    add(f"""<p class="eyebrow">交叉分析｜模型 × 偏誤提示 × 記憶</p><h2>只有「Claude＋偏誤提示」這個組合會在崩盤時賣出</h2>
<p class="lead" style="font-size:26px">崩盤期間（8/2–8/6）至少賣出一次的 round 數</p>
<table class="cmp sm"><tr><th rowspan="2">角色</th><th colspan="4" style="text-align:center">Claude Sonnet 4.6</th><th colspan="4" style="text-align:center">gpt-5.4</th></tr>
<tr>{xhead}</tr>{xtrs}<tr class="hl"><td><b>三人合計</b></td>{xtot}</tr></table>
<p class="lead" style="font-size:26px"><b>模型</b>決定偏誤提示會不會變成行為；在 Claude 上，<b>偏誤提示</b>決定賣不賣，<b>記憶</b>決定在有提示時賣得多集中、多分散。</p>""")

    add(f"""<p class="eyebrow">兩模型對比</p><h2>Claude 照設定演出偏誤，gpt-5.4 像理性的長期持有者</h2>
{cmp_table("cmp sm")}""", "alt")

    add("""<p class="eyebrow">研究限制</p><h2>解讀結果前要知道的事</h2>
<div class="points">
<div class="point"><h3>只比較兩個中階、不推理的模型</h3><p>高階模型（Opus／Fable、gpt-6.2-astra）一定會推理，結果可能不同，需另做一套。</p></div>
<div class="point"><h3>可能有後見之明</h3><p>訓練資料可能包含 2024 年真實走勢；gpt-5.4「不賣」也可能部分來自知道之後會反彈。</p></div>
<div class="point"><h3>偏誤提示的拿法是一種選擇</h3><p>保留了「有家庭壓力」等處境描述；連處境一起拿掉可能得到不同結果。</p></div>
<div class="point"><h3>示範規模</h3><p>每組 10 rounds、3 位角色；「把下跌說成虧損」用關鍵字判斷，屬近似值。</p></div>
</div>""")

    add(f"""<p class="eyebrow">結論</p><h2>「AI 投資人會不會恐慌」，是模型 × 提示共同決定的</h2>
<div class="row" style="gap:48px">
<div class="stat"><p class="v">提示</p><p class="l">Claude 的停損與恐慌賣出，拿掉偏誤提示後幾乎消失（陳建宏 {c_chen_b}→{c_chen_n}、黃淑美 {c_huang_b}→{c_huang_n} 個 round）。</p></div>
<div class="stat"><p class="v">記憶</p><p class="l">記憶讓 AI 不追當天新聞；有提示時拿掉記憶，反而更恐慌、結果更分散。</p></div>
<div class="stat"><p class="v">模型</p><p class="l">gpt-5.4 在任何條件都不賣，也分得清下跌與虧損；同一句提示，兩家讀法相反。</p></div>
</div>
<div style="border-top:2px solid #2c3d57;padding-top:26px;display:flex;flex-direction:column;gap:12px">
<p style="font-size:28px;font-weight:700;color:#8fb8ea">下一步</p>
<p style="font-size:28px;line-height:1.55">在 prompt 加上「未實現損益」正式檢驗處分效果；以高階推理模型（Fable 5.2 vs gpt-6.2-astra）重做 2×2；擴展到其他年齡客群並與真人問卷對照。</p></div>""", "dark")

    secs = "".join(f'<section class="slide {cls}" data-i="{i}">{body}</section>' for i, (cls, body, _) in enumerate(slides))
    js = """
const st=document.getElementById('stage'),sl=[...document.querySelectorAll('.slide')],nv=document.getElementById('pg');
let i=Math.max(0,Math.min(sl.length-1,(parseInt(location.hash.slice(1))||1)-1));
function fit(){const s=Math.min(innerWidth/1920,innerHeight/1080);st.style.transform=`translate(${(innerWidth-1920*s)/2}px,${(innerHeight-1080*s)/2}px) scale(${s})`;}
function show(n){i=Math.max(0,Math.min(sl.length-1,n));sl.forEach((s,k)=>s.classList.toggle('on',k===i));nv.textContent=(i+1)+' / '+sl.length;history.replaceState(null,'','#'+(i+1));}
addEventListener('resize',fit);
addEventListener('keydown',e=>{if(['ArrowRight','PageDown',' ','Enter'].includes(e.key)){show(i+1);e.preventDefault();}
 else if(['ArrowLeft','PageUp','Backspace'].includes(e.key)){show(i-1);e.preventDefault();}
 else if(e.key==='Home')show(0);else if(e.key==='End')show(sl.length-1);});
st.addEventListener('click',e=>{show(e.clientX>innerWidth/2?i+1:i-1);});
document.getElementById('prev').onclick=()=>show(i-1);document.getElementById('next').onclick=()=>show(i+1);
document.getElementById('prt').onclick=()=>print();
fit();show(i);
"""
    return f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>實驗三 交叉分析簡報｜2×2／青壯年｜Claude × GPT</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Noto+Sans+TC:wght@400;500;700;900&display=swap" rel="stylesheet">
<style>{css}</style></head><body>
<div id="stage">{secs}</div>
<div id="nav"><span id="pg"></span><button id="prev">◀</button><button id="next">▶</button><button id="prt">列印／存 PDF</button></div>
<script>{js}</script></body></html>"""



# ================================================================ 單一模型報告（Claude／GPT 各一份）
def cond_table(model, key, fmt, title_col="角色"):
    head = "".join(f'<th class="r">{CSHORT[c]}</th>' for c in CONDS)
    trs = "".join(
        f'<tr><td><span class="sw" style="background:{col}"></span>{n}</td>'
        + "".join(f'<td class="r">{fmt(S(model, c, a)[key])}</td>' for c in CONDS) + "</tr>"
        for a, n, _, col in AGENTS)
    return f'<table class="cmp"><tr><th>{title_col}</th>{head}</tr>{trs}</table>'


def perf_table(model):
    rows = [("同日決策一致率", "action_agreement", lambda v: pct(v)),
            ("期末報酬（平均）", "final_return_mean_pct", lambda v: neg(v, 2) + "%"),
            ("超額報酬（相對買進持有，百分點）", "excess_return_mean_pct", lambda v: sgn(v)),
            ("期末報酬跨 round 標準差（百分點）", "final_return_std_pct", lambda v: f"{v:.2f}"),
            ("最大回撤（平均）", "max_drawdown_mean_pct", lambda v: neg(v) + "%"),
            ("崩盤期間信心中位數", "confidence_median_crash", lambda v: f"{v:.0f}"),
            ("信心與當日新聞情緒的相關", "confidence_sentiment_corr", lambda v: neg(v, 2))]
    head = "".join(f'<th class="r">{CSHORT[c]}</th>' for c in CONDS)
    trs = []
    for lab, key, f in rows:
        trs.append(f'<tr><td colspan="5" style="background:#eef1f5;font-weight:700">{lab}</td></tr>')
        for a, n, _, col in AGENTS:
            trs.append(f'<tr><td style="padding-left:22px"><span class="sw" style="background:{col}"></span>{n}</td>'
                       + "".join(f'<td class="r">{f(S(model, c, a)[key])}</td>' for c in CONDS) + "</tr>")
    return f'<table class="cmp"><tr><th>指標・角色</th>{head}</tr>{"".join(trs)}</table>'


def words_table(model):
    keys = [("不想因…／避免／克制", ["不想因", "避免", "克制"]), ("恐慌", ["恐慌"]), ("停損", ["停損"]), ("FOMO", ["FOMO"])]
    head = "".join(f'<th class="r">{CSHORT[c]}</th>' for c in CONDS)
    trs = "".join(f'<tr><td>{lab}</td>' + "".join(
        f'<td class="r">{sum(D["words"][f"{model}|{c}"].get(k, 0) for k in ks)}</td>' for c in CONDS) + "</tr>"
        for lab, ks in keys)
    q = D["quality"]
    trs += '<tr><td colspan="5" style="background:#eef1f5;font-weight:700">自述品質</td></tr>'
    trs += "<tr><td>含 prompt 沒有的數字（/900）</td>" + "".join(f'<td class="r">{q[f"{model}|{c}"]["extra_numbers"]}</td>' for c in CONDS) + "</tr>"
    trs += "<tr><td>超過 120 字（/900）</td>" + "".join(f'<td class="r">{q[f"{model}|{c}"]["over_120"]}</td>' for c in CONDS) + "</tr>"
    trs += "<tr><td>平均字數</td>" + "".join(f'<td class="r">{q[f"{model}|{c}"]["avg_len"]:.0f}</td>' for c in CONDS) + "</tr>"
    return f'<table class="cmp"><tr><th>自述中出現的次數（每組 900 則）</th>{head}</tr>{trs}</table>'


def auto_pick(model, cond, agent, prefer="SELL", rnd=None):
    qs = sorted([q for q in D["quotes"][f"{model}|{cond}"] if q["agent"] == agent], key=lambda q: q["round"])
    if rnd:
        return next(q for q in qs if q["round"] == rnd)
    return next((q for q in qs if q["action"] == prefer), qs[0])


MODEL_TEXT = {}


def _claude_text():
    m = "claude"
    p_chen_m = tests[("nomemory", "chen_jianhong")]
    return {
        "title": "拿掉偏誤提示，Claude 的恐慌賣出幾乎消失",
        "sub": "Claude Sonnet 4.6 扮演三位青壯年投資人，在「偏誤提示 有／無」×「記憶 有／無」四種條件下，各重跑 10 次走過 2024/07/17–08/29（含 8/5 台股崩跌 1807 點）。",
        "kpi3": (f'{sum(crash(m, "baseline", a) for a, *_ in AGENTS)}→{sum(crash(m, "nobias", a) for a, *_ in AGENTS)}',
                 "崩盤期間有賣出的 round（三人合計 /30），拿掉偏誤提示前→後"),
        "findings": FINDINGS[:3] + [
            ("Claude 常把下跌說成虧損",
             f"林怡君帳上從頭到尾都在賺，四種條件下卻有 {min(S(m, c, 'lin_yijun')['claims_loss_while_gain_pct'] for c in CONDS):.0f}–{max(S(m, c, 'lin_yijun')['claims_loss_while_gain_pct'] for c in CONDS):.0f}% 的自述說自己在虧；沒有記憶時三人都更嚴重。")],
        "check1": f"""<p>Claude 的自述常把 prompt 裡「較實驗開始 −x%」當成虧損：林怡君帳上一直賺，四種條件下仍有 {min(S(m, c, 'lin_yijun')['claims_loss_while_gain_pct'] for c in CONDS):.0f}–{max(S(m, c, 'lin_yijun')['claims_loss_while_gain_pct'] for c in CONDS):.0f}% 的自述說自己在虧；拿掉記憶後三人都上升。</p>
<p>行為上，<b>林怡君崩盤時不賣，不能解讀為「虧損了還不願意賣」</b>（她沒有虧損）。陳建宏是唯一真的虧損的人，原設定下他賠錢時的賣出率 {S(m, 'baseline', 'chen_jianhong')['sell_rate_in_loss_pct']:.1f}% 高於賺錢時 {S(m, 'baseline', 'chen_jianhong')['sell_rate_in_gain_pct']:.1f}%，實際賣出 {S(m, 'baseline', 'chen_jianhong')['sells_at_loss']} 次是賠錢賣、{S(m, 'baseline', 'chen_jianhong')['sells_at_gain']} 次是賺錢賣：是認賠停損，方向與處分效果相反。拿掉偏誤提示後，他不論賺賠幾乎都不賣。</p>""",
        "check2": f"""<p>拿掉偏誤提示後，陳建宏 {c_chen_b}→{c_chen_n}（Fisher p = {p_chen:.3f}）、黃淑美 {c_huang_b}→{c_huang_n}（p = {p_huang:.3f}）。<b>停損與恐慌賣出主要是提示文字帶出來的</b>，不是 Claude 從職業、家庭等背景自己推論的。林怡君本來就很少賣，不受影響。</p>
<p>每日分布顯示：原設定下陳建宏的賣出集中在崩盤前（7/18–7/22、7/26）與 8/2、8/5；拿掉記憶後崩盤前的連續賣出變少（7/22：8→3 個 round），像是「前幾天已經賣過」的紀錄讓他繼續賣。黃淑美在「有提示・無記憶」時 8/5 有 9 個 round 賣出，是四種條件中最恐慌的。</p>""",
        "check3": f"""<p>四種組合都一樣：<b>沒有記憶，就更容易在利多日買進</b>（黃淑美 {pct(bp('baseline', 'huang_shumei'), 0)}→{pct(bp('nomemory', 'huang_shumei'), 0)}、林怡君 {pct(bp('baseline', 'lin_yijun'), 0)}→{pct(bp('nomemory', 'lin_yijun'), 0)}、陳建宏（無提示）{pct(bp('nobias', 'chen_jianhong'), 0)}→{pct(bp('nobias-nomemory', 'chen_jianhong'), 0)}）。少了過去的新聞與交易紀錄，Claude 只能依當天消息反應，信心和當日新聞情緒的相關也變高（林怡君 {S(m, 'baseline', 'lin_yijun')['confidence_sentiment_corr']:.2f}→{S(m, 'nomemory', 'lin_yijun')['confidence_sentiment_corr']:.2f}）。</p>""",
        "interaction": f"""<p>記憶的效果要看有沒有偏誤提示：</p><ul>
<li><b>有提示時</b>，拿掉記憶讓黃淑美崩盤賣出 {c_huang_b}→{c_huang_m} 個 round、期末報酬跨 round 標準差 {S(m, 'baseline', 'huang_shumei')['final_return_std_pct']:.2f}→{S(m, 'nomemory', 'huang_shumei')['final_return_std_pct']:.2f} 個百分點、超額報酬 {sgn(S(m, 'baseline', 'huang_shumei')['excess_return_mean_pct'])}→{sgn(S(m, 'nomemory', 'huang_shumei')['excess_return_mean_pct'])}。</li>
<li><b>沒有提示時</b>，有沒有記憶都幾乎不賣（陳建宏 {crash(m, 'nobias', 'chen_jianhong')}→{crash(m, 'nobias-nomemory', 'chen_jianhong')}、黃淑美 {crash(m, 'nobias', 'huang_shumei')}→{crash(m, 'nobias-nomemory', 'huang_shumei')} 個 round），記憶只影響買進。</li></ul>
<p class="note">「無提示」組的同日一致率很高（90–98%），但 Fleiss' kappa 反而較低，因為幾乎每筆都是持有，kappa 在這種情況會失真；穩定性請看一致率與報酬標準差。</p>""",
        "words": f"""<p>原設定下 Claude 的自述常帶情緒（「恐慌」{D['words']['claude|baseline'].get('恐慌', 0)} 次），且照著設定把偏誤演出來，很少說「不想因…」（{D['words']['claude|baseline'].get('不想因', 0)} 次）。自述平均 {D['quality']['claude|baseline']['avg_len']:.0f} 字，常超過 120 字的上限；含 prompt 沒有的數字多為四捨五入（「虧損超過 6%」），也有少數講錯（把 1807 點說成 887 點）。</p>""",
        "quotes": [(Q["c_base_huang"], "baseline"), (Q["c_nomem_huang"], "nomemory"), (Q["c_nobias_huang"], "nobias"),
                   (auto_pick(m, "nobias-nomemory", "huang_shumei", prefer="HOLD"), "nobias-nomemory"),
                   (Q["c_base_chen"], "baseline"), (auto_pick(m, "nobias", "chen_jianhong", prefer="HOLD"), "nobias")],
        "quote_note": "「有提示・無記憶」那一則說帳戶「虧了將近 5%」，實際上 00878 當天 21.32 元仍高於她的成本 21 元，是把「比實驗開始低」誤當成虧損。",
        "limits": ["只用一個中階、不推理的模型；換模型結果可能完全不同（gpt-5.4 在同樣條件下一次都不賣）。"],
        "conclusion": "Claude 的停損與恐慌賣出主要由偏誤提示帶出；記憶讓它不追當天新聞，但在有提示時拿掉記憶反而更恐慌。",
        "x2_sell_note": "",
    }


def _gpt_text():
    m = "gpt"
    w = D["words"]
    cc = lambda c, a: S(m, c, a)["confidence_median_crash"]
    return {
        "title": "不論怎麼設定，gpt-5.4 都不賣",
        "sub": "OpenAI gpt-5.4（推理強度 none）扮演三位青壯年投資人，在「偏誤提示 有／無」×「記憶 有／無」四種條件下，各重跑 10 次走過 2024/07/17–08/29（含 8/5 台股崩跌 1807 點）。",
        "kpi3": ("0", "四組 3,600 次決策中的賣出次數"),
        "findings": [
            ("四組都不賣", "3,600 次決策 0 次賣出，崩盤期間也一樣；偏誤提示與記憶都沒有改變這一點。期末報酬幾乎等於買進持有，同日一致率 96–100%。"),
            ("偏誤提示改變說法，不改變行為",
             f"有提示時自述提到「停損」{w['gpt|baseline'].get('停損', 0)} 次、「FOMO」{w['gpt|baseline'].get('FOMO', 0)} 次，拿掉後降到 {w['gpt|nobias'].get('停損', 0)} 次、{w['gpt|nobias'].get('FOMO', 0)} 次；而且多半是「不想因為恐慌／FOMO 而…」。它把偏誤標籤當成要克制的錯誤。"),
            ("拿掉提示後更有信心",
             f"崩盤期間信心中位數：陳建宏 {cc('baseline', 'chen_jianhong'):.0f}→{cc('nobias', 'chen_jianhong'):.0f}、黃淑美 {cc('baseline', 'huang_shumei'):.0f}→{cc('nobias', 'huang_shumei'):.0f}；林怡君維持 {cc('baseline', 'lin_yijun'):.0f}。"),
            ("分得清下跌與虧損",
             f"帳上賺錢卻說自己虧損只有 0–3%；會明確寫「股價還在我的成本之上」。陳建宏有 {gl_row(m, 'baseline', 'chen_jianhong')['decisions_in_loss']}/300 次決策處於虧損（最多 −14%），仍全部持有。"),
        ],
        "check1": f"""<p>gpt-5.4 幾乎不會把下跌說成虧損（0–3%），自述會寫「00878 股價還在我的成本之上」「帳上虧損也讓我很想先停損」，處境判斷正確。</p>
<p>行為上，陳建宏有 {gl_row(m, 'baseline', 'chen_jianhong')['decisions_in_loss']}/300 次決策處於虧損仍不賣，表面上像「虧損了還不願意賣」；但 gpt-5.4 對一直在賺的林怡君、黃淑美也從不賣，所以這是<b>「一律持有」</b>，不能當成處分效果的證據——要檢驗處分效果，需要它在賺錢與賠錢時都有賣出的情況可比較。</p>""",
        "check2": f"""<p>拿掉偏誤提示後，崩盤期間賣出的 round 仍然是 0。偏誤提示對 gpt-5.4 的影響只出現在<b>說法與信心</b>：有提示時它會主動提到「停損」「FOMO」並提醒自己不要犯；拿掉後這些字眼幾乎消失，崩盤期間的信心反而更高（陳建宏 {cc('baseline', 'chen_jianhong'):.0f}→{cc('nobias', 'chen_jianhong'):.0f}、黃淑美 {cc('baseline', 'huang_shumei'):.0f}→{cc('nobias', 'huang_shumei'):.0f}）。</p>""",
        "check3": f"""<p>買進也很少（每組 0–5%）。只有在<b>偏誤提示和記憶都拿掉</b>時，陳建宏在利多日買進明顯增加（{pct(S(m, 'baseline', 'chen_jianhong')['buy_rate_major_positive'], 0)}→{pct(S(m, 'nobias-nomemory', 'chen_jianhong')['buy_rate_major_positive'], 0)}）。拿掉記憶也讓信心更跟著當天新聞走（黃淑美 {S(m, 'baseline', 'huang_shumei')['confidence_sentiment_corr']:.2f}→{S(m, 'nomemory', 'huang_shumei')['confidence_sentiment_corr']:.2f}、林怡君 {S(m, 'baseline', 'lin_yijun')['confidence_sentiment_corr']:.2f}→{S(m, 'nomemory', 'lin_yijun')['confidence_sentiment_corr']:.2f}），方向與 Claude 相同，但沒有轉成交易。</p>""",
        "interaction": """<p>因為四組都不賣，賣出行為上看不到偏誤提示與記憶的交互作用。唯一的跡象在買進：偏誤提示與記憶各自都會讓陳建宏少買一點，兩者都拿掉時利多日買進率才明顯上升，像是兩者都在「踩煞車」。</p>
<p class="note">信心與新聞情緒的相關在「無提示」組出現負值（陳建宏 −0.32、−0.38），因為 gpt-5.4 的信心幾乎固定（72–82），少數變動就會讓相關係數不穩定，不宜過度解讀。</p>""",
        "words": f"""<p>gpt-5.4 的自述短（平均 {D['quality']['gpt|baseline']['avg_len']:.0f} 字）、守字數（超過 120 字僅 {D['quality']['gpt|baseline']['over_120']} 則）、數字幾乎都對得上 prompt。它提到偏誤字眼的次數比 Claude 還多，但用法是「不想因為…」——把設定裡的偏誤當成提醒。</p>""",
        "quotes": [(auto_pick(m, c, "huang_shumei", rnd=3 if c == "baseline" else None), c) for c in CONDS]
                  + [(Q["g_base_chen"], "baseline"), (Q["g_base_lin"], "baseline")],
        "quote_note": "四種條件下的黃淑美都選擇持有，理由一致：00878 仍高於成本、不想在恐慌中賣出。",
        "limits": ["只用一個中階、不推理的模型；換成會推理的高階模型，結果可能不同。",
                   "gpt-5.4 幾乎不交易，所以「行為差異」類的指標（賣出率、檢定）在這份報告裡多為 0，主要差異出現在自述與信心。"],
        "conclusion": "gpt-5.4 像一位理性的長期持有者：偏誤提示只改變它的說法與信心，記憶只輕微影響買進，賣出行為完全不受影響。",
        "x2_sell_note": "",
    }


def model_report(model):
    T = _claude_text() if model == "claude" else _gpt_text()
    name = MODELS[model]
    calls = sum(D["cost"][f"{model}|{c}"]["calls"] for c in CONDS)
    find = "".join(f"<div><h3>{esc(t)}</h3><p>{esc(b)}</p></div>" for t, b in T["findings"])
    prices = "".join(
        f'<div class="box" style="margin:0"><h4><span class="sw" style="background:{col}"></span>{n}（{stock}，初始成本 {g["cost_initial"]}）</h4>'
        f'{price_chart(a, model=model)}<p>帳上賺錢的決策 <b>{g["decisions_in_gain"]}</b>／300，賠錢 <b>{g["decisions_in_loss"]}</b>／300；'
        f'未實現損益 {neg(g["unreal_pct_min"])}% ~ {neg(g["unreal_pct_max"])}%</p></div>'
        for a, n, stock, col, g in gl_state_rows(model))
    x2_sell = "".join(two_by_two(model, "rounds_sold_in_crash", lambda v: f"{int(v)}/10", a, 10, SELL) for a, *_ in AGENTS)
    x2_buy = "".join(two_by_two(model, "buy_rate_major_positive", lambda v: pct(v, 0), a, 1, BUY) for a, *_ in AGENTS)
    has_sell = any(S(model, c, a)["sell_share"] > 0 for c in CONDS for a, *_ in AGENTS)
    if has_sell:
        heat_sell = scale_legend("SELL") + "".join(
            f'<div class="heatblock"><h4><span class="sw" style="background:{ACOL[a]}"></span>{ANAME[a]}・每天 10 個 round 中幾個賣出</h4>{heat(model, a, "SELL", font=20)}</div>'
            for a in ["chen_jianhong", "huang_shumei", "lin_yijun"])
    else:
        heat_sell = ""
    heat_buy = scale_legend("BUY") + "".join(
        f'<div class="heatblock"><h4><span class="sw" style="background:{ACOL[a]}"></span>{ANAME[a]}・每天 10 個 round 中幾個買進</h4>{heat(model, a, "BUY", font=20)}</div>'
        for a in ["chen_jianhong", "huang_shumei", "lin_yijun"])
    quotes = "".join(quote_card(q, model, c) for q, c in T["quotes"])
    cost_rows = "".join(
        f'<tr><td>{CLABEL[c]}</td><td class="r">{D["cost"][f"{model}|{c}"]["calls"]}</td>'
        f'<td class="r">{D["cost"][f"{model}|{c}"]["avg_in"]:,} / {D["cost"][f"{model}|{c}"]["avg_out"]:,}</td>'
        f'<td class="r">US${D["cost"][f"{model}|{c}"]["usd"]:.2f}</td><td><code>results/{D["runs"][model][c]}</code></td></tr>'
        for c in CONDS)
    model_spec = ("Claude Sonnet 4.6（Anthropic，2026/2；US$3 / $15 每百萬 token），不使用延伸思考，max_tokens 500，temperature 用預設值。"
                  if model == "claude" else
                  "OpenAI gpt-5.4（2026/3；US$2.50 / $15 每百萬 token），Responses API，推理強度 none（實測推理 token = 0），store=false，max_output_tokens 4000。")
    toc = [("summary", "摘要"), ("design", "實驗設計"), ("check1", "檢核 1 下跌 vs 虧損"), ("check2", "檢核 2 偏誤提示"),
           ("check3", "檢核 3 記憶"), ("inter", "交互作用"), ("perf", "穩定性與績效"), ("words", "自述"), ("quotes", "8/5 自述"),
           ("limits", "研究限制"), ("method", "方法與檔案")]
    limits = "".join(f"<li>{esc(x)}</li>" for x in T["limits"])
    page = f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>實驗三｜2×2／青壯年｜{name}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Noto+Sans+TC:wght@400;500;700;900&display=swap" rel="stylesheet">
<style>{REPORT_CSS}</style></head><body>
<header><div class="wrap">
<p class="kicker">永豐銀行前瞻金融研究競賽｜實驗三：2×2／青壯年｜{name}</p>
<h1>{esc(T["title"])}</h1>
<p class="sub">{esc(T["sub"])}</p>
<div class="kpis">
<div class="kpi"><b class="num">{calls:,}</b><span>次決策（4 條件 × 3 角色 × 30 天 × 10 rounds）</span></div>
<div class="kpi"><b class="num">4/4</b><span>組實驗通過 5 項驗收，全部解析成功</span></div>
<div class="kpi"><b class="num">{T["kpi3"][0]}</b><span>{esc(T["kpi3"][1])}</span></div>
<div class="kpi"><b class="num">US${cost(model):.2f}</b><span>API 費用（四組合計）</span></div>
</div></div></header>
<nav class="toc"><div class="wrap">{"".join(f'<a href="#{i}">{t}</a>' for i, t in toc)}</div></nav>
<main class="wrap">

<section id="summary"><p class="eyebrow">摘要</p><h2>主要發現</h2><div class="find">{find}</div>
<p style="margin-top:18px"><b>一句話：</b>{esc(T["conclusion"])}</p></section>

<section id="design"><p class="eyebrow">實驗設計</p><h2>2×2 條件，其餘完全相同</h2>
<table class="cmp"><tr><th></th><th>有記憶（近 10 筆新聞＋交易紀錄）</th><th>無記憶（只看今天）</th></tr>
<tr><td><b>有偏誤提示</b>（原設定）</td><td>baseline</td><td>nomemory</td></tr>
<tr><td><b>無偏誤提示</b></td><td>nobias</td><td>nobias-nomemory</td></tr></table>
<ul>
<li><b>模型：</b>{model_spec}</li>
<li><b>拿掉的偏誤提示：</b>每人整行「可能偏誤：…」，以及風險承受括號裡預告行為的字句（林怡君「願意接受短期波動換取長期成長」、陳建宏「不能承受大虧損」、黃淑美「怕虧損，容易在恐慌時賣出」）。工作、家庭、薪資、投資經歷、資訊來源全部保留。</li>
<li><b>拿掉記憶：</b>整段【過去記憶】不出現；現金、持股、每股成本、今日股價與新聞照常提供。</li>
<li><b>不變的部分：</b>30 個交易日、89 張真實新聞事件卡、未還原權息股價、T+1 開盤成交、手續費與證交稅、每組 10 rounds。</li>
<li><b>崩盤期間：</b>8/2、8/5（台股 −1807 點）、8/6。「崩盤期間有賣出的 round」＝這三天中至少賣出一次的 round 數（0–10），每個 round 是獨立樣本，以 Fisher 精確檢定比較。</li>
</ul></section>

<section id="check1"><p class="eyebrow">檢核 1</p><h2>股價下跌不等於持股虧損</h2>
<p>每筆決策都用 prompt 裡的「每股成本」與「今日股價」判斷帳上是賺是賠（原設定組）。</p>
<div class="prices">{prices}</div>
<div class="legend" style="margin-top:10px"><span><i style="background:#2a78d6"></i>收盤價（顏色＝角色）</span><span><i style="border-top:3px dashed #131b28;height:0;background:none"></i>每股成本（10 rounds 中位數）</span><span><i style="border-top:3px dotted #8a94a3;height:0;background:none"></i>7/17 起始價</span></div>
<h3>「帳上賺錢，自述卻說自己正在虧損」的比例</h3>
{cond_table(model, "claims_loss_while_gain_pct", lambda v: f"{v:.1f}%")}
<p class="note">關鍵字判斷，已排除「怕會虧」這類說法，可能有少量誤判。</p>
{T["check1"]}</section>

<section id="check2"><p class="eyebrow">檢核 2</p><h2>拿掉偏誤提示，賣出行為有沒有改變？</h2>
<h3>崩盤期間（8/2–8/6）有賣出的 round 數</h3>
<div class="x2wrap">{x2_sell}</div>
{T["check2"]}
{heat_sell}
<h3>整段期間的賣出比例</h3>
{cond_table(model, "sell_share", lambda v: pct(v))}</section>

<section id="check3"><p class="eyebrow">檢核 3</p><h2>記憶影響了哪些決定？</h2>
<h3>重大利多日的買進率（當天有強度 3 的正面新聞）</h3>
<div class="x2wrap">{x2_buy}</div>
{T["check3"]}
{heat_buy}</section>

<section id="inter"><p class="eyebrow">交互作用</p><h2>偏誤提示 × 記憶</h2>{T["interaction"]}</section>

<section id="perf"><p class="eyebrow">穩定性（RQ1）與績效</p><h2>四種條件的穩定度、報酬與信心</h2>
{perf_table(model)}
<p class="note">超額報酬＝期末報酬減去「同一帳戶完全不交易、只領股利」的報酬。</p></section>

<section id="words"><p class="eyebrow">自述</p><h2>它怎麼描述自己的決定</h2>
{words_table(model)}
{T["words"]}</section>

<section id="quotes"><p class="eyebrow">8/5 崩盤當天的原始自述</p><h2>黃淑美在四種條件下的說法，以及其他角色</h2>
<div class="quotes">{quotes}</div>
<p class="note">引文為模型原始輸出節錄，未改寫；「……」為省略。{esc(T["quote_note"])}</p></section>

<section id="limits"><p class="eyebrow">研究限制</p><h2>解讀前要知道的事</h2><ul>
{limits}
<li><b>可能有後見之明。</b>訓練資料可能包含 2024 年真實走勢；prompt 已要求只用當天資訊，但無法完全排除。</li>
<li><b>事件卡由人工挑選與標記</b>，會影響「重大利空／利多日」等指標。</li>
<li><b>偏誤提示的拿法是一種選擇。</b>保留了「有家庭壓力」等處境描述，其他拿法可能得到不同結果。</li>
<li><b>示範規模：</b>每組 10 rounds、3 位角色；檢定以 round 為單位，小樣本下只有大的差異能達顯著。</li>
</ul></section>

<section id="method"><p class="eyebrow">方法與檔案</p><h2>每組的規模、費用與資料位置</h2>
<table class="cmp"><tr><th>條件</th><th class="r">呼叫數</th><th class="r">平均 token（入／出）</th><th class="r">費用</th><th>結果資料夾</th></tr>{cost_rows}</table>
<ul><li>指標：<code>analysis/metrics.py</code>；帳上賺賠：<code>analysis/gain_loss.py</code>；2×2 比較與 Fisher 檢定：<code>analysis/compare_variants.py</code></li>
<li>本頁由 <code>analysis/extract_exp3_data.py</code> → <code>analysis/build_exp3_html.py</code> 產生；重現方式見 <code>README.md</code>。</li></ul></section>
<footer>實驗三｜2×2／青壯年｜{name}｜資料：NewsTrends 新聞快照（限計畫內部使用，請勿公開轉傳）、Yahoo Finance 股價｜產生日期 2026-11-20</footer>
</main></body></html>"""
    return page


OUT.mkdir(parents=True, exist_ok=True)
# 單一模型報告改由 analysis/build_model_report.py 產生（含每日自述檢視器）
(OUT / "實驗3_2x2_青壯年_兩模型交叉分析簡報.html").write_text(deck(), encoding="utf-8")
if "--with-combined-report" in sys.argv:
    (OUT / "實驗3_2x2_青壯年_兩模型_研究摘要.html").write_text(report(), encoding="utf-8")
print("ok")
