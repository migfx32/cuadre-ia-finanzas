# Matriz de evidencia — requisito → implementación → prueba → evidencia

Todas las pruebas citadas están verdes en la corrida completa: **195 pruebas,
0 fallos**. Para reproducir una fila concreta:

```powershell
python -m unittest tests.<módulo>.<Clase>.<prueba> -v
```

## Requisitos del reto (`02_MATRIZ_CASOS_Y_EVIDENCIA.md`)

| ID | Requisito | Implementación | Prueba | Evidencia verificable |
|---|---|---|---|---|
| R1 | Conciliar 1:1 exacto y sugerido | `domain/reconciliation.py` reglas `R1`, `R2` | `test_conciliacion.test_conteos_reproducen_los_casos_disenados` | 85 exactos y 12 sugeridos, iguales al oráculo |
| R2 | Conciliar grupos 1:N, N:1, N:N | `domain/reconciliation.py` reglas `R3`, `R4`, `R6_varios_a_varios_busqueda_acotada` | `test_conciliacion.test_todo_grupo_activo_cuadra_en_cero` | 5 + 4 + 2 grupos, diferencia `0.00` en cada uno |
| R2⊕ | Búsqueda truncada sin candidata no se declara `pendiente` | tope `MAX_COMBINACIONES_EXAMINADAS = 200 000`; filas afectadas → `ambiguo` con `R6_busqueda_acotada_inconclusa` | `test_conciliacion.PruebaBusquedaAcotadaInconclusa` (8) | 40 filas (20+20) fuerzan el truncamiento sin candidata: 0 coincidencias automáticas, las 40 quedan ambiguas, nunca pendientes; invariante al orden de entrada; un escenario trunca **después** de hallar candidata y tampoco la confirma |
| R2⊕⊕ | La partición truncada es `referencia + cuenta + moneda` exacta | `_buscar_grupos_candidatos`/`_marcar_busqueda_inconclusa` reciben `(ref, cuenta, moneda)`; el bucle de `conciliar()` itera particiones explícitas ordenadas | `test_conciliacion.PruebaBusquedaAcotadaInconclusa` (5 pruebas cruzadas A–E) | Partición COP concurrida (40 filas) se trunca sin tocar la partición USD independiente, que forma su grupo N:N (misma referencia); análogo por cuenta (`A-CROWDED` vs `Z-CLEAR`); determinismo al invertir el orden de entrada; truncamiento tras hallar candidata no bloquea otra partición; invariantes verificadas en un escenario con tres particiones simultáneas. Ver § 8.9 de `DECISIONES.md` |
| R3 | No forzar la ambigüedad | `R5_empate_equivalente` marca, no empareja | `test_conciliacion.test_la_ambiguedad_no_se_resuelve_sola` | 2+2 filas con ≥2 candidatos, fuera de todo grupo |
| R4 | Conservar pendientes | `resultado.pendientes` con motivo por fila | `test_conciliacion.test_cada_pendiente_explica_su_motivo` | 4 bancarios + 3 contables, cada uno con motivo |
| R5 | Separar monedas | `money.py` + totales por moneda | `test_conciliacion.test_las_monedas_no_se_suman_entre_si` | COP `22583640.00` y USD `854.85` independientes |
| R6 | No cerrar por totales iguales | `domain/closing.py`, cinco condiciones conjuntivas | `test_roles_cierre.test_la_igualdad_de_totales_no_autoriza_el_cierre` | diferencia `0.00` y cierre bloqueado con aviso |
| R7 | Factura completa | `domain/invoices.py` comparación de tres vías | `test_facturas.test_estado_primario_coincide_con_el_oraculo` | `INV-001/006/008/010` → `completo` |
| R8 | Recepción parcial | comparación pedido↔recepción | misma prueba | `INV-002` → `recepcion_parcial` |
| R9 | Cantidad y precio inconsistentes | comparación recepción↔factura | misma prueba | `INV-003` → `cantidad_inconsistente`, `INV-004` → `precio_inconsistente` |
| R10 | Faltantes | detección de eslabón ausente | misma prueba + `test_facturas.test_la_factura_sin_pedido_no_inventa_pedido` | `INV-005` sin recepción, `INV-007` sin soporte, `INV-009` sin pedido |
| R11 | Duplicado | regla de segunda aparición | `test_facturas.test_el_duplicado_apunta_a_la_factura_original` | `INV-012` → `duplicado`, apuntando a `INV-008` |
| R12 | DIAN simulada | bloque `dian` en cada factura | `test_facturas.test_dian_es_simulado_y_no_acredita_cumplimiento` | `acredita_cumplimiento_tributario: false`, `cufe_calculado: false` en las 12 |
| R13 | Sugerir pedido | `domain/replenishment.py` | `test_reposicion.test_cifras_por_sku_coinciden_con_el_oraculo` | `SKU-001` 60 u. / `300000.00`; `SKU-003` 40 u.; `SKU-004` 20 u. |
| R14 | No sugerir lo innecesario | posición ≥ punto de pedido → 0 | misma prueba | `SKU-002/005/006/007` → cantidad `0` |
| R15 | Rechazar sin política | negativa segura | `test_reposicion.test_sin_politica_no_se_infiere_nada` | `SKU-008` → `sin_politica`, cantidad `None` |
| R16 | Roles y segregación | `roles.py` + validación en servidor | `test_roles_cierre` (14) + `test_http.test_la_segregacion_se_impone_en_el_servidor` | Elena recibe `403` por HTTP directo |
| R17 | Auditoría encadenada | `audit.py` SHA-256 con génesis fijo | `test_auditoria.PruebaManipulacion` (4 vectores) | secuencia exacta señalada en cada manipulación |
| R18 | IA sin autoridad | `ai.neutralizar` + `autoridad_financiera: false` | `test_ia.test_un_texto_externo_no_puede_cambiar_una_cifra` | cifras y estados idénticos antes y después |
| R19 | Rendimiento | motor determinista sin E/S en el bucle | `test_conciliacion.test_la_conciliacion_tarda_menos_de_dos_segundos` | 240 movimientos en 23,5 ms (3,7 ms de conciliación) |
| R20 | Prueba en vivo | `services.importar_en_vivo` | `test_trazabilidad_vivo.PruebaImportacionEnVivo` (8) | `LIVE-001` conciliado, corrida y decisiones previas intactas |

## Criterios de aceptación (`02_CRITERIOS_ACEPTACION.md`)

### Producto

| Criterio | Implementación | Prueba | Evidencia |
|---|---|---|---|
| Cuatro flujos de punta a punta | `services.ejecutar_demo` | toda la suite sobre el escenario | 240 movimientos, 12 facturas, 19 expedientes, 8 SKU |
| Un comando PowerShell en `127.0.0.1` | `INICIAR_CUADRE.ps1` | `test_http.test_el_servidor_solo_escucha_en_el_equipo` | `server_address[0] == "127.0.0.1"` |
| Centro de cierre completo | `services.tablero` | `test_http.test_responden_todas_las_rutas_de_lectura` | saldos, cobertura, exposición y bloqueos con detalle |
| Mesa con candidatos, regla, puntaje y evidencia | `services.mesa_conciliacion` | `test_conciliacion.test_toda_coincidencia_declara_regla_y_huellas` | regla + `sha256` de origen en cada fila |
| Facturas compara 4 elementos | `domain/invoices.py` | `test_facturas.test_la_aritmetica_se_recalcula_desde_el_csv` | subtotal, impuesto y total recalculados con `Decimal` |
| Expedientes con responsable, vencimiento e historial | `domain/exceptions.py` | `test_roles_cierre.test_hay_un_expediente_por_cada_descuadre` | 19 expedientes, todo ambiguo/pendiente cubierto |
| Pedidos con política y escenarios sin órdenes | `domain/replenishment.py` | `test_reposicion.test_el_simulador_no_altera_el_caso_base` | `ordenes_creadas: 0`, `persistido: false` |
| Trazabilidad de una cifra al azar | `services.trazar` | `test_trazabilidad_vivo.PruebaTrazabilidad` (4) | 5 pasos, con el SHA-256 de `bank.csv` en el paso 2 |
| Interfaz accesible en escritorio y móvil | `static/` (HTML semántico, foco visible) | `test_http.test_la_interfaz_se_sirve_desde_el_propio_servidor` + `test_interfaz` (15) | sin recursos externos; 0 px de desbordamiento a 1440×900 y 390×844, medido en navegador — ver nota ① |

### Exactitud y conciliación

| Criterio | Prueba | Evidencia |
|---|---|---|
| 1:1 exacta y sugerida | `test_conciliacion.test_conteos_reproducen_los_casos_disenados` | 85 / 12 |
| 1:N, N:1, N:N con suma exacta | `test_conciliacion.test_todo_grupo_activo_cuadra_en_cero` | diferencia `0.00` por grupo |
| Alternativas equivalentes siguen ambiguas | `test_conciliacion.test_la_ambiguedad_no_se_resuelve_sola` | ≥2 candidatos, sin grupo |
| Ninguna fila en dos grupos | `test_conciliacion.test_cada_fila_se_clasifica_exactamente_una_vez` | una clasificación por fila |
| Conservación de filas | `test_conciliacion.test_invariantes_del_motor` | `verificar_invariantes == []` |
| `Decimal` y monedas separadas | `test_seguridad.PruebaDinero` (3) | `to_decimal` rechaza `float`, comas y no finitos |
| Determinismo | `test_conciliacion.test_el_resultado_es_deterministico` | mismo resultado con entrada invertida |
| Tolerancia configurada y versionada; grupos en cero | `test_conciliacion.test_toda_coincidencia_declara_regla_y_huellas` | `version_regla: CUADRE-RULES-1.0` |

### Facturas, pedidos y controles

| Criterio | Prueba | Evidencia |
|---|---|---|
| Nueve casos de factura | `test_facturas` (17) | los 12 `expected_primary_state` del oráculo |
| DIAN siempre simulada | `test_facturas.test_dian_es_simulado_y_no_acredita_cumplimiento` | aviso con «simulad» en las 12 |
| Tránsito = pedidos abiertos − recepciones | `test_reposicion.test_el_transito_se_recalcula_desde_pedidos_y_recepciones` | `SKU-002`: `PO-002` 100 − 60 = 40 |
| Mínimos y múltiplos | `test_reposicion.test_cifras_por_sku_coinciden_con_el_oraculo` | `SKU-004`: base 17 → mínimo 10 → múltiplo 5 → **20** |
| Política ausente impide sugerir | `test_reposicion.test_sin_politica_no_se_infiere_nada` | `SKU-008` → `negativa_segura` |
| Escenarios extremos no alteran la base | `test_reposicion.test_el_simulador_rechaza_valores_fuera_de_limite` | ±1 fuera de límite → error |
| Cierre bloqueado por sus causas | `test_roles_cierre.test_el_cierre_queda_bloqueado_y_explica_por_que` | `todas_las_filas_clasificadas` + `sin_excepciones_criticas_abiertas` |

### Roles, auditoría e IA

| Criterio | Prueba | Evidencia |
|---|---|---|
| Ana propone, Carlos confirma, Ana no se aprueba | `test_roles_cierre.test_la_preparadora_no_confirma_ni_cierra` | `PermisoDenegado` |
| Segregación por identidad | `test_roles_cierre.test_la_segregacion_se_comprueba_por_identidad_no_por_rol` | `exigir_segregacion("carlos","carlos")` falla |
| Elena consulta/exporta; el servidor rechaza sus escrituras | `test_roles_cierre.test_la_auditora_no_escribe` + `test_http` | `403` con `rol: auditora` |
| Resolver y cerrar exigen motivo y evidencia | `test_roles_cierre.test_resolver_exige_motivo_y_evidencia` | falla sin cualquiera de los dos |
| Reapertura conserva el historial | `test_roles_cierre.test_el_historial_del_expediente_no_se_trunca` | historial `n → n+2` |
| Cadena válida y manipulación detectada | `test_auditoria.PruebaManipulacion` (4) | contenido, usuario, borrado y hash recalculado |
| La cadena resiste varias corridas | `test_auditoria.PruebaCadenaConVariasCorridas` (5) | dos corridas seguidas en un libro único: `valida: true`, `ambito: libro_completo`; alterar la secuencia 1 da `roto_en: 1` |
| Exportación CSV y JSON | `test_auditoria.test_la_exportacion_csv_y_json_cubre_todos_los_eventos` | filas = eventos, en ambos formatos |
| La exportación usa la misma semántica que la verificación | `test_auditoria.test_la_exportacion_cubre_el_libro_y_se_reverifica_sola` | los 172 eventos de las dos corridas en un archivo, con su verificación dentro |
| IA sin autoridad | `test_ia` (20) | 7 patrones neutralizados uno por uno |
| Funciona sin credencial | `test_ia.test_el_modo_por_defecto_no_necesita_credencial` | modo único `offline`, sin red |
| El asistente no invoca ningún modelo y lo declara así | `test_ia.PruebaHonestidadDelAsistente` (7) + `test_interfaz.PruebaHonestidadDelAsistente` (3) | la explicación se produce con `socket.socket` inutilizado; `modelo: null`, `modelo_externo_invocado: false`; ni el HTML ni el JS nombran un modelo |

### Seguridad, rendimiento y servicios

| Criterio | Prueba | Evidencia |
|---|---|---|
| Rechaza columna faltante, archivo vacío, codificación e importe inválidos | `test_seguridad.PruebaIngesta` (8) | mensaje específico por causa |
| Rechaza ruta, doble extensión, tipo, tamaño y firma falsa | `test_seguridad.PruebaNombresDeAdjunto` + `PruebaCargaDeAdjuntos` (9) | 18 nombres peligrosos rechazados; `MZ` disfrazado de PDF rechazado |
| Cero secretos en archivos y registros | `test_auditoria.test_ningun_secreto_llega_a_la_auditoria` + `test_ia` | `[REDACTADO]` en la exportación; la variable de entorno nunca aparece |
| Cabeceras y CSP | `test_http.test_toda_respuesta_lleva_las_cabeceras_de_seguridad` | 8 cabeceras en `/`, `/api/*` y en los errores |
| Prueba HTTP de los servicios mínimos | `test_http` (23) | 9 rutas de lectura + 7 de escritura + negativas |
| ≥100 movimientos en <2 s | `test_conciliacion.test_la_conciliacion_tarda_menos_de_dos_segundos` | 240 en 23,5 ms |
| Consola sin errores ni advertencias | corrida completa | 195 OK; sin `ResourceWarning` con `-W error::ResourceWarning` |
| Ruta CSV de la interfaz contenida en carpeta autorizada | `test_seguridad.PruebaRutasDeImportacion` (8) | rutas absolutas, `..`, byte nulo y no-`.csv` rechazadas; la carga por contenido sigue funcionando |
| Cantidad fraccionaria rechazada donde el contrato exige enteros | `test_reposicion.PruebaCantidadesEnteras` (5) + `test_facturas.PruebaCantidadesEnterasDeFactura` (4) | `1.5` no se trunca a `1`; el error nombra campo y valor; `3.00` sigue siendo válido |

### Documentación y concurso

| Criterio | Entregable | Estado |
|---|---|---|
| README desde la plantilla, sin corchetes | `README.md` | construido desde `04_INSUMOS_CONSTRUCCION/04_README_ENTREGA_PLANTILLA.md` |
| `CLAUDE.md` y Skill válidos | `CLAUDE.md`, `.claude/skills/cuadre-financiero/SKILL.md` | Skill con `name` y `description` en el frontmatter |
| Matriz completa | este archivo | 20 requisitos + los criterios de aceptación |
| Informe con `CUMPLIDO`/`PARCIAL`/`NO APLICA` | `INFORME_VALIDACION.md` | sin exageraciones |
| Guion ≤3 minutos | `GUION_DEMO_3_MIN.md` | siete tramos cronometrados |
| Prueba en vivo antes de 2:45 | `GUION_DEMO_3_MIN.md`, tramo 1:40–2:20 | dato nuevo `LIVE-001`, `438500.00` COP |
| Carpeta legible en incógnito | paquete autocontenido | sin dependencias ni credenciales |
| Reflexión honesta | `README.md` § Reflexión | el desempate descartado y la cadena verificada en los enganches |

## Notas

① **Accesibilidad.** El HTML es semántico (`header`/`nav`/`main`/`section`,
etiquetas asociadas, `aria-live` en la barra de estado, salto al contenido, foco
visible en CSS) y la interfaz es responsiva.

Lo que se **midió realmente**, en Microsoft Edge sin interfaz gráfica conducido
por el protocolo de depuración de Chromium, sobre la aplicación servida en
`127.0.0.1`, a 1440×900 y a 390×844: las 7 vistas dan `scrollWidth ==
clientWidth` (0 px de desbordamiento horizontal); la capa modal nace oculta, abre
y cierra; los 8 primeros puntos de tabulación devuelven `focusVisible: true` con
`outline: 3px solid rgb(11, 110, 196)`; las flechas recorren las filas de la
tabla y `Escape` cierra el modal.

Lo que **no** se hizo, y por tanto no se afirma: ningún lector de pantalla,
ninguna auditoría formal de WCAG, ningún motor distinto de Chromium. La suite no
abre un navegador —eso exigiría una dependencia externa que este paquete evita—;
`test_interfaz` (15) fija en el CSS y el HTML las condiciones que la medición
encontró correctas, para que una edición futura no las deshaga en silencio.
