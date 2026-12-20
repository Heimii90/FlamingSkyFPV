@echo off
chcp 65001 >nul
cd /d "%~dp0"
start "" ".venv311\Scripts\pythonw.exe" main.py
