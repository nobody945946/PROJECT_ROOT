# src/reporter.py
from __future__ import annotations

import math
from typing import Dict, List, Optional

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
from jinja2 import Template

from .utils import yahoo_quote_url


# -------------------- Templates --------------------
STOCK_TEMPLATE = r"""
<!doctype html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>{{ title }}</title>
  <style>
    body { font-family: -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Noto Sans TC","PingFang TC","Microsoft JhengHei",Arial,sans-serif;
           background:#0b1020; color:#e9eefc; margin:0; }
    .wrap { max-width: 1280px; margin: 0 auto; padding: 20px; }
    .topbar { display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap; }
    .title { font-size: 20px; font-weight: 900; letter-spacing: .2px; }
    .sub { color:#aab5d6; font-size: 13px; margin-top:4px; }
    .grid { display:grid; grid-template-columns: repeat(12, 1fr); gap: 14px; margin-top:14px; }
    .card { background: rgba(255,255,255,.06); border:1px solid rgba(255,255,255,.10); border-radius: 16px; padding: 14px; box-shadow: 0 10px 30px rgba(0,0,0,.25); }
    .card h3 { margin:0 0 8px; font-size: 14px; color:#cfe0ff; }
    .badge { display:inline-block; padding:6px 10px; border-radius:999px; font-weight:900; font-size:12px; }
    .gradeS { background:#00d084; color:#062315; }
    .gradeA { background:#5cd6ff; color:#05212b; }
    .gradeB { background:#ffd166; color:#2a1e00; }
    .gradeC { background:#fca311; color:#2b1400; }
    .gradeD { background:#ff5c8a; color:#2b0010; }
    .gradeF { background:#ff2d2d; color:#2b0000; }

    .kpis { display:grid; grid-template-columns: repeat(6, 1fr); gap: 10px; }
    .kpi { background: rgba(0,0,0,.20); border:1px solid rgba(255,255,255,.08); border-radius: 12px; padding: 10px; }
    .kpi .lab { color:#aab5d6; font-size: 12px; }
    .kpi .val { font-size: 18px; font-weight: 900; margin-top: 4px; }
    .muted { color:#aab5d6; }
    .section { grid-column: span 12; }
    .col8 { grid-column: span 8; }
    .col4 { grid-column: span 4; }
    .table { width:100%; border-collapse: collapse; font-size: 13px; }
    .table th,.table td { padding: 8px 10px; border-bottom: 1px solid rgba(255,255,255,.10); text-align:left; }
    .table th { color:#cfe0ff; font-weight: 800; }
    a { color:#9ad0ff; text-decoration:none; }
    a:hover { text-decoration: underline; }
    .note { font-size: 12px; color:#aab5d6; line-height: 1.5; }
    code { background: rgba(0,0,0,.25); padding: 2px 6px; border-radius: 8px; }
    @media (max-width: 980px){
      .col8,.col4 { grid-column: span 12; }
      .kpis { grid-template-columns: repeat(2, 1fr); }
    }
  </style>
</head>
<body>
<div class="wrap">
  <div class="topbar">
    <div>
      <div class="title">{{ title }}</div>
      <div class="sub">
        股票：<a href="{{ yahoo_url }}" target="_blank">{{ ticker }}</a>
        <span class="muted">｜Benchmark：{{ benchmark }}</span>
        <span class="muted">｜模式：{{ mode }}</span>
      </div>
      <div class="sub muted">
        最佳參數（WF）：<code>{{ best_params }}</code>
      </div>
    </div>
    <div>
      <span class="badge {{ grade_class }}">評級 {{ grade }}</span>
    </div>
  </div>

  <div class="grid">
    <div class="card section">
      <h3>成績單（Scorecard）</h3>
      <div class="kpis">
        <div class="kpi"><div class="lab">CAGR</div><div class="val">{{ cagr }}</div></div>
        <div class="kpi"><div class="lab">Max Drawdown</div><div class="val">{{ mdd }}</div></div>
        <div class="kpi"><div class="lab">Sharpe</div><div class="val">{{ sharpe }}</div></div>
        <div class="kpi"><div class="lab">Calmar</div><div class="val">{{ calmar }}</div></div>
        <div class="kpi"><div class="lab">Win Rate</div><div class="val">{{ winrate }}</div></div>
        <div class="kpi"><div class="lab">Trades</div><div class="val">{{ trades }}</div></div>

        <div class="kpi"><div class="lab">Benchmark CAGR</div><div class="val">{{ bench_cagr }}</div></div>
        <div class="kpi"><div class="lab">Alpha</div><div class="val">{{ alpha }}</div></div>
        <div class="kpi"><div class="lab">OOS CAGR</div><div class="val">{{ oos_cagr }}</div></div>
        <div class="kpi"><div class="lab">OOS Sharpe</div><div class="val">{{ oos_sharpe }}</div></div>
        <div class="kpi"><div class="lab">OOS MDD</div><div class="val">{{ oos_mdd }}</div></div>
        <div class="kpi"><div class="lab">OOS Calmar</div><div class="val">{{ oos_calmar }}</div></div>
      </div>
      <p class="note">
        圖表中灰底＝訓練期（IS），白底＝驗證期（OOS）。若模式為 Walk-Forward，本框架預設「只串接 OOS 區段」形成嚴格驗證曲線。
      </p>
    </div>

    <div class="card col8">
      <h3>權益曲線（含 Benchmark 對比）</h3>
      {{ plot_div | safe }}
    </div>

    <div class="card col4">
      <h3>交易明細（最近 25 筆）</h3>
      {% if trade_rows|length == 0 %}
        <div class="muted">沒有交易（可能條件太嚴格或資料不足）。</div>
      {% else %}
      <table class="table">
        <thead>
          <tr>
            <th>進場</th><th>出場</th><th>原因</th><th>損益</th><th>R倍數</th>
          </tr>
        </thead>
        <tbody>
        {% for r in trade_rows %}
          <tr>
            <td>{{ r.EntryDate }}</td>
            <td>{{ r.ExitDate }}</td>
            <td>{{ r.Reason }}</td>
            <td>{{ r.PnL }}</td>
            <td>{{ r.RMultiple }}</td>
          </tr>
        {% endfor %}
        </tbody>
      </table>
      {% endif %}
      <p class="note">
        出場原因優先序：停損/移動停損 → 停利 → 訊號出場。成本已含手續費 + 滑價（簡化模型）。
      </p>
      <p class="note">
        <a href="index.html">← 回總覽首頁</a>
      </p>
    </div>
  </div>
</div>
</body>
</html>
"""


INDEX_TEMPLATE = r"""
<!doctype html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>{{ title }}</title>
  <style>
    body { font-family: -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Noto Sans TC","PingFang TC","Microsoft JhengHei",Arial,sans-serif;
           background:#0b1020; color:#e9eefc; margin:0; }
    .wrap { max-width: 1280px; margin: 0 auto; padding: 20px; }
    .title { font-size: 22px; font-weight: 900; }
    .sub { color:#aab5d6; font-size: 13px; margin-top:6px; }
    .card { background: rgba(255,255,255,.06); border:1px solid rgba(255,255,255,.10); border-radius: 16px; padding: 14px; box-shadow: 0 10px 30px rgba(0,0,0,.25); margin-top:14px; }
    table { width:100%; border-collapse: collapse; font-size: 13px; }
    th,td { padding: 10px; border-bottom: 1px solid rgba(255,255,255,.10); text-align:left; }
    th { color:#cfe0ff; font-weight: 900; }
    a { color:#9ad0ff; text-decoration:none; }
    a:hover { text-decoration: underline; }
    .badge { display:inline-block; padding:4px 10px; border-radius:999px; font-weight:900; font-size:12px; }
    .gradeS { background:#00d084; color:#062315; }
    .gradeA { background:#5cd6ff; color:#05212b; }
    .gradeB { background:#ffd166; color:#2a1e00; }
    .gradeC { background:#fca311; color:#2b1400; }
    .gradeD { background:#ff5c8a; color:#2b0010; }
    .gradeF { background:#ff2d2d; color:#2b0000; }
    .muted { color:#aab5d6; }
    .filters { display:flex; gap:10px; flex-wrap:wrap; margin-top: 10px; }
    input { padding:10px; border-radius: 12px; border:1px solid rgba(255,255,255,.12); background: rgba(0,0,0,.25); color:#e9eefc; width: 260px; }
    @media (max-width: 980px){
      input { width: 100%; }
    }
  </style>
</head>
<body>
<div class="wrap">
  <div class="title">{{ title }}</div>
  <div class="sub">
    這是批次回測總覽。點擊 Report 可開啟單股儀表板。所有股票（含虧損）都保留，避免幸存者偏差。
  </div>

  <div class="card">
    <div class="filters">
      <input id="q" placeholder="搜尋股票代號 (例如 2330 或 AAPL)..." oninput="filterTable()" />
      <div class="muted">共 {{ n }} 檔</div>
    </div>
    <table id="tbl">
      <thead>
        <tr>
          <th>股票</th><th>評級</th><th>CAGR</th><th>MDD</th><th>Sharpe</th><th>WinRate</th><th>Trades</th><th>Alpha</th><th>Report</th>
        </tr>
      </thead>
      <tbody>
      {% for r in rows %}
        <tr>
          <td><a href="{{ r.yahoo }}" target="_blank">{{ r.ticker }}</a></td>
          <td><span class="badge {{ r.grade_class }}">{{ r.grade }}</span></td>
          <td>{{ r.cagr }}</td>
          <td>{{ r.mdd }}</td>
          <td>{{ r.sharpe }}</td>
          <td>{{ r.winrate }}</td>
          <td>{{ r.trades }}</td>
          <td>{{ r.alpha }}</td>
          <td><a href="{{ r.report }}">Open</a></td>
        </tr>
      {% endfor %}
      </tbody>
    </table>
  </div>
</div>

<script>
function filterTable(){
  const q = document.getElementById('q').value.toLowerCase();
  const rows = document.querySelectorAll('#tbl tbody tr');
  rows.forEach(tr => {
    const t = tr.children[0].innerText.toLowerCase();
    tr.style.display = t.includes(q) ? '' : 'none';
  });
}
</script>

</body>
</html>
"""


# -------------------- helpers --------------------
def _fmt_pct(x: float) -> str:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return "—"
    return f"{x * 100:.2f}%"


def _fmt_num(x: float) -> str:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return "—"
    return f"{x:.2f}"


def _grade_class(g: str) -> str:
    return {
        "S": "gradeS",
        "A": "gradeA",
        "B": "gradeB",
        "C": "gradeC",
        "D": "gradeD",
        "F": "gradeF",
    }.get(g, "gradeD")


class Reporter:
    def __init__(self, title_prefix: str) -> None:
        self.title_prefix = title_prefix

    def _build_plot(self, equity_df: pd.DataFrame) -> str:
        df = equity_df.copy().reset_index().rename(columns={"index": "Date"})
        df["Date"] = pd.to_datetime(df["Date"])

        fig = go.Figure()

        # Benchmark gray line
        fig.add_trace(go.Scatter(
            x=df["Date"], y=df["BenchEquity"],
            mode="lines",
            name="Benchmark",
            line=dict(width=2, color="rgba(200,200,200,0.85)"),
        ))
        # Strategy
        fig.add_trace(go.Scatter(
            x=df["Date"], y=df["Equity"],
            mode="lines",
            name="Strategy",
            line=dict(width=3),
        ))

        # Shading: IS=gray background
        phase = df.get("Phase", pd.Series(["IS"] * len(df))).astype(str)
        is_mask = phase == "IS"
        if is_mask.any():
            seg_start = None
            for i in range(len(df)):
                if is_mask.iloc[i] and seg_start is None:
                    seg_start = df["Date"].iloc[i]
                if (not is_mask.iloc[i] or i == len(df) - 1) and seg_start is not None:
                    seg_end = df["Date"].iloc[i] if not is_mask.iloc[i] else df["Date"].iloc[i]
                    fig.add_vrect(
                        x0=seg_start, x1=seg_end,
                        fillcolor="rgba(150,150,150,0.18)",
                        line_width=0,
                        layer="below",
                    )
                    seg_start = None

        fig.update_layout(
            height=560,
            margin=dict(l=10, r=10, t=10, b=10),
            template="plotly_dark",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            hovermode="x unified",
        )
        fig.update_yaxes(title_text="Equity")
        fig.update_xaxes(title_text="Date")

        return pio.to_html(fig, include_plotlyjs="inline", full_html=False)

    def render_stock_html(
        self,
        ticker: str,
        benchmark: str,
        mode: str,
        grade: str,
        metrics: Dict[str, float],
        oos_metrics: Dict[str, float],
        equity_df: pd.DataFrame,
        trades: pd.DataFrame,
        best_params: Optional[Dict[str, object]],
    ) -> str:
        plot_div = self._build_plot(equity_df)

        trade_rows = []
        if trades is not None and not trades.empty:
            t = trades.copy().tail(25)
            for _, r in t.iterrows():
                trade_rows.append({
                    "EntryDate": str(pd.to_datetime(r["EntryDate"]).date()) if "EntryDate" in r else "—",
                    "ExitDate": str(pd.to_datetime(r["ExitDate"]).date()) if "ExitDate" in r else "—",
                    "Reason": str(r.get("Reason", "—")),
                    "PnL": _fmt_num(float(r.get("PnL", 0.0))),
                    "RMultiple": _fmt_num(float(r.get("RMultiple", float("nan")))),
                })

        title = f"{self.title_prefix} - {ticker}"
        tpl = Template(STOCK_TEMPLATE)
        html = tpl.render(
            title=title,
            ticker=ticker,
            benchmark=benchmark,
            yahoo_url=yahoo_quote_url(ticker),
            mode=mode,
            grade=grade,
            grade_class=_grade_class(grade),
            best_params=str(best_params) if best_params else "—",
            cagr=_fmt_pct(float(metrics.get("CAGR", 0.0))),
            mdd=_fmt_pct(float(metrics.get("MaxDrawdown", 0.0))),
            sharpe=_fmt_num(float(metrics.get("Sharpe", 0.0))),
            calmar=_fmt_num(float(metrics.get("Calmar", 0.0))),
            winrate=_fmt_pct(float(metrics.get("WinRate", 0.0))),
            trades=int(metrics.get("Trades", 0.0)),
            bench_cagr=_fmt_pct(float(metrics.get("BenchmarkCAGR", 0.0))),
            alpha=_fmt_pct(float(metrics.get("Alpha", 0.0))),
            oos_cagr=_fmt_pct(float(oos_metrics.get("CAGR", 0.0))),
            oos_sharpe=_fmt_num(float(oos_metrics.get("Sharpe", 0.0))),
            oos_mdd=_fmt_pct(float(oos_metrics.get("MaxDrawdown", 0.0))),
            oos_calmar=_fmt_num(float(oos_metrics.get("Calmar", 0.0))),
            plot_div=plot_div,
            trade_rows=trade_rows,
        )
        return html

    def render_index_html(self, rows: List[Dict[str, str]]) -> str:
        tpl = Template(INDEX_TEMPLATE)
        html = tpl.render(
            title=f"{self.title_prefix} - Batch Summary",
            rows=rows,
            n=len(rows),
        )
        return html
