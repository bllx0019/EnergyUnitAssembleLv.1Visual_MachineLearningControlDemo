<#
.SYNOPSIS
    Deploy the Orbbec Astra Pro camera integration (10 new/modified files)
    into a LeRobot source tree.

.DESCRIPTION
    Two deployment modes:
      1. Default (copy mode): copy files by their src/lerobot/ relative paths,
         back up overwritten files, and verify SHA256 before and after copy.
         Works with any close LeRobot version (merge manually if upstream changed).
      2. -UsePatch: apply patches/0001-orbbec-astra-integration.patch.
         Requires the target to be checked out at base commit 0f392484.
         Runs "git apply --check" first, then applies and verifies checksums.

.PARAMETER LerobotPath
    LeRobot source tree root (must contain src\lerobot and pyproject.toml).
    Example: C:\Users\me\lerobot

.PARAMETER UsePatch
    Deploy by applying the git patch instead of copying files.

.PARAMETER SkipVerify
    Skip the Python import verification after deployment.

.EXAMPLE
    .\deploy.ps1 -LerobotPath "C:\Users\me\lerobot"

.EXAMPLE
    .\deploy.ps1 -LerobotPath "C:\Users\me\lerobot" -UsePatch
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$LerobotPath,

    [switch]$UsePatch,

    [switch]$SkipVerify
)

$ErrorActionPreference = 'Stop'

$here       = Split-Path -Parent $MyInvocation.MyCommand.Path
$srcRoot    = Join-Path $here 'src\lerobot'
$patchFile  = Join-Path $here 'patches\0001-orbbec-astra-integration.patch'
$sumsFile   = Join-Path $here 'SHA256SUMS.txt'

function Get-ExpectedFiles {
    $list = @()
    foreach ($line in (Get-Content -LiteralPath $sumsFile)) {
        if ($line -match '^([0-9a-fA-F]{64})\s+\*?(.+)$') {
            $list += [pscustomobject]@{
                Hash = $Matches[1].ToLower()
                Rel  = $Matches[2].Trim()
            }
        }
    }
    return $list
}

function Test-TargetChecksums {
    param([string]$Root)
    $bad = @()
    foreach ($e in (Get-ExpectedFiles)) {
        $p = Join-Path $Root $e.Rel
        if (-not (Test-Path -LiteralPath $p)) {
            $bad += ($e.Rel + ' (missing)')
            continue
        }
        $h = (Get-FileHash -Algorithm SHA256 -LiteralPath $p).Hash.ToLower()
        if ($h -ne $e.Hash) { $bad += $e.Rel }
    }
    return $bad
}

Write-Host '==============================================' -ForegroundColor Cyan
Write-Host ' Orbbec Astra Pro x LeRobot deployment' -ForegroundColor Cyan
Write-Host '==============================================' -ForegroundColor Cyan
Write-Host ('Source : ' + $here)
Write-Host ('Target : ' + $LerobotPath)
if ($UsePatch) { Write-Host 'Mode   : git patch' } else { Write-Host 'Mode   : copy files' }

if (-not (Test-Path -LiteralPath (Join-Path $LerobotPath 'src\lerobot'))) {
    throw ('Target does not contain src\lerobot. Point -LerobotPath to the LeRobot source root: ' + $LerobotPath)
}
if (-not (Test-Path -LiteralPath $sumsFile)) {
    throw ('Missing SHA256SUMS.txt: ' + $sumsFile)
}
$targetRoot = Join-Path $LerobotPath 'src\lerobot'

if ($UsePatch) {
    if (-not (Test-Path -LiteralPath $patchFile)) { throw ('Patch not found: ' + $patchFile) }
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        throw 'git was not found. Install Git for Windows or use the default copy mode.'
    }

    Write-Host "`n[1/3] Checking that the patch applies cleanly ..." -ForegroundColor Yellow
    & git -c core.autocrlf=false -C $LerobotPath apply --check $patchFile
    if ($LASTEXITCODE -ne 0) {
        throw 'Patch does not apply: the target is probably not at base commit 0f392484. Use copy mode, or check out the base commit first.'
    }

    Write-Host '[2/3] Applying patch ...' -ForegroundColor Yellow
    & git -c core.autocrlf=false -C $LerobotPath apply $patchFile
    if ($LASTEXITCODE -ne 0) { throw 'git apply failed' }

    Write-Host '[3/3] Verifying applied files ...' -ForegroundColor Yellow
    $bad = Test-TargetChecksums -Root $targetRoot
    if ($bad.Count -gt 0) {
        throw ('Files differ from expected after patch: ' + ($bad -join ', '))
    }
    Write-Host 'Patch applied; all 10 files match expected checksums.' -ForegroundColor Green
    Write-Host 'To roll back: run "git checkout -- src/lerobot" in the target repo.' -ForegroundColor DarkGray
}
else {
    $stamp  = Get-Date -Format 'yyyyMMdd_HHmmss'
    $backup = Join-Path $here ('backup_' + $stamp)
    $copied = 0

    Write-Host "`n[1/2] Copying files (existing files are backed up) ..." -ForegroundColor Yellow
    foreach ($e in (Get-ExpectedFiles)) {
        $srcFile = Join-Path $srcRoot $e.Rel
        $dstFile = Join-Path $targetRoot $e.Rel

        if (-not (Test-Path -LiteralPath $srcFile)) { throw ('Source file missing: ' + $srcFile) }
        $srcHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $srcFile).Hash.ToLower()
        if ($srcHash -ne $e.Hash) {
            throw ('Source checksum mismatch (was lerobot_modified changed?): ' + $e.Rel)
        }

        if (Test-Path -LiteralPath $dstFile) {
            $bakFile = Join-Path $backup (Join-Path 'src\lerobot' $e.Rel)
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $bakFile) | Out-Null
            Copy-Item -LiteralPath $dstFile -Destination $bakFile -Force
        }

        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dstFile) | Out-Null
        Copy-Item -LiteralPath $srcFile -Destination $dstFile -Force
        $copied++

        $dstHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $dstFile).Hash.ToLower()
        if ($dstHash -ne $e.Hash) { throw ('Target checksum mismatch after copy: ' + $dstFile) }
        Write-Host ('  OK  ' + $e.Rel) -ForegroundColor DarkGray
    }

    Write-Host ('[2/2] Copied and verified ' + $copied + ' files.') -ForegroundColor Green
    if (Test-Path -LiteralPath $backup) {
        Write-Host ('Backup of overwritten files: ' + $backup) -ForegroundColor DarkYellow
    }
}

if (-not $SkipVerify) {
    Write-Host "`n[Verify] Python import check ..." -ForegroundColor Yellow
    $python = Get-Command python -ErrorAction SilentlyContinue
    if (-not $python) {
        Write-Host 'python not found; skipped import verification. Run the commands in README.md manually.' -ForegroundColor DarkYellow
    }
    else {
        $code = "from lerobot.cameras.orbbec_astra import OrbbecAstraCamera; from lerobot.cameras.configs import CameraConfig; print('orbbec types:', [k for k in CameraConfig._choice_registry if 'orbbec' in k])"
        & python -c $code
        if ($LASTEXITCODE -ne 0) {
            Write-Host 'Import verification failed: activate the lerobot conda env and run "pip install -e ." in the target tree.' -ForegroundColor Red
            exit 1
        }
        Write-Host 'Import verification passed.' -ForegroundColor Green
    }
}

Write-Host "`nDeployment finished." -ForegroundColor Cyan
Write-Host 'See README.md in this folder for usage and troubleshooting.' -ForegroundColor Cyan
