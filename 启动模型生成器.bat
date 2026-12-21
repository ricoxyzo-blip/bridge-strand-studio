@echo off
chcp 65001 >nul
cd /d "%~dp0bridge_strand_studio"
python server.py 8765
pause
