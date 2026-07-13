"""The FastAPI application. Run from backend/ with:
    uvicorn app.main:app --reload

Not to be confused with backend/main.py, the separate CLI entry point.
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, business, team, uploads
from app.core.config import settings

app = FastAPI(title="Customer Churn Analyzer API")

# allow_credentials=True is what lets the browser send/accept the httpOnly
# auth cookies on a cross-origin request from the frontend dev server -
# without it, cookie-based auth simply can't work across origins at all.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(business.router)
app.include_router(uploads.router)
app.include_router(team.router)


@app.get("/health")
def health():
    return {"status": "ok"}
