@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动 筹码工坊 (http://127.0.0.1:8770/) ...
start "" http://127.0.0.1:8770/
python server.py 8770
pause
