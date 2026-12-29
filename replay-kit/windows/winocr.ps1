# Windows PowerShell 5.1. Read one base64 PNG at a time from stdin.
# Only recognized words and their coordinates go back to the Python caller.
param([string]$Language = "")
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$script:writer = [IO.StreamWriter]::new([Console]::OpenStandardOutput(), [Text.UTF8Encoding]::new($false))

function Send-Reply([hashtable]$Data) {
    $text = ConvertTo-Json -InputObject $Data -Compress -Depth 5
    $script:writer.WriteLine('OCR:' + $text)
    $script:writer.Flush()
}

function Get-OperationResult([object]$Operation, [type]$ResultType) {
    $method = $script:adapter.MakeGenericMethod([type[]]@($ResultType))
    $task = $method.Invoke($null, [object[]]@($Operation))
    return $task.GetAwaiter().GetResult()
}

try {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
    $null = [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime]
    $null = [Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]
    $null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
    $null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
    $null = [Windows.Graphics.Imaging.BitmapPixelFormat, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
    $null = [Windows.Graphics.Imaging.BitmapAlphaMode, Windows.Graphics.Imaging, ContentType=WindowsRuntime]

    $script:adapter = [System.WindowsRuntimeSystemExtensions].GetMethods() |
        Where-Object {
            $_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and
            $_.GetGenericArguments().Length -eq 1 -and
            $_.GetParameters().Length -eq 1 -and
            $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
        } | Select-Object -First 1
    if ($null -eq $script:adapter) {
        throw "Windows Runtime task bridge unavailable. Use Windows PowerShell 5.1 on Windows 10 or 11."
    }
    $available = @([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages)
    $tags = @($available | ForEach-Object { $_.LanguageTag }) -join ', '
    $engine = $null
    if ($Language) {
        $preferred = [Windows.Globalization.Language]::new($Language)
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($preferred)
    } else {
        $english = $available | Where-Object { $_.LanguageTag -like 'en-*' } | Select-Object -First 1
        if ($null -ne $english) {
            $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($english)
        }
        if ($null -eq $engine) {
            $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
        }
    }
    if ($null -eq $engine) {
        throw "No Windows OCR pack for '$Language' or the user profile. Available OCR languages: [$tags]. Select an installed OCR language or an existing Tesseract installation."
    }
    Send-Reply @{ ok = $true; language = $engine.RecognizerLanguage.LanguageTag }
} catch {
    Send-Reply @{ ok = $false; error = $_.Exception.GetBaseException().Message }
    exit 1
}

while ($null -ne ($line = [Console]::In.ReadLine())) {
    $stream = $null
    $random = $null
    $bitmap = $null
    try {
        if ($line.Length -gt 9000000) { throw "OCR frame too large." }
        $bytes = [Convert]::FromBase64String($line)
        $stream = [IO.MemoryStream]::new($bytes, $false)
        $random = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($stream)
        $decoder = Get-OperationResult ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($random)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $maxSize = [Windows.Media.Ocr.OcrEngine]::MaxImageDimension
        if ($decoder.PixelWidth -gt $maxSize -or $decoder.PixelHeight -gt $maxSize) {
            throw "Frame exceeds Windows OCR MaxImageDimension $maxSize. Use fewer regions."
        }
        $operation = $decoder.GetSoftwareBitmapAsync(
            [Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,
            [Windows.Graphics.Imaging.BitmapAlphaMode]::Ignore
        )
        $bitmap = Get-OperationResult $operation ([Windows.Graphics.Imaging.SoftwareBitmap])
        $result = Get-OperationResult ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        $words = [Collections.Generic.List[object]]::new()
        foreach ($row in $result.Lines) {
            foreach ($word in $row.Words) {
                $rect = $word.BoundingRect
                $words.Add([object[]]@($rect.X, $rect.Y, $rect.Height, $word.Text))
            }
        }
        Send-Reply @{ ok = $true; words = $words.ToArray() }
    } catch {
        Send-Reply @{ ok = $false; error = $_.Exception.GetBaseException().Message }
    } finally {
        if ($null -ne $bitmap) { $bitmap.Dispose() }
        if ($null -ne $random) { $random.Dispose() }
        if ($null -ne $stream) { $stream.Dispose() }
    }
}
