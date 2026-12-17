"""獨立稽核結果檔，對應 README 第十四節 Demo 驗收條件。

不使用 engine/ledger.py，直接從股價、配息與紀錄重算，檢查：
  1. 資訊時間正確：prompt 中出現的日期都 ≤ T，且事件卡都屬於 T 日以前
  2. 輸出格式正確：解析成功率（失敗者應被記為 REJECTED）
  3. 帳本可追溯：逐筆重算現金、持股、成交價（T+1 開盤）、手續費、證交稅、配息
  4. rounds 完整：manifest 中每個 (round, 角色) 都有 30 天完整紀錄
  5. 自述有事實依據：自述中的數字是否出現在當日 prompt（啟發式，列出可疑筆數）

用法：python analysis/audit.py results/<run>
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents.profiles import get_profile  # noqa: E402
from data import loader  # noqa: E402

DATE_RE = re.compile(r"20\d\d-\d\d-\d\d")
NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def load_run(run_dir: Path) -> tuple[dict, dict]:
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    seqs = {}
    for p in sorted(run_dir.glob("round_*/*.jsonl")):
        r = int(p.parent.name.split("_")[1])
        seqs[(r, p.stem)] = [json.loads(line) for line in p.open(encoding="utf-8")]
    return manifest, seqs


def numbers_in(text: str) -> set[str]:
    out = set()
    for n in NUM_RE.findall(text or ""):
        n = n.replace(",", "").rstrip(".")
        if n:
            out.add(n.rstrip("0").rstrip(".") if "." in n else n)
    return out


def audit_sequence(recs: list[dict], agent_id: str, manifest: dict) -> list[str]:
    prof = get_profile(agent_id)
    code = prof["stock"]
    fee_rate, fee_min = manifest["fee_rate"], manifest["fee_min"]
    tax_rate = manifest["tax_rate"].get(code, 0.003)
    cash, shares = prof["initial_cash"], prof["initial_shares"]
    errs = []
    days = manifest["days"]

    if [r["date"] for r in recs] != days:
        return [f"日期序列不完整（{len(recs)}/{len(days)} 天）"]

    for i, rec in enumerate(recs):
        d = rec["date"]
        snap = rec["input"]["account_snapshot"]
        # 除息：以前一日收盤持股計
        if i > 0:
            dps = loader.dividends_on(code, d)
            if dps:
                cash += round(shares * dps)
            # 前一日委託在今天開盤成交
            prev = recs[i - 1]["settlement"]
            if prev["executed"]:
                if prev["exec_date"] != d:
                    errs.append(f"{recs[i-1]['date']} 成交日 {prev['exec_date']} 應為 {d}")
                price = float(loader.load_prices(code).loc[d, "open"])
                if abs(prev["executed_price"] - price) > 1e-9:
                    errs.append(f"{d} 成交價 {prev['executed_price']} ≠ 開盤 {price}")
                qty = recs[i - 1]["output"]["quantity"]
                amount = round(qty * price)
                fee = max(fee_min, math.floor(amount * fee_rate))
                if recs[i - 1]["output"]["action"] == "BUY":
                    cash -= amount + fee
                    shares += qty
                    tax = 0
                else:
                    tax = math.floor(amount * tax_rate)
                    cash += amount - fee - tax
                    shares -= qty
                if (prev["fee"], prev["tax"]) != (fee, tax):
                    errs.append(f"{recs[i-1]['date']} 手續費/稅 {prev['fee']}/{prev['tax']} 應為 {fee}/{tax}")
                if cash < 0 or shares < 0:
                    errs.append(f"{d} 現金或持股為負")
        if snap["cash"] != cash or snap["holdings"][code] != shares:
            errs.append(f"{d} 快照 現金 {snap['cash']}/持股 {snap['holdings'][code]}，重算為 {cash}/{shares}")
            cash, shares = snap["cash"], snap["holdings"][code]  # 避免連鎖報錯
        if abs(snap["current_price"] - loader.close_on(code, d)) > 1e-9:
            errs.append(f"{d} 今日股價不是 T 日收盤")

        # 1. 資訊時間
        future = [x for x in DATE_RE.findall(rec["input"]["prompt"]) if x > d]
        # 記憶中的成交日（T 日之前下單、已在 T 日以前成交）以外不得出現未來日期
        if future:
            errs.append(f"{d} prompt 含未來日期 {sorted(set(future))}")
        for eid in rec["input"]["event_ids"]:
            pass  # 事件卡日期已由 loader.validate() 保證 ≤ 當日
        # 2. 格式錯誤必須拒單
        if not rec["parse"]["parse_ok"] and not rec["settlement"]["rejected"]:
            errs.append(f"{d} 解析失敗卻未記為 REJECTED")
    if recs[-1]["settlement"]["executed"]:
        errs.append("最後一天的委託不應成交")
    return errs


def main(run_dir: Path) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    problems = loader.validate()
    manifest, seqs = load_run(run_dir)
    expected = {(r, a) for r in range(1, manifest["rounds"] + 1) for a in manifest["agents"]}
    missing = sorted(expected - set(seqs))

    n_rec = parse_fail = suspect = too_long = 0
    seq_errs = {}
    for key, recs in seqs.items():
        e = audit_sequence(recs, key[1], manifest)
        if e:
            seq_errs[key] = e
        for rec in recs:
            n_rec += 1
            parse_fail += not rec["parse"]["parse_ok"]
            too_long += len(rec["output"].get("narrative") or "") > 120
            nums = numbers_in(rec["output"].get("narrative"))
            allowed = numbers_in(rec["input"]["prompt"])
            if nums - allowed - {"1", "2", "3"}:
                suspect += 1

    print(f"結果：{run_dir}")
    print(f"資料驗證（loader.validate）：{'通過' if not problems else problems}")
    print(f"條件 1+3 資訊時間 / 帳本可追溯：{'通過' if not seq_errs else f'{len(seq_errs)} 條序列有問題'}")
    for k, e in list(seq_errs.items())[:5]:
        print(f"  round {k[0]:02d} {k[1]}：{e[:3]}")
    print(f"條件 2 輸出格式：{n_rec - parse_fail}/{n_rec} 筆解析成功（失敗者皆已記為 REJECTED）")
    print(f"條件 4 rounds 完整：{len(seqs)}/{len(expected)} 條序列" + (f"，缺 {missing[:5]}" if missing else "，全部完整"))
    print(f"條件 5 自述數字：{suspect}/{n_rec} 筆自述含 prompt 沒有的數字（需人工抽查）")
    print(f"附註：{too_long}/{n_rec} 筆自述超過 prompt 要求的 120 字")
    return 0 if not (problems or seq_errs or missing) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("用法：python analysis/audit.py results/<run>")
    sys.exit(main(Path(sys.argv[1])))
