<#
.SYNOPSIS
    Protege la rama main del repositorio actual en GitHub.

.DESCRIPTION
    Pensado para que lo ejecute el dueño del repositorio (Roberto), que sí
    tiene permisos de administrador sobre él.

    - Sin parámetros: muestra la protección actual de la rama y si la cuenta
      autenticada en `gh` puede modificarla.
    - -Apply: crea la protección (o la actualiza) exigiendo el check "Calidad"
      del CI, con la rama al día, y prohibiendo force-push y borrado.

    Si la protección ya existe y cumple la política, no cambia nada: puedes
    ejecutarlo las veces que quieras para verificarla ("aceptarla").

    Requisitos: gh CLI instalado y autenticado como dueño/admin del repo
    (gh auth login). Alternativa sin script: GitHub > Settings > Branches.

.PARAMETER Apply
    Crea o actualiza la protección. Sin este parámetro solo se muestra el estado.

.PARAMETER EnforceAdmins
    Aplica la protección también a administradores: incluso el dueño tendrá que
    pasar por PR y checks. Por defecto está desactivado para permitir excepciones
    de emergencia.

.PARAMETER Yes
    No pide confirmación antes de aplicar.

.PARAMETER Force
    Reaplica la protección aunque ya cumpla la política.

.PARAMETER Branch
    Rama a proteger. Por defecto: main.

.PARAMETER RequiredCheck
    Nombre del check de CI obligatorio. Por defecto: Calidad (job de ci.yml).

.EXAMPLE
    pwsh -File scripts/protect-main.ps1

.EXAMPLE
    pwsh -File scripts/protect-main.ps1 -Apply

.EXAMPLE
    pwsh -File scripts/protect-main.ps1 -Apply -EnforceAdmins -Yes
#>
[CmdletBinding()]
param(
    [switch]$Apply,
    [switch]$EnforceAdmins,
    [switch]$Yes,
    [switch]$Force,
    [string]$Branch = "main",
    [string]$RequiredCheck = "Calidad"
)

$ErrorActionPreference = "Continue"
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

function Write-Fail {
    param([string]$Message)
    Write-Host "ERROR: $Message" -ForegroundColor Red
    exit 1
}

function Write-Ok {
    param([string]$Message)
    Write-Host "  OK  $Message" -ForegroundColor Green
}

function Write-Warn {
    param([string]$Message)
    Write-Host "  !!  $Message" -ForegroundColor Yellow
}

# --- Detectar repositorio -----------------------------------------------------

$Remote = git remote get-url origin 2>$null
if ($LASTEXITCODE -ne 0 -or -not $Remote) {
    Write-Fail "no se encontró el remoto 'origin'. Ejecuta el script dentro del clon del repo."
}
if ($Remote -notmatch "github\.com[:/](?<owner>[^/]+)/(?<repo>[^/]+?)(\.git)?/?$") {
    Write-Fail "el remoto 'origin' no parece de GitHub: $Remote"
}
$Owner = $Matches.owner
$Repo = $Matches.repo
$Slug = "$Owner/$Repo"

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    Write-Fail "falta el CLI de GitHub. Instálalo con: winget install --id GitHub.cli"
}

$Account = gh api user --jq ".login" 2>$null
if ($LASTEXITCODE -ne 0 -or -not $Account) {
    Write-Fail "gh no está autenticado. Ejecuta: gh auth login"
}

Write-Host ""
Write-Host "Repositorio : $Slug"
Write-Host "Cuenta gh   : $Account"
Write-Host "Rama        : $Branch"
Write-Host ""

# --- Estado actual ------------------------------------------------------------

$IsAdmin = (gh api "repos/$Slug" --jq ".permissions.admin" 2>$null) -eq "true"
if ($IsAdmin) { Write-Ok "la cuenta tiene permisos de administrador" }
else { Write-Warn "la cuenta NO tiene permisos de administrador (no podrá aplicar cambios)" }

$ProtectionJson = gh api "repos/$Slug/branches/$Branch/protection" 2>$null
$HasProtection = ($LASTEXITCODE -eq 0 -and $ProtectionJson)

if (-not $HasProtection) {
    Write-Warn "la rama '$Branch' no tiene protección"
    if (-not $Apply) {
        Write-Host ""
        Write-Host "Para crearla:  pwsh -File scripts/protect-main.ps1 -Apply" -ForegroundColor Cyan
        exit 0
    }
}
else {
    $Protection = $ProtectionJson | ConvertFrom-Json
    $Contexts = @()
    if ($Protection.required_status_checks -and $Protection.required_status_checks.contexts) {
        $Contexts = @($Protection.required_status_checks.contexts)
    }
    $Strict = [bool]($Protection.required_status_checks -and $Protection.required_status_checks.strict)
    $ForcePush = [bool]($Protection.allow_force_pushes -and $Protection.allow_force_pushes.enabled)
    $Deletions = [bool]($Protection.allow_deletions -and $Protection.allow_deletions.enabled)
    $Admins = [bool]($Protection.enforce_admins -and $Protection.enforce_admins.enabled)

    Write-Ok "la rama '$Branch' está protegida"
    Write-Host "      checks obligatorios : $($Contexts -join ', ')"
    Write-Host "      rama al día exigida : $Strict"
    Write-Host "      aplica a admins     : $Admins"
    Write-Host "      force-push          : $ForcePush"
    Write-Host "      borrado de rama     : $Deletions"

    $Compliant = ($Contexts -contains $RequiredCheck) -and $Strict -and (-not $ForcePush) -and (-not $Deletions)
    if ($Compliant -and -not $Force) {
        Write-Host ""
        Write-Host "La protección ya cumple la política; no hay nada que cambiar." -ForegroundColor Green
        exit 0
    }
}

# --- Aplicar -------------------------------------------------------------------

if (-not $IsAdmin) {
    Write-Fail "la cuenta '$Account' no es administradora de $Slug. Autentica la cuenta dueña con: gh auth login"
}

if (-not $Yes) {
    Write-Host ""
    $Answer = Read-Host "¿Aplicar la protección a '$Branch' en $Slug? (s/N)"
    if ($Answer -notmatch "^(s|si|sí|y|yes)$") {
        Write-Host "Cancelado."
        exit 0
    }
}

$Payload = @{
    required_status_checks        = @{ strict = $true; contexts = @($RequiredCheck) }
    enforce_admins                = [bool]$EnforceAdmins
    required_pull_request_reviews = $null
    restrictions                  = $null
    allow_force_pushes            = $false
    allow_deletions               = $false
} | ConvertTo-Json -Depth 5

Write-Host ""
Write-Host "Aplicando protección..." -ForegroundColor Cyan
$Payload | gh api -X PUT "repos/$Slug/branches/$Branch/protection" --input - 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Fail "GitHub rechazó la operación (¿permisos, plan o rama inexistente?)"
}

$Check = gh api "repos/$Slug/branches/$Branch/protection" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Fail "no se pudo verificar la protección después de aplicarla"
}

Write-Host ""
Write-Host "Listo: '$Branch' protegida en $Slug." -ForegroundColor Green
Write-Host "  - Check obligatorio: $RequiredCheck (rama al día)"
Write-Host "  - Force-push y borrado: prohibidos"
Write-Host "  - Admins incluidos: $([bool]$EnforceAdmins)"
exit 0
