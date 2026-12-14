#!/usr/bin/env bash
# Levanta todo con una sola instrucción: ./run.sh
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -f .env ]; then
  echo "Falta el .env: copiá .env.example a .env y completá OPENAI_API_KEY y PINECONE_API_KEY." >&2
  exit 1
fi
docker compose up --build -d
echo "Esperando a la API (el primer arranque carga la base de conocimiento en Pinecone)..."
until curl -sf http://localhost:8000/health > /dev/null; do sleep 2; done
echo "Listo → API: http://localhost:8000/docs · Phoenix: http://localhost:6006"
