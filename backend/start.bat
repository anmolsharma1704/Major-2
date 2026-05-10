@echo off
echo Starting CodeSense Backend...
if "%GEMINI_MODEL%"=="" set "GEMINI_MODEL=gemini-3.1-flash-lite"
if "%GEMINI_API_KEY%"=="" (
  echo GEMINI_API_KEY is not set. Gemini will be skipped and Phi3 fallback will be used.
)
uvicorn main:app --reload
pause
