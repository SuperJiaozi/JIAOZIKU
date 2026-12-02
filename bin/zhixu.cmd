@echo off
setlocal
set "PYTHONPATH=%~dp0..\lib\python;%PYTHONPATH%"
if not defined ZHIXU_PYTHON set "ZHIXU_PYTHON=python"
"%ZHIXU_PYTHON%" -m zhixu %*
exit /b %errorlevel%
