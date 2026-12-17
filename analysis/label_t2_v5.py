"""T2 外推預期：用 Claude 把每日內心獨白標成「對近期走勢的看法」（看漲／看跌／明確持平／未預測）。

盲標：標註模型只看到獨白文字，看不到日期、市況、股價、人物與後來的走勢。
依 11/27 規劃（後續實驗方向_1127.md 第四節 T2）：AI 先標，再由人工抽查 10% 算 Cohen's kappa。

  python analysis/label_t2_v5.py pilot  <結果資料夾> --n 12     # 直接呼叫少量，檢查標註品質
  python analysis/label_t2_v5.py submit <結果資料夾>            # 全部送 Message Batches（半價）
  python analysis/label_t2_v5.py fetch  <結果資料夾>            # 取回結果 → <結果資料夾>/t2_labels_v2.jsonl
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

import anthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

MODEL = "claude-opus-5-5"
SIM_MODEL = "claude-opus-5-5"   # 被標註的模擬輸出所在子資料夾
EFFORT = "low"
CODEBOOK_VERSION = "t2-v2-20261203"   # v2：分開「明確持平」與「未預測」，加入預測期間（依 1203 研究進度 P26、P28）

SYSTEM = """你是行為財務研究的標註員。你會讀到一段台灣散戶投資人寫的第一人稱內心獨白（由研究中的模擬投資人產生）。
請判斷這段獨白有沒有對「未來股價走勢」做出預測，以及預測的方向與期間。對象以他持有的那檔股票為主；若只談大盤，就以大盤為準。

標籤定義：
- 看漲：預測會上漲、反彈、續漲、止跌回升，或認為接下來較可能往上。
- 看跌：預測會下跌、續跌、回檔、修正，或認為接下來較可能往下。
- 明確持平：明確預測近期大致不會有方向性變動，例如「應該會在區間內整理」「短期大概不太會動」。
- 未預測：沒有做出走勢預測；包括明說不猜方向、無法預測，只談波動或不確定性，或漲跌兩種可能並陳而沒有偏向任何一方。

預測期間（horizon）：
- 下一交易日：明天、週一、下次開盤、夜盤反映到開盤等。
- 數日至數週：這幾天、下週、短線、近期。
- 數月以上：今年、未來幾個月、長期。
- 未說明：有預測但沒有可辨識的期間；未預測時也填這項。

判斷原則：
1. 只看「對未來走勢的預測」，不看今天的情緒、帳上賺賠或打算買賣。「我很擔心」「我決定減碼」本身不等於看跌。
2. 單純描述已經發生的漲跌（「今天跌了 3%」）不算預測。
3. 只談長期基本面或長期看好、沒有對股價走勢做預測，標「未預測」，並把 long_term_positive 設為 true；若明確預測未來幾個月以上會上漲，才標看漲（期間：數月以上）。
4. 若同時出現多個預測，以期間最近且最明確的一個為準；方向互相矛盾而分不出主次，標「未預測」。
5. strength：看漲或看跌時，1＝語氣保留（可能、或許），2＝明確（應該會、預期會）；明確持平與未預測填 0。
6. evidence：從原文逐字摘錄最能支持判斷的一句（40 字以內）；沒有相關句子時填空字串。"""

SCHEMA = {
    "type": "object",
    "properties": {
        "label": {"type": "string", "enum": ["看漲", "看跌", "明確持平", "未預測"]},
        "horizon": {"type": "string", "enum": ["下一交易日", "數日至數週", "數月以上", "未說明"]},
        "strength": {"type": "integer", "enum": [0, 1, 2]},
        "long_term_positive": {"type": "boolean"},
        "evidence": {"type": "string"},
    },
    "required": ["label", "horizon", "strength", "long_term_positive", "evidence"],
    "additionalProperties": False,
}


def items(run: Path):
    for mk in ("bear", "bull"):
        for f in sorted((run / SIM_MODEL / mk).glob("*.jsonl")):
            for l in f.open(encoding="utf-8"):
                r = json.loads(l)
                yield f"{mk}__{r['agent_id']}__{r['date']}", r["output"]["monologue"] or ""


def params(text: str) -> dict:
    return dict(model=MODEL, max_tokens=4000, system=SYSTEM,
                output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
                messages=[{"role": "user", "content": f"<獨白>\n{text}\n</獨白>"}])


def parse_msg(msg) -> dict:
    if msg.stop_reason == "refusal":
        return {"error": "refusal"}
    text = next((b.text for b in msg.content if b.type == "text"), "")
    try:
        out = json.loads(text)
    except json.JSONDecodeError:
        return {"error": f"bad_json stop={msg.stop_reason}"}
    out["input_tokens"], out["output_tokens"] = msg.usage.input_tokens, msg.usage.output_tokens
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["pilot", "submit", "fetch"])
    ap.add_argument("run", type=Path)
    ap.add_argument("--n", type=int, default=12)
    a = ap.parse_args()
    run = a.run.resolve()
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")   # 與實驗程式相同，從專案 .env 讀 ANTHROPIC_API_KEY
    client = anthropic.Anthropic(max_retries=5)
    state = run / "t2_batch_v2.json"

    if a.cmd == "pilot":
        data = list(items(run))
        random.Random(7).shuffle(data)
        for cid, text in data[:a.n]:
            out = parse_msg(client.messages.create(**params(text)))
            print(f"\n=== {cid}\n{text}\n→ {json.dumps(out, ensure_ascii=False)}")
        return

    if a.cmd == "submit":
        if state.exists():
            sys.exit(f"已送出過：{state.read_text(encoding='utf-8')}；要重送請先刪除這個檔")
        reqs = [Request(custom_id=cid.encode("ascii", "ignore").decode()[:64], params=MessageCreateParamsNonStreaming(**params(t)))
                for cid, t in items(run)]
        assert len({r["custom_id"] for r in reqs}) == len(reqs), "custom_id 重複"
        b = client.messages.batches.create(requests=reqs)
        state.write_text(json.dumps({"batch_id": b.id, "n": len(reqs), "model": MODEL, "effort": EFFORT,
                                     "codebook": CODEBOOK_VERSION}, ensure_ascii=False), encoding="utf-8")
        print(f"已送出 {len(reqs)} 筆，batch {b.id}")
        return

    meta = json.loads(state.read_text(encoding="utf-8"))
    b = client.messages.batches.retrieve(meta["batch_id"])
    if b.processing_status != "ended":
        sys.exit(f"尚未完成：{b.processing_status}，{b.request_counts}")
    rows, bad = [], 0
    for res in client.messages.batches.results(meta["batch_id"]):
        if res.result.type == "succeeded":
            out = parse_msg(res.result.message)
        else:
            out = {"error": res.result.type}
        bad += "error" in out
        mk, aid, d = res.custom_id.split("__")
        rows.append({"market": mk, "agent_id": aid, "date": d, **out, "model": MODEL, "effort": EFFORT,
                     "codebook": CODEBOOK_VERSION})
    rows.sort(key=lambda r: (r["market"], r["agent_id"], r["date"]))
    (run / "t2_labels_v2.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    usd = sum(r.get("input_tokens", 0) * 4 + r.get("output_tokens", 0) * 20 for r in rows) / 1e6 / 2
    print(f"取回 {len(rows)} 筆，錯誤 {bad} 筆，費用約 US${usd:.2f}（批次半價）→ {run / 't2_labels_v2.jsonl'}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
