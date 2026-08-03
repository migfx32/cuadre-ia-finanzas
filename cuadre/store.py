"""Persistencia SQLite. Fuentes inmutables fuera, resultados derivados dentro.

Toda cifra, regla, decisión y explicación queda registrada aquí. Los eventos de
auditoría se insertan siempre en una única transacción serializada para que la
cadena `previous_hash → event_hash` no pueda bifurcarse.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from . import audit
from .config import BASE_DATOS, asegurar_resultados

ESQUEMA = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS corridas (
    corrida_id      TEXT PRIMARY KEY,
    dataset_id      TEXT NOT NULL,
    version_regla   TEXT NOT NULL,
    creada_en       TEXT NOT NULL,
    creada_por      TEXT NOT NULL,
    lote            TEXT NOT NULL DEFAULT 'principal',
    resumen_json    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fuentes (
    corrida_id      TEXT NOT NULL,
    nombre          TEXT NOT NULL,
    ruta            TEXT NOT NULL,
    sha256          TEXT NOT NULL,
    bytes_totales   INTEGER NOT NULL,
    filas           INTEGER NOT NULL,
    PRIMARY KEY (corrida_id, nombre)
);

CREATE TABLE IF NOT EXISTS movimientos (
    corrida_id      TEXT NOT NULL,
    id              TEXT NOT NULL,
    lado            TEXT NOT NULL,
    cuenta          TEXT NOT NULL,
    fecha           TEXT NOT NULL,
    fecha_valor     TEXT NOT NULL,
    importe         TEXT NOT NULL,
    moneda          TEXT NOT NULL,
    referencia      TEXT,
    descripcion     TEXT,
    tipo            TEXT,
    contraparte     TEXT,
    origen          TEXT NOT NULL,
    sha256_fuente   TEXT NOT NULL,
    lote            TEXT NOT NULL,
    estado          TEXT NOT NULL,
    motivo          TEXT,
    PRIMARY KEY (corrida_id, id)
);

CREATE TABLE IF NOT EXISTS coincidencias (
    corrida_id      TEXT NOT NULL,
    match_id        TEXT NOT NULL,
    tipo            TEXT NOT NULL,
    regla           TEXT NOT NULL,
    version_regla   TEXT NOT NULL,
    moneda          TEXT NOT NULL,
    cuenta          TEXT NOT NULL,
    datos_json      TEXT NOT NULL,
    estado_revision TEXT NOT NULL,
    revisado_por    TEXT,
    revisado_en     TEXT,
    motivo_revision TEXT,
    PRIMARY KEY (corrida_id, match_id)
);

CREATE TABLE IF NOT EXISTS facturas (
    corrida_id      TEXT NOT NULL,
    invoice_id      TEXT NOT NULL,
    estado_primario TEXT NOT NULL,
    datos_json      TEXT NOT NULL,
    PRIMARY KEY (corrida_id, invoice_id)
);

CREATE TABLE IF NOT EXISTS sugerencias (
    corrida_id      TEXT NOT NULL,
    sku             TEXT NOT NULL,
    estado          TEXT NOT NULL,
    datos_json      TEXT NOT NULL,
    PRIMARY KEY (corrida_id, sku)
);

CREATE TABLE IF NOT EXISTS excepciones (
    corrida_id      TEXT NOT NULL,
    expediente_id   TEXT NOT NULL,
    categoria       TEXT NOT NULL,
    prioridad       TEXT NOT NULL,
    estado          TEXT NOT NULL,
    responsable     TEXT,
    vence_en        TEXT,
    abierta_en      TEXT NOT NULL,
    monto           TEXT,
    moneda          TEXT,
    material        INTEGER NOT NULL DEFAULT 0,
    datos_json      TEXT NOT NULL,
    propuesta_por   TEXT,
    resuelta_por    TEXT,
    resuelta_en     TEXT,
    PRIMARY KEY (corrida_id, expediente_id)
);

CREATE TABLE IF NOT EXISTS cierres (
    corrida_id      TEXT NOT NULL,
    periodo         TEXT NOT NULL,
    estado          TEXT NOT NULL,
    preparado_por   TEXT,
    revisado_por    TEXT,
    actualizado_en  TEXT NOT NULL,
    motivo          TEXT,
    evidencia_json  TEXT,
    PRIMARY KEY (corrida_id, periodo)
);

CREATE TABLE IF NOT EXISTS eventos (
    secuencia       INTEGER PRIMARY KEY AUTOINCREMENT,
    corrida_id      TEXT NOT NULL,
    tipo            TEXT NOT NULL,
    entidad         TEXT NOT NULL,
    entidad_id      TEXT NOT NULL,
    estado_anterior TEXT,
    estado_nuevo    TEXT,
    usuario         TEXT,
    rol             TEXT,
    regla           TEXT,
    version_regla   TEXT,
    motivo          TEXT,
    evidencia       TEXT NOT NULL,
    huellas_fuente  TEXT NOT NULL,
    creado_en       TEXT NOT NULL,
    previous_hash   TEXT NOT NULL,
    event_hash      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS explicaciones_ia (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    corrida_id      TEXT NOT NULL,
    entidad         TEXT NOT NULL,
    entidad_id      TEXT NOT NULL,
    modo            TEXT NOT NULL,
    modelo          TEXT,
    sha256_entrada  TEXT NOT NULL,
    sha256_salida   TEXT NOT NULL,
    autoridad       TEXT NOT NULL DEFAULT 'ninguna',
    datos_json      TEXT NOT NULL,
    creado_en       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS adjuntos (
    adjunto_id      TEXT PRIMARY KEY,
    corrida_id      TEXT NOT NULL,
    entidad_id      TEXT NOT NULL,
    nombre_original TEXT NOT NULL,
    nombre_guardado TEXT NOT NULL,
    extension       TEXT NOT NULL,
    bytes_totales   INTEGER NOT NULL,
    sha256          TEXT NOT NULL,
    subido_por      TEXT NOT NULL,
    creado_en       TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_mov_corrida ON movimientos(corrida_id, estado);
CREATE INDEX IF NOT EXISTS idx_eventos_entidad ON eventos(entidad, entidad_id);
CREATE INDEX IF NOT EXISTS idx_exc_estado ON excepciones(corrida_id, estado);
"""


class Almacen:
    """Acceso serializado a SQLite. Un único candado para toda la escritura."""

    def __init__(self, ruta=None):
        asegurar_resultados()
        self.ruta = Path(ruta) if ruta else BASE_DATOS
        self._local = threading.local()
        self._candado = threading.RLock()
        self._abiertas = []          # toda conexión creada, para poder cerrarlas
        with self.conexion() as cx:
            cx.executescript(ESQUEMA)

    def conexion(self):
        cx = getattr(self._local, "cx", None)
        if cx is None:
            cx = sqlite3.connect(self.ruta, timeout=30, isolation_level=None)
            cx.row_factory = sqlite3.Row
            cx.execute("PRAGMA foreign_keys=ON")
            self._local.cx = cx
            with self._candado:
                self._abiertas.append(cx)
        return cx

    # -- escritura ---------------------------------------------------------

    def registrar_evento(self, **campos):
        """Inserta un evento sellando la cadena. Serializado por candado."""
        with self._candado:
            cx = self.conexion()
            cx.execute("BEGIN IMMEDIATE")
            try:
                fila = cx.execute(
                    "SELECT event_hash FROM eventos ORDER BY secuencia DESC LIMIT 1"
                ).fetchone()
                previo = fila["event_hash"] if fila else audit.HASH_GENESIS
                siguiente = cx.execute(
                    "SELECT COALESCE(MAX(secuencia), 0) + 1 AS s FROM eventos"
                ).fetchone()["s"]
                evento = audit.construir_evento(siguiente, previo, **campos)
                cx.execute(
                    """INSERT INTO eventos (
                        secuencia, corrida_id, tipo, entidad, entidad_id, estado_anterior,
                        estado_nuevo, usuario, rol, regla, version_regla, motivo, evidencia,
                        huellas_fuente, creado_en, previous_hash, event_hash
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        evento["secuencia"], evento["corrida_id"], evento["tipo"],
                        evento["entidad"], evento["entidad_id"], evento["estado_anterior"],
                        evento["estado_nuevo"], evento["usuario"], evento["rol"],
                        evento["regla"], evento["version_regla"], evento["motivo"],
                        audit.canonico(evento["evidencia"]), audit.canonico(evento["huellas_fuente"]),
                        evento["creado_en"], evento["previous_hash"], evento["event_hash"],
                    ),
                )
                cx.execute("COMMIT")
                return evento
            except Exception:
                cx.execute("ROLLBACK")
                raise

    def ejecutar(self, sql, parametros=()):
        with self._candado:
            return self.conexion().execute(sql, parametros)

    def ejecutar_muchos(self, sql, filas):
        with self._candado:
            return self.conexion().executemany(sql, filas)

    # -- lectura -----------------------------------------------------------

    def consultar(self, sql, parametros=()):
        return [dict(f) for f in self.conexion().execute(sql, parametros).fetchall()]

    def uno(self, sql, parametros=()):
        fila = self.conexion().execute(sql, parametros).fetchone()
        return dict(fila) if fila else None

    def eventos(self, corrida_id=None):
        if corrida_id:
            filas = self.consultar(
                "SELECT * FROM eventos WHERE corrida_id = ? ORDER BY secuencia", (corrida_id,)
            )
        else:
            filas = self.consultar("SELECT * FROM eventos ORDER BY secuencia")
        for f in filas:
            f["evidencia"] = json.loads(f["evidencia"])
            f["huellas_fuente"] = json.loads(f["huellas_fuente"])
        return filas

    def verificar_cadena(self, corrida_id=None):
        """La cadena es **una sola y global**: `secuencia` es un contador único
        del libro y cada evento sella al inmediatamente anterior, sea cual sea su
        corrida. Por eso la verificación recorre siempre el libro completo.

        `corrida_id` no recorta nada —un tramo recortado no arranca en la
        secuencia 1 y parecería roto sin estarlo, que es justo el falso negativo
        que aparecía tras ejecutar dos escenarios—. Sólo añade la proyección de
        cuántos eventos pertenecen a esa corrida."""
        resultado = audit.verificar(self.eventos())
        resultado["ambito"] = "libro_completo"
        resultado["corridas"] = len(self.consultar(
            "SELECT DISTINCT corrida_id FROM eventos"))
        if corrida_id:
            resultado["corrida_id"] = corrida_id
            resultado["eventos_corrida"] = len(self.eventos(corrida_id))
        return resultado

    def cerrar_hilo(self):
        """Cierra la conexión del hilo actual. La usa el servidor al terminar
        cada conexión HTTP: un hilo atendido no debe dejar el archivo abierto."""
        cx = getattr(self._local, "cx", None)
        if cx is not None:
            with self._candado:
                if cx in self._abiertas:
                    self._abiertas.remove(cx)
            cx.close()
            self._local.cx = None

    def cerrar(self):
        """Cierra todas las conexiones abiertas, las haya creado quien las haya
        creado. Sin esto, un hilo de servidor ya terminado retendría el archivo."""
        self.cerrar_hilo()
        with self._candado:
            pendientes, self._abiertas = list(self._abiertas), []
        for cx in pendientes:
            try:
                cx.close()
            except sqlite3.Error:
                pass
