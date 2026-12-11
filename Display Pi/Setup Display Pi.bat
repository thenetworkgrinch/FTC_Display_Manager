@echo off
title FTC Display Pi - Setup
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_display_pi.ps1" %*
pause
