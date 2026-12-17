# 研究重現資料包

**人心有跡，機心可循？——生成式人工智慧投資代理人之決策穩定性與行為財務理論符合性分析**

本資料包收錄書面研究報告所用的模擬程式、輸入資料、模擬原始紀錄、分析程式與資料表，供審查時核對數字或重跑。

## 目錄

| 資料夾 | 內容 |
| :---- | :---- |
| `experiment/` | 模擬主程式：`run_v2.py`（RQ1）、`run_v5.py`（RQ2、RQ3、敏感性測試、實驗六） |
| `engine/` | prompt 組裝與記憶（`prompt_builder.py`）、帳本與交易規則（`ledger.py`）、模型呼叫（`agent.py`） |
| `agents/` | RQ1 的 3 位青壯年角色設定 |
| `人物設定/` | RQ2、RQ3 的 25 份人物稿（`人物設定/01–05_*.md`）；實驗六移除資金目標的版本（`實驗6_無資金目標/`） |
| `data/v5/` | RQ2、RQ3 的股價、除息（臺灣證券交易所）與每日事件卡 |
| `data/events_daily/`、`data/prices/` | RQ1 的事件卡與股價 |
| `scripts/` | 股價下載、事件卡建立、報告圖表 |
| `analysis/` | 稽核、指標計算、文字標註、統計檢定、資料表 |
| `results/` | 每次模擬的原始紀錄（每行一天，含完整 prompt 與模型原始輸出）與分析輸出 |
| `tables/` | 人物表（25 列）、每日資料表（2,250 列） |
| `figures/` | 報告圖 1–3 |

## 報告與資料的對應

| 報告 | 結果資料夾 | 分析程式 |
| :---- | :---- | :---- |
| RQ1 穩定性（3 人 × 10 回合 × 90 交易日） | `results/v2_90d-r1_20261125_112707` | `analysis/audit_v2.py`、`analysis/analyze_v2.py` |
| RQ2、RQ3 正式實驗（25 人 × 牛熊市 × 30 交易日） | `results/v5_run_20261130_102007` | `analysis/audit_v5.py`、`analyze_v5.py`、`build_tables_v5.py` |
| RQ3 T2 外推預期（獨白盲標、人工抽查、第二模型交叉標註） | 同上（`t2_*` 檔案） | `analysis/label_t2_v5.py`、`analyze_t2_v5.py` |
| RQ3 T3 與買賣理由（盲標與人工核對） | 同上（`reasons_*` 檔案） | `analysis/label_reasons_v5.py` |
| 3.5 敏感性測試（刪除每日提示句） | `results/v5_nogoal_20261130_113625` | `analysis/compare_nogoal_v5.py` |
| 3.6 實驗六（人物稿移除資金目標） | 第一輪 `results/v5_exp6_20261203_210805`，對照組為敏感性測試資料夾<br>第二輪 `results/v5_exp6rep_20261203_212351`，對照組 `results/v5_exp6rep_ctrl_20261203_212349` | `analysis/compare_exp6.py`；預先登錄內容見 `實驗6_預先登錄.md` |
| 圖 1–3 | — | `scripts/make_report_figures.py` |

各結果資料夾的 `manifest.json` 記錄模型、期間、角色、條件與資料指紋。

## 重現步驟

需要 Python 3.10 以上（開發時用 3.13）。

```sh
pip install -r requirements.txt

# 1. 離線測試：不呼叫 API、不需要金鑰，檢查整個流程能跑完
python experiment/run_v5.py --mock
python analysis/audit_v5.py results/v5_mock_<時間>

# 2. 重算報告數字：直接讀 results/ 內的原始紀錄，不呼叫 API
python analysis/audit_v5.py   results/v5_run_20261130_102007
python analysis/analyze_v5.py results/v5_run_20261130_102007
python analysis/analyze_t2_v5.py analyze results/v5_run_20261130_102007
python analysis/label_reasons_v5.py analyze results/v5_run_20261130_102007
python analysis/compare_nogoal_v5.py results/v5_run_20261130_102007 results/v5_nogoal_20261130_113625
python analysis/compare_exp6.py results/v5_nogoal_20261130_113625 results/v5_exp6_20261203_210805
python analysis/compare_exp6.py results/v5_exp6rep_ctrl_20261203_212349 results/v5_exp6rep_20261203_212351
python analysis/audit_v2.py   results/v2_90d-r1_20261125_112707
python analysis/analyze_v2.py results/v2_90d-r1_20261125_112707
python scripts/make_report_figures.py

# 3. 重新模擬：需要 Anthropic API 金鑰（複製 .env.example 為 .env 並填入）
python experiment/run_v5.py              # 正式實驗
python experiment/run_v5.py --variant nogoal --persona-dir 人物設定/實驗6_無資金目標 --agents hsu_tinghsuan tseng_huiling fang_meichen lo_kuanting   # 實驗六
python experiment/run_v2.py              # RQ1
```

程式呼叫付費 API 前會先印出呼叫次數與粗估費用並詢問確認。原研究的實際花費：正式實驗 US$87.91、敏感性測試 US$17.54、實驗六 US$41.59、文字標註與人物欄位提取約 US$26。模擬使用 Claude Opus 5.5（推理強度 medium）；同一模型重跑的結果不會逐字相同，RQ1 衡量的正是這種變異。

Windows 終端機若出現中文亂碼，先設定 `PYTHONUTF8=1`。

## 資料使用說明

- **股價與除息**：臺灣證券交易所公開資料，為當時實際成交價（未還原）。
- **事件卡**：新聞取自 NewsTrends 新聞快照，該快照限計畫內部使用，**新聞原文不納入本資料包**。事件卡只保留模型撰寫的摘要（60–110 字）、正負面與強度標註，以及原始新聞的來源與連結（`source_ref`）。`scripts/extract_news_v5.py` 需要原始快照才能執行，審查時請直接使用 `data/v5/events_daily/` 內已建立的事件卡。
- **模擬紀錄**：`results/` 內的獨白、決策與理由均為 AI 代理人生成的模擬資料，不是真實投資人的資料；人物稿中的人名皆為虛構。
- **先導實驗**：`results/demo*`、`comparison*`、`mock_*`、`smoke_*`、`v2_pilot*`，以及根目錄的實驗 1–3 與實驗 4 少量測試報告，為研究設計階段的先導實驗，未列入書面報告的正式結果，保留供參考。
