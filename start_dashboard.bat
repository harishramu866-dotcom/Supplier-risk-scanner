@echo off
rem Double-click to start the Supplier Risk Scanner dashboard. Close this window to stop it.
cd /d "%~dp0"
py -m streamlit run app.py
pause
