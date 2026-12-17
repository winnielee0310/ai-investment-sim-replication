"""v2 實驗參數（test_4.md 第三節：每日心態紀錄＋有／無記憶）。"""

START_DATE = "2024-07-17"
END_DATE = "2024-11-28"          # 90 個交易日（135 個日曆日）；最後一筆指令以 11/29 開盤成交
# 少量測試（results/v2_pilot_20261121_162754）用的是 END_DATE 2024-08-09、ROUNDS 2、effort xhigh
AGENTS = ["lin_yijun", "chen_jianhong", "huang_shumei"]
GROUPS = ["memory", "nomemory"]  # 有記憶／無記憶
ROUNDS = 1                       # 先跑 1 回合，看變異再決定正式回合數
MEMORY_DAYS = 10                 # 前 10 個日曆日（不含今天）的事件卡、交易紀錄、心理摘要

MONOLOGUE_CHARS = (200, 300)     # 內心獨白字數
SUMMARY_CHARS = (100, 150)       # 心理摘要字數

# 受試模型與推理設定（同名推理等級不代表相同算力）
MODELS = {
    "claude-opus-5-5": {"provider": "anthropic", "effort": "medium", "max_tokens": 32000},
    "gpt-6.2-sol": {"provider": "openai", "effort": "medium", "max_tokens": 32000},
}
PRICE_PER_MTOK = {"claude-opus-5-5": (4.0, 20.0), "gpt-6.2-sol": (2.0, 10.0)}
MAX_RETRIES = 5
CONCURRENCY = 8

HOLIDAY_REASON = {"2024-07-24": "凱米颱風", "2024-07-25": "凱米颱風", "2024-09-17": "中秋節",
                  "2024-10-02": "山陀兒颱風", "2024-10-03": "山陀兒颱風", "2024-10-10": "國慶日",
                  "2024-10-31": "康芮颱風"}
