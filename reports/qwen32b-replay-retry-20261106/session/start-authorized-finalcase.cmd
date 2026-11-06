@echo off
chcp 65001 >nul
title 32B head_tail-warm4 - server authentication
"C:\Users\feiya\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" -B -X utf8 "C:\pim_gemv\reports\qwen32b-replay-retry-20261106\session\auth_entry.py"
pause
