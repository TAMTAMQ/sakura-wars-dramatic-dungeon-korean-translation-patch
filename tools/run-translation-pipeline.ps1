[CmdletBinding()]
param(
    [ValidateSet('Prepare', 'ExportText', 'ImportText', 'ExportVisual', 'ExportPng', 'ExportComparePng', 'InitVisualEdit', 'ImportPng', 'ExportCpk', 'ImportCpkPng', 'Validate', 'Build', 'All')]
    [string]$Mode = 'Build',

    [string]$Source = '',
    [string]$Base = '',
    [string]$TranslationTsv = '',
    [string]$VisualExportRoot = '',
    [string]$VisualPngRoot = '',
    [string]$Output = '',
    [string]$Python = '',
    [string]$Armips = ''
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if ([string]::IsNullOrWhiteSpace($Source)) { $Source = Join-Path $projectRoot 'Dramatic Dungeon Sakura Taisen Kimi Arugatame.nds' }
if ([string]::IsNullOrWhiteSpace($Base)) { $Base = Join-Path $projectRoot 'work\chinese-patched.nds' }
if ([string]::IsNullOrWhiteSpace($TranslationTsv)) { $TranslationTsv = Join-Path $projectRoot 'work\translations.tsv' }
if ([string]::IsNullOrWhiteSpace($VisualExportRoot)) { $VisualExportRoot = Join-Path $projectRoot 'work\visual-source' }
if ([string]::IsNullOrWhiteSpace($VisualPngRoot)) { $VisualPngRoot = Join-Path $projectRoot 'work\visual-png' }
if ([string]::IsNullOrWhiteSpace($Output)) { $Output = Join-Path $projectRoot 'out\dramatic-dungeon-kr-dev.nds' }
$sourceInventory = Join-Path $projectRoot 'work\nitrofs-inventory.json'
$baseInventory = Join-Path $projectRoot 'work\nitrofs-inventory-cn.json'
$outputInventory = Join-Path $projectRoot 'work\nitrofs-inventory-output.json'
$translationIndex = Join-Path $projectRoot 'assets\translation\index.json'
$visualIndex = Join-Path $projectRoot 'assets\visual\index.json'
$fontConfig = Join-Path $projectRoot 'config\font_layout.json'
$bannerConfig = Join-Path $projectRoot 'config\banner.json'
$lipsSpec = Join-Path $projectRoot 'assets\visual\lips-translation.json'
$visualEditRoot = Join-Path $projectRoot 'assets\visual\edits\nitrofs'
$cpkEditRoot = Join-Path $projectRoot 'assets\visual\edits\cpk'
$report = [IO.Path]::ChangeExtension($Output, '.report.json')
$buildStage = Join-Path $projectRoot 'work\build-stage.nds'
$buildStageReport = Join-Path $projectRoot 'work\build-stage.report.json'
$relocatedStage = Join-Path $projectRoot 'work\build-relocated.nds'
$previewReport = Join-Path $projectRoot 'work\preview-subtitles\build-report.json'
$previewStage = Join-Path $projectRoot 'work\build-preview.nds'
$imeReport = Join-Path $projectRoot 'work\hangul-ime\build-report.json'
if ([string]::IsNullOrWhiteSpace($Armips)) {
    $Armips = Join-Path $projectRoot '..\..\vendor\armips-v0.11.0\armips.exe'
}
$relocationReport = Join-Path $projectRoot 'work\relocate-overflow.report.json'
$relocationVerifyReport = Join-Path $projectRoot 'work\relocation-verify.json'

if ([string]::IsNullOrWhiteSpace($Python)) {
    $projectPython = Join-Path $projectRoot '..\..\hanpatch\venv\Scripts\python.exe'
    $Python = if (Test-Path -LiteralPath $projectPython) { $projectPython } else { 'python' }
}

function Invoke-Python([string[]]$Arguments) {
    & $Python @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Python command failed with exit code $LASTEXITCODE"
    }
}

function Invoke-Prepare {
    & (Join-Path $PSScriptRoot 'survey-nitrofs.ps1') -Source $Source -OutputPath $sourceInventory
    & (Join-Path $PSScriptRoot 'survey-nitrofs.ps1') -Source $Base -OutputPath $baseInventory -AllowUnregisteredSurvey
}

function Invoke-Validate {
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'verify-translation-assets.py'),
        '--source', $Source, '--inventory', $sourceInventory, '--index', $translationIndex
    )
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'manage-visual-assets.py'), 'validate',
        '--source', $Source, '--inventory', $sourceInventory, '--index', $visualIndex
    )
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'verify-lips-consistency.py'),
        '--spec', $lipsSpec, '--translation-index', $translationIndex,
        '--visual-index', $visualIndex, '--visual-edit-root', $visualEditRoot,
        '--visual-source-root', $VisualExportRoot
    )
}

if ($Mode -in @('Prepare', 'All')) { Invoke-Prepare }
if ($Mode -in @('ExportText', 'All')) {
    Invoke-Python @((Join-Path $PSScriptRoot 'manage-translations.py'), 'export', '--index', $translationIndex, '--output', $TranslationTsv)
}
if ($Mode -eq 'ImportText') {
    Invoke-Python @((Join-Path $PSScriptRoot 'manage-translations.py'), 'import', '--index', $translationIndex, '--input', $TranslationTsv)
}
if ($Mode -in @('ExportVisual', 'All')) {
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'manage-visual-assets.py'), 'extract',
        '--source', $Source, '--inventory', $sourceInventory, '--index', $visualIndex,
        '--output-root', $VisualExportRoot
    )
}
if ($Mode -in @('ExportPng', 'All')) {
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'convert-visual-assets.py'),
        '--index', $visualIndex, '--source-root', $VisualExportRoot,
        '--output-root', $VisualPngRoot
    )
}
if ($Mode -in @('ExportComparePng', 'All')) {
    $priorVisualRoot = Join-Path $projectRoot 'work\visual-prior-patch'
    $priorPngRoot = Join-Path $projectRoot 'work\visual-png-prior-patch'
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'manage-visual-assets.py'), 'extract',
        '--source', $Base, '--inventory', $baseInventory, '--index', $visualIndex,
        '--output-root', $priorVisualRoot, '--variant', 'prior-patch'
    )
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'convert-visual-assets.py'),
        '--index', $visualIndex, '--source-root', $priorVisualRoot,
        '--output-root', $priorPngRoot
    )
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'build-visual-comparison-gallery.py'),
        '--index', $visualIndex, '--source-png-root', $VisualPngRoot,
        '--prior-png-root', $priorPngRoot,
        '--output', (Join-Path $projectRoot 'work\visual-compare\index.html')
    )
}
if ($Mode -in @('ExportCpk', 'All')) {
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'extract-cpk-itoc.py'),
        '--cpk', (Join-Path $VisualExportRoot 'cpk\faCpkData.cpk'),
        '--compare-rom', $Base, '--compare-inventory', $baseInventory,
        '--output-root', (Join-Path $projectRoot 'work\cpk-extracted'),
        '--manifest', (Join-Path $projectRoot 'work\cpk-extracted\manifest.json')
    )
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'extract-cpk-visuals.py'),
        '--cpk-manifest', (Join-Path $projectRoot 'work\cpk-extracted\manifest.json'),
        '--extracted-root', (Join-Path $projectRoot 'work\cpk-extracted'),
        '--output-root', (Join-Path $projectRoot 'work\cpk-visual-png')
    )
}
if ($Mode -eq 'InitVisualEdit') {
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'initialize-visual-edits.py'),
        '--visual-manifest', (Join-Path $VisualPngRoot 'preview-manifest.json'),
        '--visual-source-root', $VisualPngRoot,
        '--visual-edit-root', $visualEditRoot,
        '--cpk-manifest', (Join-Path $projectRoot 'work\cpk-visual-png\manifest.json'),
        '--cpk-source-root', (Join-Path $projectRoot 'work\cpk-visual-png\source'),
        '--cpk-edit-root', $cpkEditRoot
    )
}
if ($Mode -eq 'ImportPng') {
    # Leader-tactic glyphs: writes the icon cell edits below and the raw
    # effect textures, which rebuild-visual-assets does not handle.
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'translate-tactic-images.py'),
        '--source', $Source, '--inventory', $sourceInventory,
        '--icon-source-root', $VisualPngRoot, '--edit-root', $visualEditRoot,
        '--replacement-root', (Join-Path $projectRoot 'assets\visual\replacements'),
        '--font', 'C:\Windows\Fonts\HANBatangB.ttf'
    )
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'rebuild-visual-assets.py'),
        '--index', $visualIndex, '--source-root', $VisualExportRoot,
        '--png-root', $visualEditRoot,
        '--replacement-root', (Join-Path $projectRoot 'assets\visual\replacements'),
        '--report', (Join-Path $projectRoot 'work\visual-import.report.json'),
        '--update-index'
    )
}
if ($Mode -eq 'ImportCpkPng') {
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'build-attract-logo.py'),
        '--cpk', (Join-Path $VisualExportRoot 'cpk\faCpkData.cpk'),
        '--plan', (Join-Path $projectRoot 'assets\visual\cpk-raw-texture-translation.json'),
        '--edits-root', (Join-Path $cpkEditRoot 'text-images')
    )
    # The finished logo the chapter previews draw is built from the atlas above.
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'build-preview-logo.py'),
        '--cpk', (Join-Path $VisualExportRoot 'cpk\faCpkData.cpk'),
        '--plan', (Join-Path $projectRoot 'assets\visual\cpk-raw-texture-translation.json'),
        '--edits-root', (Join-Path $cpkEditRoot 'text-images')
    )
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'apply-cpk-text-images.py'),
        '--cpk', (Join-Path $VisualExportRoot 'cpk\faCpkData.cpk'),
        '--cpk-manifest', (Join-Path $projectRoot 'work\cpk-extracted\manifest.json'),
        '--decompressed-root', (Join-Path $projectRoot 'work\cpk-decompressed'),
        '--extracted-root', (Join-Path $projectRoot 'work\cpk-extracted'),
        '--nns-root', (Join-Path $projectRoot 'work\cpk-nns'),
        '--edits-root', (Join-Path $cpkEditRoot 'text-images'),
        '--sprite-targets', (Join-Path $projectRoot 'assets\visual\cpk-text-assets.json'),
        '--clut-targets', (Join-Path $projectRoot 'assets\visual\cpk-clut-targets.json'),
        '--raw-targets', (Join-Path $projectRoot 'assets\visual\cpk-raw-texture-translation.json'),
        '--visual-index', $visualIndex,
        '--output', (Join-Path $projectRoot 'assets\visual\replacements\cpk\faCpkData.cpk'),
        '--report', (Join-Path $projectRoot 'work\cpk-visual-import.report.json'),
        '--work-root', (Join-Path $projectRoot 'work\cpk-combined-rebuild')
    )
}
if ($Mode -in @('Validate', 'Build', 'All')) { Invoke-Validate }
if ($Mode -in @('Build', 'All')) {
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'build-translation.py'),
        '--source', $Source, '--base', $Base,
        '--source-inventory', $sourceInventory, '--base-inventory', $baseInventory,
        '--translation-index', $translationIndex, '--visual-index', $visualIndex,
        '--font-config', $fontConfig, '--banner-config', $bannerConfig,
        '--output', $buildStage, '--report', $buildStageReport
    )
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'relocate-overflow-strings.py'),
        '--source', $Source, '--rom', $buildStage, '--inventory', $sourceInventory,
        '--index', $translationIndex, '--build-report', $buildStageReport,
        '--output', $relocatedStage, '--report', $relocationReport
    )
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'verify-relocation.py'),
        '--before', $buildStage, '--after', $relocatedStage, '--index', $translationIndex,
        '--build-report', $buildStageReport, '--relocation-report', $relocationReport,
        '--report', $relocationVerifyReport
    )
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'verify-lips-consistency.py'),
        '--spec', $lipsSpec, '--translation-index', $translationIndex,
        '--visual-index', $visualIndex, '--rom', $relocatedStage, '--build-report', $buildStageReport
    )

    # Refuse incomplete relocation before replacing the final ROM.
    $relocationResult = Get-Content -LiteralPath $relocationReport -Raw | ConvertFrom-Json
    if ($relocationResult.skipped_count -ne 0) {
        throw "String relocation left $($relocationResult.skipped_count) unresolved records; final ROM was not written"
    }
    $relocationVerification = Get-Content -LiteralPath $relocationVerifyReport -Raw | ConvertFrom-Json
    if ($relocationVerification.finding_count -ne 0) {
        throw "String relocation verification failed; final ROM was not written"
    }
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'verify-name-keyboard.py'),
        '--rom', $relocatedStage, '--build-report', $buildStageReport,
        '--segment', (Join-Path $projectRoot 'assets\translation\segments\arm9.json'),
        '--report', (Join-Path $projectRoot 'work\name-keyboard-verification.json')
    )

    Invoke-Python @(
        (Join-Path $PSScriptRoot 'build-preview-subtitles.py'),
        '--source', $Source, '--rom', $relocatedStage, '--output', $previewStage,
        '--report', $previewReport, '--armips', $Armips,
        '--work-root', (Join-Path $projectRoot 'work\preview-subtitles\build')
    )
    Invoke-Python @(
        (Join-Path $PSScriptRoot 'build-hangul-ime.py'),
        '--source', $Source, '--rom', $previewStage, '--output', $Output,
        '--build-report', $buildStageReport, '--report', $imeReport,
        '--armips', $Armips, '--work-root', (Join-Path $projectRoot 'work\hangul-ime\build')
    )

    Invoke-Python @(
        (Join-Path $PSScriptRoot 'finalize-build-report.py'),
        '--build-report', $buildStageReport, '--relocation-report', $relocationReport,
        '--relocation-verify-report', $relocationVerifyReport,
        '--preview-subtitles-report', $previewReport,
        '--hangul-ime-report', $imeReport,
        '--rom', $Output, '--output', $report
    )

    & (Join-Path $PSScriptRoot 'survey-nitrofs.ps1') -Source $Output -OutputPath $outputInventory -AllowUnregisteredSurvey
}
