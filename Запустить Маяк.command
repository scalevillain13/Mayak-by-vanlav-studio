#!/bin/zsh
cd "${0:A:h}"
url=http://127.0.0.1:5178
if curl -fsS "$url/" 2>/dev/null | grep -q 'Маяк 2.0 · Vanlav'; then
 open "$url/"
 exit
fi
if [[ ! -x .venv/bin/python ]] || ! .venv/bin/python -c "import dotenv,playwright" 2>/dev/null; then
 python3 -m venv .venv && .venv/bin/python -m pip install -r requirements-local.txt || exit 1
  .venv/bin/python -m playwright install chromium --only-shell || exit 1
fi
( for n in {1..30}; do
 if curl -fsS "$url/" 2>/dev/null | grep -q 'Маяк 2.0 · Vanlav'; then open "$url/"; break; fi
 sleep 0.4
done ) &
echo "Маяк работает, пока открыто это окно. Для остановки нажмите Control+C."
exec .venv/bin/python app.py
