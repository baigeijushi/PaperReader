@echo off
echo ============================================
echo   PaperReader - 智能论文检索与推荐系统
echo ============================================
echo.
echo 启动前请确保已配置 .env 中的 DEEPSEEK_API_KEY
echo.

cd /d "%~dp0"
del /s /q backend\__pycache__\*.pyc 2>nul
envforpaperreader\Scripts\python.exe -c "from backend.main import app; import uvicorn,webbrowser,threading; threading.Timer(1.5,lambda:webbrowser.open('http://127.0.0.1:8000')).start(); uvicorn.run(app,host='127.0.0.1',port=8000)"

pause
