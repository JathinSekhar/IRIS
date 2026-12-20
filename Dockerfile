# IRIS as one web service. Two modes, picked by IRIS_MODE:
#   (unset)  the demo SANDBOX: stand-in sign-in, a throwaway database and fictional accounts (the Render demo). Run it with IRIS_DEMO_PASSWORD set.
#   real     the real app: Supabase sign-in and the Supabase Postgres database (the Hugging Face Space). Migrations run on every start.
# Either way it is a prototype that no clinician has reviewed: keep an access password on and never invite the public.

FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.10-slim
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/ backend/
COPY ml/iris_ml ml/iris_ml
COPY ml/configs ml/configs
COPY --from=web /web/dist frontend/dist

ENV PYTHONUNBUFFERED=1 IRIS_DEMO_HOST=0.0.0.0 IRIS_DEMO_WEB_DIR=/app/frontend/dist
WORKDIR /app/backend
EXPOSE 8000 7860
CMD ["sh", "-c", "if [ \"$IRIS_MODE\" = real ]; then alembic upgrade head && export IRIS_WEB_DIR=/app/frontend/dist && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860} --proxy-headers --forwarded-allow-ips '*'; else exec python -m devtools.demo_server; fi"]
