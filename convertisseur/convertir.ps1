# Convertit HEIC -> JPG et MOV -> MP4 dans une copie "NOM_converti" du dossier. L'original n'est jamais touche.
param([string]$Src)
$ErrorActionPreference = 'Continue'
function Refresh-Path { $env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User') + ';' + $env:Path }
function Fin { Read-Host 'Entree pour fermer' | Out-Null; exit }

# --- 1. Outils (installes automatiquement la premiere fois) ---
$need = @{ 'ffmpeg' = 'Gyan.FFmpeg'; 'magick' = 'ImageMagick.ImageMagick' }
foreach ($tool in $need.Keys) {
  if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
    Write-Host "Premiere utilisation : installation de $tool (quelques minutes)..."
    winget install -e --id $need[$tool] --accept-source-agreements --accept-package-agreements
    Refresh-Path
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { Write-Host "Echec installation de $tool. Redemarre le PC et relance."; Fin }
  }
}

# --- 2. Dossier a convertir ---
if (-not $Src) { $Src = Read-Host 'Glisse ton dossier dans cette fenetre puis appuie sur Entree' }
$Src = $Src.Trim().Trim('"').TrimEnd('\')
if (-not (Test-Path -LiteralPath $Src -PathType Container)) { Write-Host "Dossier introuvable : $Src"; Fin }
$Src = (Get-Item -LiteralPath $Src).FullName.TrimEnd('\')
$Dst = "${Src}_converti"
New-Item -ItemType Directory -Force -Path $Dst | Out-Null
$errors = @()

# --- 3. Conversion ---
$files = @(Get-ChildItem -LiteralPath $Src -Recurse -File -Force)
$n = 0
foreach ($f in $files) {
  $n++
  $rel = $f.FullName.Substring($Src.Length + 1)
  $ext = $f.Extension.ToLower()
  $out = switch ($ext) { { $_ -in '.heic','.heif' } { [IO.Path]::ChangeExtension($rel, '.jpg') } '.mov' { [IO.Path]::ChangeExtension($rel, '.mp4') } default { $rel } }
  $out = Join-Path $Dst $out
  Write-Host "Fichier $n/$($files.Count) : $rel"
  if (Test-Path -LiteralPath $out) { continue }   # deja fait (permet de relancer apres une coupure)
  New-Item -ItemType Directory -Force -Path (Split-Path $out) | Out-Null
  $tmp = "$out.part"
  try {
    switch ($ext) {
      { $_ -in '.heic','.heif' } { & magick $f.FullName -auto-orient -quality 95 "jpg:$tmp" 2>$null }
      '.mov' { & ffmpeg -nostdin -loglevel error -y -i $f.FullName -map 0:v:0 -map '0:a?' -map_metadata 0 `
                 -c:v libx264 -crf 18 -preset medium -pix_fmt yuv420p -c:a aac -b:a 192k `
                 -movflags +faststart -f mp4 $tmp 2>$null }
      default { Copy-Item -LiteralPath $f.FullName -Destination $tmp -ErrorAction Stop }
    }
    $ok = ($ext -notin '.heic','.heif','.mov' -or $LASTEXITCODE -eq 0) -and (Test-Path -LiteralPath $tmp) -and (Get-Item -LiteralPath $tmp).Length -gt 0
  } catch { $ok = $false }
  if ($ok) {
    Move-Item -LiteralPath $tmp -Destination $out -Force
    $o = Get-Item -LiteralPath $out
    $o.CreationTime = $f.CreationTime; $o.LastWriteTime = $f.LastWriteTime
  } else {
    Remove-Item -LiteralPath $tmp -ErrorAction SilentlyContinue
    $errors += $rel; Write-Host '   -> ERREUR, on passe au suivant' -ForegroundColor Red
  }
}

# --- 4. Bilan ---
Write-Host ''
if ($errors.Count) {
  $errors | Set-Content -LiteralPath (Join-Path $Dst 'erreurs.txt') -Encoding UTF8
  Write-Host "Termine, mais $($errors.Count) fichier(s) en erreur (liste dans erreurs.txt) :" -ForegroundColor Yellow
  $errors | ForEach-Object { Write-Host $_ }
} else { Write-Host "Termine sans erreur ! Resultat : $Dst" -ForegroundColor Green }
if ($IsWindows -ne $false) { Invoke-Item -LiteralPath $Dst }
Fin
