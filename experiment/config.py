"""實驗參數。換客群只要改 TARGET_GROUP（README 第十一節）。"""

# ---------- 客群 ----------
AGE_GROUPS = {
    "young_adult":    ["lin_yijun", "chen_jianhong", "huang_shumei"],  # Demo 先用 3 個，wang_zhiwei / zhang_yating 備用
    "fresh_graduate": [],   # 22–28 歲，之後新增
    "middle_aged":    [],   # 42–55 歲，之後新增
    "senior":         [],   # 55–65 歲，之後新增
    "elderly":        [],   # 65 歲以上，之後新增
}

# 只改這一行就換客群
TARGET_GROUP = "young_adult"

# ---------- 期間與重跑 ----------
START_DATE = "2024-07-17"
END_DATE = "2024-08-29"      # 30 個交易日（7/24、7/25 颱風休市）
ROUNDS = 10

# ---------- 模型 ----------
MODEL = "claude-sonnet-4-6"  # README 指定；要換模型改這裡
MAX_TOKENS = 500             # 自述 + 決策格式夠用
# 換成 OpenAI 模型：MODEL 改成 OpenAI 的模型名稱（例如 gpt-...），或執行時加 --model；key 放 .env 的 OPENAI_API_KEY
OPENAI_MAX_OUTPUT_TOKENS = 4000  # 推理型模型的思考 token 也算在內，所以比 500 大
# Claude Sonnet 4.6 那組沒有開延伸思考；為了可比，OpenAI 推理強度設最低。None = 用模型預設
OPENAI_REASONING_EFFORT = "none"
OPENAI_COMPARABLE_MODEL = "gpt-5.4"  # 與 claude-sonnet-4-6 同期、同價位（US$2.50 / $15 per MTok）
MAX_RETRIES = 5              # SDK 自動重試 429 / 5xx / 連線錯誤
CONCURRENCY = 4              # 同時跑幾個 (round, 角色)；同一條序列內的天數一定依序

# ---------- 記憶 ----------
MEMORY_LIMIT = 10            # 近 10 個交易日的事件 + 交易紀錄

# ---------- 交易成本（README 第九節）----------
FEE_RATE = 0.001425          # 手續費
FEE_MIN = 20                 # 手續費最低 20 元
# 證交稅（賣出）：README 寫 0.3%；實際 ETF 為 0.1%。
# 預設依實際稅率；若要完全照 README，把 0050 / 00878 改成 0.003。
TAX_RATE = {
    "2330": 0.003,
    "2454": 0.003,
    "0050": 0.001,
    "00878": 0.001,
    # 實驗 5 新增標的
    "0056": 0.001,
    "2317": 0.003,
    "2882": 0.003,
}


def target_agents() -> list[str]:
    agents = AGE_GROUPS[TARGET_GROUP]
    if not agents:
        raise ValueError(f"客群 {TARGET_GROUP} 尚未設定角色")
    return agents
