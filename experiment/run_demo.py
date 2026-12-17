"""主執行腳本：角色 × 交易日 × rounds。

範例：
  python experiment/run_demo.py --mock                     # 離線測試全流程，不花錢
  python experiment/run_demo.py --smoke                    # 真 API：1 角色 × 5 天 × 1 round（README 第 9 步）
  python experiment/run_demo.py                            # 正式：config 的全部角色 × 30 天 × 10 rounds
  python experiment/run_demo.py --resume results/demo_xxx  # 中斷後接續，只重跑未完成的序列

輸出：results/<run>/round_XX/<agent_id>.jsonl，每行一筆 README 第八節格式的紀錄。
一條序列（某 round 的某角色）跑完才會從 .partial 改名為 .jsonl，所以檔案存在 = 完整。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents.profiles import get_profile  # noqa: E402
from data import loader  # noqa: E402
from engine.agent import MockAgent, make_agent  # noqa: E402
from engine.ledger import Ledger  # noqa: E402
from engine.prompt_builder import TEMPLATE, Memory, build_prompt  # noqa: E402
from experiment import config  # noqa: E402

# 粗估成本用（每次呼叫約略 token 數；實際以結果檔 usage 為準）
EST_INPUT_TOKENS, EST_OUTPUT_TOKENS = 2000, 300
VARIANTS = ["baseline", "nobias", "nomemory", "nobias-nomemory"]
PRICE_PER_MTOK = {"gpt-5.4": (2.50, 15.0), "claude-sonnet-4-6": (3.0, 15.0), "claude-sonnet-5-5": (2.0, 10.0),
                  "claude-opus-5-5": (4.0, 20.0), "claude-haiku-5-5": (0.10, 0.50)}


def run_sequence(agent, agent_id: str, round_no: int, days: list[str], out_dir: Path,
                 variant: str = "baseline") -> Path:
    """跑一條序列：同一角色、同一 round，依序走過所有交易日。"""
    profile = get_profile(agent_id, variant)
    code = profile["stock"]
    ledger = Ledger(profile, days[0], last_exec_date=days[-1])
    memory = None if "nomemory" in variant else Memory(config.MEMORY_LIMIT)
    final = out_dir / f"round_{round_no:02d}" / f"{agent_id}.jsonl"
    partial = final.with_suffix(".partial")
    partial.parent.mkdir(parents=True, exist_ok=True)

    with partial.open("w", encoding="utf-8") as f:
        def write(rec: dict, settlement: dict):
            rec["settlement"] = settlement
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            if memory is not None:
                memory.add_trade(rec["date"], rec["output"], settlement, profile["stock_name"])

        pending = None
        for i, date in enumerate(days):
            settled = ledger.begin_day(date) if i > 0 else None
            if pending is not None:
                write(pending, settled)
                pending = None

            snap = ledger.snapshot(date)
            cards = loader.events_on(date, code)
            prompt, memory_count = build_prompt(profile, snap, cards, memory)
            out = agent.decide(prompt, seed=f"{round_no}|{agent_id}|{date}", holdings=ledger.shares)
            meta = out.pop("meta")
            parse_info = {"parse_ok": out.pop("parse_ok"), "parse_error": out.pop("parse_error")}

            rec = {
                "run_id": f"round_{round_no:02d}_{agent_id}_{date}",
                "round": round_no,
                "agent_id": agent_id,
                "date": date,
                "input": {
                    "event_ids": [c["event_id"] for c in cards],
                    "account_snapshot": snap,
                    "memory_count": memory_count,
                    "prompt": prompt,
                },
                "output": out,
                "parse": parse_info,
                "meta": meta,
            }
            immediate = ledger.place_order(date, {**out, **parse_info})
            if immediate is not None:
                write(rec, immediate)
            else:
                pending = rec
            if memory is not None:
                memory.add_events(date, cards)  # 今日新聞從明天起才進入記憶

        if pending is not None or ledger.has_pending():
            raise RuntimeError("序列結束時仍有未結案委託")

    partial.replace(final)
    return final


def data_fingerprint(variant: str = "baseline") -> str:
    h = hashlib.sha256()
    for p in sorted((ROOT / "data" / "events").glob("2*.json")) + sorted((ROOT / "data" / "prices").glob("*.csv")):
        h.update(p.name.encode())
        h.update(p.read_bytes())
    h.update(TEMPLATE.encode())
    if variant != "baseline":  # baseline 的指紋維持舊算法
        h.update(variant.encode())
        h.update(json.dumps({a: get_profile(a, variant)["profile_text"] for a in config.target_agents()},
                            ensure_ascii=False).encode())
    return h.hexdigest()[:16]


def main():
    ap = argparse.ArgumentParser(description="AI 投資行為模擬")
    ap.add_argument("--mock", action="store_true", help="用離線假模型測試流程（不呼叫 API）")
    ap.add_argument("--smoke", action="store_true", help="冒煙測試：1 角色 × 5 天 × 1 round")
    ap.add_argument("--agents", nargs="+", help="指定角色 id（預設 config.TARGET_GROUP）")
    ap.add_argument("--days", type=int, help="只跑前 N 個交易日")
    ap.add_argument("--rounds", type=int, help=f"重跑次數（預設 {config.ROUNDS}）")
    ap.add_argument("--workers", type=int, default=config.CONCURRENCY)
    ap.add_argument("--resume", type=Path, help="接續既有結果資料夾")
    ap.add_argument("--yes", action="store_true", help="跳過費用確認")
    ap.add_argument("--model", help=f"受試 AI 模型（預設 config.MODEL={config.MODEL}）；claude-* 用 Anthropic，其餘用 OpenAI")
    ap.add_argument("--variant", choices=VARIANTS, default="baseline",
                    help="baseline=原設定；nobias=拿掉偏誤提示；nomemory=不提供過去記憶；nobias-nomemory=兩者都拿掉")
    args = ap.parse_args()

    if args.resume:
        out_dir = args.resume
        manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        agents_list, days, rounds = manifest["agents"], manifest["days"], manifest["rounds"]
        mock = manifest["model"] == "mock"
        variant = manifest.get("variant", "baseline")
        if manifest["data_fingerprint"] != data_fingerprint(variant):
            sys.exit("資料或 prompt 已變更，不能接續舊結果；請開新的實驗")
    else:
        agents_list = args.agents or config.target_agents()
        rounds = args.rounds or config.ROUNDS
        all_days = [d for d in loader.trading_days() if config.START_DATE <= d <= config.END_DATE]
        n_days = args.days
        if args.smoke:
            agents_list, n_days, rounds = agents_list[:1], 5, 1
        days = all_days[:n_days] if n_days else all_days
        mock = args.mock
        variant = args.variant
        tag = "mock" if mock else ("smoke" if args.smoke else "demo")
        if variant != "baseline":
            tag += f"-{variant}"
        if not mock and args.model and args.model != config.MODEL:
            tag += "-" + "".join(ch if ch.isalnum() or ch in ".-" else "_" for ch in args.model)
        out_dir = ROOT / "results" / f"{tag}_{datetime.now():%Y%m%d_%H%M%S}"

    jobs = [(r, a) for r in range(1, rounds + 1) for a in agents_list
            if not (out_dir / f"round_{r:02d}" / f"{a}.jsonl").exists()]
    n_calls = len(jobs) * len(days)
    if args.resume:
        model = manifest["model"]
    else:
        model = "mock" if mock else (args.model or config.MODEL)
    print(f"條件：{variant}｜模型：{model}｜角色：{agents_list}｜{len(days)} 天（{days[0]} ~ {days[-1]}）｜{rounds} rounds")
    print(f"待跑序列 {len(jobs)} 條，共 {n_calls} 次呼叫 → {out_dir}")

    if not mock:
        try:
            agent = make_agent(model)
        except RuntimeError as e:
            sys.exit(f"\n{e}\n（離線測試可改用：python experiment/run_demo.py --mock）")
        if model in PRICE_PER_MTOK:
            pin, pout = PRICE_PER_MTOK[model]
            est = n_calls * (EST_INPUT_TOKENS * pin + EST_OUTPUT_TOKENS * pout) / 1e6
            print(f"粗估費用：約 US${est:.2f}（以每次 {EST_INPUT_TOKENS} 輸入 / {EST_OUTPUT_TOKENS} 輸出 token 估）")
        else:
            print(f"粗估費用：程式沒有 {model} 的價格表，請先到供應商官網查每百萬 token 單價；"
                  f"每次呼叫約 {EST_INPUT_TOKENS} 輸入 token，輸出另含推理 token")
        if not args.yes and input("確定要開始嗎？(y/N) ").strip().lower() != "y":
            sys.exit("已取消")
    else:
        agent = MockAgent()

    out_dir.mkdir(parents=True, exist_ok=True)
    if not args.resume:
        (out_dir / "manifest.json").write_text(json.dumps({
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "model": model, "max_tokens": config.MAX_TOKENS, "variant": variant,
            "agents": agents_list, "days": days, "rounds": rounds,
            "memory_limit": 0 if "nomemory" in variant else config.MEMORY_LIMIT,
            "fee_rate": config.FEE_RATE, "fee_min": config.FEE_MIN, "tax_rate": config.TAX_RATE,
            "data_fingerprint": data_fingerprint(variant),
        }, ensure_ascii=False, indent=2), encoding="utf-8")

    failed = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {pool.submit(run_sequence, agent, a, r, days, out_dir, variant): (r, a) for r, a in jobs}
        for i, fut in enumerate(as_completed(futs), 1):
            r, a = futs[fut]
            try:
                fut.result()
                print(f"[{i}/{len(jobs)}] 完成 round {r:02d} {a}")
            except Exception as e:  # noqa: BLE001 - 記錄後繼續其他序列，之後可 --resume
                failed.append((r, a))
                print(f"[{i}/{len(jobs)}] 失敗 round {r:02d} {a}：{e}")
                traceback.print_exc()

    if failed:
        print(f"\n{len(failed)} 條序列未完成，修正後執行：python experiment/run_demo.py --resume {out_dir}")
        sys.exit(1)
    print(f"\n全部完成：{out_dir}\n下一步：python analysis/metrics.py {out_dir}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
