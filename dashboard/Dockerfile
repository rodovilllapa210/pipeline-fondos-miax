# Imagen opcional del dashboard (App Runner, ECS o EC2). Construir desde la raíz del repo:
#   docker build -f dashboard/Dockerfile -t pipeline-fondos-dashboard .
#   docker run -p 8501:8501 pipeline-fondos-dashboard            # modo demo
FROM python:3.13-slim

WORKDIR /app
COPY dashboard/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY dashboard/ .
RUN useradd --create-home app && rm -f .streamlit/secrets.toml
USER app

ENV DASHBOARD_MODO=demo
EXPOSE 8501
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"
CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]
