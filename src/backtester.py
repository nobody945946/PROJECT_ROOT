# src/backtester.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from .config import BacktestConfig, RiskConfig, WalkForwardConfig


@dataclass
class BacktestResult:
    ticker: str
    benchmark: str
    equity: pd.DataFrame        # index=date: Equity, BenchEquity, Ret, BenchRet, Position, Phase, Drawdown
    trades: pd.DataFrame        # detailed trades
    metrics: Dict[str, float]   # overall metrics
    is_metrics: Dict[str, float]
    oos_metrics: Dict[str, float]
    grade: str
    best_params: Optional[Dict[str, object]] = None


# ---------------- Metrics helpers ----------------
def _max_drawdown(equity: pd.Series) -> float:
    if equity.empty:
        return 0.0
    peak = equity.cummax()
    dd = (equity / peak) - 1.0
    return float(dd.min())


def _cagr(equity: pd.Series, periods_per_year: int = 252) -> float:
    if equity.empty:
        return 0.0
    n = len(equity)
    years = n / periods_per_year
    if years <= 0:
        return 0.0
    start = float(equity.iloc[0])
    end = float(equity.iloc[-1])
    if start <= 0:
        return 0.0
    return (end / start) ** (1 / years) - 1


def _sharpe(daily_ret: pd.Series, periods_per_year: int = 252) -> float:
    r = daily_ret.dropna()
    if r.empty:
        return 0.0
    mu = float(r.mean())
    sd = float(r.std(ddof=0))
    if sd == 0:
        return 0.0
    return (mu / sd) * np.sqrt(periods_per_year)


def _calmar(cagr: float, mdd: float) -> float:
    dd = abs(mdd)
    if dd == 0:
        return float("inf") if cagr > 0 else 0.0
    return cagr / dd


def _metric_bundle(equity: pd.Series, ret: pd.Series, bench_equity: pd.Series) -> Dict[str, float]:
    cagr = _cagr(equity)
    mdd = _max_drawdown(equity)
    sharpe = _sharpe(ret)
    bench_cagr = _cagr(bench_equity)
    alpha = cagr - bench_cagr
    calmar = _calmar(cagr, mdd)
    return {
        "CAGR": float(cagr),
        "MaxDrawdown": float(mdd),
        "Sharpe": float(sharpe),
        "BenchmarkCAGR": float(bench_cagr),
        "Alpha": float(alpha),
        "Calmar": float(calmar if np.isfinite(calmar) else 0.0),
    }


def _grade(cagr: float, mdd: float, sharpe: float) -> str:
    dd = abs(mdd)
    score = 0.0
    score += cagr * 100
    score -= dd * 80
    score += sharpe * 10
    if score >= 25:
        return "S"
    if score >= 15:
        return "A"
    if score >= 8:
        return "B"
    if score >= 3:
        return "C"
    if score >= -2:
        return "D"
    return "F"


# ---------------- Backtester core ----------------
class Backtester:
    def __init__(self, cfg: BacktestConfig) -> None:
        self.cfg = cfg

    # ---- phase labeling (for chart shading) ----
    def _phase_oos(self, idx: pd.DatetimeIndex) -> pd.Series:
        n = len(idx)
        split = int(round(n * (1 - self.cfg.oos_ratio)))
        split = max(1, min(n - 1, split))
        phase = pd.Series("IS", index=idx, dtype="object")
        phase.iloc[split:] = "OOS"
        return phase

    def _phase_walk_forward(self, idx: pd.DatetimeIndex) -> pd.Series:
        wf = self.cfg.wf
        phase = pd.Series("IS", index=idx, dtype="object")
        n = len(idx)

        start = 0
        while True:
            train_end = start + wf.train_days
            test_end = train_end + wf.test_days
            if test_end > n:
                break
            phase.iloc[train_end:test_end] = "OOS"
            start += wf.step_days
            if start >= n:
                break

        if (phase == "OOS").sum() == 0:
            return self._phase_oos(idx)
        return phase

    # ---- execution price series ----
    def _exec_price(self, df: pd.DataFrame, side: str, exec_mode: str) -> pd.Series:
        """
        side: "buy" or "sell"
        exec_mode:
          - "close": execute at same-day close
          - "next_open": execute at next day open (shifted)
        """
        if exec_mode == "close":
            return df["Close"]
        # next_open
        if "Open" not in df.columns:
            return df["Close"].shift(-1)
        return df["Open"].shift(-1)

    # ---- costs ----
    def _apply_cost(self, px: float, risk: RiskConfig) -> float:
        """
        Apply slippage+commission to execution price.
        For buy: pay more; for sell: receive less handled in trade logic via sign.
        Here returns multiplicative cost factor not used; keep explicit in pnl calc.
        """
        return px  # we handle costs as proportional at entry/exit separately

    def _trade_cost_amount(self, notional: float, risk: RiskConfig) -> float:
        return abs(notional) * (risk.commission_rate + risk.slippage_rate)

    # ---- sizing ----
    def _calc_shares(self, equity: float, entry_px: float, stop_px: float, risk: RiskConfig) -> int:
        if entry_px <= 0:
            return 0
        if risk.position_sizing == "all_in":
            shares = int(equity // entry_px)
            return max(shares, 0)

        # risk-based
        risk_budget = equity * float(risk.risk_per_trade)
        stop_dist = max(entry_px - stop_px, 0.0)
        if stop_dist <= 0:
            return 0
        shares = int(risk_budget // stop_dist)
        return max(shares, 0)

    # ---- stop/TP levels ----
    def _initial_stop_tp(self, entry_px: float, atr: float, risk: RiskConfig) -> Tuple[Optional[float], Optional[float]]:
        stop_px = None
        tp_px = None

        if risk.enable_stop:
            if risk.stop_type == "atr":
                stop_px = entry_px - float(risk.stop_atr_mult) * float(atr)
            else:
                stop_px = entry_px * (1 - float(risk.stop_pct))

        if risk.enable_take_profit:
            if risk.take_profit_type == "atr":
                tp_px = entry_px + float(risk.take_profit_atr_mult) * float(atr)
            else:
                tp_px = entry_px * (1 + float(risk.take_profit_pct))

        return stop_px, tp_px

    def _update_trailing_stop(self, current_stop: Optional[float], close_px: float, atr: float, risk: RiskConfig) -> Optional[float]:
        if not risk.enable_trailing:
            return current_stop
        if atr is None or np.isnan(atr) or atr <= 0:
            return current_stop
        # Trailing stop for long: raise stop as price rises
        candidate = close_px - float(risk.trailing_atr_mult) * float(atr)
        if current_stop is None:
            return candidate
        return max(current_stop, candidate)

    # ---- core single-run backtest (no WF selection) ----
    def run_single(self, ticker: str, benchmark: str, df: pd.DataFrame, risk: RiskConfig) -> Tuple[pd.DataFrame, pd.DataFrame, Dict[str, float]]:
        """
        df must contain:
          Open/High/Low/Close, BenchRet, EntrySignal, ExitSignal
          optional ATR column: 'ATR_X' or user-defined; we use any column startswith 'ATR'
        """
        data = df.copy()

        # choose ATR column (first match)
        atr_col = None
        for c in data.columns:
            if c.upper().startswith("ATR"):
                atr_col = c
                break
        if atr_col is None:
            # fallback: no ATR => use close-based proxy (not ideal)
            data["_ATR_FALLBACK_"] = data["Close"].pct_change().abs().rolling(14).mean().fillna(0.0) * data["Close"]
            atr_col = "_ATR_FALLBACK_"

        # phase label
        if self.cfg.wf.enable:
            phase = self._phase_walk_forward(data.index)
        else:
            phase = self._phase_oos(data.index)
        data["Phase"] = phase

        # returns for benchmark
        data["BenchRet"] = data["BenchRet"].fillna(0.0)

        # execution price series
        buy_px_series = self._exec_price(data, "buy", risk.execution_price)
        sell_px_series = self._exec_price(data, "sell", risk.execution_price)

        # Portfolio states
        equity = float(risk.initial_capital)
        cash = equity
        position_shares = 0
        entry_px = None
        entry_date = None
        stop_px = None
        tp_px = None
        trail_stop = None

        # outputs per day
        out = pd.DataFrame(index=data.index)
        out["Position"] = 0
        out["Equity"] = np.nan
        out["Ret"] = 0.0
        out["BenchRet"] = data["BenchRet"]
        out["BenchEquity"] = np.nan
        out["Phase"] = data["Phase"].astype(str)

        bench_equity = float(risk.initial_capital)

        trades: List[Dict[str, object]] = []

        prev_equity = equity

        for i, dt in enumerate(data.index):
            close_px = float(data.loc[dt, "Close"])
            high_px = float(data.loc[dt, "High"]) if "High" in data.columns else close_px
            low_px = float(data.loc[dt, "Low"]) if "Low" in data.columns else close_px
            atr_val = float(data.loc[dt, atr_col]) if atr_col in data.columns else 0.0

            # update benchmark equity
            bench_equity *= (1 + float(out.loc[dt, "BenchRet"]))
            out.loc[dt, "BenchEquity"] = bench_equity

            entry_sig = bool(data.loc[dt, "EntrySignal"]) if "EntrySignal" in data.columns else False
            exit_sig = bool(data.loc[dt, "ExitSignal"]) if "ExitSignal" in data.columns else False

            # update trailing stop if in position
            if position_shares > 0:
                trail_stop = self._update_trailing_stop(trail_stop, close_px, atr_val, risk)

            # decide exit reason (priority: stop/trail -> tp -> signal)
            exit_reason = None
            do_exit = False
            exec_sell_px = float(sell_px_series.loc[dt]) if not pd.isna(sell_px_series.loc[dt]) else close_px

            if position_shares > 0:
                # stop check (use intraday low for realism)
                active_stop = trail_stop if (risk.enable_trailing and trail_stop is not None) else stop_px
                if risk.enable_stop and active_stop is not None and low_px <= float(active_stop):
                    do_exit = True
                    exit_reason = "STOP"
                    exec_sell_px = float(active_stop)  # assume filled at stop
                elif risk.enable_take_profit and tp_px is not None and high_px >= float(tp_px):
                    do_exit = True
                    exit_reason = "TAKE_PROFIT"
                    exec_sell_px = float(tp_px)
                elif exit_sig:
                    do_exit = True
                    exit_reason = "SIGNAL"

            # execute exit
            if do_exit and position_shares > 0:
                notional = position_shares * exec_sell_px
                cost = self._trade_cost_amount(notional, risk)
                cash += (notional - cost)

                # finalize trade
                trade_pnl = (exec_sell_px - float(entry_px)) * position_shares - (
                    self._trade_cost_amount(position_shares * float(entry_px), risk) + cost
                )
                trade_ret = trade_pnl / max(prev_equity, 1e-9)

                stop_dist = (float(entry_px) - float(stop_px)) if (stop_px is not None) else np.nan
                r_mult = (trade_pnl / (stop_dist * position_shares)) if (stop_dist and stop_dist > 0) else np.nan

                trades.append({
                    "EntryDate": entry_date,
                    "ExitDate": dt,
                    "EntryPx": float(entry_px),
                    "ExitPx": exec_sell_px,
                    "Shares": int(position_shares),
                    "Reason": exit_reason,
                    "PnL": float(trade_pnl),
                    "ReturnOnEquity": float(trade_ret),
                    "RMultiple": float(r_mult) if np.isfinite(r_mult) else np.nan,
                })

                # reset position
                position_shares = 0
                entry_px = None
                entry_date = None
                stop_px = None
                tp_px = None
                trail_stop = None

            # decide entry (after exit so you can re-enter later if allowed by execution)
            # for simplicity: do not allow same-day re-entry when using next_open
            exec_buy_px = float(buy_px_series.loc[dt]) if not pd.isna(buy_px_series.loc[dt]) else close_px
            can_enter = (position_shares == 0) and entry_sig

            if can_enter:
                # compute stop/tp based on ATR (entry price known)
                init_stop, init_tp = self._initial_stop_tp(exec_buy_px, atr_val, risk)
                shares = self._calc_shares(cash, exec_buy_px, init_stop if init_stop is not None else exec_buy_px, risk)

                if shares > 0:
                    notional = shares * exec_buy_px
                    cost = self._trade_cost_amount(notional, risk)
                    if notional + cost <= cash:
                        cash -= (notional + cost)
                        position_shares = shares
                        entry_px = exec_buy_px
                        entry_date = dt
                        stop_px = init_stop
                        tp_px = init_tp
                        trail_stop = init_stop  # start trailing baseline

            # mark-to-market equity end-of-day using close
            equity = cash + position_shares * close_px
            out.loc[dt, "Position"] = 1 if position_shares > 0 else 0
            out.loc[dt, "Equity"] = equity
            out.loc[dt, "Ret"] = (equity / prev_equity - 1.0) if prev_equity > 0 else 0.0
            prev_equity = equity

        out["Drawdown"] = (out["Equity"] / out["Equity"].cummax()) - 1.0

        trades_df = pd.DataFrame(trades)
        if not trades_df.empty:
            trades_df["Win"] = trades_df["PnL"] > 0
        win_rate = float(trades_df["Win"].mean()) if (not trades_df.empty and "Win" in trades_df.columns) else 0.0

        metrics = _metric_bundle(out["Equity"], out["Ret"], out["BenchEquity"])
        metrics["WinRate"] = float(win_rate)
        metrics["Trades"] = float(len(trades_df))

        return out, trades_df, metrics

    # ---- WF selection metric ----
    def _select_score(self, metric_name: str, metrics: Dict[str, float]) -> float:
        m = metric_name.lower()
        if m == "sharpe":
            return float(metrics.get("Sharpe", 0.0))
        if m == "cagr":
            return float(metrics.get("CAGR", 0.0))
        if m == "alpha":
            return float(metrics.get("Alpha", 0.0))
        if m == "calmar":
            return float(metrics.get("Calmar", 0.0))
        return float(metrics.get("Calmar", 0.0))

    # ---- WF: grid params generator ----
    def _param_product(self, grid: Dict[str, List]) -> List[Dict[str, object]]:
        keys = list(grid.keys())
        if not keys:
            return [dict()]

        # iterative product to avoid importing itertools in case user prefers minimal
        combos: List[Dict[str, object]] = [dict()]
        for k in keys:
            vals = grid[k]
            new_combos: List[Dict[str, object]] = []
            for base in combos:
                for v in vals:
                    nb = dict(base)
                    nb[k] = v
                    new_combos.append(nb)
            combos = new_combos
        return combos

    # ---- public run (with WF selection) ----
    def run(
        self,
        ticker: str,
        benchmark: str,
        merged_with_signals_builder,
        raw_merged_df: pd.DataFrame,
    ) -> BacktestResult:
        """
        merged_with_signals_builder: callable(params_dict) -> df_with_signals
          - 由 main.py 先用 StrategyEngine 根據 params 產生 Entry/Exit/Factors
        raw_merged_df: base df includes OHLC + BenchRet etc (before factors)
        """
        wf = self.cfg.wf
        risk = self.cfg.risk

        # If WF disabled, just single-run using default params
        if not wf.enable:
            df = merged_with_signals_builder(self.cfg.template_params)
            equity, trades, metrics = self.run_single(ticker, benchmark, df, risk)
            phase = equity["Phase"]
            is_mask = phase == "IS"
            oos_mask = phase == "OOS"
            is_metrics = _metric_bundle(equity.loc[is_mask, "Equity"], equity.loc[is_mask, "Ret"], equity.loc[is_mask, "BenchEquity"]) if is_mask.any() else {}
            oos_metrics = _metric_bundle(equity.loc[oos_mask, "Equity"], equity.loc[oos_mask, "Ret"], equity.loc[oos_mask, "BenchEquity"]) if oos_mask.any() else {}
            grade = _grade(metrics.get("CAGR", 0.0), metrics.get("MaxDrawdown", 0.0), metrics.get("Sharpe", 0.0))
            return BacktestResult(ticker, benchmark, equity, trades, metrics, is_metrics, oos_metrics, grade, best_params=self.cfg.template_params)

        # Walk-forward loop:
        idx = raw_merged_df.index
        n = len(idx)

        all_equity_parts: List[pd.DataFrame] = []
        all_trades_parts: List[pd.DataFrame] = []
        best_params_last: Optional[Dict[str, object]] = None

        start = 0
        # For realism: each window resets cash/equity, but we want a continuous curve.
        # We will "chain" equity by scaling each window to start at last equity.
        chain_equity_start = float(risk.initial_capital)

        while True:
            train_end = start + wf.train_days
            test_end = train_end + wf.test_days
            if test_end > n:
                break

            train_idx = idx[start:train_end]
            test_idx = idx[train_end:test_end]

            # grid search on train window
            combos = self._param_product(wf.param_grid)
            best_score = -1e18
            best_params = None
            best_train_metrics = None

            # also allow risk params injection from grid (STOP_ATR, TP_ATR)
            for params in combos:
                merged_params = dict(self.cfg.template_params)
                merged_params.update(params)

                # Build df with signals
                df_full = merged_with_signals_builder(merged_params)

                df_train = df_full.loc[train_idx].copy()
                # risk clone with injected params if present
                r = RiskConfig(**vars(risk))
                if "STOP_ATR" in params:
                    r.stop_atr_mult = float(params["STOP_ATR"])
                if "TP_ATR" in params:
                    r.take_profit_atr_mult = float(params["TP_ATR"])

                eq_train, tr_train, m_train = self.run_single(ticker, benchmark, df_train, r)
                score = self._select_score(wf.selection_metric, m_train)

                if np.isfinite(score) and score > best_score:
                    best_score = score
                    best_params = merged_params
                    best_train_metrics = m_train

            if best_params is None:
                best_params = dict(self.cfg.template_params)

            best_params_last = dict(best_params)

            # run on test with best params
            df_full_best = merged_with_signals_builder(best_params)
            df_test = df_full_best.loc[test_idx].copy()

            r_best = RiskConfig(**vars(risk))
            # inject risk params
            if "STOP_ATR" in best_params:
                r_best.stop_atr_mult = float(best_params["STOP_ATR"])
            if "TP_ATR" in best_params:
                r_best.take_profit_atr_mult = float(best_params["TP_ATR"])

            # IMPORTANT: chain equity start
            r_best.initial_capital = chain_equity_start

            eq_test, tr_test, m_test = self.run_single(ticker, benchmark, df_test, r_best)

            # Force label phase: this test window is OOS
            eq_test["Phase"] = "OOS"

            # chain next start
            chain_equity_start = float(eq_test["Equity"].iloc[-1])

            # collect
            all_equity_parts.append(eq_test)
            if tr_test is not None and not tr_test.empty:
                all_trades_parts.append(tr_test)

            start += wf.step_days
            if start >= n:
                break

        if not all_equity_parts:
            # fallback to single
            df = merged_with_signals_builder(self.cfg.template_params)
            equity, trades, metrics = self.run_single(ticker, benchmark, df, risk)
            phase = equity["Phase"]
            is_mask = phase == "IS"
            oos_mask = phase == "OOS"
            is_metrics = _metric_bundle(equity.loc[is_mask, "Equity"], equity.loc[is_mask, "Ret"], equity.loc[is_mask, "BenchEquity"]) if is_mask.any() else {}
            oos_metrics = _metric_bundle(equity.loc[oos_mask, "Equity"], equity.loc[oos_mask, "Ret"], equity.loc[oos_mask, "BenchEquity"]) if oos_mask.any() else {}
            grade = _grade(metrics.get("CAGR", 0.0), metrics.get("MaxDrawdown", 0.0), metrics.get("Sharpe", 0.0))
            return BacktestResult(ticker, benchmark, equity, trades, metrics, is_metrics, oos_metrics, grade, best_params=self.cfg.template_params)

        equity_all = pd.concat(all_equity_parts).sort_index()
        # add IS shading: we only have OOS windows in WF chain; mark others as IS if needed
        # For honesty, we set everything in chain as OOS; but chart still benefits from showing OOS clearly.
        # You can later add "IS" segments if you decide to chain train+test; keeping simple & strict.
        equity_all["Phase"] = "OOS"
        equity_all["Drawdown"] = (equity_all["Equity"] / equity_all["Equity"].cummax()) - 1.0

        trades_all = pd.concat(all_trades_parts) if all_trades_parts else pd.DataFrame()

        # metrics overall
        metrics = _metric_bundle(equity_all["Equity"], equity_all["Ret"], equity_all["BenchEquity"])
        if not trades_all.empty:
            trades_all["Win"] = trades_all["PnL"] > 0
            metrics["WinRate"] = float(trades_all["Win"].mean())
            metrics["Trades"] = float(len(trades_all))
        else:
            metrics["WinRate"] = 0.0
            metrics["Trades"] = 0.0

        # In WF chain, we treat all as OOS
        is_metrics: Dict[str, float] = {}
        oos_metrics = dict(metrics)

        grade = _grade(metrics.get("CAGR", 0.0), metrics.get("MaxDrawdown", 0.0), metrics.get("Sharpe", 0.0))

        return BacktestResult(
            ticker=ticker,
            benchmark=benchmark,
            equity=equity_all,
            trades=trades_all,
            metrics=metrics,
            is_metrics=is_metrics,
            oos_metrics=oos_metrics,
            grade=grade,
            best_params=best_params_last,
        )
