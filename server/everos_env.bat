@echo off
rem ============================================================
rem  EverOS Windows 运行环境（fcntl shim 注入）
rem  用法：在启动 everos 之前 call 本脚本，或直接使用
rem        scripts\everos.bat / scripts\everos-server.bat
rem ============================================================
set "EVEROS_SHIM_DIR=%~dp0winshim"
if defined PYTHONPATH (
    set "PYTHONPATH=%EVEROS_SHIM_DIR%;%PYTHONPATH%"
) else (
    set "PYTHONPATH=%EVEROS_SHIM_DIR%"
)
