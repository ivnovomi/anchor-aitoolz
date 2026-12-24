@echo off
rem ANCHOR launcher for Windows shells (PowerShell, cmd). Same rules as bin/anchor:
rem uvx runs the commit pinned in ..\cli-version; only without uv, an installed anchor.exe.
rem bin/anchor (the plugin's hooks run it first) writes down the folder of the
rem environment uvx made for that commit; while it is there, its anchor.exe is
rem started directly, without the second or so uvx needs to find it.
rem
rem The marker is data, never code: cmd would read quotes, & or %% in it as part
rem of the script, so text holding any of " & | < > ^ %% !, or a line feed,
rem is not used at all (checked by :safe, with delayed expansion), and only then
rem expanded.
setlocal DisableDelayedExpansion
where uvx >nul 2>&1
if errorlevel 1 goto installed
set /p REF=<"%~dp0..\cli-version"
rem The same data folder, in the same order, as bin/anchor and
rem anchor-pre-edit: Claude Code's, the one the session-start hook passed on,
rem else a private one of this user (never a shared temporary folder).
set "DATA=%CLAUDE_PLUGIN_DATA%"
if not defined DATA set "DATA=%ANCHOR_PLUGIN_DATA%"
if not defined DATA if defined XDG_CACHE_HOME set "DATA=%XDG_CACHE_HOME%\anchor-plugin"
if not defined DATA if defined USERPROFILE set "DATA=%USERPROFILE%\.cache\anchor-plugin"
if not defined DATA goto uvx
call :safe DATA
if not "%SAFE%"=="1" goto uvx
set "ENVBIN="
if exist "%DATA%\cli-ready-%REF%" set /p ENVBIN=<"%DATA%\cli-ready-%REF%"
if not defined ENVBIN goto uvx
call :safe ENVBIN
if not "%SAFE%"=="1" goto uvx
if "%ENVBIN%"=="uvx" goto uvx
rem The marker decides which program runs: only a folder inside uv's cache
rem is started directly. Anything else goes through uvx.
set "ENVBIN=%ENVBIN:/=\%"
if not "%ENVBIN:..=%"=="%ENVBIN%" goto uvx
set "UVCACHE=%UV_CACHE_DIR%"
if not defined UVCACHE if defined LOCALAPPDATA set "UVCACHE=%LOCALAPPDATA%\uv\cache"
if not defined UVCACHE goto uvx
call :safe UVCACHE
if not "%SAFE%"=="1" goto uvx
set "UVCACHE=%UVCACHE:/=\%"
if "%UVCACHE:~-1%"=="\" set "UVCACHE=%UVCACHE:~0,-1%"
call set "TAIL=%%ENVBIN:*%UVCACHE%\=%%"
if /i not "%UVCACHE%\%TAIL%"=="%ENVBIN%" goto uvx
if exist "%ENVBIN%\anchor.exe" goto direct
:uvx
uvx --from "git+https://github.com/ivnovomi/anchor-aitoolz@%REF%" anchor %*
exit /b %ERRORLEVEL%
:direct
"%ENVBIN%\anchor.exe" %*
exit /b %ERRORLEVEL%
:installed
for /f "delims=" %%p in ('where anchor.exe 2^>nul') do (
  "%%p" %*
  exit /b %ERRORLEVEL%
)
echo anchor: ANCHOR needs uv to run ^(https://docs.astral.sh/uv/^). Ask the user to install uv, then restart the session. 1>&2
exit /b 127

:safe
rem SAFE=1 if the variable named %1 holds none of " & | < > ^ %% ! or a line feed
rem First, with delayed expansion (its text is never parsed as script): no
rem quotes, & | < > or %%. Then, now safe to expand normally: no ! or ^.
set "SAFE=0"
setlocal EnableDelayedExpansion
set "T=!%1!"
rem A line feed (a marker with LF-only lines) would end a line of this
rem script. LF holds one; the two empty lines after the caret are needed.
set LF=^


for %%n in ("!LF!") do set "T=!T:%%~n=!"
set "T=!T:"=!"
set "T=!T:&=!"
set "T=!T:|=!"
set "T=!T:<=!"
set "T=!T:>=!"
set "T=!T:%%=!"
set "OK=0"
if "!T!"=="!%1!" set "OK=1"
endlocal & set "OK=%OK%"
if not "%OK%"=="1" exit /b 0
setlocal DisableDelayedExpansion
call set "T=%%%1%%"
set "U=%T:!=%"
set "U=%U:^=%"
if not "%U%"=="%T%" (endlocal & exit /b 0)
endlocal & set "SAFE=1"
exit /b 0
