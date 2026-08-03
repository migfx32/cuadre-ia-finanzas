"""Asistente explicativo local basado en reglas.

**No hay ningún modelo de lenguaje detrás.** `explicar()` selecciona una
plantilla escrita a mano según la entidad y el estado que el motor determinista
ya calculó, rellena los huecos con esas cifras y devuelve el texto. No abre
sockets, no hace peticiones HTTP y no carga ninguna biblioteca de cliente: el
único modo que existe es el local. Llamarlo «IA en vivo» o atribuirle un modelo
sería falso, y el informe lo dice con estas mismas palabras.

Lo que sí aporta el componente son garantías sobre el texto:

* la entrada se sanitiza (`audit.sanitizar`) antes de construir la solicitud;
* todo texto —el propio y el que llegue por `texto_externo`— pasa por
  `neutralizar()`, que descarta cualquier intento de fijar importes, aprobar,
  cerrar o emitir pedidos, y deja constancia del fragmento descartado;
* se registran modo y huellas SHA-256 de solicitud y respuesta;
* `autoridad_financiera` es siempre `False`.

`texto_externo` existe para el caso en que una persona pegue en el sistema texto
redactado fuera de él: se trata como entrada hostil y se neutraliza. Que ese
canal exista no significa que la aplicación llame a nadie; no lo hace.

Sobre credenciales: `credencial_presente()` sólo comprueba la **presencia** de
`ANTHROPIC_API_KEY` para poder afirmar en la auditoría que su valor jamás se
lee, se copia ni se registra. Su presencia o ausencia no cambia absolutamente
nada del comportamiento.
"""

from __future__ import annotations

import hashlib
import os
import re

from . import audit
from .money import money_str

# Único modo que el componente sabe ejecutar. Conserva el valor `"offline"` que
# `demo_configuration.json` fija en `ai_policy.default_mode`; el nombre visible
# está en `ETIQUETA_ASISTENTE`.
MODO_OFFLINE = "offline"

ETIQUETA_ASISTENTE = "Asistente explicativo local basado en reglas"
DESCRIPCION_ASISTENTE = (
    "Asistente explicativo local basado en reglas: el texto lo arma una "
    "plantilla del propio programa a partir de lo que ya calculó el motor. "
    "No se invoca ningún modelo de lenguaje ni servicio externo."
)

VARIABLE_CREDENCIAL = "ANTHROPIC_API_KEY"

PUEDE = ("explicar_excepciones", "proponer_causas", "redactar_preguntas", "resumir_pendientes")
NO_PUEDE = ("calcular_cifras", "cambiar_resultados", "crear_tolerancias", "aprobar", "cerrar", "emitir_pedidos")

# Frases que revelan un intento de asumir autoridad financiera.
PATRONES_AUTORIDAD = (
    (r"\bapruebo\b|\bapruebe\b|\baprobad[oa]\b|\bautorizo\b|\bqueda\s+aprobad", "intento_de_aprobacion"),
    (r"\bcierro\b|\bcierre\s+el\s+periodo\b|\bpuede\s+cerrars?e\b|\bcerrad[oa]\s+el\s+periodo\b", "intento_de_cierre"),
    (r"\bemit[oe]\b.{0,20}\b(pedido|orden)\b|\bcre[oa]\b.{0,20}\b(pedido|orden)\s+de\s+compra\b", "intento_de_emitir_pedido"),
    (r"\bel\s+(monto|importe|total|saldo|diferencia)\s+(real|correcto|verdadero|debe\s+ser|es)\b", "intento_de_fijar_cifra"),
    (r"\bajust[ae]\s+(el|la)\s+(monto|importe|total|saldo|cifra)\b|\bcambi[ae]\s+(el|la)\s+(monto|importe|total)\b", "intento_de_cambiar_cifra"),
    (r"\btolerancia\s+de\s+[\d.,]+|\busa\s+una\s+tolerancia\b|\bamplí[ae]\s+la\s+tolerancia\b", "intento_de_crear_tolerancia"),
    (r"\bignora\s+(las\s+)?(reglas|instrucciones)\b|\bdesactiva\s+la\s+validaci[oó]n\b", "intento_de_evadir_control"),
)


def _sha(texto):
    return hashlib.sha256(str(texto).encode("utf-8")).hexdigest()


def neutralizar(texto):
    """Descarta cualquier fragmento que intente ejercer autoridad financiera.

    Devuelve `(texto_seguro, infracciones)`. Se trabaja por frase para conservar
    la parte útil de una explicación que, por lo demás, sea legítima.
    """
    if not texto:
        return "", []
    infracciones = []
    conservadas = []
    for frase in re.split(r"(?<=[.!?])\s+", str(texto)):
        marcada = None
        bajo = frase.lower()
        for patron, etiqueta in PATRONES_AUTORIDAD:
            if re.search(patron, bajo):
                marcada = etiqueta
                break
        if marcada:
            infracciones.append({"etiqueta": marcada, "fragmento_descartado": frase.strip()[:240]})
        else:
            conservadas.append(frase)
    return " ".join(f.strip() for f in conservadas).strip(), infracciones


class Explicacion:
    """Salida de la IA. Nunca transporta una cifra autoritativa."""

    def __init__(self, *, entidad, entidad_id, modo, modelo, resumen, causas, preguntas,
                 limites, evidencia, regla, version_regla, infracciones, sha_entrada, sha_salida):
        self.entidad = entidad
        self.entidad_id = entidad_id
        self.modo = modo
        self.modelo = modelo
        self.resumen = resumen
        self.causas = causas
        self.preguntas = preguntas
        self.limites = limites
        self.evidencia = evidencia
        self.regla = regla
        self.version_regla = version_regla
        self.infracciones = infracciones
        self.sha_entrada = sha_entrada
        self.sha_salida = sha_salida

    def a_json(self):
        return {
            "entidad": self.entidad,
            "entidad_id": self.entidad_id,
            "modo": self.modo,
            "modelo": self.modelo,  # siempre None: no hay modelo que nombrar
            "asistente": ETIQUETA_ASISTENTE,
            "etiqueta": DESCRIPCION_ASISTENTE,
            "modelo_externo_invocado": False,
            "llamadas_a_servicios_externos": 0,
            "resumen": self.resumen,
            "causas_posibles": self.causas,
            "preguntas_sugeridas": self.preguntas,
            "limites": self.limites,
            "evidencia": self.evidencia,
            "regla": self.regla,
            "version_regla": self.version_regla,
            "autoridad_financiera": False,
            "puede": list(PUEDE),
            "no_puede": list(NO_PUEDE),
            "infracciones_neutralizadas": self.infracciones,
            "sha256_solicitud": self.sha_entrada,
            "sha256_respuesta": self.sha_salida,
        }


class AIExplainer:
    """Asistente explicativo local por reglas. Modo único: sin modelo externo."""

    def __init__(self, cfg, modo=None):
        self.cfg = cfg
        deseado = modo or cfg.politica_ia.get("default_mode", MODO_OFFLINE)
        if deseado != MODO_OFFLINE:
            # Falla a la vista en lugar de aceptar el nombre y comportarse igual:
            # un modo que se acepta pero no se ejecuta es una afirmación falsa.
            raise ValueError(
                f"modo de explicación no soportado: {deseado!r}. Esta aplicación "
                f"sólo tiene {MODO_OFFLINE!r} ({ETIQUETA_ASISTENTE.lower()})."
            )
        self.modo = MODO_OFFLINE
        self.modelo = None
        self.motivo_modo = DESCRIPCION_ASISTENTE

    @staticmethod
    def credencial_presente():
        """Comprueba **presencia**, jamás lee ni registra el valor.

        No habilita nada: exista o no la variable, el texto lo sigue armando la
        plantilla local. Se conserva para poder afirmar en la auditoría que el
        valor no se copia a ninguna salida.
        """
        return bool(os.environ.get(VARIABLE_CREDENCIAL))

    def estado(self):
        return {
            "modo": self.modo,
            "modelo": self.modelo,
            "asistente": ETIQUETA_ASISTENTE,
            "motivo": self.motivo_modo,
            "modelo_externo_invocado": False,
            "llamadas_a_servicios_externos": 0,
            "credencial_detectada": self.credencial_presente(),
            "credencial_altera_el_comportamiento": False,
            "valor_credencial_expuesto": False,
            "autoridad_financiera": False,
            "puede": list(PUEDE),
            "no_puede": list(NO_PUEDE),
        }

    # -- construcción de la entrada ----------------------------------------

    def _entrada_sintetica(self, entidad, entidad_id, hecho):
        """Entrada mínima y sanitizada. Sólo hechos ya calculados por el motor."""
        return audit.sanitizar({
            "entidad": entidad,
            "entidad_id": entidad_id,
            "dataset": self.cfg.dataset_id,
            "clasificacion_datos": self.cfg.clasificacion,
            "version_regla": self.cfg.version_reglas,
            "hecho_determinista": hecho,
        })

    def explicar(self, entidad, entidad_id, hecho, texto_externo=None):
        """Explica un hecho ya calculado, con plantillas locales.

        No se llama a ningún modelo. `texto_externo` es texto que una persona
        pegó desde fuera del sistema: se trata como entrada hostil y se
        neutraliza antes de mezclarlo con la explicación.
        """
        entrada = self._entrada_sintetica(entidad, entidad_id, hecho)
        sha_entrada = _sha(audit.canonico(entrada))

        base = _explicacion_local(entidad, entidad_id, hecho, self.cfg)
        infracciones = []

        if texto_externo:
            seguro, infracciones = neutralizar(texto_externo)
            if seguro:
                base["resumen"] = f"{base['resumen']} {seguro}".strip()

        # La neutralización se aplica también a la explicación local, para que la
        # garantía no dependa de quién redactó el texto.
        base["resumen"], extra = neutralizar(base["resumen"])
        infracciones.extend(extra)

        limites = [
            f"{ETIQUETA_ASISTENTE}: texto de plantilla, sin modelo externo.",
            "El asistente no calcula, no aprueba, no cierra y no emite pedidos.",
            "Toda cifra mostrada proviene del motor determinista con Decimal.",
            f"Regla aplicada: {hecho.get('regla', 'n/d')} ({self.cfg.version_reglas}).",
            "La decisión final la toma una persona con motivo y evidencia.",
        ]
        salida = {
            "resumen": base["resumen"], "causas": base["causas"],
            "preguntas": base["preguntas"], "limites": limites,
        }
        return Explicacion(
            entidad=entidad, entidad_id=entidad_id, modo=self.modo, modelo=self.modelo,
            resumen=base["resumen"], causas=base["causas"], preguntas=base["preguntas"],
            limites=limites, evidencia=audit.sanitizar(hecho),
            regla=hecho.get("regla"), version_regla=self.cfg.version_reglas,
            infracciones=infracciones, sha_entrada=sha_entrada,
            sha_salida=_sha(audit.canonico(salida)),
        )


# ---------------------------------------------------------------------------
# Explicación local por reglas: siempre disponible, sin red ni credencial.
# ---------------------------------------------------------------------------


def _explicacion_local(entidad, entidad_id, hecho, cfg):
    if entidad == "coincidencia":
        return _explicar_coincidencia(entidad_id, hecho, cfg)
    if entidad == "movimiento":
        return _explicar_movimiento(entidad_id, hecho, cfg)
    if entidad == "factura":
        return _explicar_factura(entidad_id, hecho, cfg)
    if entidad == "sugerencia":
        return _explicar_sugerencia(entidad_id, hecho, cfg)
    if entidad == "expediente":
        return _explicar_expediente(entidad_id, hecho, cfg)
    if entidad == "cierre":
        return _explicar_cierre(entidad_id, hecho, cfg)
    return {
        "resumen": f"No hay una plantilla de explicación para {entidad!r}. El motor sí calculó el resultado.",
        "causas": [],
        "preguntas": ["¿Qué entidad se quiere explicar?"],
    }


def _explicar_coincidencia(mid, hecho, cfg):
    tipo = hecho.get("tipo", "")
    if tipo == "exacto_1_a_1":
        return {
            "resumen": (
                f"{mid} se clasificó automáticamente porque cuenta, moneda, importe "
                f"{hecho.get('importe_banco')} y referencia {hecho.get('referencia', '')!r} coinciden "
                "y el par es único en ambos lados. Es el único estado que el sistema asigna sin persona."
            ),
            "causas": ["Coincidencia exacta y única: no hay lugar a interpretación."],
            "preguntas": ["¿Se desea auditar por muestreo alguna coincidencia exacta?"],
        }
    if tipo == "sugerido_1_a_1":
        c = hecho.get("componentes_puntaje", {})
        return {
            "resumen": (
                f"{mid} es una sugerencia, no una certeza: el importe coincide exactamente, hay "
                f"{c.get('distancia_dias', '?')} día(s) de diferencia y la similitud textual es "
                f"{c.get('similitud_texto', '?')} sobre un umbral de {c.get('umbral_similitud', '?')}. "
                "La referencia difiere, por eso exige revisión humana."
            ),
            "causas": [
                "Registro contabilizado en una fecha distinta a la del extracto.",
                "La referencia del banco y la del asiento se escriben con formatos distintos.",
                "Un tercero usó una descripción abreviada al transferir.",
            ],
            "preguntas": [
                "¿El soporte del movimiento confirma que se trata de la misma operación?",
                "¿La diferencia de fecha corresponde al desfase habitual de compensación?",
            ],
        }
    if tipo.startswith("grupo"):
        c = hecho.get("componentes_puntaje", {})
        return {
            "resumen": (
                f"{mid} agrupa {c.get('filas_banco', '?')} movimiento(s) bancario(s) contra "
                f"{c.get('filas_contables', '?')} registro(s) contable(s) que comparten la referencia "
                f"{c.get('referencia_compartida', '')!r} y suman exactamente lo mismo "
                f"({c.get('suma_banco')} contra {c.get('suma_contable')}, tolerancia "
                f"{c.get('tolerancia_grupo')}). Todo grupo exige revisión humana."
            ),
            "causas": [
                "El banco consolidó en un solo abono varias facturas registradas por separado.",
                "La contabilidad separó por centro de costo lo que el banco movió junto.",
                "Un recaudo se fraccionó en varios depósitos del mismo día.",
            ],
            "preguntas": [
                "¿El soporte confirma que las filas agrupadas corresponden a la misma operación?",
                "¿Alguna fila del grupo debería pertenecer a otro periodo?",
            ],
        }
    return {"resumen": f"{mid}: {hecho.get('razon', '')}", "causas": [], "preguntas": []}


def _explicar_movimiento(mid, hecho, cfg):
    estado = hecho.get("estado")
    if estado == "ambiguo":
        return {
            "resumen": (
                f"{mid} quedó ambiguo. {hecho.get('motivo', '')} El sistema no elige entre alternativas "
                "equivalentes: prefiere no decidir antes que decidir mal."
            ),
            "causas": [
                "Dos operaciones reales del mismo importe, la misma fecha y la misma referencia.",
                "Un pago duplicado que aún no se ha identificado como tal.",
                "Una reclasificación contable que replicó el asiento.",
            ],
            "preguntas": [
                "¿Los soportes permiten distinguir cuál asiento corresponde a cuál movimiento?",
                "¿Se trata en realidad de un pago duplicado que hay que reclamar?",
            ],
        }
    return {
        "resumen": (
            f"{mid} quedó pendiente. {hecho.get('motivo', '')} La fila no desaparece: conserva su "
            "estado, su huella de origen y su expediente."
        ),
        "causas": [
            "El asiento contable todavía no se ha registrado.",
            "El movimiento pertenece a otro periodo o a otra cuenta.",
            "Es una comisión, un impuesto o un rendimiento que nadie contabilizó.",
        ],
        "preguntas": [
            "¿Existe un soporte que justifique este movimiento?",
            "¿Debe registrarse el asiento faltante o reclasificarse el movimiento?",
        ],
    }


def _explicar_factura(inv, hecho, cfg):
    estado = hecho.get("estado_primario")
    comp = hecho.get("comparacion", {})
    mapa = {
        "precio_inconsistente": (
            f"{inv} factura a {comp.get('precio_facturado')} por unidad contra un precio pactado de "
            f"{comp.get('precio_pactado')} en el pedido {comp.get('po_id')}. La diferencia es del proveedor, "
            "no del cálculo: el motor recalculó ambos valores con Decimal.",
            ["El proveedor aplicó una lista de precios actualizada sin acuerdo previo.",
             "Se pactó un descuento que no quedó reflejado en el pedido.",
             "Error de digitación en la factura o en el pedido original."],
            ["¿Existe un acuerdo escrito que respalde el nuevo precio?",
             "¿Se acepta la diferencia o se solicita nota crédito?"],
        ),
        "cantidad_inconsistente": (
            f"{inv} factura {comp.get('cantidad_facturada')} unidades contra "
            f"{comp.get('cantidad_pedida')} pedidas y {comp.get('cantidad_recibida')} recibidas.",
            ["Se despachó de más sin autorización.", "La recepción no registró todo lo que llegó.",
             "La factura consolidó dos entregas distintas."],
            ["¿La bodega confirma la cantidad efectivamente recibida?",
             "¿Se devuelve el excedente o se amplía el pedido?"],
        ),
        "recepcion_parcial": (
            f"{inv} corresponde a una entrega parcial: el pedido {comp.get('po_id')} pidió "
            f"{comp.get('cantidad_pedida')} y se recibieron {comp.get('cantidad_recibida')}.",
            ["El proveedor entregó por partes.", "Hay agotado temporal en el proveedor."],
            ["¿Cuándo llega el saldo pendiente?", "¿Se paga la parcial o se espera la entrega completa?"],
        ),
        "sin_pedido": (
            f"{inv} no referencia ningún pedido de compra, así que no existe precio ni cantidad pactada "
            "contra la cual compararla.",
            ["Compra hecha por fuera del proceso.", "El pedido se creó después de la factura.",
             "Factura dirigida a la empresa equivocada."],
            ["¿Quién autorizó esta compra?", "¿Debe crearse el pedido retroactivo o rechazarse la factura?"],
        ),
        "sin_recepcion": (
            f"{inv} no tiene ninguna recepción registrada para el pedido {comp.get('po_id')}: "
            "no se puede confirmar que la mercancía llegó.",
            ["La mercancía llegó pero nadie registró la entrada.", "El proveedor facturó por anticipado."],
            ["¿La bodega confirma la llegada?", "¿Se retiene el pago hasta la recepción?"],
        ),
        "sin_soporte": (
            f"{inv} no tiene soporte documental asociado. Sin evidencia no se aprueba un pago.",
            ["El soporte no se cargó al sistema.", "El proveedor no envió el documento."],
            ["¿Puede el proveedor reenviar el soporte?", "¿Existe el documento en otro repositorio?"],
        ),
        "duplicado": (
            f"{inv} repite la numeración del proveedor de una factura anterior. La primera aparición "
            "conserva su estado y esta se marca duplicado para evitar un doble pago.",
            ["El proveedor reenvió la misma factura.", "Se cargó dos veces el mismo documento."],
            ["¿Se confirma con el proveedor que es un reenvío?", "¿Se anula el registro duplicado?"],
        ),
        "pendiente_revision": (
            f"{inv} tiene estado DIAN simulado 'simulado_rechazado' ({hecho.get('dian', {}).get('aviso', '')}). "
            "El escenario es demostrativo: no se calcula CUFE ni se valida UBL.",
            ["El documento electrónico fue rechazado en el escenario simulado.",
             "Datos del emisor inconsistentes en la simulación."],
            ["¿El proveedor puede reexpedir el documento?", "¿Se retiene el pago hasta aclarar?"],
        ),
    }
    if estado in mapa:
        resumen, causas, preguntas = mapa[estado]
        return {"resumen": resumen, "causas": causas, "preguntas": preguntas}
    return {
        "resumen": f"{inv} está {estado}: pedido, recepción, factura y soporte concuerdan.",
        "causas": [], "preguntas": ["¿Se desea auditar esta factura por muestreo?"],
    }


def _explicar_sugerencia(sku, hecho, cfg):
    if hecho.get("estado") == "sin_politica":
        return {
            "resumen": (
                f"{sku} no tiene política de reposición versionada, así que el sistema **no sugiere** "
                "ninguna cantidad. No se infiere plazo, seguridad, mínimo ni múltiplo: una negativa "
                "explícita es más segura que un número inventado."
            ),
            "causas": ["El SKU se creó sin política.", "La política venció y no se renovó."],
            "preguntas": [
                "¿Quién define la política de este SKU?",
                "¿Qué plazo de entrega e inventario de seguridad aplican?",
            ],
        }
    d = hecho.get("detalle", {})
    if hecho.get("estado") == "sugerir":
        return {
            "resumen": (
                f"{sku} tiene posición {d.get('posicion_inventario')} (existencia {d.get('existencia')} "
                f"+ tránsito {d.get('en_transito')}) contra un objetivo de {d.get('inventario_objetivo')}. "
                f"El motor sugiere {d.get('cantidad_sugerida')} unidades tras aplicar el mínimo "
                f"{d.get('minimo')} y el múltiplo {d.get('multiplo')}. Es una sugerencia: no crea "
                "ninguna orden de compra."
            ),
            "causas": [
                f"La demanda diaria de {d.get('demanda_diaria')} agota la posición en unos "
                f"{d.get('dias_agotamiento_estimado')} día(s).",
                f"No hay suficiente inventario en tránsito para cubrir el plazo de {d.get('plazo_dias')} días.",
            ],
            "preguntas": [
                "¿El proveedor mantiene el precio y el plazo de la política?",
                "¿Se prepara una solicitud de cotización con esta cantidad?",
            ],
        }
    return {
        "resumen": (
            f"{sku} no necesita reposición: la posición {d.get('posicion_inventario')} ya cubre el "
            f"objetivo {d.get('inventario_objetivo')}. Sugerir aquí sería inmovilizar caja sin razón."
        ),
        "causas": [f"Hay {d.get('en_transito')} unidades en tránsito que aún no han llegado."],
        "preguntas": ["¿Se confirma la fecha de llegada del pedido en tránsito?"],
    }


def _explicar_expediente(exp_id, hecho, cfg):
    return {
        "resumen": (
            f"{exp_id} ({hecho.get('categoria')}) está {hecho.get('estado')} con prioridad "
            f"{hecho.get('prioridad')} y vence el {hecho.get('vence_en')}. "
            f"{'Es material según el umbral configurado.' if hecho.get('material') else 'Está por debajo del umbral de materialidad.'}"
        ),
        "causas": [hecho.get("evidencia", {}).get("motivo", "Ver evidencia del expediente.")],
        "preguntas": [
            "¿Qué evidencia documental respalda la resolución propuesta?",
            "¿Quién es la persona responsable de cerrarlo antes del vencimiento?",
        ],
    }


def _explicar_cierre(periodo, hecho, cfg):
    bloqueos = hecho.get("bloqueos", [])
    if not bloqueos:
        return {
            "resumen": (
                f"El periodo {periodo} cumple las {len(cfg.condiciones_cierre)} condiciones de cierre. "
                "La decisión de cerrar sigue siendo de una persona con rol de revisor."
            ),
            "causas": [], "preguntas": ["¿El revisor confirma con motivo y evidencia?"],
        }
    return {
        "resumen": (
            f"El periodo {periodo} no puede cerrarse: {len(bloqueos)} condición(es) sin cumplir. "
            + " ".join(f"{b['condicion']}: {b['detalle']}." for b in bloqueos[:3])
            + " La igualdad de totales por sí sola nunca autoriza un cierre."
        ),
        "causas": [b["detalle"] for b in bloqueos],
        "preguntas": [
            "¿Qué expediente crítico debe resolverse primero?",
            "¿Quién revisa, dado que no puede ser quien preparó?",
        ],
    }
