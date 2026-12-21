from fastapi import FastAPI
from contextlib import asynccontextmanager
from app.core.database import Base
from app.core.database import engine,get_db
from app.auth.auth_routes import auth_router
from app.projects.routes import project_router
from app.epics.routes import epic_router
from app.sprints.routes import sprint_router
from app.attachments.routes import attachment_router
from app.agent.routes import assistant_router
from app.notifications.routes import notification_router
import app.agent.models, app.notifications.models  # noqa: F401  (register tables)
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
import redis
from app.core.llm import get_gemini_client
from sqlalchemy.exc import OperationalError



def health_check():
    return {'status':'ok'}

@asynccontextmanager
async def lifespan(app: FastAPI):
    db=get_db()
    client=get_gemini_client()
    app.state.gemini=client
    app.state.redis=redis.Redis(host=settings.REDIS_URL,port=settings.REDIS_PORT)
    try:
        Base.metadata.create_all(bind=engine)
    except OperationalError as exc:
        print(f"WARNING: Database unavailable; server will start without database access: {exc.orig}")
    yield
    print("Server Disconnected successfully")
    db.close()
    client.close()

app = FastAPI(version="1.0.0",title="Agile Bot",description="This is a FastAPI application for Agile Bot",lifespan=lifespan)

origins = [
    "http://localhost:5173/",
    "http://localhost:5174"
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173","https://frontend-rosy-mu-62.vercel.app"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def root():
    return {"message": "Hello, World!"}
@app.get("/health")
async def health():
    return health_check()

app.include_router(auth_router)
app.include_router(project_router)
app.include_router(epic_router)
app.include_router(sprint_router)
app.include_router(attachment_router)
app.include_router(assistant_router)
app.include_router(notification_router)