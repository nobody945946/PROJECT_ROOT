@echo off
setlocal enabledelayedexpansion

echo ==========================================
echo  Quant Backtest Runner (One-Click)
echo ==========================================
echo.

REM 切到 bat 所在目錄（專案根目錄）
cd /d "%~dp0"

REM 找可用的 Python（優先穩定版本）
set PY_CMD=

for %%V in (3.13 3.12 3.11 3.14) do (
    py -%%V -V >nul 2>&1
    if !errorlevel! == 0 (
        set PY_CMD=py -%%V
        goto :FOUND_PY
    )
)

:FOUND_PY
if "%PY_CMD%"=="" (
    echo [ERROR] 找不到可用的 Python
    echo 請安裝 Python 3.11 ~ 3.13（建議）
    pause
    exit /b 1
)

echo [INFO] 使用 Python: %PY_CMD%
echo.

REM 建立 venv（如果不存在）
if not exist ".venv\Scripts\python.exe" (
    echo [INFO] 建立虛擬環境 .venv
    %PY_CMD% -m venv .venv
) else (
    echo [INFO] 已存在虛擬環境 .venv
)

set VENV_PY=.venv\Scripts\python.exe

REM 升級 pip
echo.
echo [INFO] 升級 pip
%VENV_PY% -m pip install --upgrade pip

REM 安裝套件
if exist requirements.txt (
    echo.
    echo [INFO] 安裝 requirements.txt
    %VENV_PY% -m pip install -r requirements.txt
) else (
    echo.
    echo [WARN] 找不到 requirements.txt，安裝最小套件
    %VENV_PY% -m pip install yfinance pandas numpy plotly jinja2 tqdm
)

REM 執行主程式
echo.
echo [INFO] 執行回測...
%VENV_PY% main.py

echo.
echo ==========================================
echo  完成！
echo  請開啟：reports\index.html
echo ==========================================
echo.

pause
