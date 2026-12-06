@echo off
setlocal EnableExtensions DisableDelayedExpansion
if not exist "%~dp0portable\TimbreAnalyzerWebView2\TimbreAnalyzer.exe" (
  echo Desktop application is missing. Extract the complete release ZIP.
  pause
  exit /b 1
)
start "" "%~dp0portable\TimbreAnalyzerWebView2\TimbreAnalyzer.exe" %*
exit /b
