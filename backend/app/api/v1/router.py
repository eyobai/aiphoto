from fastapi import APIRouter

from app.api.v1 import ai, credits, devices, uploads

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(devices.router)
api_router.include_router(credits.router)
api_router.include_router(uploads.router)
api_router.include_router(ai.router)
