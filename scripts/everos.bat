@echo off
chcp 65001 >nul
rem ============================================================
rem  everos CLI（Windows）——自动注入 fcntl shim，UTF-8 输出
rem  用法：scripts\everos.bat <everos 子命令...>
rem ============================================================
call "%~dp0..\server\everos_env.bat"
everos %*
