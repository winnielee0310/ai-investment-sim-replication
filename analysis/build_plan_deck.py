"""後續實驗規劃簡報（對應 後續實驗規劃_1125.md）。版型沿用實驗三交叉分析簡報。

用法：python analysis/build_plan_deck.py
輸出：專案根目錄 後續實驗規劃簡報_1125.html
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "實驗3_2x2_青壯年_兩模型交叉分析簡報.html"
OUT = ROOT / "後續實驗規劃簡報_1125.html"

EXTRA_CSS = """
.steps{display:grid;grid-template-columns:repeat(7,1fr);gap:14px}
.step{background:var(--card);border:2px solid var(--rule);border-top:8px solid var(--accent);border-radius:10px;padding:20px 18px;display:flex;flex-direction:column;gap:10px}
.step.paid{border-top-color:var(--sell)}
.step .n{font-size:22px;font-weight:700;color:var(--accent)}
.step.paid .n{color:var(--sell)}
.step h4{font-size:27px;line-height:1.3}
.step p{font-size:21px;line-height:1.45;color:var(--ink2)}
.step .c{font-size:24px;font-weight:700;margin-top:auto}
.pill{display:inline-block;font-size:20px;font-weight:700;padding:3px 12px;border-radius:14px;background:var(--bg2);color:var(--accent);margin-right:6px}
.pill.pay{background:#fff3d6;color:#8a5a00}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:32px}
.x2big{border-collapse:separate;border-spacing:8px;font-size:28px}
.x2big th{color:var(--muted);font-weight:500;padding:6px 10px}
.x2big td{background:var(--card);border:2px solid var(--rule);border-radius:10px;padding:22px 26px;text-align:center;font-weight:700;font-size:40px;color:var(--accent)}
.layer{display:flex;gap:24px}
.layer .card{border-top:8px solid var(--accent)}
.layer .card.main{border-top-color:var(--sell);background:#fffaf0}
ul.lst{font-size:27px;line-height:1.6;color:var(--ink2);padding-left:34px;display:flex;flex-direction:column;gap:6px}
ul.lst b{color:var(--ink)}
.dark ul.lst{color:var(--navy-ink2)}
.dark ul.lst b{color:var(--navy-ink)}
.dark table.cmp th{background:#1c2a40;color:var(--navy-ink2)}
.dark table.cmp td{border-bottom-color:#2c3d57;color:var(--navy-ink)}
"""


def table(head, rows, cls="cmp", right=()):
    h = "".join(f"<th{' class=\"r\"' if i in right else ''}>{c}</th>" for i, c in enumerate(head))
    b = "".join("<tr>" + "".join(f"<td{' class=\"r\"' if i in right else ''}>{c}</td>" for i, c in enumerate(r)) + "</tr>"
                for r in rows)
    return f'<table class="{cls}"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>'


S = []


def slide(body, cls=""):
    S.append(f'<section class="slide {cls}">{body}</section>')


# 1 封面
slide("""<p class="kicker">永豐銀行前瞻金融研究競賽｜後續實驗規劃</p>
<div style="display:flex;flex-direction:column;gap:30px"><h1>從 v2 90 天，<br>到 5 客群正式實驗</h1>
<p class="sub">先補齊 10 回合、用現有資料回答 RQ1–RQ3，<br>再收斂成單一模型、5 客群 × 4 位代理人 × 5 回合</p></div>
<div class="meta"><p>報告繳交 <b>12/01–12/21</b></p><p>決賽 <b>2027/01/22</b></p><p>總預算 <b>約 US$870</b></p><p>識別策略 <b>占 30%</b></p></div>""", "dark cover")

# 2 現況
slide('<p class="eyebrow">現況</p><h2>目前已有的實驗資料</h2>' + table(
    ["實驗", "模型", "設計", "規模", "狀態"],
    [["實驗二（v1）", "Claude Sonnet 4.6", "有偏誤提示＋記憶", "30 交易日 × 10 回合", "✅"],
     ["實驗三（v1）", "Sonnet 4.6、gpt-5.4", "偏誤提示 × 記憶（2×2）", "30 交易日 × 10 回合 × 4 條件", "✅"],
     ["v2 少量測試", "Opus 5.5、GPT-6.2-Sol", "不點名偏誤；有／無記憶；每日心態", "24 天 × 2 回合（xhigh）", "✅"],
     ["v2 90 天", "Opus 5.5、GPT-6.2-Sol", "同上（medium）", "90 交易日 × 1 回合", "✅ 驗收全過"]])
    + '<p class="lead">v1 能回答「<b>點名偏誤時 AI 會不會照演</b>」；v2 能回答「<b>不點名時偏誤會不會自然出現</b>」。</p>'
    + '<p class="src">結果皆在 results/；新聞快照與 API key 不上傳。</p>')

# 3 總覽
steps = [("0", "v2 90 天補到 10 回合", "2 模型 × 有／無記憶 × 3 人", "US$300", "11/26–28", True),
         ("1", "現有資料分析", "v1＋v2 回答 RQ1–RQ3 初步結果", "0", "11/26–30", False),
         ("2", "正式設計", "單一模型；5 客群 × 4 人", "0", "11/29–12/01", False),
         ("3", "改程式＋離線測試", "人物稿、客群、遮蔽版", "0", "12/01–02", False),
         ("4", "小測試", "20 人 × 30 天 × 1 回合", "US$30", "12/02", True),
         ("5", "正式實驗", "主實驗 5 回合＋消融＋遮蔽", "US$540", "12/03–07", True),
         ("6", "分析與報告", "真人資料比對、三大框架", "0", "12/08–21", False)]
slide('<p class="eyebrow">總覽</p><h2>七個步驟，花錢的只有三步</h2><div class="steps">' + "".join(
    f'<div class="step{" paid" if p else ""}"><p class="n">步驟 {n}</p><h4>{t}</h4><p>{d}</p><p>{w}</p><p class="c">{c}</p></div>'
    for n, t, d, c, w, p in steps) + '</div><p class="lead">合計約 <b>US$870</b>（加緩衝約 US$950）。每一步花錢前都會先列出規模與費用，確認後才執行。</p>'
    '<p class="src">橘色：需付費呼叫 API；藍色：不花錢。</p>')

# 3a 嚴謹性
slide('<p class="eyebrow">線上討論重點①｜實驗嚴謹性</p><h2>每個結論都要經得起「怎麼知道不是別的原因？」</h2>' + table(
    ["做法", "具體內容", "解決的疑慮"],
    [["先寫好假設與分析方法再跑", "正式實驗前，把 RQ1–RQ3 的假設、指標、檢定方法與判定標準寫成文件並上傳 GitHub（時間戳可查）", "避免看完結果才挑分析方法"],
     ["一次只改一個變數", "客群內 2×2（損益 × 資金用途）、記憶消融、日期遮蔽，其餘條件全部相同", "因果識別（占 30%）"],
     ["多回合＋信賴區間", "每條件 5 回合、bootstrap 區間；v2 先用 10 回合估計回合間變異", "單一回合可能是偶然"],
     ["多重比較校正", "六項理論 × 多個比較，用 Holm 校正 p 值", "測很多次總會有顯著"],
     ["不點名偏誤", "人物稿只寫背景與資金用途；點名版本只當對照", "AI 照預期作答"],
     ["資訊時間與帳本驗收", "每次執行後自動驗收：無未來新聞、帳本可重算、格式合格", "資料錯誤、前瞻資訊"],
     ["前瞻偏誤檢驗", "日期遮蔽組對照＋獨白事後資訊檢查", "Gao et al. (2025)"],
     ["可重現", "程式、事件卡、人物稿、原始紀錄全部公開於研究重現資料包", "結果無法驗證"]], "cmp sm"), "alt")

# 3b Impact
slide('<p class="eyebrow">線上討論重點②｜Impact</p><h2>研究結果能改變銀行的哪些決定？</h2><div class="row">'
      '<div class="card"><p class="tag">崩盤前的風險溝通</p><h3>哪個客群最先動搖？</h3><p>用 8/5、9/4 的推演，找出各客群信心下降最多、最可能賣出的情境，提前設計推播與理專話術。</p></div>'
      '<div class="card"><p class="tag">新服務上線前測試</p><h3>先用 AI 客群試反應</h3><p>例如定期定額扣款日調整、高股息 ETF 除息說明，先看 5 個客群的反應差異，再決定溝通方式。</p></div>'
      '<div class="card"><p class="tag">AI 導入的把關標準</p><h3>什麼情況不能信 AI？</h3><p>給出可操作的驗證清單：至少幾回合、和哪些真人統計比對、跨模型差異多大就不採信。</p></div></div>'
      + table(["量化 Impact 的方式", "做法"],
              [["與真人行為的吻合度", "AI 客群在崩盤前後的買賣方向 vs 證交所自然人買賣、融資餘額、集保人數"],
               ["成本", "一位 AI 代理人跑 90 天約 US$4.4，對比問卷或焦點團體的成本與時間"],
               ["可信邊界", "列出「AI 結果與真人不一致」的客群與市況，作為銀行不宜採信的範圍"]], "cmp sm"))

# 4 步驟 0
slide('<p class="eyebrow">步驟 0｜11/26–11/28｜約 US$300</p><h2>v2 90 天補到 10 回合</h2><div class="grid2"><div>' + table(
    ["項目", "設定"],
    [["期間", "7/17–11/28（135 天、90 交易日）"], ["模型", "Opus 5.5、GPT-6.2-Sol（medium）"],
     ["組別", "有記憶（前 10 天）／無記憶"], ["人物", "林怡君、陳建宏、黃淑美"],
     ["回合", "已有第 1 回合，補第 2–10 回合"], ["呼叫", "14,580 次"],
     ["費用", "Claude 約 US$237＋GPT 約 US$63"], ["時間", "約 12–25 小時（分兩晚）"]], "cmp sm")
    + '</div><div style="display:flex;flex-direction:column;gap:20px"><p style="font-size:30px;font-weight:700">跑完要看的</p><ul class="lst">'
    '<li><b>驗收五項</b>：完整性、休市日、資訊時間、帳本、格式</li>'
    '<li><b>回合間差異</b>：決定正式實驗 5 回合夠不夠</li>'
    '<li><b>兩模型差異</b>：10 回合下是否仍成立 → 決定步驟 2 選哪個模型</li>'
    '<li><b>跨模型一致性</b>：作為「導入前驗證建議」的證據</li></ul></div></div>'
    '<p class="src">指令：python experiment/run_v2.py --resume results/v2_90d-r1_20261125_112707 --rounds 10 --yes</p>', "alt")

# 5 步驟 1
slide('<p class="eyebrow">步驟 1｜不花錢</p><h2>先用現有資料回答 RQ1–RQ3</h2><div class="row">'
      '<div class="card"><p class="tag">RQ1 穩定性</p><h3>stability_test.py</h3><p>回合間同日決策一致率、買賣次數與期末報酬的變異（bootstrap 信賴區間）</p></div>'
      '<div class="card"><p class="tag">RQ2 行為差異</p><h3>behavior_analysis.py</h3><p>模型 × 記憶、人物之間的買賣率、信心、報酬（Fisher exact、混合效果迴歸）</p></div>'
      '<div class="card"><p class="tag">RQ3 理論符合性</p><h3>theory_test.py</h3><p>六項理論的「點名時照演／不點名時自發」總表</p></div></div>'
      + table(["資料", "內容", "用途"],
              [["v1 實驗二、三", "Sonnet 4.6、gpt-5.4；4 條件 × 10 回合", "RQ1；RQ3 A 層（點名偏誤時是否照演）"],
               ["v2 90 天 10 回合", "Opus 5.5、GPT-6.2-Sol；不點名偏誤", "RQ2；RQ3 B 層（不點名時是否自發出現）"]], "cmp sm"))

# 6 模型選擇
slide('<p class="eyebrow">步驟 2｜正式設計</p><h2>收斂成單一模型：建議 Claude Opus 5.5</h2>' + table(
    ["", "Claude Opus 5.5", "GPT-6.2-Sol"],
    [["行為是否隨情境變化", "會（跟著新聞、記憶、帳戶）", "幾乎全部持有"],
     ["90 天買進次數（3 人合計，有／無記憶）", "10／26", "0／0"],
     ["能否看出客群差異", "可以", "困難（行為被抹平）"],
     ["獨白符合 200–300 字", "1–14%（常超字數）", "90–100%"],
     ["每位代理人 90 天 1 回合", "約 US$4.4", "約 US$1.2"]])
    + '<p class="lead">RQ2、RQ3 都需要「<b>行為會動</b>」的模型。GPT 的結果保留，寫成發現：<b>不同模型模擬出的投資人差異很大，銀行導入前必須做跨模型驗證</b>。最後由步驟 0 的 10 回合結果確認。</p>', "alt")

# 7 客群
slide('<p class="eyebrow">步驟 2｜正式設計</p><h2>5 客群 × 4 位代理人，每群內做 2×2</h2><div class="grid2"><div>' + table(
    ["客群", "年齡", "持股"],
    [["社會新鮮人", "22–28", "0050、00878（小額）"], ["青壯年", "28–42", "台積電、0050、00878（現有 3 人＋1）"],
     ["中壯年", "42–55", "台積電、0050"], ["熟齡", "55–65", "00878、0050"], ["銀髮族", "65＋", "00878"]], "cmp sm")
    + '</div><div style="display:flex;flex-direction:column;gap:18px"><table class="x2big"><tr><th></th><th>帳上獲利</th><th>帳上虧損</th></tr>'
    '<tr><th>資金短期要用</th><td>A</td><td>B</td></tr><tr><th>資金長期不用</th><td>C</td><td>D</td></tr></table>'
    '<ul class="lst"><li><b>損益狀態</b>：直接測處分效果（賺時賣、賠時抱）</li><li><b>資金用途</b>：測客群特徵的影響</li>'
    '<li>每個比較只改<b>一個變數</b> → 識別策略清楚</li><li>20 人特徵系統化 → 敏感度分析、特徵重要性</li></ul></div></div>'
    '<p class="src">持股限於已有 90 天事件卡的標的；加聯發科、0056 需另補事件卡。</p>')

# 8 規模
slide('<p class="eyebrow">步驟 4–5｜需付費</p><h2>小測試＋正式實驗：約 US$570</h2>' + table(
    ["實驗", "規模", "目的", "費用"],
    [["小測試", "20 人 × 有記憶 × 1 回合 × 30 交易日", "人物是否合理、輸出是否合格", "約 US$30"],
     ["主實驗", "20 人 × 有記憶 × 5 回合 × 90 交易日", "RQ1–RQ3 主結果", "約 US$440"],
     ["記憶消融", "青壯年 4 人 × 無記憶 × 5 回合", "記憶機制的效果", "約 US$88"],
     ["日期遮蔽", "4 人 × 3 回合 × 崩盤前後 45 天；日期改「第 N 天」、指數改漲跌幅", "前瞻偏誤的影響大小（Gao et al. 2025）", "約 US$27"],
     ["可沿用", "青壯年 3 人在步驟 0 的 Opus 有記憶回合", "—", "−US$13"]], "cmp", right=(3,))
    + '<p class="lead">5 回合的分析方式：<b>合併同一因子比較</b>（例如獲利 vs 虧損各 50 條序列），以<b>混合效果迴歸</b>為主、<b>bootstrap 信賴區間</b>呈現穩定性。</p>', "alt")

# 9 步驟 3–5
slide('<p class="eyebrow">步驟 3–5</p><h2>改程式 → 小測試 → 正式實驗</h2><div class="row">'
      '<div class="card"><p class="tag">步驟 3｜不花錢</p><h3>改程式</h3><p>新增 17 位人物稿（不點名偏誤，先給老師確認）<br>prompt 開頭依客群改寫<br>加入客群、損益、資金用途標籤<br>日期遮蔽選項<br>假模型跑完整流程並驗收</p></div>'
      '<div class="card"><p class="tag">步驟 4｜約 US$30</p><h3>小測試</h3><p>獨白是否符合人物設定<br>虧損人物是否理解自己在賠錢<br>解析成功率、字數、費用<br>有無明顯虛構內容<br>→ 有問題就改人物稿再測</p></div>'
      '<div class="card"><p class="tag">步驟 5｜約 US$540</p><h3>正式實驗</h3><p>主實驗 → 消融 → 遮蔽，分批晚上跑<br>約 130 條序列、15–30 小時<br>每批跑完都驗收<br>上傳 GitHub（不含 key、新聞原文）</p></div></div>')

# 10 RQ1+RQ2
slide('<p class="eyebrow">步驟 6｜要分析的內容</p><h2>RQ1 穩定性、RQ2 行為差異</h2><div class="grid2"><div>'
      '<p style="font-size:30px;font-weight:700;margin-bottom:12px">RQ1　重跑是否一致？</p>' + table(
          ["指標", "方法"],
          [["回合間同日決策一致率", "比例＋bootstrap 區間；另報非 HOLD 日"], ["買賣次數、報酬的回合間變異", "變異係數、範圍"],
           ["崩盤日（8/2、8/5、8/6、9/4）反應", "各回合並列比較"], ["信心值群聚", "分布；v1 的 62 占 38%"]], "cmp sm")
      + '</div><div><p style="font-size:30px;font-weight:700;margin-bottom:12px">RQ2　特徵是否造成行為分化？</p>' + table(
          ["指標", "方法"],
          [["客群間買賣率、持股變化、信心", "混合效果邏輯斯迴歸（人物、回合為隨機效果）"], ["特徵重要性", "迴歸係數、樹模型"],
           ["記憶效果", "有 vs 無記憶：追新聞買進、決策連貫"], ["模型效果", "Claude vs GPT 同人同日比較"]], "cmp sm")
      + '</div></div><p class="src">迴歸式：行為 ~ 客群＋損益狀態＋資金用途＋當日事件</p>', "alt")

# 11 RQ3 三層
slide('<p class="eyebrow">步驟 6｜RQ3 理論符合性</p><h2>每項理論分三層檢驗</h2><div class="layer">'
      '<div class="card"><p class="tag">A｜指示重現</p><h3>點名偏誤時，AI 會不會照演？</h3><p>v1 有偏誤提示 vs 拿掉提示<br>→ 說明「能力」</p></div>'
      '<div class="card main"><p class="tag" style="color:#8a5a00">B｜自發符合（主結果）</p><h3>不點名時，行為會不會自然符合理論？</h3><p>v1 無提示條件、v2、正式實驗<br>→ 說明「限制」</p></div>'
      '<div class="card"><p class="tag">C｜與真人比較</p><h3>符合程度和真實投資人一樣嗎？</h3><p>文獻數值、台灣 8/5 前後散戶資料<br>→ 說明「可信度」</p></div></div>'
      '<p class="lead">已知方向：有提示時 Claude 會照演（拿掉提示後崩盤賣出回合 陳建宏 9→1、黃淑美 6→0）；<b>不點名時，兩個模型 8/5、9/4 都沒有恐慌賣出</b>。</p>'
      '<p class="src">注意：v1 baseline 的人物稿本身寫了「損失趨避強烈」，RQ3 主結果不能用 baseline，否則是循環論證。</p>')

# 12 六項理論
slide('<p class="eyebrow">步驟 6｜RQ3 理論符合性</p><h2>六項理論、指標與方法</h2>' + table(
    ["理論", "理論預測", "指標", "方法"],
    [["損失趨避／展望理論", "壞消息反應大於同等好消息", "依事件卡正負面與強度，比較信心變化、買賣機率", "置換檢定、迴歸"],
     ["處分效果", "賺錢時賣、賠錢時抱", "獲利組 vs 虧損組賣出率（PGR／PLR）、減碼意圖", "Fisher exact、迴歸"],
     ["參考點效應", "以某價格為賺賠基準", "帳上賺錢卻自述虧損的比例（gain_loss.py）", "比例檢定"],
     ["恐慌賣出／過度反應", "大跌時殺出", "崩盤日賣出率、信心跌幅", "Fisher exact"],
     ["注意力驅動買進", "看到利多就追買", "利多日買進率；有／無記憶比較", "Fisher exact"],
     ["過度自信", "信心高但判斷不準", "信心與後續報酬的校準；交易次數與報酬", "相關、校準曲線"]], "cmp sm")
    + '<p class="lead">最後產出一張總表：每項理論 × A／B／C 三層 × 結論（例如「僅在指示下重現」）。</p>', "alt")

# 13 真人資料與前瞻偏誤
slide('<p class="eyebrow">步驟 6｜回應評審必問的弱點</p><h2>與真人資料比對、檢驗前瞻偏誤</h2><div class="grid2"><div>'
      '<p style="font-size:30px;font-weight:700;margin-bottom:12px">C 層真人資料（官方公開）</p>' + table(
          ["資料", "來源", "比對"],
          [["三大法人與自然人買賣", "證交所", "崩盤前後 AI 買賣方向"], ["融資餘額", "證交所", "散戶是否在大跌時被迫賣出"],
           ["集保股東人數", "集保結算所", "AI 是否也逢低加碼"]], "cmp sm")
      + '</div><div style="display:flex;flex-direction:column;gap:16px"><p style="font-size:30px;font-weight:700">前瞻偏誤（Gao et al. 2025）</p><ul class="lst">'
      '<li><b>日期遮蔽組 vs 正常組</b>：8/5、9/4 的反應差多少</li>'
      '<li><b>獨白檢查</b>：是否出現「之後會反彈」等事後才知道的說法（關鍵字＋人工抽查）</li>'
      '<li><b>事件卡</b>：標題取自真實新聞原標題，摘要由 AI 依單篇原文改寫，程式逐字比對標題、逐一核對數字</li></ul></div></div>')

# 14 三大框架
slide('<p class="eyebrow">最後要呈現的結論</p><h2>對應永豐期待成果的三大框架</h2>' + table(
    ["框架", "證據來源"],
    [["可借鏡的應用情境", "有記憶組的客群差異（RQ2）、崩盤情境推演"],
     ["不宜採信的邊界", "無記憶組缺乏連貫、單一回合不穩、信心值群聚、誤判損益、不點名時偏誤不自發出現、模型間差異大"],
     ["導入前的驗證建議", "多回合穩定性（RQ1）、與真人統計比對（C 層）、跨模型一致性（Claude vs GPT）、日期遮蔽檢查"]]), "dark")

# 15 待決定
slide('<p class="eyebrow">需要先決定的事</p><h2>五項決定與期限</h2>' + table(
    ["項目", "選項", "最晚決定"],
    [["步驟 0 是否執行", "執行（約 US$300）／只補 GPT（約 US$63）", "11/26"],
     ["正式實驗的模型", "Claude Opus 5.5（建議）／GPT-6.2-Sol", "11/29"],
     ["每客群人數", "4 人 2×2（建議）／3 人／5 人", "11/29"],
     ["日期遮蔽實驗", "做（建議）／只寫在限制", "11/29"],
     ["總預算上限", "約 US$870（全做）／自訂", "11/29"]])
    + '<p class="lead">決定後，第一件事是寫 17 位新人物的人物稿草稿給老師確認。</p>', "alt")


def main():
    base = BASE.read_text(encoding="utf-8")
    head = base[:base.index("</style>")] + EXTRA_CSS + "</style></head><body>"
    head = re.sub(r"<title>.*?</title>", "<title>後續實驗規劃簡報</title>", head, count=1)
    tail = base[base.index('<div id="nav">'):]
    html = head + '<div id="stage">' + "".join(S) + "</div>" + tail
    OUT.write_text(html, encoding="utf-8")
    print(OUT.name, len(S), "張")


if __name__ == "__main__":
    main()
