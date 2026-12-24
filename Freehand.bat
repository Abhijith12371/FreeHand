@echo off
setlocal
cd /d "%~dp0"
if not exist "freehand\__main__.py" goto :notextracted
if exist ".venv\ready.txt" goto :start

echo.
echo  Setting up Freehand. This happens once and can take 5 to 15 minutes.
echo  Please keep this window open.
echo.
call :findpython
if not defined PY call :getpython
if not defined PY goto :nopython
%PY% -m venv .venv || goto :failed
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt || goto :failed
if exist "%SystemRoot%\System32\nvcuda.dll" (
  echo.
  echo  NVIDIA graphics card found. Getting the files that make speech faster, about 2 GB on disk...
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements-nvidia.txt || echo  That did not work. Freehand will use the processor for speech instead.
)
echo ok> ".venv\ready.txt"

:start
start "" ".venv\Scripts\pythonw.exe" -m freehand
exit /b 0

:findpython
set "PY="
for %%V in (3.12 3.13 3.11 3.10) do if not defined PY py -%%V -c "" >nul 2>&1 && set "PY=py -%%V"
if not defined PY python -c "import sys; sys.exit(not (3,10) <= sys.version_info[:2] <= (3,13))" >nul 2>&1 && set "PY=python"
if not defined PY if exist "%LocalAppData%\Programs\Python\Python312\python.exe" set PY="%LocalAppData%\Programs\Python\Python312\python.exe"
exit /b 0

:getpython
where winget >nul 2>&1 || exit /b 0
echo  Freehand needs Python 3.10 to 3.13, which is free and was not found on this PC.
choice /c YN /m " Install Python 3.12 from python.org now"
if errorlevel 2 exit /b 0
winget install -e --id Python.Python.3.12 --scope user
call :findpython
exit /b 0

:nopython
echo.
echo  Please install Python 3.12 from https://www.python.org/downloads/ and then open Freehand.bat again.
pause
exit /b 1

:notextracted
echo.
echo  Please extract the zip first: right-click it, choose Extract All, then open Freehand.bat in the new folder.
pause
exit /b 1

:failed
echo.
echo  Setup did not finish. Check your internet connection and open Freehand.bat again: it carries on from here.
pause
exit /b 1
