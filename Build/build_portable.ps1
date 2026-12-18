param(
    [switch]$AllowDownloads,
    [switch]$SkipTests,
    [string]$Python313 = '',
    [string]$WorkDir = '',  # short path if the checkout is deep (MAX_PATH)
    [string]$OutDir = ''
)
# PERFORMANCE 3.0 — reproducible portable Windows x64 build (no MSI, no signature).
# 1. isolated Python 3.13 venv with the pinned requirements and the bundled rbsync source
# 2. full test gate (historical suites + RekordSync engine + GUI)
# 3. private runtime + application + x64 launcher, self-checks with the copied runtime
# 4. ZIP archive, SHA-256 of every file and of the archive
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$Root = Split-Path $PSScriptRoot -Parent
$Work = if ($WorkDir) { $WorkDir } else { Join-Path $Root '.build-portable' }
$Venv = Join-Path $Work 'venv313'
$Python = Join-Path $Venv 'Scripts\python.exe'
$Version = (Get-Content (Join-Path $Root 'Sources_application\release_info.py') | Select-String "VERSION = '(.+)'").Matches[0].Groups[1].Value
$Slug = 'LBR_DJ_Library_Manager_' + ($Version -replace '[^A-Za-z0-9.]+', '_') + '_Windows_x64'
$Payload = Join-Path $Work $Slug
$Distribution = if ($OutDir) { $OutDir } else { Join-Path $Root 'Distribution' }
if (Test-Path $Payload) { throw "Le dossier $Payload existe déjà : supprimez .build-portable pour une compilation neuve." }
New-Item -ItemType Directory -Force -Path $Work, $Distribution | Out-Null

if (-not (Test-Path $Python)) {
    if ($Python313) { & $Python313 -m venv $Venv } else { & py -3.13 -m venv $Venv }
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.13 (avec Tcl/Tk) est requis pour la compilation.' }
}
if ($AllowDownloads) {
    & $Python -m pip --isolated install --index-url https://pypi.org/simple --require-virtualenv `
        --report (Join-Path $Work 'pypi-install-report.json') -r (Join-Path $PSScriptRoot 'requirements-windows.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Échec de l''installation des dépendances épinglées.' }
    & $Python -m pip --isolated install --no-deps --require-virtualenv --report (Join-Path $Work 'vendor-install-report.json') (Join-Path $Root 'Licences\rbsync-source.zip')
    if ($LASTEXITCODE -ne 0) { throw 'Échec de rbsync depuis la source fournie.' }
}
& $Python -m pip inspect --local | Set-Content -Encoding utf8 (Join-Path $Work 'installed-packages.json')
& $Python -c "import sys,tkinter,PIL,mutagen,rbsync,pyrekordbox,sqlcipher3,sqlalchemy; assert sys.version_info[:2]==(3,13); assert rbsync.__version__=='0.2.0'; import importlib.metadata as m; assert m.version('pyrekordbox')=='0.4.4' and m.version('SQLAlchemy')=='2.0.44' and m.version('sqlcipher3-wheels')=='0.5.7'; print('Dépendances épinglées OK')"
if ($LASTEXITCODE -ne 0) { throw 'Dépendances absentes ou versions différentes des versions épinglées.' }
& $Python -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dépendances incohérentes.' }

if (-not $SkipTests) {
    & $Python (Join-Path $Root 'Tests\run_local.py') --gui --output (Join-Path $Work 'validation')
    if ($LASTEXITCODE -ne 0) { throw 'Tests échoués : compilation bloquée. Voir .build-portable\validation.' }
}

$Base = (& $Python -c 'import sys;print(sys.base_prefix)').Trim()
$Site = Join-Path $Venv 'Lib\site-packages'
$Runtime = Join-Path $Payload '_internal\python'
$App = Join-Path $Payload '_internal\app'
New-Item -ItemType Directory -Force -Path $Runtime, $App | Out-Null
foreach ($Name in @('python.exe', 'pythonw.exe', 'python313.dll', 'python3.dll', 'vcruntime140.dll', 'vcruntime140_1.dll', 'LICENSE.txt')) {
    $From = Join-Path $Base $Name
    if (Test-Path $From) { Copy-Item $From $Runtime }
}
# robocopy: long-path aware (deep site-packages trees exceed MAX_PATH under Copy-Item); caches never copied.
function Copy-Tree([string]$From, [string]$To, [string[]]$ExcludeDirs = @(), [string[]]$ExcludeFiles = @()) {
    $Arguments = @($From, $To, '/E', '/R:1', '/W:1', '/NFL', '/NDL', '/NJH', '/NJS', '/NP', '/XD', '__pycache__') + $ExcludeDirs
    if ($ExcludeFiles.Count) { $Arguments += @('/XF') + $ExcludeFiles }
    & robocopy @Arguments | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "Copie échouée ($LASTEXITCODE) : $From" }
    $global:LASTEXITCODE = 0
}
$BaseLib = Join-Path $Base 'Lib'
Copy-Tree $BaseLib (Join-Path $Runtime 'Lib') @('site-packages', 'test', 'idlelib', 'ensurepip', 'venv' | ForEach-Object { Join-Path $BaseLib $_ })
foreach ($Name in @('DLLs', 'tcl')) { Copy-Tree (Join-Path $Base $Name) (Join-Path $Runtime $Name) }
Copy-Tree $Site (Join-Path $Runtime 'Lib\site-packages') (@('pip', '_distutils_hack', 'setuptools', 'pkg_resources' | ForEach-Object { Join-Path $Site $_ }) + @('pip-*.dist-info', 'setuptools-*.dist-info')) @('distutils-precedence.pth')
Copy-Tree (Join-Path $Root 'Sources_application') $App
# Packages installed from a local archive record its absolute build path (PEP 610):
# drop that record from the delivered runtime, so no build-machine path is shipped.
# The archive itself is identified by its SHA-256 in VERSIONS.json.
Get-ChildItem (Join-Path $Runtime 'Lib\site-packages') -Directory -Filter '*.dist-info' | ForEach-Object {
    $Direct = Join-Path $_.FullName 'direct_url.json'
    if ((Test-Path $Direct) -and ((Get-Content $Direct -Raw) -match '"url":\s*"file:')) {
        Remove-Item $Direct -Force
        $Record = Join-Path $_.FullName 'RECORD'
        if (Test-Path $Record) {
            $Lines = Get-Content $Record | Where-Object { $_ -notmatch '/direct_url\.json,' }
            [IO.File]::WriteAllLines($Record, [string[]]$Lines, (New-Object Text.UTF8Encoding($false)))
        }
    }
}
Get-ChildItem $App -Filter '*.marker' | Remove-Item -Force

$Compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $Compiler)) { throw 'Compilateur .NET Framework x64 absent.' }
& $Compiler /nologo /codepage:65001 /target:winexe /platform:x64 /optimize+ "/win32icon:$(Join-Path $Root 'Sources_application\assets\lbr.ico')" `
    "/out:$(Join-Path $Payload 'LBR_DJ_Library_Manager.exe')" /reference:System.Windows.Forms.dll (Join-Path $PSScriptRoot 'Launcher.cs')
if ($LASTEXITCODE -ne 0) { throw 'Compilation du lanceur x64 échouée.' }

New-Item -ItemType Directory -Force -Path (Join-Path $Payload 'Documentation') | Out-Null
foreach ($Doc in @('GUIDE_UTILISATEUR.md', 'REKORDSYNC_ENGINE6.md', 'PERFORMANCE3_RAPPORT.md', 'CHANGELOG_PERFORMANCE3.md', 'ARCHITECTURE.md', 'DESIGN_SYSTEM.md', 'VALIDATION_SERATO.md', 'SERATO_RC2.md', 'QUALIFICATION_RC2.md', 'DEMARRAGE_RAPIDE.md', 'GUIDE_MODULES.md', 'SAUVEGARDE_RECUPERATION.md', 'COMPATIBILITE_REKORDBOX_SERATO.md', 'LIMITATIONS_CONNUES.md', 'MISE_A_JOUR_ET_RETOUR.md', 'LICENCES_ET_CREDITS.md', 'QUALIFICATION_FINALE.md', 'RELEASE_NOTES_3.0.0.md', 'RELEASE_NOTES_3.0.1.md', 'PERFORMANCE_BETA2.md', 'QUALIFICATION_BETA2.md', 'AUDIT_SERATO_BETA3.md', 'QUALIFICATION_BETA3.md', 'ANOMALIES_CORRIGEES_BETA3.md', 'VALIDATION_BETA3.md', 'AUDIT_FINAL_RC1.md', 'QUALIFICATION_RC1.md', 'PERFORMANCE_RC1.md', 'VALIDATION_RC1.md')) {
    $From = Join-Path $Root "Documentation\$Doc"
    if (Test-Path $From) { Copy-Item $From (Join-Path $Payload 'Documentation') }
}
Copy-Item (Join-Path $Root 'Licences') $Payload -Recurse
Copy-Item (Join-Path $Root 'LICENSE') (Join-Path $Payload 'LICENSE.txt')

# Self-checks with the copied private runtime only (-I: no user site, no environment).
$RtPython = Join-Path $Runtime 'python.exe'
& $RtPython -I -B -c "import sys,tkinter,PIL,mutagen,rbsync,pyrekordbox,sqlcipher3; assert sys.version_info[:2]==(3,13); print('Runtime privé OK', sys.version)"
if ($LASTEXITCODE -ne 0) { throw 'Runtime copié inutilisable.' }
# The self-checks never look at the real Rekordbox library: isolated profile and a non-existent DB path.
$Temp = Join-Path $Work 'selfcheck-profile'
New-Item -ItemType Directory -Force -Path $Temp | Out-Null
$OldLocal = $env:LOCALAPPDATA; $OldRoaming = $env:APPDATA; $OldHome = $env:LBR_RS_HOME; $OldBackups = $env:LBR_RS_BACKUPS
try {
    $env:LOCALAPPDATA = $Temp; $env:APPDATA = $Temp
    $env:LBR_RS_HOME = Join-Path $Temp 'rs-home'; $env:LBR_RS_BACKUPS = Join-Path $Temp 'rs-backups'
    $Request = (@{ db = (Join-Path $Temp 'absent\master.db') } | ConvertTo-Json -Compress)
    $Status = $Request | & $RtPython -s -B -X utf8 (Join-Path $App 'rekord_engine.py') status
    if ($LASTEXITCODE -ne 0 -or -not (($Status -join "`n") -match '"ok": true')) { throw "Moteur RekordSync non fonctionnel dans le runtime privé : $Status" }
    $Proc = Start-Process -FilePath (Join-Path $Runtime 'pythonw.exe') -ArgumentList @('-I', '-B', "`"$(Join-Path $App 'start.pyw')`"", '--self-check') -WorkingDirectory $App -PassThru -Wait
    if ($Proc.ExitCode -ne 0) { throw "Auto-test de démarrage de l'interface échoué (code $($Proc.ExitCode))." }
} finally { $env:LOCALAPPDATA = $OldLocal; $env:APPDATA = $OldRoaming; $env:LBR_RS_HOME = $OldHome; $env:LBR_RS_BACKUPS = $OldBackups }

# Self-checks must leave no bytecode in the delivered tree.
Get-ChildItem $Payload -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force
$Freeze = & $Python -m pip freeze --all | ForEach-Object { $_ -replace '@ file:///\S*/Licences/', '@ Licences/' }
$Freeze | Set-Content -Encoding utf8 (Join-Path $Payload 'DEPENDANCES_INSTALLEES.txt')
$Commit = try { (& git -C $Root rev-parse HEAD) } catch { "" }
@{
    version = $Version; runtime = 'Python ' + (& $Python -c 'import platform;print(platform.python_version())').Trim()
    rbsync = '0.2.0'; pyrekordbox = '0.4.4'; sqlalchemy = '2.0.44'; sqlcipher3_wheels = '0.5.7'
    rbsync_source_sha256 = (Get-FileHash (Join-Path $Root 'Licences\rbsync-source.zip') -Algorithm SHA256).Hash.ToLowerInvariant()
    source_commit = "$Commit"; tests = $(if ($SkipTests) { 'skipped' } else { 'passed' })
    # LBR RekordSync 6.0 — Adaptive Engine: « FINAL » is shown only when this build ran and passed
    # every qualification suite (engine integrity hash included). Skipped tests never confirm it.
    rekordsync = 'LBR RekordSync 6.0 — Adaptive Engine'; rekordsync_qualification = $(if ($SkipTests) { 'pending' } else { 'confirmed' })
    product = 'LBR DJ Library Manager'; product_version = '3.0.1'
    launcher_version = '3.0.1.7'; release_stage = 'FINAL'
    # Real validation by the Product Owner on the Product Owner's test environment (RC2, commit 6476187,
    # tag performance3-rc2-validated): recorded as such, never as a universal guarantee.
    windows_manual = 'validated (Product Owner, RC2 6476187, test environment)'
    real_rekordbox_validation = 'validated (Product Owner, RC2 6476187, test environment)'
    real_serato_validation = 'validated (Product Owner, RC2 6476187, Serato DJ Pro, test environment)'
    # Stable only when this build passed every qualification suite; publication stays a separate,
    # explicitly authorised step (GitHub Release kept as a draft).
    stable = $(if ($SkipTests) { $false } else { $true })
} | ConvertTo-Json | Set-Content -Encoding utf8 (Join-Path $Payload 'VERSIONS.json')
Get-ChildItem $Payload -File -Recurse | ForEach-Object {
    $h = Get-FileHash $_.FullName -Algorithm SHA256
    "$($h.Hash.ToLowerInvariant())  $($_.FullName.Substring($Payload.Length + 1))"
} | Set-Content -Encoding utf8 (Join-Path $Work "$Slug.files.sha256")
Copy-Item (Join-Path $Work "$Slug.files.sha256") (Join-Path $Payload 'SHA256_FICHIERS.txt')

$Zip = Join-Path $Distribution "$Slug.zip"
if (Test-Path $Zip) { Remove-Item $Zip }
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::CreateFromDirectory($Payload, $Zip, [IO.Compression.CompressionLevel]::Optimal, $true)
$ZipHash = (Get-FileHash $Zip -Algorithm SHA256).Hash.ToLowerInvariant()
"$ZipHash  $Slug.zip" | Set-Content -Encoding ascii "$Zip.sha256"
Write-Host "Archive : $Zip"
Write-Host "SHA-256 : $ZipHash"
Write-Host $(if ($SkipTests) { 'Tests ignorés : paquet NON qualifié, jamais distribuable.' } else { 'PERFORMANCE 3.0.1 : qualification complète réussie. Publication soumise à l''autorisation du Product Owner.' })
