@echo off
rem Starts Tally and opens it in your browser. Close this window to stop the app.
cd /d "%~dp0"
echo Starting Tally. Your browser will open http://localhost:8501 in a few seconds.
echo Keep this window open while you use the app. Close it to stop the app.
start "" /b cmd /c "ping -n 6 127.0.0.1 >nul & start http://localhost:8501"
"C:\Users\gentilg1\tally-env\Scripts\python.exe" -m streamlit run app.py --server.headless true --server.port 8501
pause
