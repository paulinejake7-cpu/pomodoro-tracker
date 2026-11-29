@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY goto nopython

%PY% --version
%PY% -c "import tkinter" >nul 2>nul
if errorlevel 1 goto notk

%PY% pomodoro_app.py
if errorlevel 1 goto failed
exit /b 0

:nopython
echo Python не найден. Установите Python 3.9 или новее с https://www.python.org/downloads/
echo и отметьте галочку Add python.exe to PATH.
echo Если открывается Microsoft Store, отключите заглушку: Параметры - Приложения - Псевдонимы выполнения приложения.
pause
exit /b 1

:notk
echo В этой установке Python нет tkinter.
echo Переустановите Python с python.org, выбрав Modify - tcl/tk and IDLE.
pause
exit /b 1

:failed
echo.
echo Программа завершилась с ошибкой. Текст ошибки выше. Пришлите его мне.
pause
exit /b 1
