@echo off
chcp 65001 >nul
cd /d "%~dp0"

where claude >nul 2>nul
if errorlevel 1 (
    echo.
    echo  [!] Claude Code가 설치되어 있지 않습니다.
    echo      https://claude.com/claude-code 에서 설치한 뒤
    echo      이 파일을 다시 더블클릭하세요.
    echo.
    pause
    exit /b 1
)

echo 이 프로젝트 폴더에서 Claude Code를 시작합니다.
echo 예: "앱 실행해줘" / "테스트 돌려줘" / "버핏 에이전트 말투 바꿔줘"
claude
