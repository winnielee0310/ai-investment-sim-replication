"""v2（每日版）事件卡：每個台北日曆日各自一份，含週末與休市日（test_4.md 3.7）。

做法：
1. 舊事件卡（data/events/）依 source_ref.publish_time_taipei 重新分到「實際發布日」。
2. 補上週末／休市日與卡片不足日的新卡（NEW_CARDS 與 data/events/new_cards_daily/*.json，標題為新聞原標題，body 為依原文改寫的摘要）。
3. 輸出 data/events_daily/YYYY-MM-DD.json；舊的 data/events/ 不動，舊實驗可照原樣重現。

用法：python scripts/build_event_cards_daily.py 2024-07-17 2024-08-09
type / intensity 為人工判斷，定稿前請研究團隊檢閱。
"""
import csv
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / "data" / "events"
OUT = ROOT / "data" / "events_daily"
CAND = ROOT / "data" / "events" / "_candidates_daily"
# 8/10 以後新增的卡片（每段一個 JSON：[{date, headline, body, type, intensity, related_stock}, ...]）
NEW_DIR = ROOT / "data" / "events" / "new_cards_daily"

# (日期, 新聞原標題, 摘要, type, intensity, related_stock)
NEW_CARDS = [
    ("2024-07-20", "外資19日狂倒貨644億元！ 台股慘跌529點失守23000點",
     "受川普「保護費」說與美國可能加強晶片禁令影響，外資19日賣超台股644億元；台積電跌破千元收970元，加權指數重挫529點收22869點，單週下跌1047點。",
     "negative", 2, "market"),
    ("2024-07-20", "受益人數逾130萬！上班族最愛ETF 00878滿四周年 去年含息報酬勝大盤",
     "00878掛牌滿四年，規模逾2900億元、受益人超過130萬人，定期定額逾28萬戶；追蹤指數含息報酬47.8%，高於加權報酬指數的31.5%。",
     "neutral", 1, "00878"),
    ("2024-07-20", "川普劍指台積電｢股價單週下跌70元｣! 謝金河：撞破瓷器店的灰犀牛",
     "謝金河指川普主張台灣應付保護費，造成台積電單週下跌70元、跌幅6.73%；費半單週大跌8.8%，台積電ADR一週跌近15%。",
     "negative", 1, "2330"),
    ("2024-07-21", "八大官股護盤！19日買超185億寫歷史新高 狂敲台積電近85億元",
     "外資19日賣超644億元之際，八大官股券商逆勢買超185億元創新高，其中買進台積電約85億元，已連續3個交易日加碼台股。",
     "positive", 1, "market"),
    ("2024-07-24", "美股收黑 投顧：台股上檔壓力暫看月線",
     "凱米颱風來襲，台股休市；美股23日收黑、費半跌最重。台股23日大漲615點收22872點，投顧認為觸季線止跌反彈，上檔壓力先看月線23412點。",
     "negative", 1, "market"),
    ("2024-07-24", "台股ETF受益人突破900萬大關 彎腰撿便宜「這5檔」受青睞",
     "台股ETF投資人數突破900萬人、連續21週創新高，投資人逢回加碼；今年受益人增加最多的前5名都是高股息ETF，包含00878。",
     "neutral", 1, "00878"),
    ("2024-07-24", "特斯拉財報不佳暴跌12% 台積電ADR挫逾4％",
     "特斯拉第二季營收年減7%、淨利衰退45%，股價24日美股盤中重挫約12%，科技股全面走弱，台積電ADR盤中跌逾4%。",
     "negative", 2, "2330"),
    ("2024-07-25", "美股受特斯拉和Alphabet財報欠佳衝擊 四大指數全面重挫",
     "特斯拉與Alphabet財報不如預期，道瓊24日跌504點、跌破4萬點，那斯達克跌3.64%，費半重挫5.41%；輝達跌6.8%，台積電ADR跌5.9%。",
     "negative", 2, "market"),
    ("2024-07-27", "史上第二大 台股重挫752點 跌破季線",
     "颱風假後台股26日補跌，外資賣超846億元創史上第三大，加權指數重挫752點收22119點、跌破季線，台積電盤中最低915元。",
     "negative", 2, "market"),
    ("2024-07-28", "賣超846億元！外資撤出創史上第3大",
     "26日外資賣超846億元為史上第三大，三大法人合計賣超973億元，僅投信買超；法人認為下檔仍有買盤，止跌關鍵看下週美國科技股財報。",
     "negative", 2, "market"),
    ("2024-07-28", "台股自高點修正近滿足點 低接質優科技股",
     "台股本週下跌3.28%，基金經理人認為已自高點修正約10%、接近修正滿足點；投信連續8週買超，外資本週賣超795億元。",
     "neutral", 1, "market"),
    ("2024-07-28", "台積電股東上週增7.7萬人 總數突破140萬人",
     "台積電上週下跌46元收924元、市值縮水1.19兆元，股東人數仍增加7.7萬人、突破140萬人；法人認為回檔是漲多修正，基本面未改變。",
     "neutral", 1, "2330"),
    ("2024-08-04", "輝達AI晶片傳設計缺陷 法人：台股觀察半年線支撐",
     "輝達新AI晶片傳設計缺陷將延後交付，美股2日再挫，費半跌5.18%、台積電ADR跌5.26%；外資台指期淨空單創新高，法人建議觀察半年線21022點與融資斷頭賣壓。",
     "negative", 2, "market"),
    ("2024-08-04", "美衰退陰影 台股本周21000點保衛戰",
     "美國7月非農新增就業創3年半新低、失業率升至4.3%，美股齊跌；台股已從高點回落約2700點，分析師認為本週面臨21000點保衛戰。",
     "negative", 2, "market"),
    ("2024-08-04", "台股重摔！台積電股東大增4.1萬人 專家：股災恐還沒完",
     "台積電2日跌57元收903元，股東人數增加4.1萬人至145萬人；分析師提醒台積電ADR又跌5.26%，週一面臨900元關卡，股災恐怕還沒結束。",
     "negative", 1, "2330"),
    ("2024-08-05", "台股大逃殺》輝達遭兩利空重擊 鴻海、廣達等300多家跌停 台積電跌破半年線",
     "輝達AI晶片傳延後出貨並遭反壟斷調查，費半陷入熊市；5日台積電盤中大跌近8%至831元，鴻海等300多家跌停，加權指數盤中跌破2萬點。",
     "negative", 3, "2330"),
]


def load_new_cards() -> list[tuple]:
    out = []
    for p in sorted(NEW_DIR.glob("*.json")):
        for c in json.loads(p.read_text(encoding="utf-8")):
            out.append((c["date"], c["headline"], c["body"], c["type"], int(c["intensity"]), c["related_stock"]))
    return out


def find_source(day: str, title: str) -> dict:
    with (CAND / f"{day}.csv").open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["title"] == title:
                return {"uid": r["uid"], "url": r["url"], "publish_time_taipei": r["publish_taipei"]}
    raise KeyError(f"{day} 找不到候選新聞：{title}")


def main(start: str, end: str):
    d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
    days = [(d0 + timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]
    per_day = {d: [] for d in days}
    moved = []
    # 1. 舊卡依實際發布日重新歸日（只取期間內的卡）
    for p in sorted(OLD.glob("2*.json")):
        for c in json.loads(p.read_text(encoding="utf-8")):
            pub = c["source_ref"]["publish_time_taipei"][:10]
            if pub in per_day:
                if pub != c["date"]:
                    moved.append((c["event_id"], c["date"], pub))
                per_day[pub].append({**c, "date": pub})
    # 2. 新卡
    for i, (day, title, body, typ, inten, stock) in enumerate(NEW_CARDS + load_new_cards(), 1):
        if day not in per_day:
            continue
        assert typ in ("positive", "negative", "neutral"), (day, title)
        assert inten in (1, 2, 3) and stock in ("market", "2330", "0050", "00878"), (day, title)
        src = find_source(day, title)
        per_day[day].append({"event_id": f"D{i:03d}", "date": day, "headline": title, "body": body,
                             "source": None, "type": typ, "intensity": inten, "related_stock": stock,
                             "source_ref": src})
    # 來源名稱從候選檔補
    for day, cards in per_day.items():
        with (CAND / f"{day}.csv").open(encoding="utf-8-sig", newline="") as f:
            src_name = {r["title"]: r["source"] for r in csv.DictReader(f)}
        for c in cards:
            if c["source"] is None:
                c["source"] = src_name.get(c["headline"], "")
        cards.sort(key=lambda c: c["source_ref"]["publish_time_taipei"])
    OUT.mkdir(parents=True, exist_ok=True)
    for day, cards in per_day.items():
        (OUT / f"{day}.json").write_text(json.dumps(cards, ensure_ascii=False, indent=2), encoding="utf-8")
    print("移動的舊卡：", moved)
    for day, cards in per_day.items():
        print(day, len(cards), [c["event_id"] for c in cards])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
