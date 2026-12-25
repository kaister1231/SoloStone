@echo off
setlocal
chcp 65001 >nul
set "TOOLS=%LOCALAPPDATA%\SoloStoneTavern"
set "TAVERN_SRC=%~dp0sim\practice\native"
echo SoloStone Offline Tavern - Windows x64
if /i "%~1"=="--launch" (
  if not exist "%TOOLS%\py.zip" echo 首次启动将联网下载并校验便携 Python。
  goto prepare
)
echo 请先阅读 sim\practice\native\NOTICE.md。仅限合法本地离线研究。
echo 需要联网下载 Python、Rust、AutoTavern 源码和 SoloStone 0.7.0，并在本机编译。
echo 默认先构建和检查，安装离线副本及防火墙规则前会再次询问。不会自动启动游戏。
if /i "%~1"=="--prepare-only" goto prepare
"%SystemRoot%\System32\choice.exe" /C YN /M "确认有权使用所需本地数据并继续？"
if not "%errorlevel%"=="1" exit /b 1
:prepare
echo 检查便携 Python，请稍候。
set "PYHOME=%TEMP%\TavernPython-%RANDOM%-%RANDOM%-%RANDOM%"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; $p=Join-Path $env:TOOLS 'py.zip'; $null=[IO.Directory]::CreateDirectory($env:TOOLS); if([IO.Directory]::Exists($env:PYHOME)){throw 'Temporary directory occupied'}; if(![IO.File]::Exists($p)){[Net.WebClient]::new().DownloadFile('https://www.python.org/ftp/python/3.13.12/python-3.13.12-embed-amd64.zip',$p)}; $hash=[BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([IO.File]::ReadAllBytes($p))).Replace('-',''); if($hash -ne '76F238F606250C87C6BEAC75DCCD35EE99070A13490555936ABB6CB64ECCE3D0'){throw 'Python hash mismatch. Check the cached py.zip.'}; Add-Type -AssemblyName System.IO.Compression.FileSystem; [IO.Compression.ZipFile]::ExtractToDirectory($p,$env:PYHOME)"
if errorlevel 1 goto failed
"%PYHOME%\python.exe" -I -B -X utf8 "%TAVERN_SRC%\setup_tavern.py" %*
set "TAVERN_RESULT=%ERRORLEVEL%"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "$p=Get-Item -LiteralPath $env:PYHOME; if($p.Parent.FullName -eq [IO.Path]::GetFullPath($env:TEMP).TrimEnd('\') -and $p.Name -match '^TavernPython-\d+-\d+-\d+$' -and !$p.LinkType -and !(Get-ChildItem -LiteralPath $p.FullName -Force -Directory)){Get-ChildItem -LiteralPath $p.FullName -File | Remove-Item; Remove-Item -LiteralPath $p.FullName}"
if not "%TAVERN_RESULT%"=="0" goto failed
if /i "%~1"=="--launch" exit /b 0
if /i not "%~1"=="--prepare-only" pause
exit /b 0
:failed
echo 安装未完成。请查看上面的错误信息。
if /i not "%~1"=="--prepare-only" pause
exit /b 1
