from contextlib import asynccontextmanager
from fastapi import FastAPI

from app.db import db_close, db_init
from app.routers import chat, documents, eval as eval_router, memories, system, tasks


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db_init()
    try:
        yield
    finally:
        db_close()


app = FastAPI(title="AI Advisors Lab", version="1.0.0", lifespan=lifespan)

app.include_router(system.router)
app.include_router(chat.router)
app.include_router(documents.router)
app.include_router(tasks.router)
app.include_router(memories.router)
app.include_router(eval_router.router)
