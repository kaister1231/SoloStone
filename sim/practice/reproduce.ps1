$ErrorActionPreference="Stop"
$here=$PSScriptRoot
$temp=Join-Path ([IO.Path]::GetTempPath()) ("practice-"+[guid]::NewGuid())
New-Item -ItemType Directory $temp | Out-Null
git -C $here archive v0.6.0 -o "$temp/src.tar"
if($LASTEXITCODE){throw 'Fetch the v0.6.0 tag first'}
tar -xf "$temp/src.tar" -C $temp
if($LASTEXITCODE){throw 'Extraction failed'}
Push-Location $temp
try {
 $file='tests/ai/Program.cs'
 $code=Get-Content $file -Raw
 if(!$code.Contains('// --audit:')){throw 'Unexpected test runner'}
 $parts=foreach($f in 'turns.cs.txt','lethal.cs.txt'){Get-Content (Join-Path $here $f) -Raw}
 $code.Replace('// --audit:',($parts -join "`n")+"`n// --audit:") | Set-Content $file -Encoding utf8
 foreach($mode in '--bench','--puzzles'){
  dotnet run --project tests/ai/AiTests.csproj -c Release -p:NuGetAudit=false -- $mode
  if($LASTEXITCODE){throw "Failed $mode"}
 }
} finally {Pop-Location; Write-Host "Temporary build: $temp"}
