@echo off
REM Path ESTAVEL. NUNCA renomear ao mudar versao — os atalhos da Area de Trabalho
REM apontam para iniciar-rede.bat / iniciar.bat. Atualize o CONTEUDO deste arquivo.
REM Sistema ao vivo = ESTA pasta. Na empresa: Y: ou Z:\...\Sistema Vortech.
REM Cada PC Windows sobe o Flask daqui. Base viva = data\vortech.db nesta pasta.
REM OneDrive e so codigo/backup - use o atalho da pasta de rede.
setlocal EnableExtensions
set "PASTA=%~dp0"
pushd "%PASTA%"
if errorlevel 1 goto err_pasta
title Vortech Sites V02
set "PYTHONUNBUFFERED=1"

echo.
echo  Vortech Sites V02 - esta pasta, neste PC
echo  Pasta: %CD%
echo.

if not exist "%CD%\app.py" goto err_app
if not exist "%CD%\data" mkdir "%CD%\data" 2>nul
set "TESTE_ESCRITA=%CD%\data\._escrita.tmp"
if exist "%TESTE_ESCRITA%" del /q "%TESTE_ESCRITA%" >nul 2>&1
echo ok>"%TESTE_ESCRITA%" 2>nul
if not exist "%TESTE_ESCRITA%" goto err_ro
del /q "%TESTE_ESCRITA%" >nul 2>&1

set "PY="
where py >nul 2>&1 && set "PY=py -3"
if not defined PY where python >nul 2>&1 && set "PY=python"
if not defined PY where python3 >nul 2>&1 && set "PY=python3"
if not defined PY goto err_py

echo  Python encontrado:
%PY% --version
echo.

%PY% -c "import flask,openpyxl,reportlab" >nul 2>&1
if errorlevel 1 goto instala_deps
goto deps_ok

:instala_deps
echo  Instalando dependencias se faltar...
%PY% -m ensurepip --upgrade >nul 2>&1
if exist "%CD%\requirements.txt" goto pip_req
%PY% -m pip install "flask>=3.0" "openpyxl>=3.1" "reportlab>=4.0" "pillow>=10.0"
goto pip_done
:pip_req
%PY% -m pip install -r "%CD%\requirements.txt"
:pip_done
if errorlevel 1 goto err_deps

:deps_ok
if exist "%CD%\data\modo_rede.flag" set "VORTECH_REDE=1"
echo  Base: data\vortech.db DESTA pasta. Na empresa, a da rede.
echo  Porta 5057 neste PC - http://127.0.0.1:5057
echo  Celular/Mac: so se ESTE Windows estiver com esta janela aberta.
echo  SQLite em rede com varios Flask: pode haver espera.
echo  Deixe esta janela aberta enquanto usar o sistema.
echo.
netsh advfirewall firewall add rule name="Vortech Sites 5057" dir=in action=allow protocol=TCP localport=5057 >nul 2>&1

netstat -ano | findstr /C:":5057 " | findstr /C:"LISTENING" >nul 2>&1
if not errorlevel 1 goto mata_porta
goto porta_ok

:mata_porta
echo  AVISO: porta 5057 ja em uso. Encerrando copia antiga neste PC...
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /C:":5057 " ^| findstr /C:"LISTENING"') do (
  if not "%%P"=="0" taskkill /F /PID %%P >nul 2>&1
)
timeout /t 1 /nobreak >nul
netstat -ano | findstr /C:":5057 " | findstr /C:"LISTENING" >nul 2>&1
if not errorlevel 1 goto err_porta

:porta_ok
echo.
echo  Iniciando servidor e abrindo o navegador...
echo.
%PY% -u "%CD%\app.py"
set "CODIGO=%ERRORLEVEL%"
if "%CODIGO%"=="0" goto encerrar
if "%CODIGO%"=="3" goto err_ro_py
if "%CODIGO%"=="4" goto err_porta
if "%CODIGO%"=="5" goto reiniciado
echo.
echo  O servidor caiu com codigo %CODIGO%. Nao reinicia em loop.
echo.
pause
popd
exit /b %CODIGO%

REM Codigo 5 = botao Atualizar programa. Fecha esta janela sem pausa.
REM reiniciar_programa.py abre de novo este .bat quando a porta estiver livre.
:reiniciado
popd
exit /b 0

:encerrar
echo.
echo  O sistema foi encerrado.
pause
popd
exit /b 0

:err_pasta
echo.
echo  ERRO: nao consegui entrar na pasta do sistema.
echo  Caminho: %PASTA%
echo  Conecte Y: ou Z: e abra o .bat de dentro da pasta.
echo.
pause
exit /b 1

:err_app
echo  ERRO: app.py nao esta nesta pasta.
echo  Abra iniciar.bat de DENTRO da pasta do sistema.
echo.
pause
popd
exit /b 1

:err_ro
echo  ERRO: esta pasta data\ esta somente leitura neste PC.
echo  O SQLite precisa gravar o journal em data\.
echo  Peca ao TI: Modificar em data\ para Usuarios autenticados.
echo  Codigo permanece so leitura para os outros.
echo  Nao reinicia em loop.
echo.
pause
popd
exit /b 3

:err_ro_py
echo.
echo  Encerrado codigo 3: pasta data\ somente leitura. Nao reinicia.
echo  TI: Modificar em data\. Codigo do app continua RX.
echo.
pause
popd
exit /b 3

:err_py
echo  Python nao foi encontrado neste computador.
echo  Instale o Python 3 com a opcao Add python.exe to PATH.
echo.
start https://www.python.org/downloads/
pause
popd
exit /b 1

:err_deps
echo.
echo  Nao foi possivel instalar as dependencias.
echo.
pause
popd
exit /b 1

:err_porta
echo.
echo  ERRO: porta 5057 continua ocupada.
echo  Feche a outra janela preta do Vortech Sites e tente de novo.
echo  Ou abra http://127.0.0.1:5057 - pode ser a copia antiga.
echo.
pause
popd
exit /b 4
