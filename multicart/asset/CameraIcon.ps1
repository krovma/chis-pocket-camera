# Match the camera and inverted palette in the menu ROM's title bar.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$icons = (Get-Content -Raw -LiteralPath "$PSScriptRoot\icons.txt") -split '\r?\n\r?\n'
$camera = ($icons -cmatch '^camera\r?\n') -split '\r?\n' | Select-Object -Skip 1
$source = Get-Content -Raw -LiteralPath "$PSScriptRoot\..\menu.asm"
if ($source -notmatch '(?m)^Palette:\s+dw\s+([^\r\n;]+)') { throw 'Missing menu palette' }
$colors = foreach ($word in $Matches[1].Split(',')) {
    $rgb = [Convert]::ToInt32($word.Trim().TrimStart('$'),16)
    $channels = foreach ($shift in 0,5,10) { [Math]::Round((($rgb -shr $shift) -band 31) * 255 / 31) }
    [Drawing.Color]::FromArgb($channels[0],$channels[1],$channels[2])
}
if (!$camera -or $colors.Count -ne 4) { throw 'Invalid camera or palette' }

# Use nearest-neighbor scaling to keep the camera's pixel edges sharp.
$sizes = 16,24,32,48,64,128,256
$icon = [IO.BinaryWriter]::new([IO.File]::Create("$PSScriptRoot\..\build\camera.ico"))
try {
    $icon.Write([uint16]0)
    $icon.Write([uint16]1)
    $icon.Write([uint16]$sizes.Count)
    $offset = 6 + 16 * $sizes.Count
    foreach ($size in $sizes) {
        $bitmap = [Drawing.Bitmap]::new($size,$size)
        $stream = [IO.MemoryStream]::new()
        try {
            # Keep every source pixel at 16 px. Larger sizes have a dark margin.
            $width = $camera[0].Length
            if ($size -gt $width) { $width += 2 }
            $scale = $size / $width
            for ($y=0; $y -lt $size; $y++) {
                $row = [Math]::Floor(($y+0.5-$size/2)/$scale + $camera.Count/2)
                for ($x=0; $x -lt $size; $x++) {
                    $col = [Math]::Floor(($x+0.5-$size/2)/$scale + $camera[0].Length/2)
                    $color = 3
                    if ($row -ge 0 -and $row -lt $camera.Count -and $col -ge 0 -and $col -lt $camera[0].Length) {
                        $pixel = $camera[$row][$col]
                        if ($pixel -ne '.') { $color = 3 - [int]([string]$pixel) }
                    }
                    $bitmap.SetPixel($x,$y,$colors[$color])
                }
            }
            $bitmap.Save($stream,[Drawing.Imaging.ImageFormat]::Png)
            # Each ICO directory entry points to one PNG. A zero dimension means 256.
            $icon.Write([byte]($size % 256))
            $icon.Write([byte]($size % 256))
            $icon.Write([uint16]0)
            $icon.Write([uint16]1)
            $icon.Write([uint16]32)
            $icon.Write([uint32]$stream.Length)
            $icon.Write([uint32]$offset)
            $next = $icon.BaseStream.Position
            $icon.BaseStream.Position = $offset
            $icon.Write($stream.ToArray())
            $offset += $stream.Length
            $icon.BaseStream.Position = $next
        } finally {
            $stream.Dispose()
            $bitmap.Dispose()
        }
    }
} finally {
    $icon.Dispose()
}
