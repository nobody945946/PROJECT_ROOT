# src/data_loader.py
from __future__ import annotations

import os
import pickle
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pandas as pd
import yfinance as yf

from .config import BacktestConfig
from .utils import ensure_dir, detect_market


@dataclass
class LoadedData:
    ticker: str
    benchmark: str
    df: pd.DataFrame
    bench_df: pd.DataFrame
    merged: pd.DataFrame


class DataLoader:
    """
    - 下載 ticker 與 benchmark 的 OHLCV
    - 自動依市場選 benchmark（TW: ^TWII / US: ^GSPC）
    - 對齊交易日：只保留 ticker 與 benchmark 同時有資料的日期
    - 剔除個股停牌但大盤有開市的日子（intersection + dropna close）
    - 快取到 data/（pickle）
    """

    def __init__(self, config: BacktestConfig, data_dir: str = "data") -> None:
        self.config = config
        self.data_dir = data_dir
        ensure_dir(self.data_dir)

    def _cache_path(self, symbol: str) -> str:
        safe = symbol.replace("^", "_IDX_").replace("/", "_")
        return str(Path(self.data_dir) / f"{safe}.pkl")

    def _load_cache(self, symbol: str) -> Optional[pd.DataFrame]:
        p = self._cache_path(symbol)
        if not os.path.exists(p):
            return None
        try:
            with open(p, "rb") as f:
                df = pickle.load(f)
            if isinstance(df, pd.DataFrame) and not df.empty:
                return df
        except Exception:
            return None
        return None

    def _save_cache(self, symbol: str, df: pd.DataFrame) -> None:
        p = self._cache_path(symbol)
        try:
            with open(p, "wb") as f:
                pickle.dump(df, f)
        except Exception:
            pass

    def _download(self, symbol: str) -> pd.DataFrame:
        df = yf.download(
            symbol,
            start=self.config.start,
            end=self.config.end,
            auto_adjust=False,
            progress=False,
            group_by="column",
            threads=True,
        )
        if df is None or df.empty:
            return pd.DataFrame()

        df = df.copy()
        # normalize columns
        df.columns = [str(c).strip().title() for c in df.columns]
        keep = [c for c in ["Open", "High", "Low", "Close", "Adj Close", "Volume"] if c in df.columns]
        df = df[keep]
        df.index = pd.to_datetime(df.index)
        df = df.sort_index()
        return df

    def get_benchmark_symbol(self, ticker: str) -> str:
        market = detect_market(ticker)
        if market == "TW":
            return self.config.tw_benchmark
        return self.config.us_benchmark

    def load(self, ticker: str) -> LoadedData:
        bench = self.get_benchmark_symbol(ticker)

        df = self._load_cache(ticker)
        if df is None:
            df = self._download(ticker)
            if not df.empty:
                self._save_cache(ticker, df)

        bench_df = self._load_cache(bench)
        if bench_df is None:
            bench_df = self._download(bench)
            if not bench_df.empty:
                self._save_cache(bench, bench_df)

        if df is None or df.empty:
            raise ValueError(f"No data for ticker: {ticker}")
        if bench_df is None or bench_df.empty:
            raise ValueError(f"No data for benchmark: {bench}")

        # 對齊交易日（只保留交集）
        common_index = df.index.intersection(bench_df.index)
        df_aligned = df.loc[common_index].copy()
        bench_aligned = bench_df.loc[common_index].copy()

        # 剔除個股停牌/缺資料日（大盤有開但個股沒 close）
        df_aligned = df_aligned.dropna(subset=["Close"])
        bench_aligned = bench_aligned.loc[df_aligned.index].dropna(subset=["Close"])

        merged = pd.DataFrame(index=df_aligned.index)
        merged["Open"] = df_aligned.get("Open")
        merged["High"] = df_aligned.get("High")
        merged["Low"] = df_aligned.get("Low")
        merged["Close"] = df_aligned.get("Close")
        merged["Volume"] = df_aligned.get("Volume")

        merged["BenchClose"] = bench_aligned.get("Close")
        merged["BenchRet"] = merged["BenchClose"].pct_change().fillna(0.0)

        return LoadedData(
            ticker=ticker,
            benchmark=bench,
            df=df_aligned,
            bench_df=bench_aligned,
            merged=merged,
        )
