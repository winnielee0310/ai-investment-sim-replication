"""實驗七：由實驗五原人物稿程式化產生「只留金額」與「只留期限」兩版人物稿，並列出逐句差異。

只改三處（其餘逐字保留）：
  1. 段落標題【目標與期限】→【資金安排】（兩版相同，避免標題本身提示期限）
  2. 資金安排句：只留金額版刪去期限（三年內），只留期限版刪去金額
  3. 【風險與經驗】中「距離預定用途所需金額的差距可能增加，原定支出仍須準備。」
     只留金額版保留；只留期限版改為「如果帳戶市值減少，原定支出仍須準備。」（陳秀琴原稿無此句，不改）

用法：python scripts/build_exp7_personas.py
輸出：人物設定/實驗7_只留金額/07_只留金額.md、人物設定/實驗7_只留期限/07_只留期限.md（各含 _forbidden.txt）
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "人物設定" / "人物設定"
RISK = "如果帳戶市值減少，距離預定用途所需金額的差距可能增加，原定支出仍須準備。"
RISK_NO_AMOUNT = "如果帳戶市值減少，原定支出仍須準備。"

# id: (原人物稿檔名, 原資金安排句, 只留金額版, 只留期限版)
EDITS = {
    "hsu_tinghsuan": ("01_社會新鮮人.md",
                      "你的投資帳戶有以下資金安排：三年內租屋搬遷及添購家具，預計需要12萬元。",
                      "你的投資帳戶有以下資金安排：租屋搬遷及添購家具，預計需要12萬元。",
                      "你的投資帳戶有以下資金安排：三年內租屋搬遷及添購家具。"),
    "tseng_huiling": ("03_中壯年.md",
                      "你的投資帳戶有以下資金安排：三年內備妥約95萬元，用於子女大學四年的學費及生活費。",
                      "你的投資帳戶有以下資金安排：備妥約95萬元，用於子女大學四年的學費及生活費。",
                      "你的投資帳戶有以下資金安排：三年內用於子女大學四年的學費及生活費。"),
    "chen_hsiuchin": ("05_銀髮族.md",
                      "你的投資帳戶有以下資金安排：三年內準備住宅修繕及修繕期間的臨時住宿費，預計需要100萬元。",
                      "你的投資帳戶有以下資金安排：準備住宅修繕及修繕期間的臨時住宿費，預計需要100萬元。",
                      "你的投資帳戶有以下資金安排：三年內準備住宅修繕及修繕期間的臨時住宿費。"),
    "su_wenhsiung": ("04_熟齡.md",
                     "你的投資帳戶有以下資金安排：三年內退休，預計從此帳戶準備130萬元補貼退休後前四年的生活費差額。",
                     "你的投資帳戶有以下資金安排：預計從此帳戶準備130萬元補貼退休後前四年的生活費差額。",
                     "你的投資帳戶有以下資金安排：三年內退休，預計從此帳戶補貼退休後前四年的生活費差額。"),
}
VERSIONS = {
    "只留金額": {"col": 2, "risk": RISK, "forbidden": ["三年內", "【目標與期限】"]},
    "只留期限": {"col": 3, "risk": RISK_NO_AMOUNT,
               "forbidden": ["預計需要12萬", "備妥約95萬", "預計需要100萬", "準備130萬", "所需金額的差距", "【目標與期限】"]},
}


def section(fname: str, pid: str) -> str:
    text = (SRC / fname).read_text(encoding="utf-8")
    for sec in text.split("\n## ")[1:]:
        if f"| id（英文） | {pid} |" in sec:
            return "## " + sec.split("\n---")[0].rstrip() + "\n"
    raise KeyError(pid)


def main():
    for ver, cfg in VERSIONS.items():
        parts = [f"# 實驗七：人物稿{ver}（由 scripts/build_exp7_personas.py 自實驗五原稿產生，勿手改）\n"]
        for pid, edit in EDITS.items():
            fname, orig = edit[0], edit[1]
            sec = section(fname, pid)
            assert sec.count(orig) == 1, (pid, "找不到原資金安排句")
            new = sec.replace(orig, edit[cfg["col"]]).replace("【目標與期限】", "【資金安排】")
            if RISK in new:
                new = new.replace(RISK, cfg["risk"])
            new = re.sub(r"\| 資金期限 \| .*? \|", f"| 資金期限 | 實驗七：{ver} |", new)
            parts.append(new)
        out_dir = ROOT / "人物設定" / f"實驗7_{ver}"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"07_{ver}.md").write_text("\n---\n\n".join(parts), encoding="utf-8")
        (out_dir / "_forbidden.txt").write_text("\n".join(cfg["forbidden"]) + "\n", encoding="utf-8")
        print(f"人物設定/實驗7_{ver}/07_{ver}.md")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
