# Trazas en Phoenix (proyecto `intelligence-system`)

- Trazas: 8 · tokens: 111,266 · costo total: US$ 0.0589
- Latencia: p50 22.7 s · p95 45.6 s

| Inicio (UTC) | Conversación | Job | Latencia | Tokens | Costo (US$) | Llamadas LLM | Búsquedas RAG | Nodos |
|---|---|---|---|---|---|---|---|---|
| 11:42:08 | `ba144e53` | ejecución | 20.5 s | 12,520 | 0.0068 | 8 | 4 | supervisor → investigador → supervisor → analista → supervisor → sintesis |
| 11:42:08 | `2ee16c0c` | ejecución | 43.7 s | 27,329 | 0.0144 | 17 | 2 | supervisor → investigador → supervisor → analista → supervisor → analista → supervisor → analista → supervisor → analista → supervisor → sintesis → aprobacion_humana |
| 11:42:08 | `72dc1573` | ejecución | 24.9 s | 12,908 | 0.0071 | 11 | 2 | supervisor → investigador → supervisor → analista → supervisor → analista → supervisor → sintesis |
| 11:42:08 | `6db27166` | ejecución | 19.9 s | 11,055 | 0.0058 | 8 | 2 | supervisor → investigador → supervisor → analista → supervisor → sintesis |
| 11:42:08 | `fa5b0d0f` | ejecución | 17.3 s | 10,731 | 0.0054 | 11 | 3 | supervisor → investigador → supervisor → investigador → supervisor → investigador → supervisor → sintesis |
| 11:42:52 | `2ee16c0c` | reanudación (aprobado) | 0.0 s | 0 | 0.0000 | 0 | 0 | aprobacion_humana |
| 11:42:53 | `72dc1573` | ejecución | 46.5 s | 20,233 | 0.0114 | 12 | 3 | supervisor → investigador → supervisor → analista → supervisor → analista → supervisor → sintesis |
| 11:46:10 | `72dc1573` | ejecución | 24.9 s | 16,490 | 0.0080 | 12 | 6 | supervisor → investigador → supervisor → analista → supervisor → investigador → supervisor → sintesis |
