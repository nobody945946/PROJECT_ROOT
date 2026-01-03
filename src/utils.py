# src/utils.py
import os
import sys
import time
import zipfile
from pathlib import Path
from typing import Optional


def ensure_dir(path: str) -> None:
    Path(path).mkdir(parents=True, exist_ok=True)


def is_colab() -> bool:
    try:
        import google.colab  # type: ignore
        return True
    except Exception:
        return False


def safe_filename(s: str) -> str:
    # Make filenames Windows-friendly
    bad = ['\\', '/', ':', '*', '?', '"', '<', '>', '|']
    for ch in bad:
        s = s.replace(ch, "_")
    return s


def now_ts() -> str:
    return time.strftime("%Y%m%d_%H%M%S", time.localtime())


def zip_folder(folder: str, out_zip_path: str) -> str:
    folder_path = Path(folder)
    out_zip = Path(out_zip_path)
    out_zip.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in folder_path.rglob("*"):
            if p.is_file():
                zf.write(p, arcname=str(p.relative_to(folder_path)))
    return str(out_zip)


def colab_download(filepath: str) -> None:
    # Only works on Colab
    try:
        from google.colab import files  # type: ignore
        files.download(filepath)
    except Exception as e:
        print(f"[WARN] Colab download failed: {e}", file=sys.stderr)


def detect_market(ticker: str) -> str:
    # Rough heuristic
    t = ticker.upper()
    if t.endswith(".TW") or t.endswith(".TWO") or t.endswith(".TSE") or t.endswith(".OTC"):
        return "TW"
    return "US"


def yahoo_quote_url(ticker: str) -> str:
    # Requirement: https://tw.stock.yahoo.com/quote/{code}
    # For non-TW tickers, still make link (Yahoo TW can redirect/search)
    return f"https://tw.stock.yahoo.com/quote/{ticker}"
