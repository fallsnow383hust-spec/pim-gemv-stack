@echo off
ssh -t -o BatchMode=yes -o ConnectTimeout=12 -i C:/Users/feiya/.ssh/id_ed25519_codex_pim_server pim-server "python3 -B /home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-timing-input-v1/reference_round2.py --start"
if errorlevel 1 exit /b %errorlevel%
powershell.exe -NoProfile -File "%~dp0connect-timing-input.ps1"
exit /b %errorlevel%
