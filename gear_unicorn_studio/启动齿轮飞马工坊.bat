@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动 齿轮飞马工坊 (http://127.0.0.1:8790) ...
start "" http://127.0.0.1:8790
python server.py
pause
