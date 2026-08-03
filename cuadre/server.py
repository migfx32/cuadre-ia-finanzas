"""Servidor HTTP local. Sólo biblioteca estándar, sólo `127.0.0.1`.

No es un servidor de producción y no lo aparenta: no hay sesiones, ni cookies,
ni TLS. La identidad llega en la cabecera `X-Usuario` (o en el cuerpo) porque los
roles del escenario son demostrativos. Lo que sí es real es que **cada permiso se
comprueba en el servidor**: la interfaz puede esconder un botón, pero es esta capa
la que rechaza la acción.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import re
import socket
import sys
import threading
import webbrowser
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__, roles
from .config import ESTATICOS, MAX_BYTES_ADJUNTO, asegurar_resultados
from .ingest import ErrorIngesta
from .money import ErrorMonetario
from .services import ErrorServicio, ServicioCuadre

DIRECCION = "127.0.0.1"          # nunca 0.0.0.0: la aplicación no sale de la máquina
PUERTO_POR_DEFECTO = 8765
MAX_CUERPO = MAX_BYTES_ADJUNTO + (1024 * 1024)

CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "font-src 'self'; "
    "object-src 'none'; "
    "frame-ancestors 'none'; "
    "base-uri 'none'; "
    "form-action 'self'"
)

ENCABEZADOS_SEGURIDAD = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=(), interest-cohort=()",
    "Cache-Control": "no-store",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}

TIPOS_ESTATICOS = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".webmanifest": "application/manifest+json",
}


class Manejador(BaseHTTPRequestHandler):
    servicio: ServicioCuadre = None
    registrar = True                 # las pruebas lo desactivan: consola limpia
    server_version = f"CuadreLocal/{__version__}"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    # -- infraestructura ---------------------------------------------------

    def handle(self):
        """Cada conexión HTTP se atiende en su hilo; al terminar, su conexión
        SQLite se cierra. De otro modo el proceso acumularía descriptores."""
        try:
            super().handle()
        finally:
            try:
                self.servicio.almacen.cerrar_hilo()
            except Exception:            # cerrar nunca debe tumbar el servidor
                pass

    def log_message(self, formato, *args):
        # Registro escueto y sin cabeceras: nada de tokens en la consola.
        if not self.registrar:
            return
        sys.stderr.write(f"[cuadre] {self.command} {self.path.split('?')[0]} {args[1]}\n")

    def _encabezados(self, codigo, tipo, longitud, extra=None):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(longitud))
        for k, v in ENCABEZADOS_SEGURIDAD.items():
            self.send_header(k, v)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def _json(self, datos, codigo=200, extra=None):
        cuerpo = json.dumps(datos, ensure_ascii=False, default=str).encode("utf-8")
        self._encabezados(codigo, "application/json; charset=utf-8", len(cuerpo), extra)
        if self.command != "HEAD":
            self.wfile.write(cuerpo)

    def _error(self, codigo, mensaje, detalle=None):
        # Un rechazo puede ocurrir antes de leer el cuerpo. Para que esos bytes
        # no se interpreten como la siguiente petición, la conexión se cierra.
        self.close_connection = True
        self._json({"error": mensaje, "detalle": detalle, "codigo": codigo}, codigo,
                   extra={"Connection": "close"})

    def _texto(self, cuerpo, tipo, codigo=200, extra=None):
        datos = cuerpo.encode("utf-8") if isinstance(cuerpo, str) else cuerpo
        self._encabezados(codigo, tipo, len(datos), extra)
        if self.command != "HEAD":
            self.wfile.write(datos)

    def _usuario(self, cuerpo=None):
        return (
            (cuerpo or {}).get("usuario")
            or self.headers.get("X-Usuario")
            or self._consulta().get("usuario", [None])[0]
            or "ana"
        ).strip()

    def _consulta(self):
        return parse_qs(urlparse(self.path).query)

    def _param(self, nombre, defecto=None):
        valores = self._consulta().get(nombre)
        return valores[0] if valores else defecto

    def _cuerpo_json(self):
        largo = int(self.headers.get("Content-Length") or 0)
        if largo <= 0:
            return {}
        if largo > MAX_CUERPO:
            raise ErrorServicio(f"cuerpo demasiado grande ({largo} bytes)")
        crudo = self.rfile.read(largo)
        try:
            datos = json.loads(crudo.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ErrorServicio(f"cuerpo JSON inválido: {exc}") from exc
        if not isinstance(datos, dict):
            raise ErrorServicio("el cuerpo debe ser un objeto JSON")
        return datos

    # -- verbos ------------------------------------------------------------

    def do_GET(self):
        self._despachar("GET")

    def do_HEAD(self):
        self._despachar("GET")

    def do_POST(self):
        self._despachar("POST")

    def _despachar(self, metodo):
        ruta = unquote(urlparse(self.path).path)
        try:
            if ruta.startswith("/api/"):
                if metodo == "GET":
                    self._api_get(ruta)
                else:
                    self._api_post(ruta)
            elif metodo == "GET":
                self._estatico(ruta)
            else:
                self._error(405, "método no permitido en esta ruta")
        except roles.PermisoDenegado as exc:
            self._error(403, str(exc), {
                "usuario": exc.usuario, "rol": exc.rol, "accion": exc.accion,
                "nota": "La segregación de funciones se valida en el servidor.",
            })
        except (ErrorServicio, ErrorIngesta, ErrorMonetario, ValueError) as exc:
            self._error(400, str(exc))
        except FileNotFoundError as exc:
            self._error(404, f"recurso no encontrado: {exc}")
        except BrokenPipeError:
            pass
        except Exception as exc:   # último recinto: nunca se filtra una traza
            sys.stderr.write(f"[cuadre] error interno: {type(exc).__name__}: {exc}\n")
            self._error(500, "error interno del servidor",
                        {"tipo": type(exc).__name__,
                         "nota": "Consulte la consola local para el detalle."})

    # -- API de lectura ----------------------------------------------------

    def _api_get(self, ruta):
        s = self.servicio
        if ruta == "/api/health":
            return self._json({
                "estado": "ok",
                "version": __version__,
                "direccion": DIRECCION,
                "corrida_activa": s.corrida_id,
                "dataset_id": s.cfg.dataset_id,
                "hora": _ahora(),
            })
        if ruta == "/api/context":
            return self._json(s.contexto())
        if ruta == "/api/dashboard":
            return self._json(s.tablero())
        if ruta == "/api/reconciliation/workbench":
            return self._json(s.mesa_conciliacion(
                estado=self._param("estado"), moneda=self._param("moneda"),
                busqueda=self._param("q"), limite=int(self._param("limite", "200")),
            ))
        if ruta == "/api/invoices":
            return self._json(s.vista_facturas(estado=self._param("estado")))
        if ruta == "/api/orders":
            return self._json(s.vista_pedidos())
        if ruta == "/api/exceptions":
            return self._json(s.vista_excepciones(
                estado=self._param("estado"), categoria=self._param("categoria"),
                prioridad=self._param("prioridad"),
            ))
        if ruta.startswith("/api/trace/"):
            return self._json(s.trazar(ruta[len("/api/trace/"):]))
        if ruta == "/api/audit":
            # Se lista el libro completo: es la unidad que se verifica y la que
            # se exporta. Cada evento lleva su `corrida_id`.
            eventos = s.almacen.eventos()
            limite = int(self._param("limite", "300"))
            return self._json({
                "total": len(eventos),
                "ambito": "libro_completo",
                "corrida_activa": s.corrida_id,
                "verificacion": s.almacen.verificar_cadena(s.corrida_id),
                "eventos": eventos[-limite:],
            })
        if ruta == "/api/audit/verify":
            return self._json(s.verificar_auditoria(self._usuario()))
        if ruta == "/api/audit/export":
            formato = (self._param("formato", "json") or "json").lower()
            cuerpo, tipo, nombre = s.exportar_auditoria(self._usuario(), formato)
            return self._texto(cuerpo, tipo, extra={
                "Content-Disposition": f'attachment; filename="{nombre}"'
            })
        return self._error(404, f"servicio no encontrado: {ruta}")

    # -- API de escritura --------------------------------------------------

    def _api_post(self, ruta):
        s = self.servicio
        if ruta == "/api/attachments":
            return self._json(self._subir_adjunto(), 201)

        cuerpo = self._cuerpo_json()
        usuario = self._usuario(cuerpo)

        if ruta == "/api/demo/run":
            return self._json(s.ejecutar_demo(usuario))
        if ruta == "/api/import":
            return self._json(s.importar_en_vivo(
                usuario,
                ruta_banco=cuerpo.get("ruta_banco"),
                ruta_contable=cuerpo.get("ruta_contable"),
                contenido_banco=cuerpo.get("contenido_banco"),
                contenido_contable=cuerpo.get("contenido_contable"),
                lote=cuerpo.get("lote"),
            ))
        if ruta == "/api/matches/review":
            return self._json(s.revisar_coincidencia(
                usuario, _exigido(cuerpo, "match_id"), _exigido(cuerpo, "accion"),
                motivo=cuerpo.get("motivo"), evidencia=cuerpo.get("evidencia"),
            ))
        if ruta == "/api/exceptions/workflow":
            return self._json(s.flujo_excepcion(
                usuario, _exigido(cuerpo, "expediente_id"), _exigido(cuerpo, "accion"),
                motivo=cuerpo.get("motivo"), evidencia=cuerpo.get("evidencia"),
                responsable=cuerpo.get("responsable"), comentario=cuerpo.get("comentario"),
            ))
        if ruta == "/api/close/review":
            return self._json(s.revisar_cierre(
                usuario, _exigido(cuerpo, "accion"),
                motivo=cuerpo.get("motivo"), evidencia=cuerpo.get("evidencia"),
            ))
        if ruta == "/api/orders/scenario":
            return self._json(s.escenario_pedidos(
                usuario,
                demanda_pct=cuerpo.get("demanda_pct", 0),
                plazo_dias_extra=cuerpo.get("plazo_dias_extra", 0),
            ))
        if ruta == "/api/ai/explain":
            return self._json(s.explicar(
                usuario, _exigido(cuerpo, "entidad"), _exigido(cuerpo, "entidad_id"),
                texto_externo=cuerpo.get("texto_externo"),
            ))
        return self._error(404, f"servicio no encontrado: {ruta}")

    def _subir_adjunto(self):
        """`multipart/form-data` mínimo y estricto, sin dependencias externas."""
        tipo = self.headers.get("Content-Type") or ""
        if not tipo.startswith("multipart/form-data"):
            raise ErrorServicio("la carga de adjuntos exige multipart/form-data")
        m = re.search(r'boundary="?([^";]+)"?', tipo)
        if not m:
            raise ErrorServicio("falta el delimitador (boundary) del formulario")
        largo = int(self.headers.get("Content-Length") or 0)
        if largo <= 0:
            raise ErrorServicio("la carga viene vacía")
        if largo > MAX_CUERPO:
            raise ErrorServicio(
                f"la carga pesa {largo} bytes; el límite por adjunto es {MAX_BYTES_ADJUNTO}"
            )
        crudo = self.rfile.read(largo)
        campos, archivo = _partes_multipart(crudo, m.group(1).encode("utf-8"))
        if archivo is None:
            raise ErrorServicio("no se recibió ningún archivo")
        nombre, datos = archivo
        return self.servicio.adjuntar(
            self._usuario(campos), campos.get("entidad_id", "sin_entidad"), nombre, datos
        )

    # -- estáticos ---------------------------------------------------------

    def _estatico(self, ruta):
        if ruta in ("/", ""):
            ruta = "/index.html"
        destino = (ESTATICOS / ruta.lstrip("/")).resolve()
        raiz = ESTATICOS.resolve()
        # Contención de ruta: nada fuera de `static/`, se pida como se pida.
        if destino != raiz and raiz not in destino.parents:
            return self._error(403, "ruta fuera del directorio público")
        if not destino.is_file():
            return self._error(404, f"no existe {ruta}")
        sufijo = destino.suffix.lower()
        tipo = TIPOS_ESTATICOS.get(sufijo) or mimetypes.guess_type(destino.name)[0] \
            or "application/octet-stream"
        return self._texto(destino.read_bytes(), tipo)


def _exigido(cuerpo, clave):
    valor = cuerpo.get(clave)
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        raise ErrorServicio(f"falta el campo obligatorio {clave!r}")
    return valor.strip() if isinstance(valor, str) else valor


def _partes_multipart(crudo, boundary):
    """Divide un cuerpo multipart. Devuelve `(campos, (nombre_archivo, bytes))`."""
    separador = b"--" + boundary
    campos, archivo = {}, None
    for bloque in crudo.split(separador):
        if bloque in (b"", b"--", b"--\r\n", b"\r\n"):
            continue
        bloque = bloque.lstrip(b"\r\n")
        if b"\r\n\r\n" not in bloque:
            continue
        cabeceras, contenido = bloque.split(b"\r\n\r\n", 1)
        if contenido.endswith(b"\r\n"):
            contenido = contenido[:-2]
        texto = cabeceras.decode("utf-8", "replace")
        nombre = re.search(r'name="([^"]*)"', texto)
        archivo_nombre = re.search(r'filename="([^"]*)"', texto)
        if archivo_nombre:
            if archivo is not None:
                raise ErrorServicio("se admite un archivo por carga")
            archivo = (archivo_nombre.group(1), contenido)
        elif nombre:
            campos[nombre.group(1)] = contenido.decode("utf-8", "replace").strip()
    return campos, archivo


def _ahora():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _puerto_libre(preferido):
    for puerto in range(preferido, preferido + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex((DIRECCION, puerto)) != 0:
                return puerto
    raise RuntimeError(f"no hay puertos libres entre {preferido} y {preferido + 19}")


def crear_servidor(puerto=PUERTO_POR_DEFECTO, servicio=None, buscar_puerto=True,
                   registrar=True):
    asegurar_resultados()
    puerto = _puerto_libre(puerto) if buscar_puerto else puerto
    manejador = type("ManejadorCuadre", (Manejador,),
                     {"servicio": servicio or ServicioCuadre(), "registrar": registrar})
    httpd = ThreadingHTTPServer((DIRECCION, puerto), manejador)
    httpd.daemon_threads = True
    return httpd


def main(argv=None):
    parser = argparse.ArgumentParser(description="Cuadre — servidor local de demostración")
    parser.add_argument("--puerto", type=int, default=PUERTO_POR_DEFECTO)
    parser.add_argument("--sin-navegador", action="store_true")
    parser.add_argument("--sin-precarga", action="store_true",
                        help="no ejecutar el escenario al arrancar")
    args = parser.parse_args(argv)

    servicio = ServicioCuadre()
    if not args.sin_precarga:
        resumen = servicio.ejecutar_demo("ana")
        print(f"[cuadre] escenario {resumen['dataset_id']} listo: "
              f"{resumen['metricas']['movimientos_procesados']} movimientos en "
              f"{resumen['metricas']['ms_total']} ms")

    httpd = crear_servidor(args.puerto, servicio)
    url = f"http://{DIRECCION}:{httpd.server_address[1]}/"
    print(f"[cuadre] Cuadre {__version__} escuchando en {url}")
    print("[cuadre] Datos sintéticos. Enlazado sólo a 127.0.0.1. Ctrl+C para detener.")
    if not args.sin_navegador:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[cuadre] detenido por el usuario")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
