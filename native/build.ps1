[CmdletBinding(DefaultParameterSetName='Installed')]
param(
    [Parameter(Mandatory,ParameterSetName='Installed')][string]$OfflineRoot,
    [Parameter(Mandatory,ParameterSetName='References')][string]$ManagedDirectory,
    [Parameter(Mandatory,ParameterSetName='References')][string]$LoaderDirectory,
    [Parameter(Mandatory)][string]$OutputDirectory,
    [Parameter(Mandatory)][string]$BoardLibrary,
    [Parameter(ParameterSetName='Installed')][switch]$LocalSession
)
# The default remains a compile check. A private session only builds the lobby.
$ErrorActionPreference = "Stop"
if ($PSCmdlet.ParameterSetName -eq 'References') {
    $managed = (Resolve-Path -LiteralPath $ManagedDirectory).Path
    $core = (Resolve-Path -LiteralPath $LoaderDirectory).Path
    $root = $managed
} else {
    $root = (Resolve-Path -LiteralPath $OfflineRoot).Path.TrimEnd('\')
    $core = Join-Path $root 'BepInEx\core'
    $managed = Join-Path $root 'Hearthstone_Data\Managed'
    if ($LocalSession -and !(Test-Path -LiteralPath "$root\BepInEx\plugins\SoloStone.Plugin.dll" -PathType Leaf)) {throw "SoloStone client required for local play"}
}
New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null
$lib = (Resolve-Path -LiteralPath $BoardLibrary).Path
$hash = (Get-FileHash -LiteralPath $lib -Algorithm SHA256).Hash
$names = @('LocalLobby','PracticeBoard')
$define = '/define:TAVERN_COMPILE_CHECK'
if ($LocalSession) {
    & python -B -X utf8 "$PSScriptRoot\play_local.py" --validate-build $root $OutputDirectory $lib $hash
    if ($LASTEXITCODE -ne 0) {throw 'Private session requires a verified engine and offline host'}
    $names = @('LocalLobby')
    $define = '/define:TAVERN_LOCAL_PLAY'
}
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
foreach ($name in $names) {
    $source = Get-Content "$PSScriptRoot\$name.cs.in" -Raw -Encoding UTF8
    if ($name -eq 'LocalLobby') {
        # Compile-only builds have no registration or legacy host implementation.
        if ($LocalSession) {
            $source += [Environment]::NewLine + (Get-Content "$PSScriptRoot\LegacyHost.cs.in" -Raw -Encoding UTF8)
        }
        foreach ($part in 'SessionChannel','LobbySession','UnityDiagnostics','TableState','MatchRecord','Combat','PlayerBook','Players','CustomRules','GalleryControl') {
            $source += [Environment]::NewLine + (Get-Content "$PSScriptRoot\$part.cs.in" -Raw -Encoding UTF8)
        }
    }
    $source += [Environment]::NewLine + $binding
    $src = Join-Path $OutputDirectory "$name.cs"
    [IO.File]::WriteAllText([IO.Path]::GetFullPath($src),$source,[Text.UTF8Encoding]::new($true))
    & "$env:windir\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo $define /target:library "/out:$OutputDirectory\$name.dll" "/r:$core\BepInEx.dll" "/r:$core\0Harmony.dll" @refs $src
    if ($LASTEXITCODE -ne 0) {throw "Build failed for $name"}
    if (!$LocalSession) {
        # Reject host metadata names and UTF-16 reflection literals in reference builds.
        $bytes = [IO.File]::ReadAllBytes((Join-Path $OutputDirectory "$name.dll"))
        $strings = [Text.Encoding]::ASCII.GetString($bytes).Replace([string][char]0, '')
        if ($strings -match 'SoloStone|LegacyHost|NativeUIProbe|NativeHiddenEntries') {
            throw "Unexpected host dependency in $name"
        }
    }
}
# Check only the explicit build outputs. No deployment or client data copying.
if ($LocalSession) {
    # play_local verifies the already audited QA provider separately. Never
    # grant the provider exception to the adapter or to the public build.
    & python -B -X utf8 "$PSScriptRoot\..\engine\release_audit.py" --prefix $root --prefix $HOME --prefix $lib "$OutputDirectory\LocalLobby.dll"
    if ($LASTEXITCODE -ne 0) {throw 'Private adapter audit failed'}
    return
}
& python -B -X utf8 "$PSScriptRoot\..\engine\release_audit.py" --prefix $root --prefix $core --prefix $managed --prefix $HOME --prefix $lib $lib "$OutputDirectory\LocalLobby.dll" "$OutputDirectory\PracticeBoard.dll"
if ($LASTEXITCODE -ne 0) {throw 'Private build needs review. Do not stage these binaries.'}
