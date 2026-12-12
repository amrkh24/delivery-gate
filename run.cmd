@echo off
rem delivery-gate launcher: system Python if it is 3.8 or newer, otherwise the bundled one.
setlocal
set "HERE=%~dp0"
set "PY="
set "PYARGS="
where python >nul 2>&1
if not errorlevel 1 (
  python -c "import sys;raise SystemExit(0 if sys.version_info>=(3,8) else 1)" >nul 2>&1
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  where py >nul 2>&1
  if not errorlevel 1 (
    py -3 -c "import sys;raise SystemExit(0 if sys.version_info>=(3,8) else 1)" >nul 2>&1
    if not errorlevel 1 (
      set "PY=py"
      set "PYARGS=-3"
    )
  )
)
if not defined PY set "PY=%HERE%python\python.exe"
"%PY%" %PYARGS% "%HERE%cli\delivery_gate.py" %*
exit /b %ERRORLEVEL%
