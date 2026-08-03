<#
.SYNOPSIS
    Inicia Cuadre: conciliación, facturas, descuadres y reposición.

.DESCRIPTION
    Comprueba Python, verifica las huellas de las fuentes sintéticas, ejecuta el
    escenario y levanta el servidor local en 127.0.0.1. No instala nada, no sale
    a la red y no lee ni escribe variables de entorno con credenciales.

.EXAMPLE
    .\INICIAR_CUADRE.ps1
    .\INICIAR_CUADRE.ps1 -Puerto 8899 -SinNavegador
    .\INICIAR_CUADRE.ps1 -SoloPruebas
#>

[CmdletBinding()]
param(
    [int]    $Puerto = 8765,
    [switch] $SinNavegador,
    [switch] $SinPrecarga,
    [switch] $SoloPruebas
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

# La consola de Windows es cp1252 por omisión y el proyecto escribe en español.
$env:PYTHONIOENCODING = 'utf-8'
$OutputEncoding = [System.Text.Encoding]::UTF8

function Escribir([string]$Texto, [string]$Color = 'Gray') {
    Write-Host "  $Texto" -ForegroundColor $Color
}

Write-Host ''
Write-Host '  CUADRE — demostración local con datos sintéticos' -ForegroundColor Cyan
Write-Host '  ------------------------------------------------' -ForegroundColor DarkGray

# 1. Intérprete ---------------------------------------------------------------
$python = $null
foreach ($candidato in @('python', 'py')) {
    $cmd = Get-Command $candidato -ErrorAction SilentlyContinue
    if ($cmd) { $python = $cmd.Source; break }
}
if (-not $python) {
    Escribir 'No se encontró Python en el PATH.' 'Red'
    Escribir 'Instale Python 3.11 o superior desde https://www.python.org/downloads/' 'Yellow'
    exit 1
}

$version = & $python -c "import sys; print('%d.%d.%d' % sys.version_info[:3])"
$partes = $version.Split('.')
if ([int]$partes[0] -lt 3 -or ([int]$partes[0] -eq 3 -and [int]$partes[1] -lt 11)) {
    Escribir "Python $version es anterior a 3.11; el proyecto no arrancará." 'Red'
    exit 1
}
Escribir "Python $version — sólo biblioteca estándar, sin dependencias externas." 'Green'

# 2. Integridad de las fuentes ------------------------------------------------
& $python -m cuadre.ingest --verificar
if ($LASTEXITCODE -ne 0) {
    Escribir 'Las fuentes sintéticas no coinciden con su manifiesto SHA-256.' 'Red'
    Escribir 'Restaure 03_DATOS_SINTETICOS/ antes de demostrar.' 'Yellow'
    exit 1
}

# 3. Pruebas ------------------------------------------------------------------
if ($SoloPruebas) {
    Escribir 'Ejecutando la suite completa…' 'Cyan'
    & $python -m unittest discover -s tests -t .
    exit $LASTEXITCODE
}

# 4. Servidor -----------------------------------------------------------------
$argumentos = @('-m', 'cuadre.server', '--puerto', $Puerto)
if ($SinNavegador) { $argumentos += '--sin-navegador' }
if ($SinPrecarga)  { $argumentos += '--sin-precarga' }

Escribir "Enlazando únicamente a 127.0.0.1 (puerto preferido $Puerto)." 'Green'
Escribir 'Datos ficticios. DIAN simulada. Ctrl+C para detener.' 'DarkGray'
Write-Host ''

& $python @argumentos
exit $LASTEXITCODE
