#Requires -Version 5.1

<#
.SYNOPSIS
    SCIRun Windows build script -- configure and build SCIRun using CMake and Visual Studio.

.DESCRIPTION
    Walks through the full SCIRun build pipeline on Windows, optionally downloading
    and installing missing prerequisites (Git, CMake, Visual Studio Build Tools, Qt).

    WHAT IT DOES
      1. Checks for Git, CMake 3.21+, Visual Studio C++ Build Tools, and Qt
      2. Offers to download and install anything missing (internet required)
      3. Configures the Superbuild with CMake
      4. Compiles SCIRun and all its dependencies
      5. Copies required DLLs to the output directory

    FIRST-TIME BUILD
      Expect 30-90 minutes: CMake downloads and compiles Boost, Python, Eigen, and
      other libraries from source before building SCIRun itself. Subsequent builds
      are much faster.

    DISK SPACE
      Allow at least 15 GB free in the build directory.

.PARAMETER Debug
    Build with debug symbols. Slower and larger, enables debugger use.

.PARAMETER Release
    Build an optimized release version (default).

.PARAMETER BuildVerbose
    Show full compiler command lines during the build.

.PARAMETER WithoutTetgen
    Exclude the Tetgen mesh generation library. Tetgen is GPL-licensed and
    included by default, matching the Superbuild's default.
    See https://tetgen.org for license details.

.PARAMETER Headless
    Build without the graphical user interface. Qt is not required.

.PARAMETER Documentation
    Build HTML/PDF documentation (requires a LaTeX installation).

.PARAMETER CMakePath
    Full path to cmake.exe if CMake is not on your PATH.
    Example: -CMakePath "C:\Program Files\CMake\bin\cmake.exe"

.PARAMETER CMakeArgs
    Extra CMake -D arguments to pass to the configure step.
    Example: -CMakeArgs "-DBUILD_TESTING=ON"

.PARAMETER QtPath
    Path to the Qt msvc directory containing 'lib' and 'bin' subdirectories.
    Example: -QtPath "C:\Qt\5.15.2\msvc2019_64"
    If omitted, the build directory's current Qt is reused; otherwise common
    locations are searched for an installed Qt.

.PARAMETER Qt5
    Use an installed Qt 5. Without any Qt option, Qt 5.15.2 is preferred, then
    the newest Qt found.

.PARAMETER Qt6
    Use an installed Qt 6: 6.3.1 if present, then the newest found. Qt 6 has a
    more modern OpenGL stack and is the direction Qt development is heading, but
    is less battle-tested with SCIRun.

.PARAMETER QtVersion
    Exact Qt version to use; the script offers to download it if missing.
    Not needed with -QtPath: the version is read from that directory.

.PARAMETER BuildDir
    Directory for build files. Relative paths are resolved from the repo root.
    Default: <repo root>\bin

    IMPORTANT -- Windows path length: The SCIRun Superbuild generates deeply
    nested paths inside the build directory. If the total path to a generated
    file exceeds Windows' 260-character MAX_PATH limit, the MSVC compiler will
    fail with a cryptic "filename too long" or C1083 error. To avoid this,
    choose a short path near the root of a drive, such as C:\SR or D:\build,
    rather than the default location inside the repository tree (which may
    already be 40-60 characters deep).

    Example: -BuildDir "C:\SR"

.PARAMETER ExternalsFrom
    Build directory of an existing, fully built Superbuild. Its externals
    (Boost, Python, Qwt, ...) are reused and only SCIRun itself is compiled.
    -Debug, -Headless, -WithoutTetgen, -QtPath and the Qt version default to
    that build's settings; CMake stops with an error if one given here differs.
    -Debug/-Release must match a configuration that build finished: MSVC cannot
    mix runtimes, so the script stops if it doesn't.
    Example: -ExternalsFrom "C:\SR" -BuildDir "C:\SR-pr123"

.PARAMETER ExternalsOnly
    Build the externals but not SCIRun itself, e.g. to create or refresh a
    shared externals build that other builds use through -ExternalsFrom.

.PARAMETER Jobs
    Number of parallel compile jobs. Default: number of logical CPU cores.
    Lower this (e.g. -Jobs 4) if the build runs out of memory.

.PARAMETER InstallPrereqs
    Automatically install all missing prerequisites without prompting.
    Requires an internet connection and may trigger UAC elevation prompts.

.PARAMETER SkipVSInstall
    Do not offer to install Visual Studio Build Tools.

.PARAMETER SkipCMakeInstall
    Do not offer to install CMake.

.PARAMETER SkipQtInstall
    Do not offer to install Qt.

.EXAMPLE
    .\build.ps1
    Standard release build. Prompts before downloading anything.

.EXAMPLE
    .\build.ps1 -InstallPrereqs
    Installs everything needed automatically, then builds.

.EXAMPLE
    .\build.ps1 -Debug -Jobs 4
    Debug build limited to 4 parallel jobs (useful on low-memory machines).

.EXAMPLE
    .\build.ps1 -QtPath "C:\Qt\5.15.2\msvc2019_64" -BuildDir "C:\SR"
    Release build with explicit Qt path and a short build directory (recommended
    on Windows to avoid MAX_PATH filename-too-long errors).

.EXAMPLE
    .\build.ps1 -Qt6
    Release build using Qt 6.3.1 (downloaded automatically if not found).

.EXAMPLE
    .\build.ps1 -Headless
    Build without any GUI; no Qt required.

.EXAMPLE
    .\build.ps1 -ExternalsFrom "C:\SR" -BuildDir "C:\SR-pr123"
    Build this checkout against the externals already built in C:\SR.
#>

param(
    [switch]$Debug,
    [switch]$Release,
    [switch]$BuildVerbose,
    [switch]$WithoutTetgen,
    [switch]$Headless,
    [switch]$Documentation,
    [string]$CMakePath    = "",
    [string]$CMakeArgs    = "",
    [string]$QtPath       = "",
    [switch]$Qt5,
    [switch]$Qt6,
    [string]$QtVersion    = "",
    [string]$BuildDir     = "",
    [string]$ExternalsFrom = "",
    [switch]$ExternalsOnly,
    [int]$Jobs            = 0,
    [switch]$InstallPrereqs,
    [switch]$SkipVSInstall,
    [switch]$SkipCMakeInstall,
    [switch]$SkipQtInstall
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# --- Constants ---

$MIN_CMAKE_VERSION   = [Version]"3.21.0"
$DL_CMAKE_VERSION    = "3.31.4"
$DL_CMAKE_URL        = "https://github.com/Kitware/CMake/releases/download/v$DL_CMAKE_VERSION/cmake-$DL_CMAKE_VERSION-windows-x86_64.msi"
$DL_VS_BUILDTOOLS_URL = "https://aka.ms/vs/17/release/vs_buildtools.exe"
$DL_GIT_URL          = "https://github.com/git-for-windows/git/releases/download/v2.47.1.windows.1/Git-2.47.1-64-bit.exe"

$QT_ROOTS            = @("C:\Qt", "D:\Qt", "$env:USERPROFILE\Qt",
                         "$env:ProgramFiles\Qt", "${env:ProgramFiles(x86)}\Qt")

# Script-level mutable state (avoids passing refs everywhere)
$script:cmakeBin    = "cmake"
$script:vsGenerator = ""
$script:qtFoundPath = ""
$script:externalsDir = ""

# --- Console helpers ---

function Write-Banner {
    $bar = "=" * 70
    Write-Host $bar -ForegroundColor Cyan
    Write-Host "  SCIRun Windows Build Script" -ForegroundColor Cyan
    Write-Host "  Scientific Computing and Imaging Institute, University of Utah" -ForegroundColor Cyan
    Write-Host $bar -ForegroundColor Cyan
    Write-Host ""
}

function Write-Step([string]$msg) {
    Write-Host ""
    Write-Host ">>> $msg" -ForegroundColor Cyan
}

function Write-OK([string]$msg)   { Write-Host "    [OK] $msg" -ForegroundColor Green  }
function Write-Info([string]$msg) { Write-Host "    [..] $msg" -ForegroundColor Gray   }
function Write-Warn([string]$msg) { Write-Host "    [!]  $msg" -ForegroundColor Yellow }

function Exit-WithError([string]$msg) {
    Write-Host ""
    Write-Host "    [ERROR] $msg" -ForegroundColor Red
    Write-Host ""
    Write-Host "    Build aborted. Fix the issue above and try again." -ForegroundColor Red
    Write-Host ""
    exit 1
}

# Returns $true if the user agrees (or -InstallPrereqs is set).
function Confirm-Install([string]$prompt) {
    if ($InstallPrereqs) { return $true }
    Write-Host ""
    $answer = Read-Host "    $prompt [y/N]"
    return ($answer -match "^[Yy]")
}

function Test-IsAdmin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $p  = [Security.Principal.WindowsPrincipal]$id
    return $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Enable-TLS12 {
    # Older .NET defaults may not use TLS 1.2; GitHub and cmake.org require it.
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
}

function Invoke-Download([string]$url, [string]$dest, [string]$label) {
    Enable-TLS12
    Write-Info "Downloading $label..."
    # These come from github.com and friends, which serve the odd 504; a prereq
    # installer is not worth failing a 90-minute build over. Retry rather than
    # abort, as the CI workflows do for apt (#2731).
    $attempts = 3
    for ($i = 1; $i -le $attempts; $i++) {
        try {
            Invoke-WebRequest -Uri $url -OutFile $dest -UseBasicParsing
            return
        } catch {
            $err = $_
            # A failed attempt can leave a truncated file that the next one would
            # otherwise be asked to append to or that a caller might install.
            if (Test-Path $dest) { Remove-Item $dest -Force -ErrorAction SilentlyContinue }
            if ($i -lt $attempts) {
                Write-Info "Download of $label failed (attempt $i of $attempts); retrying..."
                Start-Sleep -Seconds ($i * 5)
            }
        }
    }
    Exit-WithError "Download failed for $label after $attempts attempts.`n    URL: $url`n    Error: $err"
}

function Sync-EnvPath {
    $env:PATH = [System.Environment]::GetEnvironmentVariable("PATH", "Machine") + ";" +
                [System.Environment]::GetEnvironmentVariable("PATH", "User")
}

# --- Prerequisite detection ---

function Get-CMakeBin {
    if ($CMakePath -ne "" -and (Test-Path $CMakePath)) { return $CMakePath }
    $found = Get-Command cmake -ErrorAction SilentlyContinue
    if ($found) { return $found.Source }
    foreach ($loc in @(
        "$env:ProgramFiles\CMake\bin\cmake.exe",
        "${env:ProgramFiles(x86)}\CMake\bin\cmake.exe"
    )) {
        if (Test-Path $loc) { return $loc }
    }
    return $null
}

function Get-CMakeVersion([string]$bin) {
    try {
        $line = & $bin --version 2>&1 | Select-Object -First 1
        if ($line -match "(\d+\.\d+\.\d+)") { return [Version]$Matches[1] }
    } catch { return $null }
    return $null
}

function Get-GitBin {
    $found = Get-Command git -ErrorAction SilentlyContinue
    if ($found) { return $found.Source }
    foreach ($loc in @(
        "$env:ProgramFiles\Git\cmd\git.exe",
        "$env:ProgramFiles\Git\bin\git.exe"
    )) {
        if (Test-Path $loc) { return $loc }
    }
    return $null
}

# Returns @($generatorString, $installPath) or @($null, $null).
function Get-VSInfo {
    $vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
    if (Test-Path $vswhere) {
        # Newest first: prefer VS 2026 (v18), then 2022 (v17), then 2019 (v16).
        $ranges = @{ "[18.0,19.0)" = "Visual Studio 18 2026";
                     "[17.0,18.0)" = "Visual Studio 17 2022";
                     "[16.0,17.0)" = "Visual Studio 16 2019" }
        foreach ($range in @("[18.0,19.0)", "[17.0,18.0)", "[16.0,17.0)")) {
            $path = & $vswhere -latest -version $range `
                -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 `
                -property installationPath 2>$null
            if ($path) {
                return @($ranges[$range], $path)
            }
        }
    }
    # Fallback: check well-known paths without vswhere
    if (Test-Path "$env:ProgramFiles\Microsoft Visual Studio\2026") {
        return @("Visual Studio 18 2026", "$env:ProgramFiles\Microsoft Visual Studio\2026")
    }
    if (Test-Path "$env:ProgramFiles\Microsoft Visual Studio\2022") {
        return @("Visual Studio 17 2022", "$env:ProgramFiles\Microsoft Visual Studio\2022")
    }
    if (Test-Path "${env:ProgramFiles(x86)}\Microsoft Visual Studio\2019") {
        return @("Visual Studio 16 2019", "${env:ProgramFiles(x86)}\Microsoft Visual Studio\2019")
    }
    return @($null, $null)
}

function Find-Qt([string]$version) {
    if ($QtPath -ne "" -and (Test-Path $QtPath)) { return $QtPath }

    $variants  = @("msvc2022_64", "msvc2019_64")
    foreach ($root in $QT_ROOTS) {
        foreach ($vc in $variants) {
            $candidate = "$root\$version\$vc"
            # A valid Qt install has a cmake directory under lib/
            if (Test-Path "$candidate\lib\cmake") { return $candidate }
        }
    }
    return $null
}

# Version of the Qt installed at $path, or $null if there isn't one.
function Get-QtVersionAt([string]$path) {
    foreach ($file in @("Qt6\Qt6ConfigVersionImpl.cmake", "Qt6\Qt6ConfigVersion.cmake",
                        "Qt5\Qt5ConfigVersion.cmake")) {
        $file = "$path\lib\cmake\$file"
        if (-not (Test-Path $file)) { continue }
        $m = Select-String -Path $file -Pattern 'PACKAGE_VERSION "?(\d+\.\d+\.\d+)' | Select-Object -First 1
        if ($m) { return $m.Matches[0].Groups[1].Value }
    }
    return $null
}

# Installed Qt to use when none was named: $preferred if present, else the newest
# usable one, optionally limited to one major version. $null if there is none.
function Find-InstalledQt([string]$preferred, [string]$major) {
    # Qt built with MSVC 2022 doesn't link with the older VS 2019 toolset.
    $variants = if ("$(@(Get-VSInfo)[0])" -like "*2019*") { @("msvc2019_64") } else { @("msvc2022_64", "msvc2019_64") }
    $found = foreach ($root in ($QT_ROOTS | Where-Object { Test-Path $_ })) {
        Get-ChildItem $root -Directory |
            Where-Object { $_.Name -match '^\d+\.\d+\.\d+$' } | ForEach-Object {
                foreach ($vc in $variants) {
                    $path = Join-Path $_.FullName $vc
                    $version = Get-QtVersionAt $path
                    if ($version) { [PSCustomObject]@{ Path = $path; Version = [Version]$version }; break }
                }
            }
    }
    # 6.0 - 6.2 are older than SCIRun supports.
    $found | Where-Object { ($major -eq "" -or $_.Version.Major -eq $major) -and
                            $_.Version -ge [Version]"5.15.0" -and
                            -not ($_.Version.Major -eq 6 -and $_.Version.Minor -lt 3) } |
        Sort-Object { $_.Version -eq [Version]$preferred }, Version -Descending |
        Select-Object -First 1
}

function Get-PythonBin {
    foreach ($cmd in @("python", "python3", "py")) {
        $p = Get-Command $cmd -ErrorAction SilentlyContinue
        if ($p) {
            try {
                $ver = & $p.Source --version 2>&1
                if ($ver -match "Python 3\.") { return $p.Source }
            } catch { continue }
        }
    }
    return $null
}

function Get-CacheValue([string]$dir, [string]$name) {
    if (-not (Test-Path "$dir\CMakeCache.txt")) { return "" }
    $m = Select-String -Path "$dir\CMakeCache.txt" -Pattern "^$([regex]::Escape($name)):[A-Z]+=(.*)$" |
            Select-Object -First 1
    if ($m) { return $m.Matches[0].Groups[1].Value } else { return "" }
}

# Configurations in which every external of a Superbuild finished. Visual Studio
# keeps ExternalProject stamps per configuration; "done" is the last one.
# SCIRun itself is skipped: -ExternalsOnly never finishes it.
function Get-ExternalsConfig([string]$dir) {
    $stamps = @(Get-ChildItem "$dir\Externals\Stamp" -Directory -ErrorAction SilentlyContinue |
                Where-Object Name -ne "SCIRun_external")
    if ($stamps.Count -eq 0) { return }
    foreach ($config in @("Release", "Debug")) {
        $missing = @($stamps | Where-Object { -not (Test-Path "$($_.FullName)\$config\$($_.Name)-done") })
        if ($missing.Count -eq 0) { $config }
    }
}

# --- Installation helpers ---

function Install-GitIfMissing {
    Write-Step "Checking Git..."

    if (Get-GitBin) {
        Write-OK "Git found at: $(Get-GitBin)"
        return
    }

    Write-Warn "Git not found. Git is required for SCIRun's Superbuild to download dependencies."

    # Prefer winget (Windows 10 1809+ / Windows 11)
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if ($winget -and (Confirm-Install "Install Git via winget (recommended)?")) {
        & winget install --id Git.Git --silent --accept-package-agreements --accept-source-agreements
        Sync-EnvPath
        if (Get-GitBin) { Write-OK "Git installed."; return }
        Write-Warn "winget install succeeded but git is not yet on PATH. Continuing..."
        return
    }

    if (Confirm-Install "Download and install Git for Windows directly?") {
        $tmp = "$env:TEMP\git-setup.exe"
        Invoke-Download -url $DL_GIT_URL -dest $tmp -label "Git for Windows"
        Write-Info "Running Git installer (silent)..."
        $p = Start-Process $tmp `
            -ArgumentList "/VERYSILENT /NORESTART /NOCANCEL /SP- /CLOSEAPPLICATIONS /COMPONENTS=icons,ext\reg\shellhere,assoc,assoc_sh" `
            -Wait -PassThru
        Sync-EnvPath
        if ($p.ExitCode -eq 0 -and (Get-GitBin)) { Write-OK "Git installed."; return }
        Exit-WithError "Git installer finished with code $($p.ExitCode).`n    Install manually: https://git-scm.com/download/win"
    }

    Exit-WithError "Git is required.`n    Install from https://git-scm.com/download/win and rerun."
}

function Install-CMakeIfMissing {
    if ($SkipCMakeInstall) { return }
    Write-Step "Checking CMake (need $MIN_CMAKE_VERSION or later)..."

    $bin = Get-CMakeBin
    if ($bin) {
        $ver = Get-CMakeVersion $bin
        if ($ver -and $ver -ge $MIN_CMAKE_VERSION) {
            Write-OK "CMake $ver at $bin"
            $script:cmakeBin = $bin
            return
        }
        Write-Warn "CMake $ver found but $MIN_CMAKE_VERSION is required."
    } else {
        Write-Warn "CMake not found."
    }

    if (-not (Confirm-Install "Download and install CMake $DL_CMAKE_VERSION?")) {
        Exit-WithError "CMake $MIN_CMAKE_VERSION or later is required.`n    Download from https://cmake.org/download/ and rerun."
    }

    if (-not (Test-IsAdmin)) {
        Write-Warn "Not running as Administrator. CMake install may fail or require a UAC prompt."
    }

    $msi = "$env:TEMP\cmake-setup.msi"
    Invoke-Download -url $DL_CMAKE_URL -dest $msi -label "CMake $DL_CMAKE_VERSION"
    Write-Info "Installing CMake (a UAC prompt may appear)..."
    $p = Start-Process msiexec.exe `
        -ArgumentList "/i `"$msi`" /quiet /norestart ADD_CMAKE_TO_PATH=System" `
        -Wait -PassThru
    if ($p.ExitCode -ne 0) {
        Exit-WithError "CMake MSI install failed (code $($p.ExitCode)).`n    Try running this script as Administrator, or install manually: $DL_CMAKE_URL"
    }
    Sync-EnvPath

    $bin = Get-CMakeBin
    if (-not $bin) {
        Exit-WithError "CMake was installed but still not found on PATH.`n    Restart your terminal and rerun this script."
    }
    Write-OK "CMake $DL_CMAKE_VERSION installed."
    $script:cmakeBin = $bin
}

function Install-VSIfMissing {
    if ($SkipVSInstall) { return }
    Write-Step "Checking Visual Studio C++ Build Tools..."

    $gen, $path = Get-VSInfo
    if ($gen) {
        Write-OK "$gen"
        Write-Info "  Location: $path"
        $script:vsGenerator = $gen
        return
    }

    Write-Warn "Visual Studio C++ Build Tools not found."
    Write-Host ""
    Write-Host "    SCIRun requires Visual Studio 2019 or 2022 with the C++ workload." -ForegroundColor Gray
    Write-Host "    The Build Tools download is ~1.5 GB; installation takes 15-30 minutes." -ForegroundColor Gray
    Write-Host "    A progress window will appear during installation." -ForegroundColor Gray
    Write-Host ""

    if (-not (Confirm-Install "Download and install Visual Studio 2022 Build Tools?")) {
        Exit-WithError "Visual Studio C++ Build Tools are required.`n    Download: https://visualstudio.microsoft.com/downloads/#build-tools-for-visual-studio-2022`n    During install, select the 'Desktop development with C++' workload."
    }

    if (-not (Test-IsAdmin)) {
        Write-Warn "Not running as Administrator. You will likely see a UAC prompt."
    }

    $installer = "$env:TEMP\vs_buildtools.exe"
    Invoke-Download -url $DL_VS_BUILDTOOLS_URL -dest $installer -label "VS 2022 Build Tools"

    Write-Info "Launching VS Build Tools installer (this will take 15-30 minutes)..."
    Write-Info "A separate progress window will show download/install status."

    # Workloads:
    #   VCTools         -- core C++ compiler and build tools
    #   Windows11SDK    -- Windows SDK headers/libs
    #   --includeRecommended picks up ATL, CMake integration, etc.
    $vsArgs = "--quiet --wait --norestart " +
              "--add Microsoft.VisualStudio.Workload.VCTools " +
              "--add Microsoft.VisualStudio.Component.VC.Tools.x86.x64 " +
              "--add Microsoft.VisualStudio.Component.Windows11SDK.22000 " +
              "--includeRecommended"

    $p = Start-Process $installer -ArgumentList $vsArgs -Wait -PassThru

    # 0 = success, 3010 = success but reboot recommended
    if ($p.ExitCode -ne 0 -and $p.ExitCode -ne 3010) {
        Exit-WithError "VS Build Tools installer exited with code $($p.ExitCode).`n    Try installing manually: https://visualstudio.microsoft.com/downloads/#build-tools-for-visual-studio-2022"
    }
    if ($p.ExitCode -eq 3010) {
        Write-Warn "Installation complete, but a system restart is recommended."
        Write-Warn "The build will proceed, but restart if you see unexpected errors."
    }

    $gen, $path = Get-VSInfo
    if (-not $gen) {
        Exit-WithError "VS Build Tools were installed but could not be detected.`n    Restart your terminal and rerun this script."
    }
    Write-OK "Visual Studio 2022 Build Tools installed: $gen"
    $script:vsGenerator = $gen
}

function Install-QtIfMissing {
    if ($SkipQtInstall -or $Headless) { return }
    Write-Step "Checking Qt $QtVersion..."

    $qt = Find-Qt $QtVersion
    if ($qt) {
        Write-OK "Qt found at: $qt"
        $script:qtFoundPath = $qt
        return
    }

    Write-Warn "Qt $QtVersion not found in standard locations."
    Write-Host ""
    Write-Host "    Qt provides SCIRun's graphical interface." -ForegroundColor Gray
    Write-Host "    It will be installed via 'aqtinstall' (a Python-based Qt downloader)." -ForegroundColor Gray
    Write-Host "    Download size: ~1 GB. Python 3 must be installed." -ForegroundColor Gray
    Write-Host ""
    Write-Host "    Alternatives:" -ForegroundColor Gray
    Write-Host "      - Install Qt manually: https://www.qt.io/download-open-source" -ForegroundColor Gray
    Write-Host "        Then rerun with: -QtPath C:\Qt\$QtVersion\msvc2019_64" -ForegroundColor Gray
    Write-Host "      - Build headless (no GUI): -Headless" -ForegroundColor Gray
    Write-Host ""

    if (-not (Confirm-Install "Download and install Qt $QtVersion via aqtinstall?")) {
        Exit-WithError "Qt $QtVersion is required for a GUI build.`n    Supply -QtPath or use -Headless."
    }

    # Ensure Python 3 is available
    $python = Get-PythonBin
    if (-not $python) {
        Write-Warn "Python 3 not found -- needed to run aqtinstall."
        $winget = Get-Command winget -ErrorAction SilentlyContinue
        if ($winget -and (Confirm-Install "Install Python 3.11 via winget?")) {
            & winget install --id Python.Python.3.11 --silent `
                --accept-package-agreements --accept-source-agreements
            Sync-EnvPath
            $python = Get-PythonBin
        }
    }
    if (-not $python) {
        Exit-WithError "Python 3 is required to download Qt.`n    Install from https://www.python.org/downloads/ (check 'Add Python to PATH').`n    Then rerun, or install Qt manually and use -QtPath."
    }

    Write-Info "Installing/upgrading aqtinstall..."
    & $python -m pip install aqtinstall --quiet --upgrade
    if ($LASTEXITCODE -ne 0) {
        Exit-WithError "pip install aqtinstall failed. Check your Python/pip setup."
    }

    $qtInstallRoot = "C:\Qt"
    $qtMajor = [int]($QtVersion.Split(".")[0])
    # Qt 6.5+ ships msvc2022_64; Qt 6.3.x and all Qt 5 use msvc2019_64.
    # msvc2019_64 Qt binaries work fine with VS 2022 (ABI-compatible).
    $qtMinor   = [int]($QtVersion.Split(".")[1])
    $vcVariant = if ($qtMajor -ge 6 -and $qtMinor -ge 5 -and $script:vsGenerator -like "*17*") {
        "win64_msvc2022_64"
    } else {
        "win64_msvc2019_64"
    }

    Write-Info "Downloading Qt $QtVersion ($vcVariant) to $qtInstallRoot..."
    Write-Info "This may take 10-20 minutes depending on your connection speed."
    & $python -m aqt install-qt windows desktop $QtVersion $vcVariant -O $qtInstallRoot
    if ($LASTEXITCODE -ne 0) {
        $dirVariant = $vcVariant -replace "^win64_", ""
        Exit-WithError "Qt download failed.`n    Try installing Qt manually from https://www.qt.io/download-open-source`n    Then rerun with: -QtPath $qtInstallRoot\$QtVersion\$dirVariant"
    }

    # aqtinstall strips the "win64_" prefix when creating the directory
    $dirVariant = $vcVariant -replace "^win64_", ""
    $expected = "$qtInstallRoot\$QtVersion\$dirVariant"
    if (-not (Test-Path $expected)) {
        Exit-WithError "Qt was downloaded but not found at: $expected`n    Rerun with: -QtPath <actual path to the msvc directory>"
    }
    Write-OK "Qt $QtVersion installed at: $expected"
    $script:qtFoundPath = $expected
}

# --- CMake configure ---

function Invoke-Configure([string]$buildDir, [string]$sourceDir, [string]$buildType) {
    Write-Step "Configuring SCIRun Superbuild with CMake..."

    if (-not (Test-Path $buildDir)) {
        Write-Info "Creating build directory: $buildDir"
        New-Item -ItemType Directory -Path $buildDir | Out-Null
    }

    $cmakeParams = @(
        "$sourceDir\Superbuild",
        "-G", $script:vsGenerator,
        "-A", "x64",
        "-DCMAKE_BUILD_TYPE:STRING=$buildType",
        "-DCMAKE_VERBOSE_MAKEFILE:BOOL=$(if ($BuildVerbose) {'ON'} else {'OFF'})",
        "-DWITH_GUI:BOOL=$(if ($Headless) {'OFF'} else {'ON'})",
        "-DWITH_TETGEN:BOOL=$(if ($WithoutTetgen) {'OFF'} else {'ON'})",
        "-DBUILD_DOCUMENTATION:BOOL=$(if ($Documentation) {'ON'} else {'OFF'})",
        "-DSCIRUN_QT_MIN_VERSION:STRING=$QtVersion"
    )

    if ($script:externalsDir -ne "") {
        $cmakeParams += "-DEXTERNALS_FROM:PATH=$($script:externalsDir)"
    }

    if (-not $Headless -and $script:qtFoundPath -ne "") {
        $cmakeParams += "-DQt_PATH:PATH=$($script:qtFoundPath)"
    }

    if ($CMakeArgs -ne "") {
        # Split on spaces but respect quoted segments
        $extra = $CMakeArgs -split '\s+(?=(?:[^"]*"[^"]*")*[^"]*$)'
        $cmakeParams += $extra
    }

    Write-Info "cmake $cmakeParams"
    Write-Host ""

    Push-Location $buildDir
    try {
        & $script:cmakeBin @cmakeParams
    } finally {
        Pop-Location
    }

    if ($LASTEXITCODE -ne 0) {
        Exit-WithError "CMake configuration failed (exit $LASTEXITCODE).`n`n    Common causes:`n    - Qt path wrong or missing: rerun with -QtPath <path>`n    - VS Build Tools not fully installed: re-run VS installer and select 'Desktop development with C++'`n    - CMake version too old: rerun without -SkipCMakeInstall`n`n    Full output is above. Search for 'CMake Error' lines."
    }

    Write-OK "CMake configuration succeeded."
}

# --- Build ---

function Invoke-Build([string]$buildDir, [string]$buildType, [int]$jobs) {
    Write-Step "Building SCIRun (this takes 30-90 minutes on first build)..."
    Write-Info "Build type: $buildType | Parallel jobs: $jobs"
    Write-Host ""

    $buildParams = @(
        "--build", $buildDir,
        "--config", $buildType,
        "--parallel", "$jobs"
    )
    if ($BuildVerbose) { $buildParams += "--verbose" }
    if ($ExternalsOnly) { $buildParams += @("--target", "SCIRun_external-configure") }

    Write-Info "cmake $buildParams"
    Write-Host ""

    & $script:cmakeBin @buildParams
    if ($LASTEXITCODE -ne 0) {
        Exit-WithError "Build failed (exit $LASTEXITCODE).`n`n    Common causes:`n    - Compiler errors: look for 'error C' lines above`n    - Not enough disk space: need ~15 GB free`n    - Out of memory: try -Jobs 2 to reduce parallelism`n    - Antivirus interference: try temporarily disabling real-time protection`n    - Network errors during dependency downloads: rerun to resume"
    }

    Write-OK "Build succeeded."
}

# --- Post-build DLL deployment ---

function Copy-RuntimeDLL([string]$buildDir, [string]$buildType) {
    if ($Headless) { return }

    Write-Step "Deploying runtime DLLs..."

    $outputDir = "$buildDir\SCIRun\$buildType"
    if (-not (Test-Path $outputDir)) {
        Write-Warn "Output directory not found: $outputDir"
        Write-Warn "DLL copy skipped. Run windeployqt manually if the app doesn't start."
        return
    }

    if ($script:qtFoundPath -ne "") {
        $qtBin = "$($script:qtFoundPath)\bin"
        $wdq   = "$qtBin\windeployqt.exe"
        # windeployqt rejects SCIRun.exe ("not a Qt executable"): Qt only arrives
        # through Interface_Application.dll, so deploy from that instead.
        $qtEntry = "$outputDir\Interface_Application.dll"
        if ((Test-Path $wdq) -and (Test-Path $qtEntry)) {
            Write-Info "Running windeployqt on Interface_Application.dll..."
            & $wdq "--$($buildType.ToLower())" --no-translations --no-compiler-runtime --dir $outputDir $qtEntry | Out-Null
            if ($LASTEXITCODE -eq 0) {
                Write-OK "Qt DLLs and plugins deployed via windeployqt."
            } else {
                Write-Warn "windeployqt returned $LASTEXITCODE. Qt DLLs may be incomplete."
            }
        } else {
            Write-Info "windeployqt or Interface_Application.dll not found; copying Qt manually..."
            $platformsDst = "$outputDir\platforms"
            New-Item -ItemType Directory -Path $platformsDst -Force | Out-Null
            $platformsSrc = "$($script:qtFoundPath)\plugins\platforms"
            if (Test-Path $platformsSrc) {
                Copy-Item "$platformsSrc\*" $platformsDst -Recurse -Force
                Write-OK "Qt platform plugins copied."
            }
        }

        # Top up any Qt module the binaries import that windeployqt didn't pick up
        # (or all of them, on the manual path). Repeat so Qt-to-Qt imports
        # (OpenGLWidgets -> OpenGL) are followed too.
        do {
            $copied = 0
            $qtImports = Get-ChildItem -Path "$outputDir\*" -Include *.dll, *.exe -File |
                ForEach-Object { [regex]::Matches([IO.File]::ReadAllText($_.FullName, [Text.Encoding]::ASCII), 'Qt\d\w+\.dll') } |
                ForEach-Object Value | Sort-Object -Unique
            foreach ($dll in $qtImports) {
                if (-not (Test-Path "$outputDir\$dll") -and (Test-Path "$qtBin\$dll")) {
                    Copy-Item "$qtBin\$dll" $outputDir -Force
                    Write-Info "  Copied $dll"
                    $copied++
                }
            }
        } while ($copied -gt 0)
    }

    $extRoot = if ($script:externalsDir -ne "") { $script:externalsDir } else { $buildDir }

    # Qwt (SCIRun's plotting library, built by the Superbuild)
    $qwtDll = "$extRoot\Externals\Build\Qwt_external\src\$buildType\qwt.dll"
    if (Test-Path $qwtDll) {
        Copy-Item $qwtDll $outputDir -Force
        Write-OK "Copied qwt.dll"
    }

    # Python DLL -- version varies, search with a wildcard. PCbuild holds both
    # flavors; take only the _d ones for Debug and only the plain ones otherwise.
    $pythonDlls = Get-ChildItem "$extRoot\Externals\Source\Python_external\PCbuild\amd64\python3*.dll" `
                    -ErrorAction SilentlyContinue |
                  Where-Object { ($_.BaseName -like '*_d') -eq ($buildType -eq 'Debug') }
    foreach ($pdll in $pythonDlls) {
        Copy-Item $pdll.FullName $outputDir -Force
        Write-OK "Copied $($pdll.Name)"
    }

    Write-OK "DLL deployment complete."
}

# --- Entry point ---

Write-Banner

# Guard: Windows only
if ($env:OS -ne "Windows_NT") {
    Exit-WithError "This script is for Windows only. On macOS/Linux, use build.sh."
}

# Warn about execution policy (common first-run gotcha)
$policy = Get-ExecutionPolicy -Scope CurrentUser
if ($policy -eq "Restricted" -or $policy -eq "AllSigned") {
    Write-Warn "Your PowerShell execution policy ($policy) may block this script."
    Write-Warn "If you hit an error, open PowerShell as Administrator and run:"
    Write-Warn "  Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser"
    Write-Host ""
}

# Resolve paths
$sourceDir = $PSScriptRoot
if (-not $sourceDir -or $sourceDir -eq "") { $sourceDir = (Get-Location).Path }

if ($BuildDir -ne "") {
    $resolvedBuildDir = if ([IO.Path]::IsPathRooted($BuildDir)) {
        $BuildDir
    } else {
        Join-Path $sourceDir $BuildDir
    }
} else {
    $resolvedBuildDir = Join-Path $sourceDir "bin"
}

if ($resolvedBuildDir.Length -gt 50) {
    Write-Warn "Build directory path is $($resolvedBuildDir.Length) characters long:"
    Write-Warn "  $resolvedBuildDir"
    Write-Warn "The SCIRun Superbuild generates deeply nested paths. Paths longer than"
    Write-Warn "~260 characters cause MSVC 'filename too long' (C1083) errors on Windows."
    Write-Warn "Consider a shorter path, e.g.: -BuildDir C:\SR"
    Write-Host ""
}

if ($ExternalsOnly -and $ExternalsFrom -ne "") {
    Exit-WithError "-ExternalsOnly and -ExternalsFrom cannot be combined."
}

# -ExternalsFrom: settings not given on this command line come from that build.
if ($ExternalsFrom -ne "") {
    $script:externalsDir = if ([IO.Path]::IsPathRooted($ExternalsFrom)) {
        $ExternalsFrom
    } else {
        Join-Path $sourceDir $ExternalsFrom
    }
    $extCacheFile = Join-Path $script:externalsDir "CMakeCache.txt"
    if (-not (Test-Path $extCacheFile)) {
        Exit-WithError "-ExternalsFrom: no CMakeCache.txt in $($script:externalsDir). Point it at a built Superbuild directory."
    }
    function Get-ExtCacheValue([string]$name) { Get-CacheValue $script:externalsDir $name }
    # CMAKE_BUILD_TYPE is unset when the externals were configured for Visual
    # Studio without this script, so go by which configurations finished.
    $extConfigs = @(Get-ExternalsConfig $script:externalsDir)
    $extDefault = Get-ExtCacheValue "CMAKE_BUILD_TYPE"
    if ($extConfigs.Count -gt 0 -and $extDefault -notin $extConfigs) { $extDefault = $extConfigs[0] }
    if (-not $PSBoundParameters.ContainsKey('Debug') -and -not $PSBoundParameters.ContainsKey('Release')) {
        $Debug = $extDefault -eq "Debug"
    }
    if (-not $PSBoundParameters.ContainsKey('Headless')) {
        $Headless = (Get-ExtCacheValue "WITH_GUI") -match "^(OFF|FALSE|NO|0)$"
    }
    if (-not $PSBoundParameters.ContainsKey('WithoutTetgen')) {
        $WithoutTetgen = (Get-ExtCacheValue "WITH_TETGEN") -match "^(OFF|FALSE|NO|0)$"
    }
    if ($QtPath -eq "") { $QtPath = Get-ExtCacheValue "Qt_PATH" }
    if (-not ($Qt5 -or $Qt6) -and $QtVersion -eq "") { $QtVersion = Get-ExtCacheValue "SCIRUN_QT_MIN_VERSION" }
}

if ($Debug -and $Release) {
    Exit-WithError "Cannot specify both -Debug and -Release. Omit both for the default Release build."
}
$buildType = if ($Debug) { "Debug" } else { "Release" }

if ($ExternalsFrom -ne "" -and $buildType -notin $extConfigs) {
    if ($extConfigs.Count -gt 0) {
        Exit-WithError "-ExternalsFrom: the externals in $($script:externalsDir) were built as $($extConfigs -join ', '), not $buildType.`n    Use -$($extConfigs[0]), or point -ExternalsFrom at a $buildType build."
    }
    # Only a warning: CMake itself refuses externals that never finished.
    Write-Warn "Can't tell whether the externals in $($script:externalsDir) were built as Debug or Release."
    Write-Warn "Assuming $buildType. If libraries are missing, try the other one (-Debug / -Release)."
}

if ($CMakePath -ne "" -and -not (Test-Path $CMakePath)) {
    Exit-WithError "cmake not found at: $CMakePath`n    To pass options to CMake, use: -CMakeArgs `"-DNAME=VALUE`""
}

# Resolve Qt: a named path or version wins, then the one this build directory
# already uses, then an installed one. Only a missing Qt is offered for download.
if ($Qt5 -and $Qt6) {
    Exit-WithError "Cannot specify both -Qt5 and -Qt6. Pick one."
}
$qtMajorWanted = if ($Qt6) { "6" } elseif ($Qt5) { "5" } else { "" }
if ($qtMajorWanted -ne "" -and $QtVersion -ne "" -and $QtVersion -notlike "$qtMajorWanted.*") {
    Exit-WithError "-Qt$qtMajorWanted conflicts with -QtVersion $QtVersion."
}
if (-not $Headless) {
    if ($QtPath -eq "" -and $QtVersion -eq "" -and $qtMajorWanted -eq "") {
        $cachedQt = Get-CacheValue $resolvedBuildDir "Qt_PATH"
        if ($cachedQt -ne "" -and (Get-QtVersionAt $cachedQt)) { $QtPath = $cachedQt }
    }
    if ($QtPath -ne "") {
        $foundVersion = Get-QtVersionAt $QtPath
        if (-not $foundVersion) {
            Exit-WithError "No Qt found at: $QtPath`n    Point -QtPath at the msvc directory that holds bin\ and lib\, e.g. C:\Qt\6.8.3\msvc2022_64"
        }
        $wanted = if ($QtVersion -ne "") { $QtVersion.Split(".")[0] } else { $qtMajorWanted }
        if ($wanted -ne "" -and $foundVersion -notlike "$wanted.*") {
            Exit-WithError "$QtPath holds Qt $foundVersion, but Qt $(if ($QtVersion -ne '') { $QtVersion } else { $wanted }) was requested."
        }
        if ($QtVersion -eq "") { $QtVersion = $foundVersion }
    } elseif ($QtVersion -eq "") {
        $installedQt = Find-InstalledQt $(if ($Qt6) { "6.3.1" } else { "5.15.2" }) $qtMajorWanted
        if ($installedQt) {
            $QtPath = $installedQt.Path
            $QtVersion = "$($installedQt.Version)"
        }
    }
}
if ($QtVersion -eq "") { $QtVersion = if ($Qt6) { "6.3.1" } else { "5.15.2" } }

$numJobs = if ($Jobs -gt 0) {
    $Jobs
} else {
    $env_procs = [Environment]::GetEnvironmentVariable("NUMBER_OF_PROCESSORS")
    if ($env_procs) { [int]$env_procs } else { 4 }
}

# Print summary
Write-Host "  Source dir   : $sourceDir" -ForegroundColor White
Write-Host "  Build dir    : $resolvedBuildDir" -ForegroundColor White
Write-Host "  Build type   : $buildType" -ForegroundColor White
Write-Host "  Parallel jobs: $numJobs" -ForegroundColor White
Write-Host "  Qt version   : $QtVersion$(if ($Headless) {' (N/A -- headless build)'})" -ForegroundColor White
Write-Host "  Headless     : $Headless" -ForegroundColor White
Write-Host "  With Tetgen  : $(-not $WithoutTetgen)" -ForegroundColor White
if ($script:externalsDir -ne "") {
    Write-Host "  Externals    : reused from $($script:externalsDir)" -ForegroundColor White
}
Write-Host ""

# Verify the Superbuild is where we expect it
if (-not (Test-Path "$sourceDir\Superbuild\CMakeLists.txt")) {
    Exit-WithError "Cannot find Superbuild\CMakeLists.txt under: $sourceDir`n    Run this script from the SCIRun repository root, or check out the repository first."
}

# Install / verify prerequisites
Install-GitIfMissing
Install-CMakeIfMissing
Install-VSIfMissing
Install-QtIfMissing

# Final verification pass before we start building
Write-Step "Verifying all prerequisites..."

$cmakeBin = Get-CMakeBin
if (-not $cmakeBin) {
    Exit-WithError "CMake not found after installation attempt. Restart your terminal and rerun."
}
$script:cmakeBin = $cmakeBin
$cmakeVer = Get-CMakeVersion $cmakeBin
if (-not $cmakeVer -or $cmakeVer -lt $MIN_CMAKE_VERSION) {
    Exit-WithError "CMake $MIN_CMAKE_VERSION or later required (found: $cmakeVer).`n    Download from https://cmake.org/download/"
}
Write-OK "CMake $cmakeVer"

if (-not (Get-GitBin)) {
    Exit-WithError "Git not found. Install from https://git-scm.com/download/win"
}
Write-OK "Git"

$gen, $vsPath = Get-VSInfo
if (-not $gen) {
    Exit-WithError "Visual Studio C++ Build Tools not found.`n    Install from: https://visualstudio.microsoft.com/downloads/#build-tools-for-visual-studio-2022`n    Select 'Desktop development with C++' workload."
}
$script:vsGenerator = $gen
Write-OK "$gen"

if (-not $Headless) {
    $qt = Find-Qt $QtVersion
    if (-not $qt) {
        Exit-WithError "Qt $QtVersion not found.`n    Options:`n    1. Rerun with: -QtPath C:\Qt\$QtVersion\msvc2019_64`n    2. Install Qt from https://www.qt.io/download-open-source`n    3. Build without GUI: -Headless"
    }
    $script:qtFoundPath = $qt
    Write-OK "Qt $QtVersion at $qt"
}

Write-Host ""
Write-Host "  All prerequisites satisfied. Starting build..." -ForegroundColor Green

# Configure, build, deploy
Invoke-Configure -buildDir $resolvedBuildDir -sourceDir $sourceDir -buildType $buildType
Invoke-Build     -buildDir $resolvedBuildDir -buildType $buildType -jobs $numJobs
if (-not $ExternalsOnly) {
    Copy-RuntimeDLL -buildDir $resolvedBuildDir -buildType $buildType
}

# Done
$bar = "=" * 70
Write-Host ""
Write-Host $bar -ForegroundColor Green
Write-Host "  SCIRun build complete!" -ForegroundColor Green
Write-Host ""
$exe = "$resolvedBuildDir\SCIRun\$buildType\SCIRun.exe"
if (Test-Path $exe) {
    Write-Host "  Executable: $exe" -ForegroundColor Green
} else {
    Write-Host "  Output: $resolvedBuildDir\SCIRun\$buildType\" -ForegroundColor Green
}
Write-Host $bar -ForegroundColor Green
Write-Host ""
