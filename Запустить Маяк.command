#!/bin/zsh
cd "${0:A:h}"
url=http://127.0.0.1:5178
if curl -fsS "$url/" 2>/dev/null | grep -q 'Маяк 2.0 · Vanlav'; then
 open "$url/"
 exit
fi
python=.venv/bin/python
if [[ -x .venv312/bin/python ]]; then python=.venv312/bin/python; fi
if [[ ! -x "$python" ]] || ! "$python" -c "import dotenv,playwright,onnxruntime,tokenizers" 2>/dev/null; then
 export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
 python3.12 -m venv .venv312 || exit 1
 python=.venv312/bin/python
 "$python" -m pip install -r requirements-local.txt || exit 1
 "$python" -m playwright install chromium --only-shell || exit 1
fi
( for n in {1..30}; do
 if curl -fsS "$url/" 2>/dev/null | grep -q 'Маяк 2.0 · Vanlav'; then open "$url/"; break; fi
 sleep 0.4
done ) &
echo "Маяк работает, пока открыто это окно. Для остановки нажмите Control+C."
exec "$python" app.py
