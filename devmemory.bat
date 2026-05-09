@echo off
REM DevMemory launcher (Windows)
setlocal
set "SCRIPT_DIR=%~dp0"
where python >nul 2>nul
if %errorlevel% neq 0 (
  where py >nul 2>nul
  if %errorlevel% neq 0 (
    echo Python is required but was not found. Install from https://python.org
    exit /b 1
  )
  py "%SCRIPT_DIR%devmemory.py" %*
) else (
  python "%SCRIPT_DIR%devmemory.py" %*
)
