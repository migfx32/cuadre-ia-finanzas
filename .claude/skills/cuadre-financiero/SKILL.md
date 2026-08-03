---
name: cuadre-financiero
description: Conciliación banco–contabilidad, comparación de facturas y soportes, expedientes de descuadre y sugerencias de reposición con control humano y auditoría encadenada. Úsala al operar, extender o auditar Cuadre, o al construir cualquier flujo financiero donde el código calcule, la persona decida y cada cifra deba poder rastrearse hasta su archivo de origen.
---

# Cuadre — flujos financieros con control humano

Esta Skill fija cómo se trabaja en este dominio. Vale para operar la aplicación,
para extenderla y para revisar un cambio ajeno.

## Regla que gobierna todo lo demás

El código calcula. La persona decide. La IA explica y pregunta.

Ninguna de las tres funciones se toma prestada. Si un cambio permite que la IA
fije un importe, apruebe un grupo, cree una política o emita un pedido, el
cambio está mal aunque las pruebas pasen.

## Aritmética

- Todo importe se lee con `cuadre.money.to_decimal`, que **rechaza** cadenas
  vacías, `None`, comas y valores no finitos. Nunca uses `float`.
- Redondeo explícito con `cuantizar` (dos decimales, `ROUND_HALF_UP`).
- Cada moneda se controla por separado: sumas, tolerancias y totales jamás se
  mezclan entre COP y USD.
- La tolerancia vive en `demo_configuration.json` y está versionada
  (`CUADRE-RULES-1.0`). Los grupos usan **tolerancia monetaria cero**.

## Conciliación

Reglas aplicadas en orden, cada una registrando su nombre en la coincidencia:

| Regla | Qué empareja | Automática |
|---|---|---|
| `R1_exacto_cuenta_moneda_importe_referencia` | 1:1 idéntico | sí |
| `R2_sugerido_importe_fecha_similitud` | 1:1 probable | no |
| `R3_uno_a_varios_referencia_suma_exacta` | 1:N | no |
| `R4_varios_a_uno_referencia_suma_exacta` | N:1 | no |
| `R6_varios_a_varios_busqueda_acotada` | N:N (≤4 por lado) | no |

Invariantes que no se negocian:

- Ninguna fila participa en dos grupos activos.
- `entradas = conciliadas + ambiguas + pendientes + inválidas`
  (`reconciliation.verificar_invariantes` debe devolver `[]`).
- Dos alternativas equivalentes se quedan **ambiguas**; el sistema no elige.
- Sólo `exacto_1_a_1` se da por resuelto sin persona.
- Las mismas entradas producen el mismo orden, grupos y totales, aunque el
  archivo llegue en otro orden.

## Facturas y soportes

Comparación de tres vías: pedido, recepción y factura, más el soporte. La
aritmética se recalcula siempre (`subtotal = cantidad × precio`,
`impuesto = subtotal × tasa`), nunca se acepta el total declarado. Todo estado
distinto de `completo` exige revisión humana. Cualquier campo DIAN se rotula
`simulado`: no se calcula CUFE, no se valida UBL, no acredita cumplimiento
tributario.

## Reposición

`posicion_inventario = existencias + en_transito − comprometido`, con
`en_transito = pedidos abiertos o parciales − recepciones`. Se sugiere sólo si
la posición cae bajo el punto de pedido, respetando mínimo y múltiplo. Sin
política para el SKU, la respuesta es una **negativa segura** (`sin_politica`),
nunca una cantidad inventada. El simulador de escenarios compara contra el caso
base sin tocarlo y **no crea órdenes**: la acción máxima es preparar una
solicitud de cotización para que una persona decida.

## Roles y segregación

| Persona | Rol | Puede |
|---|---|---|
| Ana | preparadora | proponer, investigar, adjuntar, importar |
| Carlos | revisor | confirmar, rechazar, resolver, cerrar, reabrir |
| Elena | auditora | ver, exportar, verificar la cadena |

- Nadie aprueba su propia propuesta: `roles.exigir_segregacion` compara
  **identidades**, no roles.
- Resolver y cerrar exigen motivo **y** evidencia.
- La comprobación vive en el servidor: ocultar un botón no es un control.
- Estos roles son simulados; no constituyen autenticación productiva.

## Cierre

Cinco condiciones, todas obligatorias. Que los totales coincidan **no** autoriza
el cierre: filas pendientes con efecto neto cero siguen siendo filas sin
clasificar. Cada bloqueo se devuelve con su detalle en lenguaje llano.

## Auditoría

Cadena SHA-256 con génesis fijo; cada evento sella al anterior. Antes de
persistir, `audit.sanitizar` sustituye por `[REDACTADO]` el valor de cualquier
clave sensible (`api_key`, `authorization`, `password`, `token`, …), de forma
recursiva. Una manipulación se detecta y se señala la secuencia exacta que deja
de encajar, incluso si quien alteró el evento recalculó su hash.

## Trazabilidad

Toda cifra se rastrea en cinco pasos: **cifra → fuente → registro → regla →
decisión**, incluyendo el SHA-256 del archivo del que salió. Un identificador
desconocido devuelve `encontrado: False`; jamás se inventa una traza.

## Seguridad

- El servidor se enlaza únicamente a `127.0.0.1`. Nunca `0.0.0.0`.
- Cabeceras en toda respuesta, incluidos los errores: CSP sin `unsafe-inline`,
  `nosniff`, `frame-ancestors 'none'`, `no-store`.
- Contención de ruta en estáticos: nada fuera de `static/`, se pida como se pida.
- Adjuntos: nombre validado, extensión permitida, firma binaria comprobada,
  ≤5 MB, guardados renombrados en `resultados/adjuntos/` y **nunca servidos**.
- Ningún secreto, dirección de gateway ni variable de entorno se guarda, se
  muestra ni se exporta. De `ANTHROPIC_API_KEY` sólo se consulta su presencia.

## Comandos

```powershell
.\INICIAR_CUADRE.ps1                 # verifica huellas, ejecuta el escenario y sirve la app
.\INICIAR_CUADRE.ps1 -SoloPruebas    # suite completa
python -m cuadre.ingest --verificar  # integridad SHA-256 de las fuentes
python -m unittest tests.test_conciliacion -v
```

## Al extender el sistema

1. Lee primero `03_DATOS_SINTETICOS/EXPECTED_RESULTS.json`: es el oráculo
   independiente. Una prueba **recalcula** desde los CSV o lee el oráculo; nunca
   copia un valor que produjo el motor.
2. Toda prueba corre sobre una base temporal aislada; `resultados/cuadre.sqlite3`
   es evidencia de la demostración y no se contamina.
3. Ante un fallo, corrige por evidencia. Jamás debilites una prueba para obtener
   verde: si la prueba y el motor discrepan, uno de los dos describe mal el
   contrato y hay que decidir cuál.
4. Las fuentes de `03_DATOS_SINTETICOS/` se abren en lectura y conservan su
   huella. Adáptalas por código, no reescribiéndolas.
