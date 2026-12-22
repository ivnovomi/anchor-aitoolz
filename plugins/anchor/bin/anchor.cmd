@echo off
rem ANCHOR launcher for Windows shells (PowerShell, cmd). Same rules as bin/anchor:
rem an installed anchor.exe wins; otherwise uvx runs the commit pinned in ..\cli-version.
setlocal
for /f "delims=" %%p in ('where anchor.exe 2^>nul') do (
  "%%p" %*
  exit /b %ERRORLEVEL%
)
where uvx >nul 2>&1
if errorlevel 1 (
  echo anchor: ANCHOR needs uv to run ^(https://docs.astral.sh/uv/^). Ask the user to install uv, then restart the session. 1>&2
  exit /b 127
)
set /p REF=<"%~dp0..\cli-version"
uvx --from "git+https://github.com/ivnovomi/anchor-aitoolz@%REF%" anchor %*
exit /b %ERRORLEVEL%
