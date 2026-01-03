# src/strategy.py
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd


# ---------------- Indicators ----------------
def MA(series: pd.Series, n: int) -> pd.Series:
    n = int(n)
    return series.rolling(n, min_periods=n).mean()


def EMA(series: pd.Series, n: int) -> pd.Series:
    n = int(n)
    return series.ewm(span=n, adjust=False, min_periods=n).mean()


def RSI(series: pd.Series, n: int = 14) -> pd.Series:
    n = int(n)
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    avg_loss = loss.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = avg_gain / (avg_loss.replace(0, np.nan))
    rsi = 100 - (100 / (1 + rs))
    return rsi.fillna(50.0)


def ATR(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 14) -> pd.Series:
    n = int(n)
    prev_close = close.shift(1)
    tr1 = (high - low).abs()
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    return atr


def CROSSUP(a: pd.Series, b: pd.Series) -> pd.Series:
    return (a > b) & (a.shift(1) <= b.shift(1))


def CROSSDOWN(a: pd.Series, b: pd.Series) -> pd.Series:
    return (a < b) & (a.shift(1) >= b.shift(1))


FUNC_MAP = {
    "MA": MA,
    "EMA": EMA,
    "RSI": RSI,
    "ATR": ATR,
    "CROSSUP": CROSSUP,
    "CROSSDOWN": CROSSDOWN,
}


# ---------------- Strategy Definition ----------------
@dataclass
class StrategyDefinition:
    factor_lines: List[str]
    entry_expr: str
    exit_expr: str
    template_params: Dict[str, object]


class StrategyEngine:
    """
    - Low-code + 模板參數
    - factor_lines / entry_expr / exit_expr 支援 {PARAM}
    """

    def __init__(self) -> None:
        self.funcs = FUNC_MAP

    def _normalize_expr(self, expr: str) -> str:
        s = expr.strip()
        s = re.sub(r"\bAND\b", "&", s, flags=re.IGNORECASE)
        s = re.sub(r"\bOR\b", "|", s, flags=re.IGNORECASE)
        s = re.sub(r"\bNOT\b", "~", s, flags=re.IGNORECASE)
        return s

    def _render_template(self, text: str, params: Dict[str, object]) -> str:
        try:
            return text.format(**params)
        except KeyError as e:
            raise ValueError(f"Missing template param: {e} in '{text}'") from e
        except Exception as e:
            raise ValueError(f"Template render failed: '{text}' | {e}") from e

    def _parse_factor_line(self, line: str) -> Tuple[str, str]:
        if "=" not in line:
            raise ValueError(f"Invalid factor line (missing '='): {line}")
        name, rhs = line.split("=", 1)
        return name.strip(), rhs.strip()

    def _eval_factor_rhs(self, rhs: str, env: Dict[str, object]) -> pd.Series:
        safe_globals = {"__builtins__": {}}
        safe_globals.update(self.funcs)
        safe_globals["np"] = np

        try:
            out = eval(rhs, safe_globals, env)  # noqa: S307
        except Exception as e:
            raise ValueError(f"Factor eval failed: {rhs} | {e}") from e

        if isinstance(out, pd.DataFrame):
            out = out.iloc[:, 0]
        if not isinstance(out, pd.Series):
            raise ValueError(f"Factor must return a Series: {rhs}")
        return out

    def build_signals(self, df: pd.DataFrame, strat: StrategyDefinition) -> pd.DataFrame:
        data = df.copy()

        # basic required cols
        for c in ["Open", "High", "Low", "Close"]:
            if c not in data.columns:
                raise ValueError(f"Missing required column: {c}")

        params = dict(strat.template_params)

        env: Dict[str, object] = {
            "Open": data["Open"],
            "High": data["High"],
            "Low": data["Low"],
            "Close": data["Close"],
            "Volume": data["Volume"] if "Volume" in data.columns else pd.Series(index=data.index, dtype=float),
        }

        # factors
        for raw in strat.factor_lines:
            raw = raw.strip()
            if not raw or raw.startswith("#"):
                continue
            line = self._render_template(raw, params)
            name, rhs = self._parse_factor_line(line)
            series = self._eval_factor_rhs(rhs, env)
            data[name] = series
            env[name] = data[name]

        entry_expr = self._normalize_expr(self._render_template(strat.entry_expr, params))
        exit_expr = self._normalize_expr(self._render_template(strat.exit_expr, params))

        try:
            data["EntrySignal"] = data.eval(entry_expr).fillna(False).astype(bool)
        except Exception as e:
            raise ValueError(f"Entry expr eval failed: {entry_expr} | {e}") from e

        try:
            data["ExitSignal"] = data.eval(exit_expr).fillna(False).astype(bool)
        except Exception as e:
            raise ValueError(f"Exit expr eval failed: {exit_expr} | {e}") from e

        return data
