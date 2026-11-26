release: APP_ENV=production DEBUG=false python -m app.migrate
web: APP_ENV=production DEBUG=false uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}
