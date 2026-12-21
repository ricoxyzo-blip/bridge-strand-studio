@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================================
echo   Bridge-Strand Studio — 一键同步更新到在线版 (GitHub Pages)
echo ============================================================
echo.

echo [1/4] 同步 web/ 与 core/ 到 docs/ 发布目录...
python build_pages.py
if errorlevel 1 (
    echo [错误] build_pages.py 执行失败，已终止发布！
    pause
    exit /b 1
)

echo.
echo [2/4] 检查文件变更...
git add bridge_strand_studio/ docs/ build_pages.py README.md Dockerfile render.yaml "一键同步到在线版.bat"
git diff --cached --quiet
if %errorlevel%==0 (
    echo 没有检测到新改动，在线版已是最新！
    pause
    exit /b 0
)

echo.
set /p MSG=请输入本次更新说明（直接回车使用默认说明）: 
if "%MSG%"=="" set MSG=Update Bridge-Strand Studio online site

echo.
echo [3/4] 提交到本地 Git...
git commit -m "%MSG%"
if errorlevel 1 (
    echo [错误] git commit 失败！
    pause
    exit /b 1
)

echo.
echo [4/4] 推送到 GitHub（约 30 秒后在线版自动生效）...
git push origin main
if errorlevel 1 (
    echo [错误] git push 失败，请检查网络连接！
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   推送成功！约 30 秒后刷新下方网址即可看到最新版本：
echo   https://ricoxyzo-blip.github.io/bridge-strand-studio/
echo   (如果浏览器有缓存，按 Ctrl+F5 强制刷新)
echo ============================================================
pause
