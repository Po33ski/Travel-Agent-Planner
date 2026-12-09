from fastapi import APIRouter

from app.api.v1 import auth, conversations, memory, speech

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(conversations.router)
api_router.include_router(memory.router)
api_router.include_router(speech.router)
