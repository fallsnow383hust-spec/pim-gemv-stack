@echo off
ssh -t -o BatchMode=yes -o ConnectTimeout=15 -i C:/Users/feiya/.ssh/id_ed25519_codex_pim_server pim-server "python3 -B /home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-capture-20261102-v1/launch_resume1.py --start"
exit /b %errorlevel%
