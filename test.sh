#!/usr/bin/env bash
# Roda todos os testes automatizados (backend Python + frontend Node)
set -euo pipefail
cd "$(dirname "$0")"

if [ -x backend/.venv/bin/python ] && [ "$(backend/.venv/bin/python -c 'import fastapi, httpx; print("OK")' </dev/null 2>/dev/null || true)" = "OK" ]; then
  PY=(backend/.venv/bin/python)
elif [ "$(python3 -c 'import fastapi, httpx; print("OK")' </dev/null 2>/dev/null || true)" = "OK" ]; then
  PY=(python3)
else
  SITE=$(ls -d backend/.venv/lib/python*/site-packages 2>/dev/null | head -n 1 || true)
  if [ -n "$SITE" ]; then
    export PYTHONPATH="${SITE}${PYTHONPATH:+:$PYTHONPATH}"
  fi
  PY=(python3)
fi

echo "==> Verificando sintaxe Python..."
"${PY[@]}" -m py_compile backend/app/*.py tests/*.py

echo "==> Rodando testes de backend (unittest)..."
"${PY[@]}" -m unittest discover -s tests -p "test_*.py" -v

echo "==> Rodando testes de frontend (node --test)..."
node --test tests/frontend.test.mjs
