"""The FastAPI application. Run from backend/ with:
    uvicorn app.main:app --reload

Not to be confused with backend/main.py, the separate CLI entry point.
"""
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded

from app.api import auth, business, team, uploads
from app.core.config import settings
from app.core.rate_limit import limiter

app = FastAPI(title="Customer Churn Analyzer API")

app.state.limiter = limiter


@app.exception_handler(RateLimitExceeded)
def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(status_code=429, content={"detail": "Too many attempts. Please wait a bit and try again."})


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


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if settings.COOKIE_SECURE:
        # Only meaningful (and safe) once actually served over https - on a
        # local http dev server this would tell browsers to force https and
        # break it.
        response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
    return response


app.include_router(auth.router)
app.include_router(business.router)
app.include_router(uploads.router)
app.include_router(team.router)


@app.get("/health")
def health():
    return {"status": "ok"}
