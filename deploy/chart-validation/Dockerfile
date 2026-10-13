FROM python:3.12-slim
WORKDIR /app
COPY scripts/simulate_chart_regime.py scripts/run_chart_validation.py /app/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 65532:65532
ENTRYPOINT ["python", "/app/run_chart_validation.py"]
