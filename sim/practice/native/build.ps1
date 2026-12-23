param(
    [Parameter(Mandatory)][string]$OfflineRoot,
    [Parameter(Mandatory)][string]$OutputDirectory,
    [Parameter(Mandatory)][string]$BoardLibrary,
    [switch]$ReferencesOnly
)
# Build only. Deployment remains separate from source and from the original client.
$ErrorActionPreference = "Stop"
$root = (Resolve-Path -LiteralPath $OfflineRoot).Path.TrimEnd('\')
$core = Join-Path $root 'BepInEx\core'
$managed = Join-Path $root 'Hearthstone_Data\Managed'
if (!$ReferencesOnly -and !(Test-Path -LiteralPath "$root\BepInEx\plugins\SoloStone.Plugin.dll")) {throw "SoloStone client required"}
New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null
$refs = @('blizzard.bgsclient','blizzard.bgssdk','Blizzard.T5.Core','Blizzard.T5.UI.Core','Blizzard.T5.UberText.Runtime','Blizzard.T5.ServiceLocator','Assembly-CSharp','Assembly-CSharp-firstpass','PlayMaker','Blizzard.T5.Game',
    'UnityEngine','UnityEngine.CoreModule','UnityEngine.TextRenderingModule','UnityEngine.IMGUIModule',
    'UnityEngine.InputLegacyModule','UnityEngine.PhysicsModule') | ForEach-Object {"/r:$managed\$_.dll"}
$lib = (Resolve-Path -LiteralPath $BoardLibrary).Path
if (!(Test-Path -LiteralPath (Join-Path (Split-Path $lib) 'cards.json') -PathType Leaf)) {throw "Missing local cards.json"}
$loader = (Get-Content "$PSScriptRoot\PortableEngine.cs.in" -Raw -Encoding UTF8).Replace('__HASH__',(Get-FileHash -LiteralPath $lib).Hash)
$compiler = Join-Path (Split-Path (Get-Command dotnet).Source) "sdk\$(dotnet --version)\Roslyn\bincore\csc.dll"
if (!(Test-Path -LiteralPath $compiler)) {throw "Install the .NET SDK pinned in global.json"}
$framework = "$env:windir\Microsoft.NET\Framework64\v4.0.30319"
$OutputDirectory = (Resolve-Path -LiteralPath $OutputDirectory).Path
foreach ($name in 'LocalLobby','PracticeBoard') {
    $source = (Get-Content "$PSScriptRoot\$name.cs.in" -Raw -Encoding UTF8)
    if ($name -eq 'LocalLobby') {
        foreach ($part in 'LobbySession','UnityDiagnostics','TableState','Combat','PlayerBook','Players','CustomRules') {
            $source += [Environment]::NewLine + (Get-Content "$PSScriptRoot\$part.cs.in" -Raw -Encoding UTF8)
        }
    }
    $source += [Environment]::NewLine + $loader
    $src = Join-Path $OutputDirectory "$name.cs"
    [IO.File]::WriteAllText([IO.Path]::GetFullPath($src),$source,[Text.UTF8Encoding]::new($true))
    & dotnet $compiler /nologo /target:library /deterministic /debug- /noconfig /nostdlib "/pathmap:$OutputDirectory=/src" "/r:$framework\mscorlib.dll" "/r:$framework\System.dll" "/r:$framework\System.Core.dll" "/out:$OutputDirectory\$name.dll" "/r:$core\BepInEx.dll" "/r:$core\0Harmony.dll" @refs $src
    if ($LASTEXITCODE -ne 0) {throw "Build failed for $name"}
}
