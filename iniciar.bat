@echo off
setlocal
chcp 65001 >nul
title VetCare
cd /d "%~dp0"

echo.
echo  ===== VetCare =====
echo  Pasta: %cd%
echo.

if not exist "requirements.txt" (
    echo  ERRO: este arquivo precisa ficar na mesma pasta do requirements.txt.
    echo  Se voce abriu direto de dentro do .zip, extraia o zip primeiro.
    goto :fim
)

rem ---------------------------------------------------------------
rem 1) Ambiente ja preparado? Pula direto para as bibliotecas.
rem ---------------------------------------------------------------
if exist ".venv\Scripts\python.exe" goto :dependencias

rem ---------------------------------------------------------------
rem 2) Procura um Python 3.10 ou mais novo
rem ---------------------------------------------------------------
call :procurar_python
if defined PY goto :criar_ambiente

echo  Python 3.10 ou mais novo nao foi encontrado.
echo  Vou instalar o Python 3.12 (so para este usuario, sem senha de administrador).
echo  Precisa de internet. Isso pode levar alguns minutos...
echo.

rem 2a) Tenta pelo winget (Windows 10/11 atualizados)
where winget >nul 2>&1
if errorlevel 1 goto :baixar_instalador
winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
call :procurar_python
if defined PY goto :criar_ambiente

:baixar_instalador
rem 2b) Sem winget (ou se falhou): baixa o instalador oficial do python.org
echo  Baixando o instalador do python.org...
set "INSTALADOR=%TEMP%\python-3.12.8-amd64.exe"
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol='Tls12'; Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe' -OutFile '%INSTALADOR%' -UseBasicParsing"
if not exist "%INSTALADOR%" (
    echo.
    echo  ERRO: nao consegui baixar o Python. Verifique a internet.
    echo  Ou instale manualmente pelo site python.org, marcando "Add python.exe to PATH",
    echo  e depois abra este arquivo de novo.
    goto :fim
)
echo  Instalando o Python...
"%INSTALADOR%" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 InstallLauncherAllUsers=0 Include_test=0
call :procurar_python
if defined PY goto :criar_ambiente

echo.
echo  O Python foi instalado, mas o Windows ainda nao o encontrou.
echo  FECHE esta janela e abra o iniciar.bat de novo.
goto :fim

:criar_ambiente
echo  Usando: %PY%
echo  Preparando o ambiente (so na primeira vez)...
"%PY%" -m venv .venv
if errorlevel 1 (
    echo  ERRO ao criar o ambiente virtual.
    goto :fim
)

:dependencias
rem ---------------------------------------------------------------
rem 3) Garante as bibliotecas (instala se faltar alguma)
rem ---------------------------------------------------------------
".venv\Scripts\python.exe" -c "import starlette, uvicorn, jwt" >nul 2>&1
if not errorlevel 1 goto :dados
echo  Instalando bibliotecas (precisa de internet, so na primeira vez)...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
    echo.
    echo  ERRO ao instalar as bibliotecas. Verifique a internet e abra este arquivo de novo.
    goto :fim
)

:dados
rem ---------------------------------------------------------------
rem 4) Dados de demonstracao na primeira vez
rem ---------------------------------------------------------------
if not exist "vetcare.db" (
    echo  Criando os dados de demonstracao...
    ".venv\Scripts\python.exe" -m vetcare.dados_exemplo
)

rem ---------------------------------------------------------------
rem 5) Sobe o sistema e abre o navegador
rem ---------------------------------------------------------------
start "" cmd /c "timeout /t 4 >nul & start http://127.0.0.1:8000"
echo.
echo  Sistema em http://127.0.0.1:8000
echo  Login: admin@vetcare.local  /  Admin@123
echo  Para desligar, feche esta janela.
echo.
".venv\Scripts\python.exe" -m vetcare

:fim
echo.
pause
exit /b

rem ===============================================================
rem Procura um python.exe 3.10+ e guarda o caminho em PY.
rem Olha o launcher "py", o "python" do PATH e as pastas padrao
rem de instalacao (funciona logo depois de instalar, sem reabrir).
rem ===============================================================
:procurar_python
set "PY="
for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable) if sys.version_info >= (3, 10) else None" 2^>nul') do set "PY=%%P"
if defined PY exit /b
for /f "delims=" %%P in ('python -c "import sys; print(sys.executable) if sys.version_info >= (3, 10) else None" 2^>nul') do set "PY=%%P"
if defined PY exit /b
for %%V in (313 312 311 310) do (
    if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
    if not defined PY if exist "%ProgramFiles%\Python%%V\python.exe" set "PY=%ProgramFiles%\Python%%V\python.exe"
)
exit /b
