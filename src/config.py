# src/config.py
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class RiskConfig:
    """
    風控/部位管理
    """
    initial_capital: float = 1_000_000.0

    # 成本
    commission_rate: float = 0.001   # 0.1% per trade
    slippage_rate: float = 0.0005    # 0.05% per trade

    # Sizing mode:
    # - "all_in": 單一標的買滿
    # - "risk": 依 stop distance 與 risk_per_trade 計算股數
    position_sizing: str = "risk"  # "all_in" or "risk"
    risk_per_trade: float = 0.01   # 每筆交易最大風險 1% 資金

    # Stop/TP
    enable_stop: bool = True
    enable_take_profit: bool = True
    enable_trailing: bool = False

    # stop/tp 型態
    # - "atr": 使用 ATR 倍數
    # - "pct": 使用固定百分比
    stop_type: str = "atr"         # "atr" or "pct"
    take_profit_type: str = "atr"  # "atr" or "pct"

    # ATR 參數（也可讓 WF 選參）
    atr_period: int = 14
    stop_atr_mult: float = 2.0
    take_profit_atr_mult: float = 3.0
    trailing_atr_mult: float = 2.5

    # PCT 參數（若 type="pct"）
    stop_pct: float = 0.05
    take_profit_pct: float = 0.10

    # 進出場執行價格
    # - "close": 當日收盤
    # - "next_open": 隔日開盤（較保守）
    execution_price: str = "next_open"  # "close" or "next_open"


@dataclass
class WalkForwardConfig:
    enable: bool = True
    train_days: int = 756
    test_days: int = 252
    step_days: int = 252

    # WF 選參目標
    selection_metric: str = "calmar"  # "sharpe" | "cagr" | "calmar" | "alpha"

    # 參數 grid（WF 注入 strategy / risk）
    param_grid: Dict[str, List] = field(default_factory=lambda: {
        "MA_FAST": [10, 20, 30],
        "MA_SLOW": [60, 120, 200],
        "RSI_N": [7, 14],
        "RSI_OS": [25, 30],
        "STOP_ATR": [1.5, 2.0, 2.5],
        "TP_ATR": [2.5, 3.0, 4.0],
    })


@dataclass
class BacktestConfig:
    # ---- Data ----
    start: str = "2015-01-01"
    end: Optional[str] = None

    # ---- OOS Split fallback ----
    oos_ratio: float = 0.3

    # ---- Benchmark ----
    tw_benchmark: str = "^TWII"
    us_benchmark: str = "^GSPC"

    # ---- Strategy template ----
    factor_lines: List[str] = field(default_factory=lambda: [
        "SMA_F = MA(Close, {MA_FAST})",
        "SMA_S = MA(Close, {MA_SLOW})",
        "RSI_X = RSI(Close, {RSI_N})",
        "ATR_X = ATR(High, Low, Close, {ATR_N})",
    ])
    entry_expr: str = "(Close > SMA_S) AND CROSSUP(Close, SMA_F) AND (RSI_X < {RSI_OS})"
    exit_expr: str = "CROSSDOWN(Close, SMA_F)"

    template_params: Dict[str, object] = field(default_factory=lambda: {
        "MA_FAST": 20,
        "MA_SLOW": 120,
        "RSI_N": 14,
        "RSI_OS": 30,
        "ATR_N": 14,
    })

    # ---- Risk / WF ----
    risk: RiskConfig = field(default_factory=RiskConfig)
    wf: WalkForwardConfig = field(default_factory=WalkForwardConfig)

    # ---- Batch ----
    tickers: List[str] = field(default_factory=lambda: ["2330.TW", "AAPL"])

    # ---- Report ----
    report_title_prefix: str = "Quant Backtest Dashboard (Advanced)"
