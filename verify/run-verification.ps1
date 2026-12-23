# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the GozVI contributors
<#
  The one double-click: check this machine, run the in-game verification, print PASS or FAIL.

  double-clicking run-verification.cmd runs this file. In order it:

    1. finds python 3 and the gozvi_verify package next to this file,
    2. fills in the runner, the replacement folder and the title (or reads run-verification.json),
    3. runs the rig's own `doctor` and refuses to start the game if that fails,
    4. runs the rig's own `run`, then finds the newest run folder wherever the rig wrote it,
    5. prints one PASS/FAIL line plus the two files to send back, and opens the folder.

  It wraps the rig and changes nothing it asserts: no threshold, no plan, no file inside a
  game or runner folder is touched. It does add two demands the rig itself leaves optional: a
  replacement folder must be named and read (--require-replace) and the W-hold frames must
  exist and not be black (--min-captures), because a PASS on this path is a release claim. Paths it cannot guess can be set in run-verification.json
  next to this file.

  Switches, for whoever maintains this rather than for the person running the check:
    -NoOpen        do not open the run folder at the end
    -DoctorOnly    check this machine and stop, without launching the game
    -JudgeOnly     launch nothing; summarise the newest run folder (or -RunDir <dir>)
    -RunDir <dir>  the run folder to summarise with -JudgeOnly
    -NoPrompt      never wait for a keypress
    -MinCaptures N how many usable W-hold frames a PASS needs (default 3)
#>
[CmdletBinding()]
param(
    [switch]$NoOpen,
    [switch]$DoctorOnly,
    [switch]$JudgeOnly,
    [string]$RunDir,
    [switch]$NoPrompt,
    [int]$MinCaptures = 3
)

$ErrorActionPreference = 'Stop'
# Any python run from this tree would otherwise write __pycache__/*.pyc, and a
# .pyc records the absolute path it was compiled from. Nothing here needs them.
$env:PYTHONDONTWRITEBYTECODE = '1'
$script:ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$script:Parent = Split-Path -Parent $script:ScriptDir
$script:ConfigPath = Join-Path $script:ScriptDir 'run-verification.json'
$script:Send = 'Send back report.json, summary.md and report.html from this folder.'

function Write-Line {
    param([string]$Text = '', [string]$Color = 'Gray')
    Write-Host $Text -ForegroundColor $Color
}

function Write-Rule {
    Write-Host ('-' * 74) -ForegroundColor DarkGray
}

# -- finding things ------------------------------------------------------

function Get-PythonPath {
    if ($env:GOZVI_VERIFY_PYTHON) { return $env:GOZVI_VERIFY_PYTHON }
    $command = Get-Command python -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    return $null
}

function Test-Python {
    param([string]$Python)
    if (-not $Python) { return $false }
    & $Python -c "import sys; sys.exit(0 if sys.version_info[0] == 3 else 1)" 2>$null
    return ($LASTEXITCODE -eq 0)
}

function Get-RigModule {
    param([string]$Python)
    foreach ($name in @('gozvi_verify')) {
        & $Python -c "import $name" 2>$null
        if ($LASTEXITCODE -eq 0) { return $name }
    }
    return $null
}

function Test-NothingToRun {
    # Ask the rig itself how it would read a --runner value. When the rig splits it
    # into a command line whose first word is not there either, the value is a path
    # that has moved (a Windows profile path holds spaces), and doctor should say so
    # instead of checking some other build.
    param([string]$Python, [string]$Module, [string]$Line)
    $env:GOZVI_VERIFY_PROBE = $Line
    try {
        & $Python -c "import os, sys; from pathlib import Path; from $Module.cli import _split_command as split; parts = split(os.environ['GOZVI_VERIFY_PROBE']); sys.exit(0 if len(parts) == 1 or not Path(parts[0]).exists() else 1)" 2>$null
        return ($LASTEXITCODE -eq 0)
    } finally {
        Remove-Item Env:\GOZVI_VERIFY_PROBE -ErrorAction SilentlyContinue
    }
}

function Get-FirstFile {
    param([string[]]$Candidates)
    foreach ($candidate in $Candidates) {
        if (-not $candidate) { continue }
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }
    return $null
}

function Get-FirstShaderDir {
    param([string[]]$Candidates)
    $existing = $null
    foreach ($candidate in $Candidates) {
        if (-not $candidate) { continue }
        if (-not (Test-Path -LiteralPath $candidate -PathType Container)) { continue }
        $resolved = (Resolve-Path -LiteralPath $candidate).Path
        if (-not $existing) { $existing = $resolved }
        $first = Get-ChildItem -LiteralPath $resolved -Filter '*.dxil' -File -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($first) { return $resolved }
    }
    return $existing
}

function Find-LmbRunner {
    $lmb = Join-Path $script:Parent 'LMB'
    if (-not (Test-Path -LiteralPath $lmb -PathType Container)) { return $null }
    $hit = Get-ChildItem -LiteralPath $lmb -Recurse -Filter 'larp.exe' -File -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -notmatch '\\launcher\\' } |
        Sort-Object Length -Descending |
        Select-Object -First 1
    if ($hit) { return $hit.FullName }
    return $null
}

function Find-RuntimeBuild {
    $builds = Join-Path $script:Parent 'builds'
    if (-not (Test-Path -LiteralPath $builds -PathType Container)) { return $null }
    $hits = Get-ChildItem -LiteralPath $builds -Directory -Filter 'gozvi-runtime-*' -ErrorAction SilentlyContinue |
        ForEach-Object { Join-Path $_.FullName 'bin\larp.exe' } |
        Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } |
        Sort-Object -Descending
    if ($hits) { return ($hits | Select-Object -First 1) }
    return $null
}

function Find-Title {
    foreach ($root in @($env:GOZVI_TITLE_ROOT)) {
        if (-not $root) { continue }
        if (-not (Test-Path -LiteralPath $root -PathType Container)) { continue }
        $hit = Get-ChildItem -LiteralPath $root -Recurse -Depth 4 -Filter 'game_*.exe' -File -ErrorAction SilentlyContinue |
            Sort-Object Length -Descending |
            Select-Object -First 1
        if ($hit) { return $hit.FullName }
    }
    return $null
}

# -- run-verification.json ----------------------------------------------

function Read-Config {
    if (-not (Test-Path -LiteralPath $script:ConfigPath -PathType Leaf)) { return @{} }
    try {
        $json = Get-Content -LiteralPath $script:ConfigPath -Raw | ConvertFrom-Json
        $table = @{}
        foreach ($property in $json.PSObject.Properties) { $table[$property.Name] = $property.Value }
        return $table
    } catch {
        Write-Line 'run-verification.json is not readable JSON, so it is being ignored.' 'Yellow'
        return @{}
    }
}

function Save-Config {
    param([string]$Runner, [string]$Title, [string]$Shaders)
    # Deliberately not the paths this run resolved: pinning them goes stale the
    # moment a newer build lands, and an absolute path here carries the profile
    # path into a folder that gets sent back. Only what was already known is
    # written; anything else stays empty and the check keeps looking for it.
    $config = [ordered]@{
        'what this file is' = 'Optional paths for run-verification.cmd. Leave a field empty and the check finds it; set it only when the check cannot. Nothing else reads this file.'
        'runner'            = ''
        'game_exe'          = $Title
        'replace'           = ''
    }
    ($config | ConvertTo-Json) | Set-Content -LiteralPath $script:ConfigPath -Encoding UTF8
}

# -- doctor --------------------------------------------------------------

function Get-DoctorProblems {
    param([string]$Text)
    $problems = @()
    if ($Text -match 'pillow missing') {
        $problems += [pscustomobject]@{
            Head   = 'Screenshots need Pillow, which is not installed.'
            Action = 'It is a one-line install; the check can do it now, or you can run:  python -m pip install pillow'
        }
    }
    if ($Text -match 'title:\s+MISSING at (.+)') {
        $problems += [pscustomobject]@{
            Head   = "The game is not where the check looks: $($Matches[1])"
            Action = 'If it is installed somewhere else, open run-verification.json in Notepad, set "game_exe" to your game_scarlett_master.exe, and double-click again.'
        }
    }
    if ($Text -match 'runner:\s+MISSING at (.+)') {
        $problems += [pscustomobject]@{
            Head   = "The GozVI build was not found: $($Matches[1])"
            Action = 'If it moved, set "runner" in run-verification.json to its larp.exe, and double-click again.'
        }
    }
    if ($Text -match 'replace folder:\s+MISSING at (.+)') {
        $problems += [pscustomobject]@{
            Head   = "The replacement shader folder was not found: $($Matches[1])"
            Action = 'If it moved, set "replace" in run-verification.json to that folder (the one holding the .dxil files).'
        }
    }
    if ($Text -match 'replace folder:\s+REQUIRED') {
        $problems += [pscustomobject]@{
            Head   = 'No replacement shader folder was found, so there would be no shaders to test.'
            Action = 'Set "replace" in run-verification.json to the folder holding the .dxil files (the built build keeps them in bin\shader-replace), then double-click again.'
        }
    }
    if ($Text -match 'warning: no \.dxil in the folder') {
        $problems += [pscustomobject]@{
            Head   = 'The shader folder is there but holds no .dxil files, so there is nothing to test.'
            Action = 'Point "replace" in run-verification.json at the folder that holds the 111 replacement shaders.'
        }
    }
    if ($Text -match 'output root NOT writable: (.+)') {
        $problems += [pscustomobject]@{
            Head   = "This account cannot write results to $($Matches[1])"
            Action = 'Check that the folder exists and is not read-only, or delete %LOCALAPPDATA%\GozVI\verify and double-click again.'
        }
    }
    return $problems
}

function Invoke-Doctor {
    param([string]$Python, [string]$Module, [string]$Runner, [string]$Title, [string]$Shaders, [switch]$Quiet)
    $arguments = @('-m', $Module, 'doctor', '--require-replace')
    if ($Runner) { $arguments += @('--runner', $Runner) }
    if ($Title) { $arguments += @('--game-exe', $Title) }
    if ($Shaders) { $arguments += @('--replace', $Shaders) }
    $output = & $Python @arguments 2>&1
    $code = $LASTEXITCODE
    if (-not $Quiet) {
        foreach ($line in $output) { Write-Host "  $line" -ForegroundColor DarkGray }
    }
    return [pscustomobject]@{ Code = $code; Text = ($output -join "`n") }
}

# -- the run folder and its report --------------------------------------

function Find-NewestRun {
    param([datetime]$Since)
    $roots = @()
    foreach ($entry in (Get-ChildItem -LiteralPath $env:LOCALAPPDATA -Directory -ErrorAction SilentlyContinue)) {
        $candidate = Join-Path $entry.FullName 'verify\runs'
        if (Test-Path -LiteralPath $candidate -PathType Container) { $roots += $candidate }
    }
    $roots += (Join-Path $script:ScriptDir '.runs')
    $found = @()
    foreach ($root in $roots) {
        foreach ($dir in (Get-ChildItem -LiteralPath $root -Directory -ErrorAction SilentlyContinue)) {
            if ($dir.LastWriteTime -lt $Since.AddMinutes(-2)) { continue }
            $found += [pscustomobject]@{
                Path   = $dir.FullName
                When   = $dir.LastWriteTime
                Report = (Test-Path -LiteralPath (Join-Path $dir.FullName 'report.json') -PathType Leaf)
            }
        }
    }
    if ($found.Count -eq 0) { return $null }
    return ($found | Sort-Object -Property @{ Expression = 'Report'; Descending = $true }, @{ Expression = 'When'; Descending = $true } |
        Select-Object -First 1).Path
}

function Read-Report {
    param([string]$Directory)
    $path = Join-Path $Directory 'report.json'
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { return $null }
    try { return (Get-Content -LiteralPath $path -Raw | ConvertFrom-Json) } catch { return $null }
}

function Get-VerdictText {
    param($Report)
    $assertions = $Report.assertions
    $drops = $assertions.drops
    $refusals = $assertions.refusals
    $folder = $assertions.folder
    $signals = $assertions.signals
    $shots = $assertions.captures

    if ($Report.exit_reason -eq 'interrupted') {
        return @{ Pass = $false; Head = 'FAIL - the run was stopped before it finished.'; Second = "Nothing was proved either way. $script:Send" }
    }
    if ($Report.exit_reason -eq 'timeout') {
        return @{ Pass = $false; Head = 'FAIL - the run hit its time limit before the check finished.'; Second = "Nothing was proved either way. $script:Send" }
    }
    if ($Report.verdict -eq 'pass') {
        # A PASS is only printed for the evidence a PASS claims. The rig fails
        # these too; this is the second, independent check, because this line is
        # the sentence a person acts on.
        if (-not $folder -or $folder.status -ne 'pass') {
            $why = if ($folder -and $folder.reason) { $folder.reason } else { 'no replacement folder was read' }
            return @{ Pass = $false; Head = "FAIL - no replacement shaders were loaded ($why), so this was not a shader test."; Second = "Nothing about the shaders was proved either way. $script:Send" }
        }
        $captureOff = $Report.inputs -and $Report.inputs.capture -eq $false
        if (-not $shots -or ($shots.status -ne 'pass' -and -not ($shots.status -eq 'skip' -and $captureOff))) {
            $why = if ($shots -and $shots.reason) { $shots.reason } else { 'no W-hold screenshots were captured' }
            return @{ Pass = $false; Head = "FAIL - the console looked clean but the visual check produced nothing usable: $why."; Second = "A console-only run cannot say whether the W-hold frames were black. $script:Send" }
        }
        $visual = if ($captureOff) {
            'and no screenshots were taken because the capture step was switched off'
        } else {
            "and $($shots.usable) W-hold frame(s) captured with none flat"
        }
        $head = "PASS - $($folder.usable) replacement shaders loaded, draws dropped 0 (the layer rounds this figure to whole numbers) on the last $($drops.final_run) of $($drops.tick_count) readings, nothing refused, $visual."
        return @{ Pass = $true; Head = $head; Second = $script:Send }
    }

    $head = "FAIL - $($drops.reason)."
    $action = ''
    if (@($signals.fatal).Count -gt 0) {
        $what = (@($signals.fatal) -join ' and ')
        $head = "FAIL - the engine died during the run ($what): the GPU device was lost or the layer crashed."
        $action = 'This says nothing about the shaders.'
    } elseif ([int]$refusals.count -gt 0) {
        $hashes = 'no hash given'
        if (@($refusals.hashes).Count -gt 0) { $hashes = (@($refusals.hashes) -join ', ') }
        $head = "FAIL - $($refusals.count) replacement shader(s) refused ($hashes). That is the failure this check exists to catch."
        $action = 'Nothing to fix on your side.'
    } elseif ($drops.reason -eq 'no ticks in the console') {
        $head = 'FAIL - the game never reported a single frame, so nothing was measured.'
        $action = 'That is what pressing F7 before a save has loaded looks like: load a save, wait until you are in the street, then press F7.'
        $waited = @($Report.stages | Where-Object { $_.type -eq 'wait_key' -and $_.status -eq 'timeout' })
        if ($waited.Count -gt 0) {
            $head = 'FAIL - F7 never reached the check, so the run never began.'
            $action = 'Click the game window once so it has focus, press F7 in-game, and let the window do the counting.'
        } elseif ($folder.status -eq 'fail' -and @($folder.reads).Count -eq 0) {
            $head = 'FAIL - the run never got going: the layer read no shader folder and posted no frames.'
            $action = 'That means the runner did not attach to the game; send this window and report.json back.'
        }
    } elseif ($folder -and $folder.status -ne 'pass') {
        $head = "FAIL - the shader folder was not usable: $($folder.reason)."
        $action = 'No shader was actually tested, so this is not a verdict on them.'
    } elseif ($shots -and $shots.status -eq 'fail') {
        $head = "FAIL - the visual check produced nothing usable: $($shots.reason)."
        $action = 'Set the game to borderless windowed mode and run it again; the console verdict alone cannot see black frames.'
    } elseif ($drops.reason -like 'never *') {
        $last = ''
        if ($drops.last_tick) {
            $value = $drops.last_tick.dropped
            if ($value -eq [math]::Floor($value)) { $value = [int]$value }
            $last = if ($value -eq 1) { '1 draw per frame in the last reading' } else { "$value draws per frame in the last reading" }
        }
        $head = "FAIL - the title kept dropping draws ($last); they never read 0 twice in a row."
        $action = 'Leave the game standing still a moment longer before holding W.'
    } elseif ($drops.reason -like 'converged*') {
        $head = "FAIL - the drops reached 0 and then came back: $($drops.reason)."
        $action = 'The summary names the reading where it came back.'
    }
    return @{ Pass = $false; Head = $head; Second = "$action $script:Send".Trim() }
}

function Show-Result {
    param([string]$Directory)
    if (-not $Directory) {
        Write-Rule
        Write-Line '  No run folder was written, so there is no report to read.' 'Red'
        Write-Line '  The check stopped before it could start the game; scroll up for the reason it gave.' 'Gray'
        Write-Rule
        return 2
    }
    $report = Read-Report $Directory
    if (-not $report) {
        Write-Rule
        Write-Line '  FAIL - the run folder has no report.json, so the run stopped before it judged anything.' 'Red'
        Write-Line "  Nothing was proved either way. $script:Send" 'Gray'
        Write-Line "  Folder: $Directory" 'DarkGray'
        Write-Rule
        if (-not $NoOpen) { Start-Process -FilePath 'explorer.exe' -ArgumentList "`"$Directory`"" }
        return 1
    }
    $verdict = Get-VerdictText $report
    $colour = 'Red'
    if ($verdict.Pass) { $colour = 'Green' }
    Write-Rule
    Write-Line ("  " + $verdict.Head) $colour
    Write-Line ("  " + $verdict.Second) 'Gray'
    Write-Line ("  Folder: " + $Directory) 'DarkGray'
    $card = Join-Path $Directory 'report.html'
    if (Test-Path -LiteralPath $card -PathType Leaf) { Write-Line ("  Report card: " + $card) 'DarkGray' }
    Write-Rule
    if (-not $NoOpen) {
        Start-Process -FilePath 'explorer.exe' -ArgumentList "`"$Directory`""
        Write-Line '  (The folder is open in Explorer.)' 'DarkGray'
    }
    if ($verdict.Pass) { return 0 }
    return 1
}

# -- main ----------------------------------------------------------------

$exitCode = 2
Push-Location -LiteralPath $script:ScriptDir
try {
    $python = Get-PythonPath
    if (-not (Test-Python $python)) {
        Write-Rule
        Write-Line '  Cannot start: Python 3 was not found on this PC.' 'Red'
        Write-Line '  Install it from https://www.python.org/downloads/windows/ and tick "Add python.exe to PATH"' 'Gray'
        Write-Line '  in the installer, then double-click run-verification.cmd again.' 'Gray'
        Write-Rule
        exit 2
    }
    $module = Get-RigModule $python
    if (-not $module) {
        Write-Rule
        Write-Line '  Cannot start: the verification code is not in this folder.' 'Red'
        Write-Line "  Looked for gozvi_verify (or gozvi_verify) in $script:ScriptDir." 'Gray'
        Write-Line '  Double-click run-verification.cmd from inside the verify folder itself.' 'Gray'
        Write-Rule
        exit 2
    }

    if ($JudgeOnly) {
        $directory = $RunDir
        if (-not $directory) { $directory = Find-NewestRun (Get-Date).AddDays(-3) }
        $exitCode = Show-Result $directory
        exit $exitCode
    }

    # An explicit path (environment variable or run-verification.json) is used as
    # given even when it does not exist, so `doctor` reports back that exact path
    # instead of this silently finding something else. Only when nothing is set
    # does anything get guessed.
    $config = Read-Config

    $runnerLine = $env:GOZVI_VERIFY_RUNNER
    if (-not $runnerLine) { $runnerLine = $config['runner'] }
    if (-not $runnerLine) {
        $runnerLine = Get-FirstFile @((Join-Path $script:ScriptDir 'runner\larp.exe'))
        $runnerLine = Find-RuntimeBuild
        if (-not $runnerLine) {
            Write-Rule
            Write-Line '  FAIL - no runtime build was found under builds\gozvi-runtime-*\bin\larp.exe.' 'Red'
            Write-Line '  Refusing instead of falling back to an older binary.' 'Gray'
            Write-Rule
            exit 2
        }
    }
    $runner = Get-FirstFile @($runnerLine)
    if (-not $runner -and $runnerLine) {
        $quoted = [regex]::Match($runnerLine, '"[^"]+"')
        if ($quoted.Success) { $runner = Get-FirstFile @($quoted.Value.Trim('"')) }
    }

    $title = $env:GOZVI_VERIFY_GAME_EXE
    if (-not $title) { $title = $config['game_exe'] }
    if (-not $title) {
        $title = Find-Title
        if (-not $title) {
            Write-Rule
            Write-Line '  FAIL - no title executable was found. Pass it as --game-exe, or set "game_exe" in run-verification.json.' 'Red'
            Write-Rule
            exit 2
        }
    }

    $shaders = $env:GOZVI_VERIFY_REPLACE
    if (-not $shaders) { $shaders = $config['replace'] }
    $shadersLine = $shaders
    if (-not $shaders) {
        $shaderCandidates = @((Join-Path $script:ScriptDir 'shader-replace'))
        if ($runner) { $shaderCandidates += (Join-Path (Split-Path -Parent $runner) 'shader-replace') }
        $shaderCandidates += (Join-Path $script:Parent 'shaders\out\shader-replace')
        $shaders = Get-FirstShaderDir $shaderCandidates
    }

    Write-Line ''
    Write-Line '  GozVI verification: one double-click' 'White'
    Write-Line ''
    if ($runnerLine) { Write-Line "  build   $runnerLine" 'DarkGray' } else { Write-Line '  build   (not found)' 'DarkGray' }
    if ($shaders) { Write-Line "  shaders $shaders" 'DarkGray' } else { Write-Line '  shaders (not found)' 'DarkGray' }
    if ($title) { Write-Line "  title   $title" 'DarkGray' } else { Write-Line '  title   (not found)' 'DarkGray' }
    if (-not (Test-Path -LiteralPath $script:ConfigPath -PathType Leaf)) {
        try { Save-Config $runner $title $shaders } catch { }
    }

    # A path given explicitly but not found is handed to doctor exactly as it was
    # written, so doctor reports "MISSING at <that path>" and the check stops with
    # the plain-English line naming it. Without this, doctor would fall back to the
    # default build, pass, and then start a build that is not the one configured.
    # A genuine command line is left alone: the rig takes it as given.
    $doctorRunner = $runner
    if (-not $doctorRunner -and $runnerLine -and (Test-NothingToRun $python $module $runnerLine)) {
        $doctorRunner = $runnerLine
    }
    $doctorShaders = $shaders
    if (-not $doctorShaders -and $shadersLine) { $doctorShaders = $shadersLine }


    Write-Line ''
    Write-Line '  Step 1 of 2: checking this machine. Nothing is launched yet.' 'Cyan'
    $doctor = Invoke-Doctor -Python $python -Module $module -Runner $doctorRunner -Title $title -Shaders $doctorShaders
    if ($doctor.Code -ne 0) {
        $problems = Get-DoctorProblems $doctor.Text
        foreach ($problem in $problems) {
            Write-Line ''
            Write-Line ("  " + $problem.Head) 'Yellow'
            Write-Line ("  " + $problem.Action) 'Gray'
        }
        if ($doctor.Text -match 'pillow missing' -and -not $NoPrompt -and -not $env:GOZVI_VERIFY_NONINTERACTIVE) {
            Write-Line ''
            Write-Line '  Install Pillow now? It needs internet. [Y/n] ' 'Cyan'
            $answer = Read-Host
            if ($answer -eq '' -or $answer -match '^[Yy]') {
                & $python -m pip install --user pillow 2>&1 | ForEach-Object { Write-Host "  $_" -ForegroundColor DarkGray }
                $doctor = Invoke-Doctor -Python $python -Module $module -Runner $doctorRunner -Title $title -Shaders $doctorShaders -Quiet
                if ($doctor.Code -eq 0) { Write-Line '  Pillow installed.' 'Green' }
            }
        }
        if ($doctor.Code -ne 0) {
            if ($problems.Count -eq 0) {
                Write-Line '  The machine check failed and the detail is above this line.' 'Yellow'
            }
            Write-Rule
            Write-Line '  Not starting the game: the check would fail for a reason that has nothing to do with the shaders.' 'Yellow'
            Write-Line '  Fix the line(s) above, then double-click run-verification.cmd again.' 'Yellow'
            Write-Rule
            exit 2
        }
    }

    if ($DoctorOnly) {
        Write-Rule
        Write-Line '  The machine check passed. -DoctorOnly stops here, so nothing was launched.' 'Green'
        Write-Rule
        exit 0
    }

    Write-Line ''
    Write-Line '  Step 2 of 2: the run. The game starts by itself; the same window shows its console.' 'Cyan'
    Write-Line '  Load a save, stand still, press F7 in the game, then hold W when it says so.' 'Gray'
    Write-Line ''

    # The rig re-splits --runner with shlex, so a runner path holding spaces has to
    # arrive quoted inside the argument. PowerShell strips quotes it passes to a
    # native command, so the run goes through a one-line batch file where the
    # quoting is ours, and the console window stays attached to it.
    $line = @()
    $line += ('"' + $python + '"')
    $line += ('-m ' + $module + ' run')
    if ($runnerLine) {
        $inner = $runnerLine
        if ($inner -notmatch '"' -and $inner -match '\s') { $inner = '"' + $inner + '"' }
        $line += ('--runner "' + ($inner -replace '"', '\"') + '"')
    }
    if ($title) { $line += ('--game-exe "' + $title + '"') }
    if ($shaders) { $line += ('--replace "' + $shaders + '"') }
    $line += '--require-replace'
    $line += ('--min-captures ' + $MinCaptures)
    $line += '--label one-click'
    if ($env:GOZVI_VERIFY_EXTRA) { $line += $env:GOZVI_VERIFY_EXTRA }
    $launcher = Join-Path $env:TEMP 'gozvi-verify-last-run.cmd'
    $body = "@echo off`r`n" + ($line -join ' ') + "`r`nexit /b %errorlevel%`r`n"
    Set-Content -LiteralPath $launcher -Value $body -Encoding ASCII

    $started = Get-Date
    & $launcher
    $runCode = $LASTEXITCODE

    $directory = Find-NewestRun $started
    $verdictCode = Show-Result $directory
    if ($verdictCode -eq 0 -and $runCode -ne 0) { $exitCode = 1 } else { $exitCode = $verdictCode }
}
catch {
    Write-Rule
    Write-Line '  Something stopped the check before it could finish:' 'Red'
    Write-Line ("  " + $_.Exception.Message) 'Gray'
    Write-Line '  Send the text in this window back. Nothing on your game, the runner or its folders was changed.' 'Gray'
    Write-Rule
    $exitCode = 2
}
finally {
    Pop-Location
}
exit $exitCode
