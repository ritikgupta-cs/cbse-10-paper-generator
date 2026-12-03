@echo off
cd /d "%~dp0"
echo Starting CBSE Class 10 Question Paper Generator (with Free Remote Access)...
python app.py --remote
if errorlevel 1 pause
