$ErrorActionPreference = 'Stop'
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $compiler)) {
    $compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
}
Push-Location $PSScriptRoot
try {
    New-Item -ItemType Directory -Path build -Force | Out-Null
    & .\asset\CameraIcon.ps1
    & $compiler /nologo /target:winexe /optimize+ /codepage:65001 /win32icon:build\camera.ico /out:ChisCameraMerge.exe /reference:System.Drawing.dll /reference:System.Windows.Forms.dll Merger.cs CameraImage.cs SavePreview.cs FolderPicker.cs
    if ($LASTEXITCODE) { throw 'C# compilation failed' }
} finally {
    Pop-Location
}
