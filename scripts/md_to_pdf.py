"""把分析結果 Markdown 轉成 PDF（與實驗五分析結果相同的版面），用 headless Chrome 列印。

用法：python scripts/md_to_pdf.py 實驗6_分析結果_1203.md
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

import markdown

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
CSS = """@page{size:A4;margin:16mm 15mm}
body{font-family:"Noto Sans TC","Microsoft JhengHei",sans-serif;font-size:10.5pt;line-height:1.65;color:#1a1f27}
h1{font-size:19pt;margin:0 0 4px;color:#0f1722}
h2{font-size:13.5pt;border-bottom:2px solid #1d4e89;padding-bottom:3px;margin:20px 0 8px;color:#1d4e89;break-after:avoid}
h3{font-size:11.5pt;margin:14px 0 6px;break-after:avoid}
p{margin:6px 0} hr{border:0;border-top:1px solid #dfe3e9;margin:12px 0}
table{border-collapse:collapse;width:100%;margin:8px 0;font-size:9.5pt;break-inside:avoid}
th,td{border:1px solid #cfd5dd;padding:4px 7px;vertical-align:top}
th{background:#eef2f7;font-weight:600}
blockquote{margin:8px 0;padding:6px 12px;border-left:4px solid #eda100;background:#fdf6e7;color:#4a3a10}
code{font-family:Consolas,monospace;font-size:9pt;background:#f2f4f7;padding:0 3px}
ul,ol{margin:6px 0;padding-left:1.5em} li{margin:3px 0}
strong{color:#0f1722}"""


def main(src: Path):
    body = markdown.markdown(src.read_text(encoding="utf-8"), extensions=["tables"])
    html = f'<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><title>{src.stem}</title><style>{CSS}</style></head><body>{body}</body></html>'
    with tempfile.TemporaryDirectory() as tmp:
        h = Path(tmp) / "page.html"
        h.write_text(html, encoding="utf-8")
        out = src.with_suffix(".pdf")
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={Path(tmp) / 'chr'}",
                        "--no-pdf-header-footer", f"--print-to-pdf={out}", h.as_uri()], check=True, capture_output=True)
    from pypdf import PdfReader
    print(f"{out.name}（{len(PdfReader(str(out)).pages)} 頁）")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(Path(sys.argv[1]).resolve())
