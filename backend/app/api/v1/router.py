from fastapi import APIRouter

from app.api.v1 import ai, batches, brand, credits, devices, templates, uploads, videos

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(devices.router)
api_router.include_router(credits.router)
api_router.include_router(uploads.router)
api_router.include_router(ai.router)
api_router.include_router(brand.router)
api_router.include_router(templates.router)
api_router.include_router(batches.router)
api_router.include_router(videos.router)
