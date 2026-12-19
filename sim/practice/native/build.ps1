param(
    [Parameter(Mandatory)][string]$OfflineRoot,
    [Parameter(Mandatory)][string]$OutputDirectory,
    [Parameter(Mandatory)][string]$BoardLibrary
)
# Build only. Deployment remains separate from source and from the original client.
$ErrorActionPreference = "Stop"
$root = (Resolve-Path -LiteralPath $OfflineRoot).Path.TrimEnd('\')
$core = Join-Path $root 'BepInEx\core'
$managed = Join-Path $root 'Hearthstone_Data\Managed'
if (!(Test-Path -LiteralPath "$root\BepInEx\plugins\SoloStone.Plugin.dll")) {throw "SoloStone client required"}
New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null
$refs = @('blizzard.bgsclient','blizzard.bgssdk','Blizzard.T5.Core','Blizzard.T5.UI.Core','Blizzard.T5.UberText.Runtime','Blizzard.T5.ServiceLocator','Assembly-CSharp','Assembly-CSharp-firstpass','PlayMaker','Blizzard.T5.Game',
    'UnityEngine','UnityEngine.CoreModule','UnityEngine.TextRenderingModule','UnityEngine.IMGUIModule',
    'UnityEngine.InputLegacyModule','UnityEngine.PhysicsModule') | ForEach-Object {"/r:$managed\$_.dll"}
foreach ($name in 'LocalLobby','PracticeBoard') {
    $source = (Get-Content "$PSScriptRoot\$name.cs.in" -Raw -Encoding UTF8).Replace('__OFFLINE_ROOT__',$root)
    if ($name -eq 'LocalLobby') {
        foreach ($part in 'LobbySession','UnityDiagnostics','TableState','Combat','PlayerBook','Players','CustomRules') {
            $source += [Environment]::NewLine + (Get-Content "$PSScriptRoot\$part.cs.in" -Raw -Encoding UTF8)
        }
    }
    if ($BoardLibrary) {
        $lib = (Resolve-Path -LiteralPath $BoardLibrary).Path
        $source = $source.Replace('__LAB_FILE__',$lib).Replace('__HASH__',(Get-FileHash -LiteralPath $lib).Hash)
    }
    $src = Join-Path $OutputDirectory "$name.cs"
    [IO.File]::WriteAllText([IO.Path]::GetFullPath($src),$source,[Text.UTF8Encoding]::new($true))
    & "$env:windir\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:library "/out:$OutputDirectory\$name.dll" "/r:$core\BepInEx.dll" "/r:$core\0Harmony.dll" @refs $src
    if ($LASTEXITCODE -ne 0) {throw "Build failed for $name"}
}
