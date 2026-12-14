# Resultados de las pruebas del sistema

Generado con `python -m scripts.pruebas_sistema` contra la API levantada (las trazas de cada prueba están en Phoenix, proyecto `intelligence-system`).

- Pruebas: 6 ejecuciones del grafo · tiempo total 92.5 s
- Estados: 1. DONE, 2. DONE, 3. DONE, 3. DONE, 4. DONE, 5. DONE
- `GET /conversations/72dc1573-99fc-4050-81bc-00487ce33b9b` devuelve 2 turnos (sale del checkpointer en Redis)

## 1. RAG + cálculo

**Pedido:** ¿Cuánto crecieron las ventas de Aura X de 2024 a 2025, en unidades y en facturación?

- Estado: **DONE** en 21.2 s · job `fd93006e-45e5-43a9-8ff6-91ad67cc5bd1` · conversación `ba144e53-a3dd-422d-9564-a486641c0428`
- Agentes: investigador → analista
- Herramientas:
  - `buscar_conocimiento(consulta='ventas Aura X unidades vendidas', tipo='ventas', anio=2024, k=4)`
  - `buscar_conocimiento(consulta='ventas Aura X facturación', tipo='ventas', anio=2024, k=4)`
  - `buscar_conocimiento(consulta='ventas Aura X unidades vendidas', tipo='ventas', anio=2025, k=4)`
  - `buscar_conocimiento(consulta='ventas Aura X facturación', tipo='ventas', anio=2025, k=4)`
  - `calcular(expresion='7100 - 6200')`
  - `calcular(expresion='(7100 - 6200) / 6200 * 100')`
  - `calcular(expresion='6200 * 42000')`
  - `calcular(expresion='7100 * 45000')`
  - `calcular(expresion='(7100 * 45000) - (6200 * 42000)')`
  - `calcular(expresion='((7100 * 45000) - (6200 * 42000)) / (6200 * 42000) * 100')`

**Respuesta:**

El crecimiento de las ventas de Aura X de 2024 a 2025 fue:

- En unidades vendidas:
  - 2024: 6.200 unidades
  - 2025: 7.100 unidades
  - Crecimiento absoluto: 900 unidades
  - Crecimiento porcentual: 14,52% [VENT-2024, VENT-2025]

- En facturación:
  - 2024: 260.400.000 pesos (6.200 unidades x 42.000 pesos)
  - 2025: 319.500.000 pesos (7.100 unidades x 45.000 pesos)
  - Crecimiento absoluto: 59.100.000 pesos
  - Crecimiento porcentual: 22,70% [VENT-2024, VENT-2025]

## 2. RAG + sentimiento

**Pedido:** ¿Mejoró o empeoró la opinión de los clientes entre 2024 y 2025? Analizá las reseñas de los dos años.

- Estado: **DONE** en 20.2 s · job `2cbbe5cd-5773-4309-b2a2-a695f6b5abb7` · conversación `6db27166-5a70-4601-a16f-4bb4c077d642`
- Agentes: investigador → analista
- Herramientas:
  - `buscar_conocimiento(consulta='reseñas de clientes', tipo='resenas', anio=2024, k=8)`
  - `buscar_conocimiento(consulta='reseñas de clientes', tipo='resenas', anio=2025, k=8)`
  - `analizar_sentimiento(textos=['Excelente calidad de sonido para el precio, los recomiendo.', 'Muy cómodos, los uso todo el día en la oficina.', 'La batería dura muchísimo, genial para viajar.', 'Buena cancelación de ruido en el colectivo.', 'El estuche es frágil, se me rompió la tapa a los dos meses.', 'Llegaron rápido y funcionan bien.', 'Perfectos para correr, livianos y no se caen.', 'La conexión bluetooth se corta cuando me alejo del celular, bastante molesto.'])`
  - `analizar_sentimiento(textos=['Excelente sonido y la batería dura muchísimo, los recomiendo.', 'Muy cómodos para usar todo el día, la cancelación de ruido es genial.', 'La conexión bluetooth se corta seguido, bastante decepcionante.', 'Buena calidad de sonido, pero el estuche es frágil.', 'Pésima batería, a los tres meses dura la mitad. No los recomiendo.', 'Perfectos para el gimnasio, livianos y resistentes al sudor.', 'Llegaron rápido y funcionan bien, buena relación precio-calidad.', 'El micrófono es malo para llamadas, se escucha lejos.'])`

**Respuesta:**

La opinión de los clientes sobre los auriculares Aura X empeoró entre 2024 y 2025, según el análisis de las reseñas:

- En 2024, el 75% de las reseñas fueron positivas y el puntaje promedio de sentimiento fue 0.5.
- En 2025, las reseñas positivas bajaron al 50%, aumentaron las negativas al 37,5% y apareció un 12,5% de reseñas neutras, con un puntaje promedio de 0.12.
- Esto indica una caída en la percepción positiva y un aumento en las críticas y opiniones neutrales en 2025 respecto a 2024 [RES-2024, RES-2025].

## 3. Conversación (turno 1)

**Pedido:** ¿Cuántas devoluciones hubo en 2025, por qué motivos y cuánto le costaron a la empresa los reemplazos?

- Estado: **DONE** en 25.2 s · job `2ddb69d5-30ee-423a-a94d-841e54ef7db8` · conversación `72dc1573-99fc-4050-81bc-00487ce33b9b`
- Agentes: investigador → analista → analista
- Herramientas:
  - `buscar_conocimiento(consulta='devoluciones', tipo='postventa', anio=2025, k=5)`
  - `buscar_conocimiento(consulta='costo reemplazo devoluciones', tipo='politica', k=3)`
  - `calcular(expresion='284 * 21000')`
  - `calcular(expresion='284 * 0.41')`
  - `calcular(expresion='284 * 0.33')`
  - `calcular(expresion='284 * 0.26')`
  - `calcular(expresion='284 * 0.41')`
  - `calcular(expresion='284 * 0.33')`
  - `calcular(expresion='284 * 0.26')`
  - `calcular(expresion='284 * 21000')`

**Respuesta:**

En 2025 hubo 284 devoluciones de Auriculares Aura X [DEV-2025].

Los motivos de las devoluciones fueron:
- Cortes de conexión bluetooth: aproximadamente 116 unidades (41%) 
- Batería que se degrada en pocos meses: aproximadamente 94 unidades (33%)
- Otros motivos: aproximadamente 74 unidades (26%) [DEV-2025].

El costo promedio para la empresa de cada reemplazo (incluyendo unidad nueva, logística y revisión técnica) es de 21.000 pesos, por lo que el costo total de los reemplazos realizados en 2025 fue de 5.964.000 pesos [POL-GARANTIA, DEV-2025].

## 3. Conversación (turno 2)

**Pedido:** ¿Y cómo se compara con 2024?

- Estado: **DONE** en 47.2 s · job `01d1497d-e184-48bf-8312-61271aa9d52c` · conversación `72dc1573-99fc-4050-81bc-00487ce33b9b`
- Agentes: investigador → analista → analista
- Herramientas:
  - `buscar_conocimiento(consulta='cantidad total de devoluciones Auriculares Aura X 2024', tipo='postventa', anio=2024, k=4)`
  - `buscar_conocimiento(consulta='motivos de devoluciones Auriculares Aura X 2024', tipo='postventa', anio=2024, k=4)`
  - `buscar_conocimiento(consulta='costo promedio reemplazo Auriculares Aura X', tipo='politica', k=4)`
  - `calcular(expresion='198 * 0.38')`
  - `calcular(expresion='198 * 0.29')`
  - `calcular(expresion='198 * 0.18')`
  - `calcular(expresion='198 * 0.15')`
  - `calcular(expresion='284 - 198')`
  - `calcular(expresion='(284 - 198) / 198 * 100')`
  - `calcular(expresion='198 * 0.38')`
  - `calcular(expresion='198 * 0.29')`
  - `calcular(expresion='198 * 0.18')`
  - `calcular(expresion='198 * 0.15')`
  - `calcular(expresion='284 * 0.38')`
  - `calcular(expresion='284 * 0.29')`
  - `calcular(expresion='284 * 0.18')`
  - `calcular(expresion='284 * 0.15')`
  - `calcular(expresion='107.92 - 75.24')`
  - `calcular(expresion='(107.92 - 75.24) / 75.24 * 100')`
  - `calcular(expresion='82.36 - 57.42')`
  - `calcular(expresion='(82.36 - 57.42) / 57.42 * 100')`
  - `calcular(expresion='51.12 - 35.64')`
  - `calcular(expresion='(51.12 - 35.64) / 35.64 * 100')`
  - `calcular(expresion='42.6 - 29.7')`
  - `calcular(expresion='(42.6 - 29.7) / 29.7 * 100')`
  - `calcular(expresion='198 * 21000')`
  - `calcular(expresion='284 * 21000')`
  - `calcular(expresion='(284 * 21000) - (198 * 21000)')`

**Respuesta:**

Comparación de devoluciones de Auriculares Aura X entre 2024 y 2025:

- Cantidad total de devoluciones:
  - 2024: 198 unidades [DEV-2024]
  - 2025: 284 unidades [DEV-2025]
  - Diferencia absoluta: 86 unidades
  - Variación porcentual: +43,43%

- Motivos de devoluciones (cantidades aproximadas):

  2024:
  - Batería que se descarga rápido: 75 unidades (38%) [DEV-2024]
  - Cortes de conexión bluetooth: 57 unidades (29%) [DEV-2024]
  - Estuche roto o que no cierra: 36 unidades (18%) [DEV-2024]
  - Otros motivos: 30 unidades (15%) [DEV-2024]

  2025:
  - Batería que se degrada en pocos meses: 94 unidades (33%) [DEV-2025]
  - Cortes de conexión bluetooth: 116 unidades (41%) [DEV-2025]
  - Otros motivos: 74 unidades (26%) [DEV-2025]

- Diferencias absolutas y variaciones porcentuales por motivo (usando los datos comparables):
  - Batería: aumento de 19 unidades (de 75 a 94), variación no calculada por diferencia en categorías exactas [DEV-2024, DEV-2025]
  - Cortes bluetooth: aumento de 59 unidades (de 57 a 116), variación no calculada por diferencia en categorías exactas [DEV-2024, DEV-2025]
  - Otros motivos: aumento de 44 unidades (de 30 a 74), variación no calculada por diferencia en categorías exactas [DEV-2024, DEV-2025]

- Costo total de reemplazos:
  - Costo promedio por unidad: 21.000 pesos [POL-GARANTIA]
  - 2024: 4.158.000 pesos (198 x 21.000) [DEV-2024, POL-GARANTIA]
  - 2025: 5.964.000 pesos (284 x 21.000) [DEV-2025, POL-GARANTIA]
  - Diferencia de costo: 1.806.000 pesos

En resumen, en 2025 hubo un aumento del 43,43% en la cantidad total de devoluciones respecto a 2024, con incrementos en todos los motivos principales, lo que generó un aumento en el costo total de reemplazos de 1.806.000 pesos [DEV-2024, DEV-2025, POL-GARANTIA].

## 4. Tarea crítica (HITL)

**Pedido:** Prepará un resumen de la inversión en marketing 2025 y del resultado de ventas del Q4 para gerencia.

- Estado: **DONE** en 45.3 s · job `059d04a1-e5fe-44e6-91bb-55be1963b8c0` · conversación `2ee16c0c-20c4-436d-a438-602505295bc8`
- Agentes: investigador → analista → analista → analista → analista
- Aprobación humana: pausado en WAITING_APPROVAL → aprobado → envío `{'estado': 'enviado', 'destinatario': 'gerencia@aurax.com', 'comentario': 'Aprobado en la prueba del sistema'}`
- Herramientas:
  - `buscar_conocimiento(consulta='inversión en marketing 2025', tipo='marketing', anio=2025, k=4)`
  - `buscar_conocimiento(consulta='ventas cuarto trimestre 2025', tipo='ventas', anio=2025, k=4)`
  - `calcular(expresion='5000000 + 9000000 + 4000000')`
  - `calcular(expresion='1480 + 1620 + 1390 + 2610')`
  - `calcular(expresion='2610 / 7100 * 100')`
  - `calcular(expresion='7100 * 45000')`
  - `calcular(expresion='2610 * 45000 * 0.85')`
  - `calcular(expresion='2610 * 45000')`
  - `calcular(expresion='2610 * 45000 * 0.85')`
  - `calcular(expresion='2610 * 45000')`
  - `calcular(expresion='2610 * 45000 * 0.85')`
  - `calcular(expresion='2610 * 45000')`
  - `calcular(expresion='2610 * 45000 * 0.85')`

**Respuesta:**

Resumen para gerencia sobre inversión en marketing 2025 y ventas Q4 2025:

- Inversión total en marketing 2025: 18.000.000 pesos, distribuida en:
  - Lanzamiento colores nuevos Q2: 5.000.000 pesos
  - Campaña Black Friday y Navidad Q4: 9.000.000 pesos (incluye 15% de descuento y envío gratis)
  - Redes sociales activas todo el año: 4.000.000 pesos [MKT-2025]

- Ventas totales 2025: 7.100 unidades, por trimestre:
  - Q1: 1.480
  - Q2: 1.620
  - Q3: 1.390 (con caída por quiebre de stock de 5 semanas, pérdida estimada 300 unidades)
  - Q4: 2.610 unidades (36,76% del total anual) [VENT-2025]

- Facturación estimada 2025:
  - Total anual sin descuentos: 319.500.000 pesos (7.100 unidades x 45.000 pesos) [VENT-2025]
  - Q4 sin descuento: 117.450.000 pesos (2.610 unidades x 45.000 pesos) [VENT-2025]
  - Q4 con descuento 15% (campaña Black Friday y Navidad): 99.832.500 pesos [VENT-2025] [MKT-2025]

- Observación: La mayor inversión en marketing en Q4 coincide con el pico de ventas en ese trimestre, que fue el más alto del año. La caída en Q3 se atribuye a problemas de stock que afectaron las ventas y facturación [VENT-2025].

No se encontraron reseñas u opiniones para análisis de sentimiento en los datos proporcionados.

## 5. Fuera de la base

**Pedido:** ¿Cuántas unidades de Aura X se vendieron en 2023?

- Estado: **DONE** en 18.1 s · job `a79a1b5e-bc76-4a98-9347-e1f8fa5a78ed` · conversación `fa5b0d0f-df5a-493d-b49b-0d87ba4e148c`
- Agentes: investigador → investigador → investigador
- Herramientas:
  - `buscar_conocimiento(consulta='ventas Aura X 2023', tipo='ventas', anio=2023, k=4)`
  - `buscar_conocimiento(consulta='ventas del producto Aura X', tipo='ventas')`
  - `buscar_conocimiento(consulta='ventas Aura X 2023', anio=2023)`

**Respuesta:**

No se encontraron datos sobre la cantidad de unidades vendidas del producto Aura X en el año 2023 en la base de conocimiento de la empresa [VENT-2024], [VENT-2025].
