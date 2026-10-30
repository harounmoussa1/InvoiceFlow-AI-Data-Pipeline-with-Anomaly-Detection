# InvoiceFlow

Local LLM pipeline that turns PDF invoices into validated, queryable data.

> Work in progress. Results, architecture diagram and dashboard screenshots will be added as the project is built.

## Stack

Tesseract OCR · Ollama (Qwen 2.5) · LangChain · pandas · Dagster · PostgreSQL · Power BI

## Run it

```bash
# Prerequisite: Ollama installed on the host (https://ollama.com)
ollama pull qwen2.5:3b
docker compose up -d          # PostgreSQL on localhost:5433
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
python scripts/generate_invoices.py
dagster dev
```
