@echo off
"%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\native\powershell\pwsh.exe" -NoProfile -File "%~dp0connect-timing-input.ps1" -ServiceStream -StartIfAbsent
exit /b %errorlevel%
