@echo off
rem Rechtsklick auf diese Datei: Als Administrator ausfuehren
cd /d "%~dp0"
py -3 mastiffos_flasher.py || python mastiffos_flasher.py
pause
