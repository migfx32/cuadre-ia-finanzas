# CUADRE — el cierre financiero de una pyme, con cada cifra rastreable

## Problema

En una pyme, el cierre del mes lo sostiene una sola persona con una hoja de
cálculo. Cuatro tareas consumen sus días: **conciliar** los movimientos del banco
contra la contabilidad, **preparar facturas y soportes** que cuadren con el
pedido y la recepción, **detectar descuadres** antes de que se conviertan en
pérdida, y **sugerir pedidos** para no quedarse sin producto ni comprar de más.

El costo no es sólo el tiempo. Cuando el emparejamiento se hace a ojo, dos
abonos con la misma referencia se cruzan mal y nadie lo nota hasta el trimestre
siguiente. Cuando un descuadre se resuelve por cansancio, no queda rastro de
quién decidió ni por qué. Cuando el archivo se recalcula, la cifra cambia y no
hay forma de reconstruir de dónde salió la anterior. El problema real no es la
aritmética: es que las decisiones no dejan huella y las cifras no tienen padre
conocido.

## Solución

Cuadre es una aplicación local que separa con firmeza tres funciones: **el código
calcula, la persona decide, el asistente explica**. Ese asistente es local y
está basado en reglas; el detalle exacto de lo que es y de lo que no es está en
§ Uso de IA. Consta de siete vistas:

- **Centro de cierre** — saldos y totales por moneda, cobertura, exposición
  material y las cinco condiciones de cierre, cada una con su bloqueo explicado
  en lenguaje llano.
- **Mesa de conciliación** — tres paneles (movimiento, contraparte y candidatos,
  decisión). Cada coincidencia llega con su regla, su puntaje, su evidencia y las
  huellas SHA-256 de los archivos que la originaron.
- **Facturas y soportes** — comparación de tres vías entre pedido, recepción y
  factura, con la aritmética recalculada y el soporte verificado por digesto.
- **Descuadres** — cada excepción abre un expediente con categoría, prioridad,
  responsable, vencimiento e historial completo.
- **Reposición** — punto de pedido y cantidad sugerida con la fórmula desplegada
  paso a paso, más un simulador de escenarios que compara sin tocar el caso base.
- **Trazabilidad** — cualquier identificador se descompone en cinco pasos: cifra,
  fuente, registro, regla y decisión.
- **Auditoría** — cadena de eventos SHA-256, verificable y exportable.

## Usuario y momento de uso

Tres personas del escenario, con permisos distintos y comprobados en el servidor:

| Persona | Rol | Momento | Puede |
|---|---|---|---|
| Ana | preparadora | cierre operativo diario | proponer, investigar, adjuntar, importar |
| Carlos | revisor | revisión de excepciones y cierre | confirmar, rechazar, resolver, cerrar, reabrir |
| Elena | auditora | revisión posterior | consultar, exportar, verificar la cadena |

Nadie aprueba su propia propuesta: la segregación se comprueba por **identidad**,
no por rol.

## Inicio rápido

```powershell
.\INICIAR_CUADRE.ps1
```

- URL: `http://127.0.0.1:8765` (si el puerto está ocupado, el iniciador busca el
  siguiente libre e imprime la URL real).
- Requisitos: **Python 3.11 o superior** (verificado en 3.14.4) y PowerShell en
  Windows. **Sin dependencias externas**: sólo biblioteca estándar.
- El iniciador comprueba la versión de Python, verifica las 26 huellas SHA-256 de
  las fuentes sintéticas, ejecuta el escenario y levanta el servidor.
- Las explicaciones las redacta un **asistente local basado en reglas**: sin
  credencial, sin modelo de lenguaje y sin salida a la red.

Otros usos:

```powershell
.\INICIAR_CUADRE.ps1 -SoloPruebas          # suite completa
.\INICIAR_CUADRE.ps1 -Puerto 8899 -SinNavegador
python -m cuadre.ingest --verificar        # sólo integridad de las fuentes
```

## Datos sintéticos

- Dataset: `CUADRE-SYNTH-2026-07-V2`, periodo 2026-07-01 a 2026-07-31.
- Fuente: creado por el participante porque Smart Ranks no publicó archivos
  adicionales.
- Ningún dato pertenece a una empresa o persona real: nombres, NIT, CUFE,
  importes y políticas fueron inventados para esta demostración.
- Campos DIAN simulados; **no acredita cumplimiento tributario**, no se calcula
  CUFE y no se valida UBL.
- Volumen: 120 movimientos bancarios + 120 contables, 12 facturas, 12 pedidos,
  240 filas de demanda, 11 soportes y 7 políticas para 8 SKU.
- Las tolerancias y la materialidad son **supuestos demostrativos explícitos**,
  no reglas atribuidas a Smart Ranks.

## Arquitectura

```
03_DATOS_SINTETICOS/*.csv        (sólo lectura; huella SHA-256 por archivo)
        │
        ▼
  ingest.py        validación estricta: columnas, UTF-8, tamaño, Decimal
        │          las filas inválidas se conservan con su motivo
        ▼
  money.py         Decimal en todo el trayecto; una moneda nunca toca otra
        │
        ▼
  domain/          reconciliation · invoices · replenishment · exceptions · closing
        │          cálculo determinista, sin estado global, sin azar
        ▼
  services.py      orquestación, permisos, expedientes, trazabilidad
        │
        ├─► roles.py    permiso por rol + segregación por identidad
        ├─► audit.py    sanitiza secretos → sella evento → encadena SHA-256
        └─► store.py    SQLite local (resultados/cuadre.sqlite3)
        │
        ▼
  server.py        HTTP sólo en 127.0.0.1, CSP estricta, contención de ruta
        │
        ▼
  static/          HTML + CSS + JS sin bibliotecas ni recursos externos
```

Las fuentes nunca se reescriben. Cada resultado carga la huella del archivo del
que salió, de modo que una cifra mostrada hoy puede reconstruirse mañana.

## Reglas y exactitud

**Dinero.** Todo importe pasa por `to_decimal`, que rechaza cadenas vacías,
`None`, comas decimales y valores no finitos. Nunca se usa `float`. El redondeo
es explícito: dos decimales, `ROUND_HALF_UP`. Cada moneda mantiene sus propios
totales, tolerancias y controles.

**Conciliación** (versión de reglas `CUADRE-RULES-1.0`), sobre el escenario:

| Regla | Empareja | Casos | ¿Automática? |
|---|---|---|---|
| `R1_exacto_cuenta_moneda_importe_referencia` | 1:1 idéntico | 85 | sí |
| `R2_sugerido_importe_fecha_similitud` | 1:1 probable | 12 | no |
| `R3_uno_a_varios_referencia_suma_exacta` | 1:N | 5 | no |
| `R4_varios_a_uno_referencia_suma_exacta` | N:1 | 4 | no |
| `R5_empate_equivalente` | **no empareja**: marca ambigüedad | 2+2 filas | no |
| `R6_varios_a_varios_busqueda_acotada` | N:N (≤4 por lado) | 2 | no |

Invariantes verificados en cada corrida:

- **No reutilización**: ninguna fila participa en dos grupos activos.
- **Conservación**: 240 entradas = 229 conciliadas + 4 ambiguas + 7 pendientes +
  0 inválidas. Nada se descarta en silencio.
- **Ambigüedad preservada**: cuando dos alternativas son equivalentes, las filas
  quedan ambiguas y pasan a un expediente. El sistema no elige por la persona.
- **Tolerancia**: cero para los grupos; la ventana de fecha y la similitud
  textual sólo generan *candidatos sugeridos*, nunca conciliaciones automáticas.
- **Determinismo**: las mismas entradas producen el mismo orden, los mismos
  grupos y los mismos totales, aunque el archivo llegue en orden invertido.
- **Búsqueda acotada honesta**: la búsqueda de grupos N:N tiene un tope de
  200 000 combinaciones examinadas **por cada partición exacta** `(referencia,
  cuenta, moneda)`. Si el tope se agota sin encontrar ninguna candidata, las
  filas afectadas no se declaran `pendiente` —eso afirmaría que se demostró la
  ausencia de pareja—: quedan `ambiguo` con la regla
  `R6_busqueda_acotada_inconclusa` y exigen revisión de una persona. La
  partición aísla el truncamiento: una cuenta o moneda distinta que comparta
  referencia sigue procesándose con normalidad y puede formar su propio grupo.
  Ver § 8.8 y § 8.9 de [`DECISIONES.md`](DECISIONES.md).

**Cierre.** Cinco condiciones, todas obligatorias. En el escenario, la diferencia
por moneda es exactamente `0.00` en COP y USD — y aun así el cierre está
**bloqueado**, porque quedan 11 filas sin conciliar y 12 excepciones críticas
abiertas. Que los totales coincidan no significa que el periodo esté cuadrado:
ese es el error que el sistema existe para evitar.

## Uso de IA

**Lo que hay dentro de la aplicación es un asistente explicativo local basado en
reglas.** El texto lo arma una plantilla del propio programa con las cifras que
ya calculó el motor. **No se invoca ningún modelo de lenguaje ni servicio
externo**, ni con credencial ni sin ella: `modelo` es siempre `null`,
`modelo_externo_invocado` siempre `false` y `llamadas_a_servicios_externos`
siempre `0`. La prueba que lo demuestra no lee el texto sino el comportamiento:
con `socket.socket` inutilizado, la explicación se produce igual.

Esto es distinto de decir «IA en vivo», y por eso no se dice. Dónde sí participó
un modelo: en la **construcción** de este paquete, mediante Claude Code, según se
detalla en § Autoría y procedencia.

El asistente **puede**: explicar por qué una regla emparejó dos filas, traducir un
estado técnico a lenguaje llano y proponer preguntas para la persona que revisa.

El asistente **no puede**: calcular o modificar una cifra, aprobar o rechazar,
crear o cambiar una política o tolerancia, cerrar un periodo, ni emitir un pedido.

Esto no es una promesa redactada: es una barrera comprobada. Toda salida pasa por
`ai.neutralizar`, que descarta las oraciones que intentan ejercer autoridad y
registra la infracción con su etiqueta (`intento_de_aprobacion`,
`intento_de_fijar_cifra`, `intento_de_cierre`, `intento_de_emitir_pedido`,
`intento_de_cambiar_cifra`, `intento_de_crear_tolerancia`,
`intento_de_evadir_control`). Cada explicación viaja con
`autoridad_financiera: false` y con las cifras tomadas del motor, no del texto.
Si existe `ANTHROPIC_API_KEY` en el entorno, sólo se consulta **su presencia**;
su valor jamás se lee, se muestra, se guarda ni se exporta.

## Control humano

- Todo lo que no sea `exacto_1_a_1` exige decisión de una persona.
- Toda decisión exige **motivo**; resolver y cerrar exigen además **evidencia**.
- Ana propone y Carlos confirma. Si Carlos intentara confirmar su propia
  propuesta, el servidor lo rechaza igual que a Ana.
- Elena consulta y exporta; cualquier escritura suya recibe `403` desde el
  servidor, no desde la interfaz. Ocultar un botón no es un control.
- Los expedientes conservan su historial completo; una reapertura añade, nunca
  reemplaza.
- Las sugerencias de reposición **no crean órdenes de compra**. La acción máxima
  del sistema es preparar una solicitud de cotización.

## Trazabilidad y seguridad

**Trazabilidad.** Cualquier identificador —`B-001`, `M-0007`, `INV-004`,
`SKU-002`, `EXC-005`— se descompone en cinco pasos: cifra → fuente (con el
SHA-256 del CSV) → registro → regla aplicada → decisión sellada. Un identificador
desconocido devuelve `encontrado: false`; nunca se inventa una traza.

**Auditoría.** Cadena SHA-256 con génesis fijo: cada evento sella al anterior.
Alterar un evento, cambiar su usuario, borrar una fila o recalcular su hash
rompe la cadena, y la verificación señala **la secuencia exacta** donde deja de
encajar. Exportable en CSV y JSON.

**Secretos.** Antes de persistir, `audit.sanitizar` sustituye por `[REDACTADO]`
el valor de toda clave sensible, de forma recursiva y en cualquier profundidad.
Ningún secreto, dirección de gateway ni variable de entorno se guarda, se muestra
ni se exporta.

**Red y archivos.** El servidor se enlaza únicamente a `127.0.0.1`. Toda
respuesta —incluidos los errores— lleva CSP sin `unsafe-inline`, `nosniff`,
`frame-ancestors 'none'` y `no-store`. Los estáticos están contenidos: `/../`,
`%2e%2e` y variantes devuelven `403`. Los adjuntos se validan por nombre,
extensión, tamaño (≤5 MB) y **firma binaria**, se renombran y se guardan en
`resultados/adjuntos/`, fuera de `static/`: la aplicación nunca los sirve.

## Pruebas

```powershell
.\INICIAR_CUADRE.ps1 -SoloPruebas
```

o directamente:

```powershell
python -m unittest discover -s tests -t .
```

**Resultado real: 195 pruebas, 195 correctas, 0 fallos, ~28 s.**

| Módulo | Pruebas | Cubre |
|---|---|---|
| `test_conciliacion` | 30 | reglas, invariantes, monedas, determinismo, rendimiento, empates entre agrupaciones, búsqueda acotada truncada sin candidata, partición exacta referencia+cuenta+moneda |
| `test_facturas` | 17 | 12 estados, aritmética recalculada, soportes, DIAN simulada, cantidades enteras |
| `test_reposicion` | 16 | 8 SKU, tránsito, negativa segura, simulador sin efectos, cantidades enteras |
| `test_roles_cierre` | 14 | permisos, segregación, expedientes, bloqueos de cierre |
| `test_auditoria` | 17 | cadena, cuatro vectores de manipulación, varias corridas, redacción, exportación |
| `test_trazabilidad_vivo` | 12 | cinco pasos de traza, importación en vivo sin pérdida |
| `test_ia` | 20 | siete patrones de autoridad, ataque por texto externo, credencial, honestidad del asistente |
| `test_seguridad` | 31 | CSV hostiles, importes inválidos, nombres y firmas de adjunto, rutas de importación contenidas |
| `test_http` | 23 | servicios mínimos, cabeceras, traversal, 403/404/405 |
| `test_interfaz` | 15 | invariantes de CSS y HTML: `[hidden]`, ancho móvil, foco visible, honestidad del asistente |

Toda cifra esperada se **recalcula** desde los CSV oficiales o se lee de
`EXPECTED_RESULTS.json`. Ninguna prueba copia un valor producido por el motor.
Cada clase corre sobre una base SQLite temporal, de modo que
`resultados/cuadre.sqlite3` —la evidencia de la demostración— nunca se contamina.

**Rendimiento medido**: 240 movimientos procesados en **23,5 ms** totales (3,7 ms
de conciliación) sobre el equipo local, muy por debajo del límite de 2 segundos.
La medición está incluida como aserción, no sólo como dato.

La matriz completa `requisito → implementación → prueba → evidencia` está en
[`MATRIZ_EVIDENCIA.md`](MATRIZ_EVIDENCIA.md); el estado de cada criterio de
aceptación, en [`INFORME_VALIDACION.md`](INFORME_VALIDACION.md).

## Demostración de tres minutos

[Ver la demostración completa en YouTube](https://youtu.be/asAGnAIeJLc)
(video oculto accesible mediante enlace).

La grabación muestra una ejecución real de Cuadre con datos sintéticos. La
narración fue generada mediante inteligencia artificial; la validación DIAN es
demostrativa y no constituye certificación tributaria.

Guion completo y cronometrado en [`GUION_DEMO_3_MIN.md`](GUION_DEMO_3_MIN.md).
Recorrido: centro de cierre → mesa de conciliación → factura `INV-004` →
`SKU-001` y `SKU-008` → **prueba en vivo entre 1:40 y 2:20** (importar
`prueba_en_vivo/live_bank.csv` y `live_ledger.csv`, que producen la coincidencia
nueva `LIVE-001` por `438500.00` COP en `BANCO-001`) → cambio de Ana a Carlos con
motivo → trazabilidad de esa cifra recién creada → cierre verbal.

## Limitaciones

- Aplicación demostrativa local, no producción.
- Roles simulados, sin autenticación productiva: el selector de persona es una
  conveniencia de demostración, no un inicio de sesión.
- DIAN simulada, sin CUFE ni UBL reales; no acredita cumplimiento tributario.
- Datos, políticas, tolerancias y materialidad ficticios y propios de este
  escenario.
- Un solo periodo (julio de 2026) y dos monedas (COP y USD).
- La ventana de agrupación está acotada a 4 filas por lado: es una decisión
  deliberada de exactitud, no una limitación de rendimiento. Un grupo mayor
  invita a emparejamientos casuales que nadie puede verificar a ojo.
- El asistente explicativo es **local y basado en reglas**: redacta con
  plantillas del propio programa. No hay integración con ningún modelo remoto en
  esta entrega, y pedir otro modo levanta un error en lugar de aceptarse en
  silencio.
- Sin concurrencia real de varios usuarios: SQLite local y candado único.
- La interfaz se midió en un solo motor (Chromium, vía Microsoft Edge sin
  interfaz gráfica) a 1440×900 y 390×844. No se probó con lector de pantalla ni
  se hizo una auditoría formal de WCAG.

## Reflexión

El primer motor de conciliación intentaba resolver la ambigüedad. Cuando dos
movimientos contables encajaban igual de bien con un abono bancario, elegía el de
fecha más cercana y seguía adelante. Parecía razonable y producía un tablero
más limpio: menos pendientes, más verde. El oráculo lo desmintió: `EXPECTED_RESULTS.json`
esperaba que `AMB-01` quedara **sin resolver**, con dos filas por lado en estado
ambiguo. La tentación fue ajustar la expectativa. La evidencia decía lo
contrario, y la regla del proyecto es explícita: se corrige por evidencia, jamás
se debilita una prueba para obtener verde.

Al quitar el desempate, el sistema mejoró de verdad. Un empate no es un problema
de cálculo: es información. Significa que los datos no alcanzan para decidir, y
la respuesta correcta es abrir un expediente y llamar a una persona, no fabricar
una certeza que no existe. Esa misma idea reapareció después en el módulo de
reposición —`SKU-008` no tiene política, así que la respuesta es una negativa
segura y no una cantidad inferida— y en el cierre, donde la diferencia por moneda
es `0.00` y aun así el periodo no puede cerrarse.

La segunda lección vino de las pruebas de manipulación. Detectar un evento
alterado resultó fácil; detectar a alguien que altera el evento **y recalcula su
hash** obligó a comprobar el enlace `previous_hash` del evento siguiente, no sólo
la integridad de cada uno por separado. Una cadena no se verifica eslabón a
eslabón: se verifica en los enganches.

La tercera llegó de una auditoría independiente, y fue la más incómoda. Señaló
siete defectos que la suite no veía porque nadie había escrito la prueba que los
vería. Tres eran graves: un modal que tapaba la aplicación desde la carga —una
regla de CSS que ganaba a `[hidden]` por especificidad—, una verificación de
auditoría que declaraba rota una cadena intacta al ejecutar dos escenarios, y una
búsqueda de agrupaciones que devolvía la **primera** combinación cuya suma
coincidía, es decir, que volvía a elegir por su cuenta justo donde el proyecto
había decidido no elegir. El cuarto fue el más instructivo: el componente de IA
redactaba con plantillas locales y, si encontraba una variable de entorno,
anunciaba un modelo que jamás invocaba. Ninguna prueba mentía; simplemente
ninguna comprobaba lo que el producto **decía de sí mismo**. Las siete
correcciones y las pruebas que las fijan están en § 8 de
[`DECISIONES.md`](DECISIONES.md).

## Autoría y procedencia

Existió preparación conceptual previa. Todo el código entregado fue construido y
verificado durante la sesión oficial registrada mediante Claude Code. Los datos
sintéticos fueron preparados para el caso demostrativo y están identificados como
ficticios.

La declaración firmada de autoría y aceptación de los términos de la entrega se
encuentra en
[`DECLARACION_AUTORIA_Y_TERMINOS.md`](DECLARACION_AUTORIA_Y_TERMINOS.md).

## Fuentes

- **Smart Ranks** — introducción autenticada del reto Cuadre: alcance literal de
  los cuatro flujos (conciliar movimientos, preparar facturas y soportes,
  detectar descuadres, sugerir pedidos) y prioridades de exactitud, control
  humano y trazabilidad. Smart Ranks no publicó paquete de datos, contratos de
  columnas ni tolerancias; todo eso es del participante y está declarado como
  tal.
- **Santiago Vélez** — recursos del programa sobre construcción asistida por IA:
  criterio de precedencia única, registro de decisiones y supuestos, y la
  disciplina de terminar el ciclo completo antes de declarar hecho.
- **Documentación de Claude Code** (Anthropic) — `CLAUDE.md` como instrucciones
  de proyecto y el formato de Skills reutilizables
  (`.claude/skills/<nombre>/SKILL.md` con `name` y `description`).
- **Documentación de Python 3** — `decimal` (contexto, `ROUND_HALF_UP`,
  `localcontext`), `sqlite3`, `hashlib`, `http.server`, `csv` y `unittest`.
- **MDN Web Docs** — Content-Security-Policy, `X-Content-Type-Options`,
  `Referrer-Policy` y accesibilidad de formularios y tablas.
- **Documentos internos de este paquete** —
  `04_INSUMOS_CONSTRUCCION/00_FICHA_RETO_Y_DECISIONES.md`,
  `01_CONTRATOS_Y_REGLAS.md`, `02_MATRIZ_CASOS_Y_EVIDENCIA.md`,
  `03_PRUEBA_EN_VIVO.md`, `05_FUENTES_Y_LIMITES.md`,
  `01_ESPECIFICACION_FINAL.md` y `02_CRITERIOS_ACEPTACION.md`.
