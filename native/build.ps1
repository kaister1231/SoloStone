param(
    [Parameter(Mandatory)][string]$OfflineRoot,
    [Parameter(Mandatory)][string]$OutputDirectory,
    [Parameter(Mandatory)][string]$BoardLibrary
)
# Compile check only. Do not register a plugin without an approved player provider.
$ErrorActionPreference = "Stop"
$root = (Resolve-Path -LiteralPath $OfflineRoot).Path.TrimEnd('\')
$core = Join-Path $root 'BepInEx\core'
$managed = Join-Path $root 'Hearthstone_Data\Managed'
if (!(Test-Path -LiteralPath "$root\BepInEx\plugins\SoloStone.Plugin.dll")) {throw "SoloStone client required"}
New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null
$lib = (Resolve-Path -LiteralPath $BoardLibrary).Path
$hash = (Get-FileHash -LiteralPath $lib -Algorithm SHA256).Hash
# Keep the offline-copy restriction without publishing the install path.
$salt = [Guid]::NewGuid().ToString('N')
$sha = [Security.Cryptography.SHA256]::Create()
try {
    $bytes = [Text.Encoding]::UTF8.GetBytes($salt + $root.ToUpperInvariant())
    $guard = [BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-','')
} finally { $sha.Dispose() }
$binding = Get-Content -LiteralPath "$PSScriptRoot\EngineBinding.cs.in" -Raw -Encoding UTF8
$binding = $binding.Replace('__ROOT_SALT__',$salt).Replace('__ROOT_HASH__',$guard).Replace('__HASH__',$hash)
$refs = @('blizzard.bgsclient','blizzard.bgssdk','Blizzard.T5.Core','Blizzard.T5.UI.Core','Blizzard.T5.UberText.Runtime','Blizzard.T5.ServiceLocator','Assembly-CSharp','Assembly-CSharp-firstpass','PlayMaker','Blizzard.T5.Game',
    'UnityEngine','UnityEngine.CoreModule','UnityEngine.TextRenderingModule','UnityEngine.IMGUIModule',
    'UnityEngine.InputLegacyModule','UnityEngine.PhysicsModule') | ForEach-Object {"/r:$managed\$_.dll"}
foreach ($name in 'LocalLobby','PracticeBoard') {
    $source = Get-Content "$PSScriptRoot\$name.cs.in" -Raw -Encoding UTF8
    if ($name -eq 'LocalLobby') {
        foreach ($part in 'LobbySession','UnityDiagnostics','TableState','Combat','PlayerBook','Players','CustomRules') {
            $source += [Environment]::NewLine + (Get-Content "$PSScriptRoot\$part.cs.in" -Raw -Encoding UTF8)
        }
    }
    $source += [Environment]::NewLine + $binding
    $src = Join-Path $OutputDirectory "$name.cs"
    [IO.File]::WriteAllText([IO.Path]::GetFullPath($src),$source,[Text.UTF8Encoding]::new($true))
    & "$env:windir\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /define:TAVERN_COMPILE_CHECK /target:library "/out:$OutputDirectory\$name.dll" "/r:$core\BepInEx.dll" "/r:$core\0Harmony.dll" @refs $src
    if ($LASTEXITCODE -ne 0) {throw "Build failed for $name"}
}
# Check only the explicit build outputs. No deployment or client data copying.
& python -B -X utf8 "$PSScriptRoot\..\engine\release_audit.py" --prefix $root --prefix $HOME --prefix $lib $lib "$OutputDirectory\LocalLobby.dll" "$OutputDirectory\PracticeBoard.dll"
if ($LASTEXITCODE -ne 0) {throw 'Private build needs review. Do not stage these binaries.'}
