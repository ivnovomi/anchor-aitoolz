@echo off
rem ANCHOR launcher for Windows shells (PowerShell, cmd). Same rules as bin/anchor:
rem uvx runs the commit pinned in ..\cli-version; only without uv, an installed anchor.exe.
setlocal
where uvx >nul 2>&1
if errorlevel 1 goto installed
set /p REF=<"%~dp0..\cli-version"
uvx --from "git+https://github.com/ivnovomi/anchor-aitoolz@%REF%" anchor %*
exit /b %ERRORLEVEL%
:installed
for /f "delims=" %%p in ('where anchor.exe 2^>nul') do (
  "%%p" %*
  exit /b %ERRORLEVEL%
)
echo anchor: ANCHOR needs uv to run ^(https://docs.astral.sh/uv/^). Ask the user to install uv, then restart the session. 1>&2
exit /b 127
