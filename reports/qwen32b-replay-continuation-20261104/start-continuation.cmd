@echo off
ssh -tt -i C:/Users/feiya/.ssh/id_ed25519_codex_pim_server -o ServerAliveInterval=15 pim-server python3 -B /home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-replay-20261104-cont1/start_service.py
pause
