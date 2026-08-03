"""Segregación de funciones, validada **en el servidor**.

Roles demostrativos del escenario (no son autenticación productiva):

* `preparadora` (Ana)  — importa, asigna, investiga y **propone**. No aprueba.
* `revisor`     (Carlos) — confirma, rechaza, solicita corrección, resuelve,
  cierra y reabre. No puede aprobar lo que él mismo preparó.
* `auditora`    (Elena) — consulta y exporta. El servidor rechaza toda escritura.

La regla dura: **quien prepara no aprueba**. Se comprueba por identidad, no por
rol, de modo que si un revisor prepara un expediente tampoco puede aprobarlo.
"""

from __future__ import annotations

PERMISOS = {
    "preparadora": {
        "ver", "exportar", "importar", "ejecutar_demo", "proponer",
        "asignar", "investigar", "comentar", "simular", "explicar_ia", "adjuntar",
    },
    "revisor": {
        "ver", "exportar", "confirmar", "rechazar", "solicitar_correccion",
        "resolver", "cerrar", "reabrir", "comentar", "asignar", "investigar",
        "simular", "explicar_ia", "adjuntar",
    },
    "auditora": {"ver", "exportar", "verificar_cadena"},
}

ACCIONES_DE_ESCRITURA = frozenset({
    "importar", "ejecutar_demo", "proponer", "asignar", "investigar", "comentar",
    "confirmar", "rechazar", "solicitar_correccion", "resolver", "cerrar",
    "reabrir", "adjuntar",
})

ACCIONES_QUE_EXIGEN_MOTIVO_Y_EVIDENCIA = frozenset({"resolver", "cerrar", "reabrir"})


class PermisoDenegado(PermissionError):
    """El rol o la identidad no habilita la acción. Se responde 403."""

    def __init__(self, mensaje, *, usuario=None, rol=None, accion=None):
        super().__init__(mensaje)
        self.usuario = usuario
        self.rol = rol
        self.accion = accion


def rol_de(cfg, usuario):
    rol = cfg.rol((usuario or "").strip())
    if rol is None:
        raise PermisoDenegado(
            f"usuario desconocido: {usuario!r}. Los usuarios válidos son "
            f"{', '.join(sorted(cfg.roles_por_usuario))}.",
            usuario=usuario, accion=None,
        )
    return rol


def puede(cfg, usuario, accion):
    return accion in PERMISOS.get(rol_de(cfg, usuario), set())


def exigir(cfg, usuario, accion):
    """Autoriza o lanza `PermisoDenegado`. Punto único de control."""
    rol = rol_de(cfg, usuario)
    if accion not in PERMISOS.get(rol, set()):
        if rol == "auditora" and accion in ACCIONES_DE_ESCRITURA:
            detalle = "La auditoría consulta y exporta; el servidor rechaza toda escritura."
        elif rol == "preparadora" and accion in ("confirmar", "resolver", "cerrar", "reabrir"):
            detalle = "Quien prepara no aprueba: la confirmación corresponde al revisor."
        else:
            detalle = f"El rol {rol!r} no habilita la acción {accion!r}."
        raise PermisoDenegado(detalle, usuario=usuario, rol=rol, accion=accion)
    return rol


def exigir_segregacion(usuario, preparado_por, accion="confirmar"):
    """Nadie aprueba su propia propuesta, sea cual sea su rol."""
    if preparado_por and usuario == preparado_por:
        raise PermisoDenegado(
            f"{usuario} preparó este registro y no puede {accion}lo. "
            "La segregación de funciones exige un revisor distinto del preparador.",
            usuario=usuario, accion=accion,
        )


def exigir_motivo_y_evidencia(accion, motivo, evidencia):
    if accion not in ACCIONES_QUE_EXIGEN_MOTIVO_Y_EVIDENCIA:
        return
    if not (motivo or "").strip():
        raise PermisoDenegado(f"la acción {accion!r} exige un motivo escrito", accion=accion)
    if not evidencia:
        raise PermisoDenegado(f"la acción {accion!r} exige evidencia registrada", accion=accion)


def descripcion_roles(cfg):
    return [
        {
            "user_id": u["user_id"],
            "nombre": u["display_name"],
            "rol": u["role"],
            "permisos": sorted(PERMISOS.get(u["role"], set())),
            "puede_escribir": bool(PERMISOS.get(u["role"], set()) & ACCIONES_DE_ESCRITURA),
        }
        for u in cfg.usuarios
    ]
