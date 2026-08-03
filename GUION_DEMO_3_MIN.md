# Guion de demostración — 3 minutos

Cronograma tomado de `04_INSUMOS_CONSTRUCCION/03_PRUEBA_EN_VIVO.md`. Cada tramo
indica lo que se hace, lo que se dice y qué debe verse en pantalla.

## Antes de grabar

```powershell
.\INICIAR_CUADRE.ps1
```

El iniciador verifica las 26 huellas SHA-256 de las fuentes, ejecuta el escenario
`CUADRE-SYNTH-2026-07-V2` y abre `http://127.0.0.1:8765`.

Lista de verificación previa:

- Escenario ejecutado: el centro de cierre ya muestra cifras.
- Selector de persona en **Ana (preparadora)**.
- `03_DATOS_SINTETICOS/prueba_en_vivo/live_bank.csv` y `live_ledger.csv` sin
  importar todavía. Si ya se importaron en un ensayo, reinicie con
  `.\INICIAR_CUADRE.ps1`: el lote sólo puede entrar una vez.
- Ventana del navegador al 100 % de zoom, pestaña **Cierre** activa.
- No se muestra ninguna terminal con variables de entorno.

---

## 0:00–0:25 · Centro de cierre

**Pestaña:** Cierre.

**Se ve:** periodo `2026-07`, totales por moneda, diferencia y bloqueos.

**Se dice:**

> «Julio de 2026. Banco y contabilidad suman lo mismo: 22.583.640 pesos y 854,85
> dólares, diferencia cero en las dos monedas. Y el periodo **no** puede
> cerrarse. El sistema lo explica: quedan once filas sin conciliar y doce
> excepciones críticas abiertas. Que los totales cuadren no significa que las
> cifras sean las correctas.»

**Evidencia visible:** cobertura 91,26 % por valor en COP, exposición
14.474.310 COP en 19 partidas, y los dos bloqueos con su detalle en texto llano.

---

## 0:25–0:55 · Mesa de conciliación

**Pestaña:** Conciliación. Use el filtro **Estado** para recorrer los casos.

**Se ve y se dice:**

> «240 movimientos. 85 parejas exactas se conciliaron solas. 12 sugeridas y 11
> grupos —uno a varios, varios a uno y varios a varios— esperan a una persona;
> cada grupo suma exactamente cero de diferencia. Y estas cuatro filas quedaron
> **ambiguas**: hay dos contrapartes igual de válidas. El sistema no elige. Abre
> expediente y espera.»

**Punto clave:** seleccione una fila ambigua y muestre sus dos candidatos con el
mismo puntaje. Toda fila lleva su regla (`CUADRE-RULES-1.0`) y la huella del
archivo de origen.

**Deje preparado el tramo 2:20:** con Ana todavía seleccionada, filtre por estado
**Sugerido 1:1**, abra la primera coincidencia y pulse **Proponer** con el motivo
«Coincide importe, fecha y contraparte». Anote su `match_id`: Carlos lo
confirmará al final. Cuesta ocho segundos y hace visible quién preparó qué.

---

## 0:55–1:20 · Factura INV-004

**Pestaña:** Facturas → `INV-004`.

**Se dice:**

> «Comparación de tres vías: pedido, recepción y factura. Aquí la cantidad
> coincide, pero el precio facturado no es el del pedido: `precio_inconsistente`.
> El total no se cree: se recalcula con aritmética decimal desde el CSV. Esto no
> se aprueba solo; va a revisión humana. Y todo campo DIAN aparece rotulado como
> simulado: no se calcula CUFE ni se acredita cumplimiento tributario.»

---

## 1:20–1:40 · SKU-001 y SKU-008

**Pestaña:** Reposición.

**Se dice:**

> «`SKU-001`: la posición cayó bajo el punto de pedido, se sugieren 60 unidades
> por 300.000 pesos, con la política y el cálculo a la vista. `SKU-008` no tiene
> política definida: el sistema responde `sin_politica` y **no** propone
> cantidad. Prefiere una negativa explícita a un número inventado. En ningún caso
> se crea una orden: lo máximo es preparar una solicitud de cotización.»

---

## 1:40–2:20 · Prueba en vivo (dato nuevo)

**Pestaña:** Conciliación → botón **Importar lote en vivo** → nombre del lote
`vivo-demo`, rutas vacías (usa `03_DATOS_SINTETICOS/prueba_en_vivo/`) →
**Confirmar**.

**Se dice:**

> «Dato nuevo, en vivo. Dos archivos que el sistema no ha visto. Se validan, se
> les calcula su propia huella y se concilian sin tocar los originales ni la
> corrida principal.»

**Debe verse en el aviso de resultado:**

- `2 filas importadas` y **una** coincidencia nueva **exacta 1:1**
  (`LIVE-B-001` con `LIVE-L-001`, referencia `LIVE-001`, cuenta `BANCO-001`,
  COP `438500.00`);
- «Corrida principal intacta»: mismo identificador de corrida, ninguna
  clasificación anterior perdida, ningún identificador reutilizado.

Si intenta importar el mismo lote otra vez, el sistema lo rechaza: un
identificador no se sobrescribe.

---

## 2:20–2:40 · Segregación de funciones

**Acción:** sobre la coincidencia sugerida que Ana propuso en el tramo anterior,
todavía como **Ana**, pulse **Confirmar** → el servidor la rechaza. Cambie el
selector de persona a **Carlos (revisor)**, pulse **Confirmar**, escriba motivo
(«Verificado contra el extracto del banco») y evidencia
(«EXTRACTO-JUL-2026, folio 12»).

**Se dice:**

> «Ana preparó esta pareja. Ana intenta aprobarla y el sistema no la deja —y no
> por ocultarle un botón: la negativa la emite el servidor. Confirma Carlos, con
> motivo y evidencia obligatorios. La decisión queda sellada con su autor, su rol
> y su hora.»

**Nota técnica:** la coincidencia de la prueba en vivo es **exacta 1:1**, así que
el sistema la clasifica solo y no admite —ni necesita— una decisión de revisión.
Por eso la segregación se demuestra sobre una coincidencia sugerida, que es
exactamente el caso en que sí hace falta una persona.

---

## 2:40–2:52 · Trazabilidad del dato nuevo

**Pestaña:** Trazabilidad → escriba `LIVE-B-001` → **Trazar**.
(`LIVE-001` es la *referencia* del movimiento; el identificador de la fila
bancaria es `LIVE-B-001`, y su contraparte contable es `LIVE-L-001`.)

**Se ve, literalmente:**

1. Cifra — `438500.00 COP`
2. Fuente — `live_bank.csv, fila id=LIVE-B-001`, con el SHA-256 del archivo
3. Registro — cuenta `BANCO-001`, fecha `2026-08-01`, referencia `LIVE-001`,
   lote `vivo-demo`
4. Regla — `R1_exacto_cuenta_moneda_importe_referencia → exacto_1_a_1`
5. Decisión — clasificación automática, con el autor y la hora de la importación

**Se dice:**

> «Cinco pasos: la cifra, el archivo del que salió con su huella, el registro, la
> regla que la emparejó y quién y cuándo. Cualquier cifra de la pantalla se abre
> así. Si el identificador no existe, el sistema dice que no lo encuentra; nunca
> inventa una traza.»

**Opcional si sobra tiempo:** pestaña Auditoría → **Verificar cadena** → cadena
válida y las 26 fuentes con su huella intacta.

---

## 2:52–3:00 · Cierre verbal

> «El código calcula. La persona decide. El asistente explica y pregunta —es
> local y basado en reglas, sin modelo externo: no calcula, no aprueba, no
> modifica cifras y no emite pedidos. Datos ficticios, ejecución local, y cada
> número con su origen a un clic.»

---

## Plan de contingencia

- **Si la importación falla:** muestre el error tal como aparece, con su
  evidencia, y diga qué lo produjo. Es una demostración de control, no un
  tropiezo que ocultar.
- **No edite la base durante la demostración.** Ni SQLite, ni los CSV.
- **Para reiniciar:** cierre el servidor y ejecute `.\INICIAR_CUADRE.ps1` de
  nuevo, con los archivos originales. El escenario vuelve a su estado limpio.
- **Nunca** se reemplaza una falla con una captura de pantalla.

## Respaldo por consola

Si el navegador falla, todo lo anterior es demostrable sin interfaz:

```powershell
.\INICIAR_CUADRE.ps1 -SoloPruebas    # 195 pruebas, 0 fallos
python -m cuadre.ingest --verificar  # 26 archivos, huellas intactas
```

## Ajuste de tiempo

Los tramos suman 3:00 exactos y la prueba en vivo termina en **2:20**, con 25
segundos de margen sobre el límite de 2:45. Si va retrasado, recorte los tramos
0:25–0:55 (menos casos de la mesa) y 1:20–1:40 (sólo `SKU-008`). **No** recorte
la prueba en vivo, la confirmación de Carlos ni la trazabilidad: son el núcleo de
lo que se demuestra.
