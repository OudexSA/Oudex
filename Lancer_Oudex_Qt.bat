@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=.venv_qt\Scripts\python.exe"
set "INSTALLED=.venv_qt\requirements_installed.txt"

if not exist "%PYTHON%" (
    py -3 -m venv .venv_qt || python -m venv .venv_qt || goto :error
)
"%PYTHON%" -c "import sys; sys.exit(sys.version_info < (3, 12))" || goto :old_python

rem Internet is only needed the first time, and when requirements_qt.txt has changed.
fc /b requirements_qt.txt "%INSTALLED%" >nul 2>&1
if errorlevel 1 (
    "%PYTHON%" -m pip install -r requirements_qt.txt || goto :error
    copy /y requirements_qt.txt "%INSTALLED%" >nul
)

"%PYTHON%" main_qt.py || goto :error
exit /b 0

:old_python
echo.
echo Oudex a besoin de Python 3.12 ou plus recent.
echo Installez-le, supprimez le dossier .venv_qt, puis relancez ce fichier.
pause
exit /b 1

:error
echo.
echo Echec du lancement Oudex.
pause
exit /b 1
