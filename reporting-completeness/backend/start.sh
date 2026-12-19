#!/bin/sh
set -eu

uvicorn app.main:app --host 0.0.0.0 --port 8000 &

# Wait for FastAPI to load the campaign and sample reports before the UI starts.
python - <<'PY'
import time
import urllib.error
import urllib.request

for _ in range(60):
    try:
        urllib.request.urlopen("http://127.0.0.1:8000/api/health", timeout=1).read()
        break
    except (urllib.error.URLError, TimeoutError):
        time.sleep(1)
else:
    raise SystemExit("FastAPI did not become ready within 60 seconds")
PY

exec streamlit run app/streamlit_app.py --server.address 0.0.0.0 --server.port 8501 --server.headless true
