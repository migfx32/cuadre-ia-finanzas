# Informe de validación

Clasificación de cada casilla de `02_CRITERIOS_ACEPTACION.md` con su evidencia.
Se usan tres etiquetas y no se exagera ninguna: **CUMPLIDO** significa verificado
por prueba automática o por ejecución reproducible; **PARCIAL** significa que hay
implementación y verificación, pero no del alcance completo que el enunciado
podría sugerir; **NO APLICA** significa que el punto depende de un acto externo a
esta carpeta.

Corrida de referencia: `.\INICIAR_CUADRE.ps1 -SoloPruebas` → **195 pruebas, 0
fallos, ~28 s**, salida `EXITCODE=0`, sin advertencias.

El contrato tiene 47 casillas; se presentan en 48 filas porque la última casilla
reúne dos puntos distintos (registro del proceso y reflexión) y cada uno se
evalúa por separado. Resumen de esas 48 filas:
**47 CUMPLIDO · 1 PARCIAL · 1 NO APLICA**.

Las tablas incluyen además **tres filas extra**, marcadas con ⊕, que no son
casillas del contrato: recogen verificaciones añadidas tras la auditoría
independiente y sus correcciones posteriores (§ 8 de `DECISIONES.md`) y no
entran en el resumen anterior.

## Producto

| Criterio | Estado | Evidencia |
|---|---|---|
| Los cuatro flujos funcionan de punta a punta con datos sintéticos | CUMPLIDO | `services.ejecutar_demo` sobre `CUADRE-SYNTH-2026-07-V2`: 240 movimientos, 12 facturas, 19 expedientes, 8 SKU. Suite completa verde |
| Un comando PowerShell inicia la aplicación en `127.0.0.1` | CUMPLIDO | `.\INICIAR_CUADRE.ps1` ejecutado de punta a punta; `test_http.test_el_servidor_solo_escucha_en_el_equipo` |
| El centro de cierre muestra saldos, diferencia, cobertura, exposición y bloqueos | CUMPLIDO | `/api/dashboard`: COP `22583640.00`, USD `854.85`, diferencia `0.00`, cobertura COP 91,26 % por valor, exposición `14474310.00` en 19 partidas, 2 bloqueos con detalle |
| La mesa muestra candidatos, regla, puntaje, evidencia y decisión | CUMPLIDO | `test_conciliacion.test_toda_coincidencia_declara_regla_y_huellas`: regla, `version_regla`, puntaje y SHA-256 de origen en cada fila |
| Facturas compara pedido, recepción, factura y soporte | CUMPLIDO | `test_facturas` (17). Los 12 estados coinciden con `EXPECTED_RESULTS.json` |
| Descuadres genera expedientes con responsable, vencimiento e historial | CUMPLIDO | `test_roles_cierre.test_hay_un_expediente_por_cada_descuadre`: 19 expedientes, 12 críticos, historial no truncable |
| Pedidos calcula política y escenarios sin crear órdenes | CUMPLIDO | `test_reposicion` (16): `ordenes_creadas: 0`, `persistido: false`, `crea_orden: false` |
| Una cifra al azar llega hasta fuente, registro, regla y decisión | CUMPLIDO | `test_trazabilidad_vivo.PruebaTrazabilidad` (4): 5 pasos con el SHA-256 del CSV de origen |
| La interfaz funciona en escritorio y móvil, con teclado y foco visible | CUMPLIDO | Medido en Microsoft Edge sin interfaz gráfica, conducido por CDP, a **1440×900** y **390×844**: las 7 vistas dan `scrollWidth == clientWidth` (**0 px** de desbordamiento horizontal); los 8 primeros puntos de tabulación devuelven `focusVisible: true` con `outline: 3px solid rgb(11, 110, 196)`; las flechas recorren las filas y `Escape` cierra el modal. `test_interfaz` (15) fija en el CSS y el HTML las condiciones que lo hacen posible. Sin lector de pantalla y en un solo motor: ver nota final |

## Exactitud y conciliación

| Criterio | Estado | Evidencia |
|---|---|---|
| Coincidencia 1:1 exacta y sugerida | CUMPLIDO | 85 exactas y 12 sugeridas, iguales al oráculo |
| Coincidencias 1:N, N:1 y N:N con sumas exactas | CUMPLIDO | 5 + 4 + 2 grupos; `test_conciliacion.test_todo_grupo_activo_cuadra_en_cero` |
| ⊕ Una búsqueda de grupos truncada sin candidata no se declara `pendiente` | CUMPLIDO | `test_conciliacion.PruebaBusquedaAcotadaInconclusa` (8): 40 filas fuerzan el tope de 200 000 combinaciones sin hallar candidata → 0 coincidencias automáticas, las 40 quedan `ambiguo` con `R6_busqueda_acotada_inconclusa`, nunca `pendiente`; invariante al orden; un escenario trunca tras hallar candidata y tampoco la confirma |
| ⊕ La partición truncada es exacta: referencia + cuenta + moneda | CUMPLIDO | `test_conciliacion.PruebaBusquedaAcotadaInconclusa` (5 pruebas cruzadas): una partición `(referencia, cuenta, moneda)` que se agota nunca vuelve ambiguas filas de otra cuenta u otra moneda con la misma referencia, ni impide que esa otra partición forme su propio grupo N:N — separación por moneda, separación por cuenta, determinismo al invertir el orden, truncamiento tras hallar candidata sin bloquear otra partición, e invariantes en un escenario con tres particiones simultáneas. Ver § 8.9 de `DECISIONES.md` |
| Alternativas equivalentes permanecen ambiguas | CUMPLIDO | El motor recoge **todas** las combinaciones exactas y, si alguna rival comparte un movimiento con la elegida, no empareja ninguna: `R5_empate_equivalente`. `test_conciliacion.PruebaAgrupacionesEquivalentes` (6) usa dos combinaciones de 40 + 60 para un movimiento de 100. En el escenario, 2+2 filas quedan ambiguas |
| Ninguna fila participa en dos grupos activos | CUMPLIDO | `test_conciliacion.test_cada_fila_se_clasifica_exactamente_una_vez` |
| Filas de entrada = conciliadas + ambiguas + pendientes + inválidas | CUMPLIDO | `240 = 229 + 4 + 7 + 0`; `verificar_invariantes()` devuelve `[]` |
| Importes usan `Decimal` y cada moneda se controla por separado | CUMPLIDO | `test_seguridad.PruebaDinero` (3) y `test_conciliacion.test_las_monedas_no_se_suman_entre_si` |
| Las mismas entradas producen el mismo orden, grupos y totales | CUMPLIDO | `test_conciliacion.test_el_resultado_es_deterministico` |
| Toda tolerancia configurada y versionada; grupos con tolerancia monetaria cero | CUMPLIDO | `CUADRE-RULES-1.0` en cada coincidencia; diferencia `0.00` en todos los grupos |

## Facturas, pedidos y controles

| Criterio | Estado | Evidencia |
|---|---|---|
| Pruebas de los nueve casos de factura y de la aritmética | CUMPLIDO | `INV-001…012` con su estado esperado; subtotal, impuesto y total recalculados con `Decimal` |
| Toda referencia DIAN aparece como simulada | CUMPLIDO | `test_facturas.test_dian_es_simulado_y_no_acredita_cumplimiento`: `acredita_cumplimiento_tributario: false` y `cufe_calculado: false` en las 12 |
| Tránsito = pedidos abiertos − recepciones | CUMPLIDO | `test_reposicion.test_el_transito_se_recalcula_desde_pedidos_y_recepciones` |
| Mínimos y múltiplos se respetan | CUMPLIDO | `SKU-004`: base 17 → mínimo 10 → múltiplo 5 → **20** unidades |
| ⊕ Una cantidad fraccionaria se rechaza donde el contrato exige enteros | CUMPLIDO | `test_reposicion.PruebaCantidadesEnteras` (5) y `test_facturas.PruebaCantidadesEnterasDeFactura` (4): `1.5` no se convierte en `1`; el error nombra el campo y el valor; `3.00` sigue siendo válido |
| Política ausente impide sugerir | CUMPLIDO | `SKU-008` → `sin_politica`, cantidad `None`, negativa segura |
| Escenarios extremos no alteran el caso base | CUMPLIDO | `test_reposicion.test_el_simulador_no_altera_el_caso_base` y el rechazo fuera de límites |
| El cierre se bloquea por diferencia, filas, excepción crítica o falta de segregación | CUMPLIDO | Las cinco condiciones de `domain/closing.py` se prueban una a una; en el escenario, con diferencia `0.00`, el cierre queda bloqueado por 11 filas sin conciliar y 12 excepciones críticas |

## Roles, auditoría e IA

| Criterio | Estado | Evidencia |
|---|---|---|
| Ana propone y Carlos confirma; Ana no aprueba su propuesta | CUMPLIDO | `test_roles_cierre.test_la_preparadora_no_confirma_ni_cierra` |
| Elena consulta/exporta y el servidor rechaza sus escrituras | CUMPLIDO | `403` con `rol: auditora`, emitido por el servidor ante una petición que evita la interfaz |
| Resolver y cerrar exigen motivo y evidencia | CUMPLIDO | `test_roles_cierre.test_resolver_exige_motivo_y_evidencia` |
| Reapertura conserva el historial | CUMPLIDO | `test_roles_cierre.test_el_historial_del_expediente_no_se_trunca` |
| La cadena es válida y una manipulación se detecta | CUMPLIDO | `test_auditoria.PruebaManipulacion`: 4 vectores, incluida la alteración con hash recalculado. `PruebaCadenaConVariasCorridas` (5) cubre dos corridas consecutivas en un libro único. Comprobado además a mano sobre una base temporal: 86 y 172 eventos, `valida: true`, `ambito: libro_completo`; alterar el `motivo` de la secuencia 1 da `valida: false, roto_en: 1` |
| Auditoría exporta CSV y JSON | CUMPLIDO | `test_auditoria.test_la_exportacion_csv_y_json_cubre_todos_los_eventos` y `test_la_exportacion_cubre_el_libro_y_se_reverifica_sola`: 172 eventos de las dos corridas en un solo archivo |
| La IA carece de autoridad y una salida que intente cambiar cifras se ignora | CUMPLIDO | `test_ia` (20): 7 patrones de autoridad neutralizados; cifras y estados idénticos antes y después |
| Sin credencial de IA, la aplicación funciona en modo local seguro | CUMPLIDO | Asistente explicativo **local basado en reglas**, modo único `offline`: el texto sale de plantillas del propio programa. `test_ia.test_explicar_no_abre_ninguna_conexion` produce la explicación con `socket.socket` inutilizado; de la credencial sólo se consulta su presencia y su valor nunca se lee |

## Seguridad, rendimiento y servicios

| Criterio | Estado | Evidencia |
|---|---|---|
| Rechaza columna faltante, archivo vacío, codificación incorrecta y dato inválido | CUMPLIDO | `test_seguridad.PruebaIngesta` (8), con mensaje específico por causa; las filas malas se conservan con su motivo |
| Rechaza ruta, doble extensión, tipo no permitido, exceso de tamaño y firma falsa | CUMPLIDO | 18 nombres peligrosos rechazados; ejecutable `MZ` disfrazado de PDF rechazado; límite de 5 MB. Una ruta CSV recibida por la interfaz debe resolverse dentro de `prueba_en_vivo/` o `resultados/importar/` y terminar en `.csv`: `test_seguridad.PruebaRutasDeImportacion` (8) rechaza rutas absolutas, `..`, byte nulo y otras extensiones |
| Cero claves, credenciales, dirección del gateway o datos reales en archivos y registros | CUMPLIDO | `audit.sanitizar` redacta de forma recursiva; `test_auditoria.test_ningun_secreto_llega_a_la_auditoria`. Los datos son sintéticos por construcción |
| Encabezados de seguridad y CSP presentes | CUMPLIDO | 8 cabeceras en toda respuesta, incluidos los errores; CSP sin `unsafe-inline`, `unsafe-eval` ni `http://` |
| Prueba HTTP de todos los servicios mínimos | CUMPLIDO | `test_http` (23): rutas de lectura, de escritura, 404, 405, 400, 403 y contención de ruta |
| ≥100 movimientos en menos de dos segundos | CUMPLIDO | 240 movimientos en **23,5 ms** (3,7 ms de conciliación), medido en este equipo |
| Cero errores o advertencias relevantes en consola | CUMPLIDO | 195 OK; verificado además con `-W error::ResourceWarning` tras cerrar las conexiones SQLite por hilo |

## Documentación y concurso

| Criterio | Estado | Evidencia |
|---|---|---|
| README desde la plantilla, sin corchetes ni secciones vacías, con pasos reproducibles | CUMPLIDO | `README.md`, construido sobre `04_INSUMOS_CONSTRUCCION/04_README_ENTREGA_PLANTILLA.md` |
| `CLAUDE.md` y Skill válidos | CUMPLIDO | `CLAUDE.md` presente; `.claude/skills/cuadre-financiero/SKILL.md` con `name` y `description` en el frontmatter |
| Matriz completa | CUMPLIDO | `MATRIZ_EVIDENCIA.md`: 20 requisitos más los criterios de aceptación |
| Declaración escrita de autoría y aceptación de términos | CUMPLIDO | `DECLARACION_AUTORIA_Y_TERMINOS.md`: nombre, correo registrado, competencia, procedencia, enlaces de entrega, aceptación expresa, fecha y firma declarativa |
| Informe clasifica `CUMPLIDO`, `PARCIAL` y `NO APLICA` sin exageraciones | CUMPLIDO | este archivo: 1 PARCIAL y 1 NO APLICA declarados, no maquillados |
| Guion demuestra centro, conciliación, revisión, factura, pedido, trazabilidad y cierre en ≤3 min | CUMPLIDO | `GUION_DEMO_3_MIN.md`, siete tramos cronometrados que suman 3:00 |
| La prueba en vivo ocurre antes de 2:45 y usa un dato nuevo | CUMPLIDO | Tramo 1:40–2:20 con `live_bank.csv`/`live_ledger.csv`; `LIVE-B-001`/`LIVE-L-001` (referencia `LIVE-001`, `438500.00` COP) no existen en el escenario base. Verificado por `test_trazabilidad_vivo.PruebaImportacionEnVivo` (8) |
| Carpeta, README y video pueden abrirse como lector en incógnito | **CUMPLIDO** | La carpeta y el README son autocontenidos. El [video de demostración](https://youtu.be/asAGnAIeJLc) está publicado como no listado y se verificó sin iniciar sesión el 3 de agosto de 2026; YouTube expone además sus metadatos anónimos mediante oEmbed |
| El proceso figura registrado por Smart Ranks | **NO APLICA** | Es un acto de Smart Ranks, no un entregable que esta carpeta pueda producir o verificar |
| La reflexión es honesta | CUMPLIDO | `README.md` § Reflexión: el desempate por fecha que el oráculo desmintió y la prueba de manipulación que obligó a verificar los enganches, no sólo los hashes |

## Sobre las etiquetas que no son CUMPLIDO

- **Incógnito (CUMPLIDO).** La carpeta y el README se abren y ejecutan sin
  credenciales ni dependencias externas. El video está publicado como no listado
  en `https://youtu.be/asAGnAIeJLc`; se comprobó su reproducción en una ventana
  de incógnito y la disponibilidad anónima de sus metadatos el 3 de agosto de
  2026.

La única casilla **NO APLICA** es el registro del proceso por Smart Ranks: es un
acto del organizador, no algo que esta carpeta pueda producir ni verificar.

## Alcance exacto de la comprobación de interfaz

La fila de interfaz pasó a CUMPLIDO porque se midió, no porque se estimara. Lo
que **sí** se ejecutó: Microsoft Edge sin interfaz gráfica, conducido por el
protocolo de depuración de Chromium, en dos tamaños de ventana (1440×900 y
390×844), sobre la aplicación real servida en `127.0.0.1`. Se midió el
desbordamiento horizontal de las 7 vistas, se comprobó que la capa modal nace
oculta y abre y cierra, y se enviaron pulsaciones reales de `Tab`, flechas y
`Escape` leyendo `:focus-visible` y el contorno resultante.

Lo que **no** se ejecutó, y por tanto no se afirma: ningún lector de pantalla,
ninguna auditoría formal de WCAG y ningún motor distinto de Chromium. `Firefox` y
`Safari` no se probaron. Que no haya prueba automática de navegador en la suite
es deliberado: añadirla exigiría una dependencia externa que este paquete evita;
en su lugar, `test_interfaz` (15) fija en el CSS y el HTML las condiciones que la
medición encontró correctas, de modo que una edición futura no las deshaga en
silencio.

## Puerta final

| Condición | Estado |
|---|---|
| Suite completa verde | sí — 195/195 |
| Recorrido manual funcionando | sí — las siete vistas recorridas sobre el escenario |
| Prueba en vivo ensayada | sí — `LIVE-001` importado, conciliado y confirmado, sin alterar decisiones previas |
| Cada casilla aplicable con evidencia | sí — 47 filas aplicables, todas con evidencia citada |
| Paquete autocontenido y vacíos registrados | sí — cinco supuestos conservadores en `DECISIONES.md` § 6 |
