"""The FastAPI application. Run from backend/ with:
    uvicorn app.main:app --reload

Not to be confused with backend/main.py, the separate CLI entry point.
"""
from fastapi import FastAPI

from app.api import auth, business, uploads

app = FastAPI(title="Customer Churn Analyzer API")
app.include_router(auth.router)
app.include_router(business.router)
app.include_router(uploads.router)


@app.get("/health")
def health():
    return {"status": "ok"}
