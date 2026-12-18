param(
    [Parameter(Mandatory)][string]$OfflineRoot,
    [Parameter(Mandatory)][string]$OutputDirectory,
    [Parameter(Mandatory)][string]$BoardLibrary,
    [switch]$Admission,
    [string]$Definitions
)
$ErrorActionPreference = "Stop"
$managed = (Resolve-Path -LiteralPath "$OfflineRoot\Hearthstone_Data\Managed").Path
$lib = (Resolve-Path -LiteralPath $BoardLibrary).Path
$inputs = @($managed)
if ($Definitions) {
    $inputs += (Resolve-Path -LiteralPath $Definitions).Path
} else {
    Write-Warning 'No local definition snapshot. Only synthetic packet tests, no card parity claim.'
}
New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null
$source = (Get-Content "$PSScriptRoot\TableChecks.cs.in" -Raw -Encoding UTF8) + [Environment]::NewLine +
    (Get-Content "$PSScriptRoot\TableState.cs.in" -Raw -Encoding UTF8) + [Environment]::NewLine +
    (Get-Content "$PSScriptRoot\PlayerBook.cs.in" -Raw -Encoding UTF8) + [Environment]::NewLine +
    (Get-Content "$PSScriptRoot\Combat.cs.in" -Raw -Encoding UTF8)
$source = $source.Replace('__LAB_FILE__',$lib).Replace('__HASH__',(Get-FileHash -LiteralPath $lib).Hash)
$src = Join-Path $OutputDirectory 'TableChecks.cs'
$exe = Join-Path $OutputDirectory 'TableChecks.exe'
[IO.File]::WriteAllText([IO.Path]::GetFullPath($src),$source,[Text.UTF8Encoding]::new($true))
if ($Admission) {
    # Reuse the repository's actual rule without requiring the full constructed
    # fixture collection. Run from the checkout with its pinned SDK.
    $repo = (Resolve-Path "$PSScriptRoot/../../..").Path
    $project = Join-Path $OutputDirectory 'TableAdmission.csproj'
    $repo = [Security.SecurityElement]::Escape($repo)
    $managedXml = [Security.SecurityElement]::Escape($managed)
    @"
<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>net10.0</TargetFramework>
    <OutputType>Exe</OutputType>
    <DefineConstants>ADMISSION</DefineConstants>
    <EnableDefaultCompileItems>false</EnableDefaultCompileItems>
    <NuGetAudit>false</NuGetAudit>
  </PropertyGroup>
  <ItemGroup>
    <Compile Include="TableChecks.cs" />
    <Compile Include="$repo/tests/native-match/NativeAdmission.cs" />
    <Compile Include="$repo/tests/shared/AdmissionFault.cs" />
    <Compile Include="$repo/engine/SabberStoneCore/src/Enums/Native.cs" />
    <Reference Include="Assembly-CSharp"><HintPath>$managedXml/Assembly-CSharp.dll</HintPath><Private>false</Private></Reference>
    <Reference Include="blizzard.bgsclient"><HintPath>$managedXml/blizzard.bgsclient.dll</HintPath><Private>false</Private></Reference>
  </ItemGroup>
</Project>
"@ | Set-Content -LiteralPath $project -Encoding utf8
    & dotnet run -c Release --project $project -- @inputs
    if ($LASTEXITCODE -ne 0) {throw "R7 checks failed"}
    return
}
& "$env:windir\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:exe /platform:x64 "/out:$exe" "/r:$managed\Assembly-CSharp.dll" "/r:$managed\blizzard.bgsclient.dll" $src
if ($LASTEXITCODE -ne 0) {throw "Table checks did not compile"}
& $exe @inputs
if ($LASTEXITCODE -ne 0) {throw "Table checks failed"}
