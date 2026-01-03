# main.py
from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd
from tqdm import tqdm

from src.config import BacktestConfig
from src.data_loader import DataLoader
from src.strategy import StrategyDefinition, StrategyEngine
from src.backtester import Backtester
from src.reporter import Reporter
from src.utils import ensure_dir, safe_filename, is_colab, zip_folder, colab_download, now_ts, yahoo_quote_url


PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = str(PROJECT_ROOT / "data")
REPORT_DIR = str(PROJECT_ROOT / "reports")


def load_tickers_from_file(path: Path) -> List[str]:
    if not path.exists():
        return []
    out = []
    for ln in path.read_text(encoding="utf-8").splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        out.append(s)
    return out


def main() -> int:
    cfg = BacktestConfig()
    ensure_dir(DATA_DIR)
    ensure_dir(REPORT_DIR)

    # tickers priority: tickers.txt > cfg.tickers
    tickers_txt = PROJECT_ROOT / "tickers.txt"
    tickers = load_tickers_from_file(tickers_txt) or cfg.tickers

    # core objects
    loader = DataLoader(cfg, data_dir=DATA_DIR)
    engine = StrategyEngine()
    bt = Backtester(cfg)
    reporter = Reporter(title_prefix=cfg.report_title_prefix)

    mode = "Walk-Forward (選參+嚴格OOS串接)" if cfg.wf.enable else "OOS Split"

    summary_rows = []
    errors = []

    for ticker in tqdm(tickers, desc="Advanced Batch Backtest"):
        try:
            loaded = loader.load(ticker)
            base_df = loaded.merged.copy()

            # builder: given template params => df with signals/factors
            def build_df(params: Dict[str, object]):
                strat = StrategyDefinition(
                    factor_lines=cfg.factor_lines,
                    entry_expr=cfg.entry_expr,
                    exit_expr=cfg.exit_expr,
                    template_params=params,
                )
                sig_df = engine.build_signals(base_df, strat)
                # ensure BenchRet exists
                sig_df["BenchRet"] = base_df["BenchRet"].fillna(0.0)
                return sig_df

            result = bt.run(
                ticker=ticker,
                benchmark=loaded.benchmark,
                merged_with_signals_builder=build_df,
                raw_merged_df=base_df,
            )

            # Always output report (no filtering)
            out_name = safe_filename(f"{ticker}_{result.grade}.html")
            out_path = Path(REPORT_DIR) / out_name

            html = reporter.render_stock_html(
                ticker=ticker,
                benchmark=loaded.benchmark,
                mode=mode,
                grade=result.grade,
                metrics=result.metrics,
                oos_metrics=result.oos_metrics if result.oos_metrics else result.metrics,
                equity_df=result.equity,
                trades=result.trades,
                best_params=result.best_params,
            )
            out_path.write_text(html, encoding="utf-8")

            row = {
                "Ticker": ticker,
                "Benchmark": loaded.benchmark,
                "Grade": result.grade,
                "CAGR": float(result.metrics.get("CAGR", 0.0)),
                "MDD": float(result.metrics.get("MaxDrawdown", 0.0)),
                "Sharpe": float(result.metrics.get("Sharpe", 0.0)),
                "WinRate": float(result.metrics.get("WinRate", 0.0)),
                "Trades": int(result.metrics.get("Trades", 0.0)),
                "Alpha": float(result.metrics.get("Alpha", 0.0)),
                "Report": out_name,  # relative for index.html
            }
            summary_rows.append(row)

        except Exception as e:
            errors.append({"Ticker": ticker, "Error": str(e)})
            continue

    summary = pd.DataFrame(summary_rows)
    if not summary.empty:
        grade_order = {"S": 0, "A": 1, "B": 2, "C": 3, "D": 4, "F": 5}
        summary["GradeRank"] = summary["Grade"].map(grade_order).fillna(99).astype(int)
        summary = summary.sort_values(["GradeRank", "CAGR"], ascending=[True, False]).drop(columns=["GradeRank"])

    # console summary
    print("\n==================== SUMMARY ====================")
    if summary.empty:
        print("No successful results.")
    else:
        with pd.option_context("display.max_rows", 200, "display.max_columns", 50, "display.width", 180):
            print(summary)

    if errors:
        err_df = pd.DataFrame(errors)
        print("\n==================== ERRORS =====================")
        with pd.option_context("display.max_rows", 200, "display.max_columns", 10, "display.width", 180):
            print(err_df)

    # Build index.html
    index_rows = []
    if not summary.empty:
        def grade_class(g: str) -> str:
            return {
                "S": "gradeS", "A": "gradeA", "B": "gradeB",
                "C": "gradeC", "D": "gradeD", "F": "gradeF"
            }.get(g, "gradeD")

        for _, r in summary.iterrows():
            index_rows.append({
                "ticker": str(r["Ticker"]),
                "yahoo": yahoo_quote_url(str(r["Ticker"])),
                "grade": str(r["Grade"]),
                "grade_class": grade_class(str(r["Grade"])),
                "cagr": f"{float(r['CAGR'])*100:.2f}%",
                "mdd": f"{float(r['MDD'])*100:.2f}%",
                "sharpe": f"{float(r['Sharpe']):.2f}",
                "winrate": f"{float(r['WinRate'])*100:.2f}%",
                "trades": str(int(r["Trades"])),
                "alpha": f"{float(r['Alpha'])*100:.2f}%",
                "report": str(r["Report"]),
            })

    index_html = reporter.render_index_html(index_rows)
    (Path(REPORT_DIR) / "index.html").write_text(index_html, encoding="utf-8")

    # Colab download zip
    if is_colab():
        zip_name = f"reports_{now_ts()}.zip"
        zip_path = str(PROJECT_ROOT / zip_name)
        zip_folder(REPORT_DIR, zip_path)
        print(f"\n[Colab] Downloading: {zip_path}")
        colab_download(zip_path)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
