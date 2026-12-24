@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动 LCD 智能拆件工坊（本地零上传）...
start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:8788"
"%~dp0.venv\Scripts\python.exe" "%~dp0server.py"
pause
