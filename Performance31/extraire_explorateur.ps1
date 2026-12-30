# Extrait un ZIP avec le moteur de l'explorateur Windows (dossiers compressés), comme « Extraire tout » : dans un dossier qui porte le nom du ZIP.
# Aucune fenêtre : 4 = sans progression, 16 = oui à tout, 1024 = sans message d'erreur. Le résultat est donc jugé sur les fichiers présents.
param([Parameter(Mandatory)][string]$Zip, [Parameter(Mandatory)][string]$Parent, [int]$Delai = 600)
$ErrorActionPreference = 'Stop'
$cible = Join-Path $Parent ([IO.Path]::GetFileNameWithoutExtension($Zip))
if (Test-Path -LiteralPath $cible) { throw "Le dossier existe déjà : $cible" }
New-Item -ItemType Directory -Path $cible -Force | Out-Null
$shell = New-Object -ComObject Shell.Application
$source = $shell.NameSpace($Zip)
if ($null -eq $source) { throw 'ZIP illisible par l''explorateur' }
$chrono = [Diagnostics.Stopwatch]::StartNew()
try { $shell.NameSpace($cible).CopyHere($source.Items(), 4 + 16 + 1024) } catch { "ERREUR " + $_.Exception.Message }
$avant = -1; $calme = 0
while ($calme -lt 4 -and $chrono.Elapsed.TotalSeconds -lt $Delai) {      # l'extraction peut continuer après le retour de CopyHere
    $n = [IO.Directory]::GetFiles($cible, '*', 'AllDirectories').Count
    if ($n -eq $avant) { $calme++ } else { $calme = 0 }
    $avant = $n; Start-Sleep -Milliseconds 500
}
"FICHIERS $avant"
"SECONDES $([int]$chrono.Elapsed.TotalSeconds)"
