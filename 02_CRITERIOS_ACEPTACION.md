# Criterios de aceptación y definición de terminado

Claude Code utiliza esta lista como contrato de entrega. Marca cada punto con evidencia en `INFORME_VALIDACION.md`.

## Producto

- [ ] Los cuatro flujos literales funcionan de punta a punta con datos sintéticos.
- [ ] Un comando PowerShell inicia la aplicación en `127.0.0.1`.
- [ ] El centro de cierre muestra saldos, diferencia, cobertura, exposición y bloqueos.
- [ ] La mesa de conciliación muestra candidatos, regla, puntaje, evidencia y decisión.
- [ ] Facturas compara pedido, recepción, factura y soporte.
- [ ] Descuadres genera expedientes con responsable, vencimiento e historial.
- [ ] Pedidos calcula política y escenarios sin crear órdenes.
- [ ] Una cifra elegida al azar llega hasta fuente, registro, regla y decisión.
- [ ] La interfaz funciona en escritorio y móvil, con teclado y foco visible.

## Exactitud y conciliación

- [ ] Coincidencia 1:1 exacta y sugerida.
- [ ] Coincidencias 1:N, N:1 y N:N con sumas exactas.
- [ ] Alternativas equivalentes permanecen ambiguas.
- [ ] Ninguna fila participa en dos grupos activos.
- [ ] Filas de entrada = conciliadas + ambiguas + pendientes + inválidas.
- [ ] Importes usan `Decimal` y cada moneda se controla por separado.
- [ ] Las mismas entradas producen el mismo orden, grupos y totales.
- [ ] Toda tolerancia está configurada y versionada; los grupos usan tolerancia monetaria cero.

## Facturas, pedidos y controles

- [ ] Pruebas de factura completa, parcial, cantidad, precio, pedido, recepción, soporte, duplicado y aritmética.
- [ ] Toda referencia DIAN aparece como simulada.
- [ ] Tránsito = pedidos abiertos − recepciones.
- [ ] Mínimos y múltiplos se respetan.
- [ ] Política ausente impide sugerir.
- [ ] Escenarios extremos no alteran el caso base.
- [ ] El cierre se bloquea por diferencia, filas, excepción crítica o falta de segregación.

## Roles, auditoría e IA

- [ ] Ana propone y Carlos confirma; Ana no aprueba su propuesta.
- [ ] Elena consulta/exporta y el servidor rechaza sus escrituras.
- [ ] Resolver y cerrar exigen motivo y evidencia.
- [ ] Reapertura conserva el historial.
- [ ] La cadena de eventos es válida y una manipulación se detecta.
- [ ] Auditoría exporta CSV y JSON.
- [ ] La IA carece de autoridad y una salida que intente cambiar cifras se ignora.
- [ ] Sin credencial de IA, la aplicación funciona en modo local seguro.

## Seguridad, rendimiento y servicios

- [ ] Rechaza columna faltante, archivo vacío, codificación incorrecta y dato inválido.
- [ ] Rechaza ruta, doble extensión, tipo no permitido, exceso de tamaño y firma falsa.
- [ ] Cero claves, credenciales, dirección del gateway o datos reales en archivos y registros.
- [ ] Encabezados de seguridad y CSP presentes.
- [ ] Prueba HTTP de todos los servicios mínimos.
- [ ] Dataset de al menos 100 movimientos procesado en menos de dos segundos en el equipo local.
- [ ] Cero errores o advertencias relevantes en consola.

## Documentación y concurso

- [ ] README final construido desde la plantilla incluida, sin corchetes ni secciones vacías y con pasos reproducibles.
- [ ] `CLAUDE.md` y Skill válidos.
- [ ] Matriz `requisito → implementación → prueba → evidencia` completa.
- [ ] Informe clasifica `CUMPLIDO`, `PARCIAL` y `NO APLICA` sin exageraciones.
- [ ] Guion demuestra centro, conciliación, revisión, factura, pedido, trazabilidad y cierre en ≤3 minutos.
- [ ] La prueba en vivo ocurre antes de 2:45 y usa un dato nuevo.
- [ ] Carpeta, README y video pueden abrirse como lector en incógnito.
- [ ] El proceso figura registrado por Smart Ranks y la reflexión es honesta.

## Puerta final

La tarea termina cuando la suite completa está verde, el recorrido manual funciona, la prueba en vivo está ensayada y cada casilla aplicable tiene evidencia. El paquete es autocontenido: un vacío residual se registra como supuesto conservador en `DECISIONES.md`, nunca se oculta ni detiene el resto de la construcción.
