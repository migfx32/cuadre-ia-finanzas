"""Auditoría encadenada: cada evento sella al anterior.

Cada evento guarda `previous_hash` y `event_hash`. `event_hash` se calcula sobre
una serialización canónica del evento **incluyendo** el hash previo, de modo que
alterar un evento antiguo invalida toda la cadena posterior y `verificar`
señala exactamente dónde se rompió.

Nunca se registra una credencial, una URL de gateway ni una variable de entorno:
`sanitizar` elimina esas claves antes de sellar.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import datetime, timezone

HASH_GENESIS = "0" * 64

# Claves cuyo valor jamás se persiste ni se exporta.
CLAVES_PROHIBIDAS = frozenset({
    "api_key", "apikey", "token", "authorization", "auth", "password", "passwd",
    "secret", "credential", "credentials", "cookie", "session", "bearer",
    "anthropic_api_key", "anthropic_auth_token", "base_url", "gateway",
    "anthropic_base_url", "proxy", "http_proxy", "https_proxy", "env",
})

REDACTADO = "[redactado]"


def ahora_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sanitizar(valor, _nivel=0):
    """Elimina cualquier secreto antes de que toque disco o una exportación."""
    if _nivel > 12:
        return REDACTADO
    if isinstance(valor, dict):
        limpio = {}
        for k, v in valor.items():
            clave = str(k)
            if clave.strip().lower() in CLAVES_PROHIBIDAS:
                limpio[clave] = REDACTADO
            else:
                limpio[clave] = sanitizar(v, _nivel + 1)
        return limpio
    if isinstance(valor, (list, tuple)):
        return [sanitizar(v, _nivel + 1) for v in valor]
    return valor


def canonico(evento):
    """Serialización estable e independiente del orden de inserción."""
    return json.dumps(evento, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def calcular_hash(campos, hash_previo):
    cuerpo = dict(campos)
    cuerpo["previous_hash"] = hash_previo
    return hashlib.sha256(canonico(cuerpo).encode("utf-8")).hexdigest()


def campos_sellables(evento):
    """Subconjunto exacto de campos que entra en la huella."""
    return {
        "secuencia": evento["secuencia"],
        "corrida_id": evento["corrida_id"],
        "tipo": evento["tipo"],
        "entidad": evento["entidad"],
        "entidad_id": evento["entidad_id"],
        "estado_anterior": evento["estado_anterior"],
        "estado_nuevo": evento["estado_nuevo"],
        "usuario": evento["usuario"],
        "rol": evento["rol"],
        "regla": evento["regla"],
        "version_regla": evento["version_regla"],
        "motivo": evento["motivo"],
        "evidencia": evento["evidencia"],
        "huellas_fuente": evento["huellas_fuente"],
        "creado_en": evento["creado_en"],
    }


def construir_evento(secuencia, hash_previo, *, corrida_id, tipo, entidad, entidad_id,
                     estado_anterior=None, estado_nuevo=None, usuario=None, rol=None,
                     regla=None, version_regla=None, motivo=None, evidencia=None,
                     huellas_fuente=None, creado_en=None):
    evento = {
        "secuencia": secuencia,
        "corrida_id": corrida_id,
        "tipo": tipo,
        "entidad": entidad,
        "entidad_id": entidad_id,
        "estado_anterior": estado_anterior,
        "estado_nuevo": estado_nuevo,
        "usuario": usuario,
        "rol": rol,
        "regla": regla,
        "version_regla": version_regla,
        "motivo": motivo,
        "evidencia": sanitizar(evidencia or {}),
        "huellas_fuente": sanitizar(huellas_fuente or {}),
        "creado_en": creado_en or ahora_iso(),
    }
    evento["previous_hash"] = hash_previo
    evento["event_hash"] = calcular_hash(campos_sellables(evento), hash_previo)
    return evento


def verificar(eventos):
    """Recorre la cadena y devuelve el primer punto de ruptura, si existe.

    Espera el **libro completo**, desde la secuencia 1: la cadena es única y
    global, y un tramo filtrado por corrida no empieza en 1 ni enlaza con
    `HASH_GENESIS`, de modo que se declararía roto sin estarlo. Quien filtre por
    corrida debe hacerlo sólo para listar, nunca para verificar.
    """
    previo = HASH_GENESIS
    for esperado_seq, ev in enumerate(eventos, start=1):
        if ev["secuencia"] != esperado_seq:
            return {
                "valida": False,
                "eventos": len(eventos),
                "roto_en": ev["secuencia"],
                "motivo": f"secuencia fuera de orden: se esperaba {esperado_seq} y llegó {ev['secuencia']}",
            }
        if ev["previous_hash"] != previo:
            return {
                "valida": False,
                "eventos": len(eventos),
                "roto_en": ev["secuencia"],
                "motivo": "previous_hash no corresponde al event_hash del evento anterior",
            }
        recalculado = calcular_hash(campos_sellables(ev), ev["previous_hash"])
        if recalculado != ev["event_hash"]:
            return {
                "valida": False,
                "eventos": len(eventos),
                "roto_en": ev["secuencia"],
                "motivo": "el contenido del evento fue alterado: event_hash no reproduce",
                "esperado": recalculado,
                "encontrado": ev["event_hash"],
            }
        previo = ev["event_hash"]
    return {
        "valida": True,
        "eventos": len(eventos),
        "roto_en": None,
        "hash_cabeza": previo,
        "motivo": "cadena íntegra: cada evento sella al anterior",
    }


COLUMNAS_CSV = [
    "secuencia", "corrida_id", "creado_en", "tipo", "entidad", "entidad_id",
    "estado_anterior", "estado_nuevo", "usuario", "rol", "regla", "version_regla",
    "motivo", "evidencia", "huellas_fuente", "previous_hash", "event_hash",
]


def exportar_csv(eventos):
    salida = io.StringIO()
    escritor = csv.DictWriter(salida, fieldnames=COLUMNAS_CSV, extrasaction="ignore")
    escritor.writeheader()
    for ev in eventos:
        fila = dict(ev)
        fila["evidencia"] = canonico(sanitizar(ev.get("evidencia") or {}))
        fila["huellas_fuente"] = canonico(sanitizar(ev.get("huellas_fuente") or {}))
        escritor.writerow(fila)
    return salida.getvalue()


def exportar_json(eventos, verificacion=None):
    return json.dumps(
        {
            "formato": "cuadre-auditoria-1.0",
            "generado_en": ahora_iso(),
            "verificacion": verificacion or verificar(eventos),
            "eventos": [sanitizar(ev) for ev in eventos],
        },
        ensure_ascii=False,
        indent=2,
    )
