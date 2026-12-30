@echo off
rem SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
rem SPDX-License-Identifier: AGPL-3.0-only
rem Start Sidon on Windows. The first start installs what it needs into .venv.
setlocal
set "HERE=%~dp0"
set "PY=%HERE%.venv\Scripts\python.exe"
set "STAMP=%HERE%.venv\sidon-installed.txt"
rem The stamp is a copy of pyproject.toml from the last install. An update can bring a new one.
"%PY%" -c "" >nul 2>&1 && fc /b "%HERE%pyproject.toml" "%STAMP%" >nul 2>&1 && goto start
echo Sidon installs what it needs. This happens once. 1>&2
"%PY%" -c "" >nul 2>&1 && goto install
if exist "%HERE%.venv" rmdir /s /q "%HERE%.venv"
set "FOUND="
for %%P in ("py -3" "python" "python3") do if not defined FOUND %%~P -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1 && set "FOUND=%%~P"
if not defined FOUND goto nopython
%FOUND% -m venv "%HERE%.venv" 1>&2 || goto nopython
:install
"%PY%" -m pip --version >nul 2>&1 || "%PY%" -m ensurepip >nul
"%PY%" -m pip install --quiet --disable-pip-version-check -e "%HERE%." 1>&2 || goto noinstall
copy /y "%HERE%pyproject.toml" "%STAMP%" >nul
:start
rem Always use the code in this folder, also after somebody copies or moves the folder.
set "PYTHONPATH=%HERE%src"
rem "exit" is on the same line, because an update can replace this file while it runs. It gives the result of Sidon,
rem 0 for good. "exit /b" without a number always says 0.
"%PY%" -m sidon %* & if errorlevel 3 (exit /b 3) else if errorlevel 2 (exit /b 2) else if errorlevel 1 (exit /b 1) else if errorlevel 0 (exit /b 0) else exit /b 1
:nopython
echo Sidon needs Python 3.11 or newer. Get it from https://www.python.org/downloads/ and start again. 1>&2
exit /b 1
:noinstall
echo Sidon could not install what it needs. Check the internet connection and start again. 1>&2
exit /b 1
