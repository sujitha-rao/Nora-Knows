FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml requirements.lock ./
COPY backend/ backend/
RUN pip install --no-cache-dir -c requirements.lock -e .
COPY data/chart_transcripts.json data/
COPY --from=web /web/dist frontend/dist
# Nora keeps who may sign in at /app/users. Mount a volume there, or they are lost with the container.
RUN useradd --system nora && mkdir users && chown nora users data
ENV NORA_USERS_FILE=/app/users/users.json
# An image is made to be hosted, so Nora won't start while anyone could use the demo account. To try
# it on your own computer only, run it with NORA_HOSTED=false.
ENV NORA_HOSTED=true
USER nora
EXPOSE 8000
# Supply OPENAI_API_KEY at run time and mount the handbook at /app/data/handbook.pdf.
CMD ["uvicorn", "nora.main:app", "--host", "0.0.0.0", "--port", "8000"]
