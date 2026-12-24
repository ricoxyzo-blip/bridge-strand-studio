@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动 造物工坊 导航页 (http://127.0.0.1:8760/hub/) ...
python serve_hub.py 8760
pause
