@echo off
setlocal
cd /d "%~dp0"
for /f "usebackq delims=" %%V in (".nvmrc") do set "NODE_HOME=%~dp0..\.tools\node-v%%V-win-x64"
if exist "%NODE_HOME%\node.exe" (
  set "PATH=%NODE_HOME%;%PATH%"
  set "npm_config_prefix=%NODE_HOME%"
)
node -e "process.exit(process.versions.node.split('.')[0] === '24' ? 0 : 1)"
if errorlevel 1 (
  echo Install Node.js 24 LTS before starting DA-Agent.
  exit /b 1
)
if not exist node_modules\.bin\vite.cmd (
  call npm.cmd ci
  if errorlevel 1 exit /b 1
)
call npm.cmd run dev %*
