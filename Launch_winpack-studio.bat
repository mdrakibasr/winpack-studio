@echo off
title WinPack Studio
start "" /B python "%~dp0app.py"
timeout /t 2 /nobreak >nul
start msedge --app=http://127.0.0.1:8209 --window-size=1400,880
