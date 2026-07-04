@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem ── find Python (py launcher first, then python) ──────────────────────────
set "PY="
where py >nul 2>nul && set "PY=py"
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo.
    echo  [!] Python이 설치되어 있지 않습니다.
    echo      https://www.python.org/downloads/ 에서 설치하세요.
    echo      설치 화면에서 "Add python.exe to PATH" 체크 필수!
    echo      설치 후 이 파일을 다시 더블클릭하면 됩니다.
    echo.
    pause
    exit /b 1
)

echo [1/2] 필요한 패키지 설치 중... (처음 한 번만 오래 걸립니다)
%PY% -m pip install -r requirements.txt --quiet
if errorlevel 1 (
    echo  [!] 패키지 설치에 실패했습니다. 인터넷 연결을 확인하세요.
    pause
    exit /b 1
)

echo [2/2] 앱 시작... 브라우저가 자동으로 열립니다.
echo       종료하려면 이 창에서 Ctrl+C 를 누르거나 창을 닫으세요.
%PY% -m streamlit run app.py

pause
