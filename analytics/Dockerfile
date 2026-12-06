# InterviewIQ analytics image: dbt Core + Postgres adapter (+ Streamlit later).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DBT_PROFILES_DIR=/app

WORKDIR /app

RUN pip install --no-cache-dir "dbt-postgres==1.10.*" streamlit psycopg2-binary

COPY dbt_project.yml profiles.yml ./
COPY models/ ./models/
COPY macros/ ./macros/
COPY tests/ ./tests/
COPY dashboard/ ./dashboard/

EXPOSE 8501

CMD ["dbt", "build"]
