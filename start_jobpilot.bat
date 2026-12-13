@echo off
cd /d "%~dp0"
if not exist .env copy .env.example .env
python -m pip install -q -r requirements.txt
python -m streamlit run app.py
pause
