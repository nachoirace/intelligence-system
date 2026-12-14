# Evaluación del RAG (12 preguntas del golden set, top-4)

| Búsqueda | Hit@4 | MRR |
|---|---|---|
| vectorial | 92% | 0.88 |
| léxica (BM25) | 100% | 0.96 |
| híbrida (RRF) | 92% | 0.92 |
| híbrida + filtros de metadata | 100% | 1.00 |

| Pregunta | Esperado | Híbrida (top-4) | Con filtros (top-4) |
|---|---|---|---|
| ¿Cuántas unidades se vendieron en 2025? | VENT-2025 | VENT-2025, VENT-2024, COMP-2025, DEV-2025 | VENT-2025, VENT-2025, VENT-2025, VENT-2025 |
| ¿Por qué cayeron las ventas en el tercer trimestre de 2025? | VENT-2025 | VENT-2025, VENT-2024, MKT-2025, VENT-2025 | VENT-2025, VENT-2025, VENT-2025, VENT-2025 |
| ¿Cuál fue el precio promedio de venta en 2024? | VENT-2024 | VENT-2024, VENT-2025, VENT-2024, MKT-2024 | VENT-2024, VENT-2024, VENT-2024 |
| ¿Qué opinaban los clientes de los auriculares en 2024? | RES-2024 | DEV-2024, COMP-2025, COMP-2025, MKT-2024 | RES-2024 |
| ¿Cuáles fueron los motivos de devolución en 2025? | DEV-2025 | DEV-2025, DEV-2024, DEV-2025, MKT-2025 | DEV-2025, DEV-2025, DEV-2025 |
| ¿Cuánto le cuesta a la empresa reemplazar una unidad en garantía? | POL-GARANTIA | POL-GARANTIA, MKT-2025, VENT-2025, VENT-2025 | POL-GARANTIA |
| ¿Cuánto se invirtió en la campaña de Black Friday? | MKT-2025 | MKT-2025, MKT-2024, VENT-2025, MKT-2025 | MKT-2025, MKT-2024, MKT-2025 |
| ¿Qué participación de mercado tuvo Aura X? | COMP-2025 | COMP-2025, MKT-2025, MKT-2024, VENT-2025 | COMP-2025, COMP-2025 |
| ¿Cuántas horas dura la batería? | PROD-AURAX | PROD-AURAX, RES-2025, DEV-2024, DEV-2025 | PROD-AURAX |
| ¿Qué hizo la competencia con sus precios? | COMP-2025 | COMP-2025, COMP-2025, MKT-2025, VENT-2025 | COMP-2025, COMP-2025 |
| ¿Cuántos días tiene el cliente para arrepentirse de la compra? | POL-GARANTIA | POL-GARANTIA, RES-2025, RES-2024, DEV-2025 | POL-GARANTIA |
| ¿Cuánto se gastó en publicidad en redes sociales en 2024? | MKT-2024 | MKT-2024, MKT-2025, MKT-2025, VENT-2024 | MKT-2024 |
