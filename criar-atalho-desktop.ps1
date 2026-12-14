param(
  [switch]$SoNavegador,
  [switch]$NoPause
)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
if (-not $root) { $root = Split-Path -Parent $MyInvocation.MyCommand.Path }
$root = $root.TrimEnd("\")

function Get-PastaRede {
  param([string]$Origem)
  $arquivo = Join-Path $Origem "data\pasta_rede.txt"
  if (Test-Path -LiteralPath $arquivo) {
    foreach ($linha in Get-Content -LiteralPath $arquivo -Encoding UTF8) {
      $t = $linha.Trim()
      if ($t -and -not $t.StartsWith("#")) { return $t }
    }
  }
  return "Z:\VORTECH\Sistema Vortech (Acesso Restrito)"
}

$rede = Get-PastaRede -Origem $root
if (-not (Test-Path -LiteralPath $rede)) {
  $rede = $root
  Write-Host " AVISO: pasta de rede nao encontrada. Atalho apontara para:"
  Write-Host "   $rede"
}

if ($SoNavegador) {
  $alvo = Join-Path $rede "abrir-sistema.bat"
  $nome = "Vortech Sites (navegador).lnk"
  $desc = "Vortech Sites — navegador (o sistema ja precisa estar aberto)"
} else {
  $alvo = Join-Path $rede "iniciar-rede.bat"
  if (-not (Test-Path -LiteralPath $alvo)) {
    $alvo = Join-Path $rede "iniciar.bat"
  }
  $nome = "Vortech Sites.lnk"
  $desc = "Vortech Sites"
}

Write-Host ""
Write-Host " Atalho da Area de Trabalho aponta para a PASTA DE REDE (nao o OneDrive):"
Write-Host "   $alvo"
Write-Host ""

if (-not (Test-Path -LiteralPath $alvo)) {
  Write-Host " ERRO: nao achei $alvo"
  Write-Host " Conecte o Y: ou Z: e tente de novo."
  if (-not $NoPause) { Read-Host "Enter para fechar" | Out-Null }
  exit 1
}

$desks = New-Object System.Collections.Generic.List[string]
foreach ($candidato in @(
    [Environment]::GetFolderPath("Desktop"),
    (Join-Path $env:USERPROFILE "OneDrive\Desktop"),
    (Join-Path $env:USERPROFILE "Desktop")
  )) {
  if ($candidato -and (Test-Path -LiteralPath $candidato)) {
    $norm = [IO.Path]::GetFullPath($candidato)
    if (-not $desks.Contains($norm)) { $desks.Add($norm) }
  }
}
if ($desks.Count -eq 0) {
  $fallback = [Environment]::GetFolderPath("Desktop")
  if (-not $fallback) { $fallback = Join-Path $env:USERPROFILE "Desktop" }
  $desks.Add($fallback)
}

$icoRede = Join-Path $rede "static\vortech-sites.ico"
$icoLocal = Join-Path $root "static\vortech-sites.ico"
$ico = $null
if (Test-Path -LiteralPath $icoRede) { $ico = "$icoRede,0" }
elseif (Test-Path -LiteralPath $icoLocal) { $ico = "$icoLocal,0" }
# UNC como "Iniciar em" faz o CMD fechar antes do .bat (pushd) rodar.
$wd = if ($rede -match '^[A-Za-z]:\\') { $rede } else { $env:WINDIR }

function New-VortechLnk {
  param([string]$PastaDesktop, [string]$NomeLnk, [string]$AlvoLnk, [string]$Descricao)
  $lnkPath = Join-Path $PastaDesktop $NomeLnk
  $w = New-Object -ComObject WScript.Shell
  $s = $w.CreateShortcut($lnkPath)
  $s.TargetPath = $AlvoLnk
  $s.WorkingDirectory = $wd
  $s.Description = $Descricao
  $s.WindowStyle = 1
  if ($ico) { $s.IconLocation = $ico }
  $s.Save()
  Write-Host " Pronto: $lnkPath"
}

foreach ($desk in $desks) {
  New-VortechLnk -PastaDesktop $desk -NomeLnk $nome -AlvoLnk $alvo -Descricao $desc
  if (-not $SoNavegador) {
    foreach ($legado in @("Vortech Sites V01.lnk", "Vortech Sites V02.lnk")) {
      $legadoPath = Join-Path $desk $legado
      if (Test-Path -LiteralPath $legadoPath) {
        New-VortechLnk -PastaDesktop $desk -NomeLnk $legado -AlvoLnk $alvo -Descricao $desc
      }
    }
  }
}
Write-Host " Uso diario: atalho Vortech Sites da Area de Trabalho (pasta de rede)."
Write-Host ""
if (-not $NoPause) { Read-Host "Enter para fechar" | Out-Null }
