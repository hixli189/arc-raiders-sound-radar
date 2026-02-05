@echo off
cd /d "%~dp0"
if exist .venv\Scripts\activate.bat (call .venv\Scripts\activate.bat)
echo Guncel arayuz (ses cubugu + 10 sn kayit) aciliyor...
python app.py
pause
