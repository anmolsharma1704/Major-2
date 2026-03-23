@echo off
echo Starting CodeSense Backend...
uvicorn main:app --reload
pause
