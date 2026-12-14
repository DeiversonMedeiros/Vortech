@echo off
REM Path ESTAVEL do atalho da Area de Trabalho. NUNCA renomear ao mudar versao.
REM Atalho oficial: "Vortech Sites" -> este arquivo na pasta de rede (Y: ou Z:).
REM Aliases iniciar-rede-V01.bat / iniciar-rede-V02.bat so chamam este.
REM pushd mapeia UNC \\servidor\... para uma letra - cd /d em UNC fecha a janela.
setlocal EnableExtensions
set "PASTA=%~dp0"
pushd "%PASTA%"
if errorlevel 1 goto err_pasta
title Vortech Sites - Rede
set "VORTECH_REDE=1"

echo.
echo  Vortech Sites - pasta de REDE
echo  Pasta: %CD%
echo.

if not exist "%CD%\app.py" goto err_app
if not exist "%CD%\iniciar.bat" goto err_ini
call "%CD%\iniciar.bat"
set "CODIGO=%ERRORLEVEL%"
popd
exit /b %CODIGO%

:err_pasta
echo.
echo  ERRO: nao consegui entrar na pasta de rede.
echo  Caminho: %PASTA%
echo  Conecte Y: ou Z: e clique no atalho Vortech Sites da Area de Trabalho.
echo.
pause
exit /b 1

:err_app
echo  ERRO: app.py nao esta nesta pasta.
echo  Use Y: ou Z:\VORTECH\Sistema Vortech - Acesso Restrito.
echo.
pause
popd
exit /b 1

:err_ini
echo  ERRO: iniciar.bat nao esta nesta pasta.
echo.
pause
popd
exit /b 1
