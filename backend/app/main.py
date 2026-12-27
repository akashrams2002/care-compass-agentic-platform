import asyncio
import hmac
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Body
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.database import get_db_pool
from app.auth import accounts_for_login, issue_token
from app.routes.data import router as data_router
from app.routes.mutations import router as mutations_router
from app.routes.scenarios import router as scenarios_router
from app.routes.automation import automation_scheduler, router as automation_router
from app.routes.h6_agent import router as h6_agent_router
from app.routes.sarah_agents import router as sarah_agents_router
from app.routes.sarah_copilot import router as sarah_copilot_router
from app.routes.s5_explanation import router as s5_explanation_router
from app.routes.s6_recall import router as s6_recall_router
from app.routes.c1_router import router as c1_router
from app.routes.c2_supervisor import router as c2_supervisor_router
from app.routes.s3_geospatial import router as s3_geospatial_router
from app.routes.s4_resilience import router as s4_resilience_router
from app.h1.api import router as h1_router
from app.routes.sarah_h1 import router as sarah_h1_router
from app.h2.api import router as h2_router
from app.routes.sarah_h2 import router as sarah_h2_router
from app.h3.api import router as h3_router
from app.routes.sarah_h3 import router as sarah_h3_router
from app.h4.api import router as h4_router
from app.h5.api import router as h5_router

settings = get_settings()
pool = get_db_pool()
log = logging.getLogger("care_compass.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool.open()
    task = None
    if settings.carecompass_enable_automation_scheduler:
        if not settings.carecompass_local_database_only or not settings.is_configured_local_database:
            pool.close()
            raise RuntimeError("Automation scheduler requires the configured isolated local database.")
        task = asyncio.create_task(automation_scheduler())
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        pool.close()


app = FastAPI(
    title="Care Compass API",
    description="Healthcare GIS Command Center API",
    version="1.0.0",
    lifespan=lifespan,
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request, exc: Exception):
    log.error("Unhandled API exception: %s", type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={"detail": {"error": "The service could not complete the request."}},
    )

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(data_router)
app.include_router(mutations_router)
app.include_router(scenarios_router)
app.include_router(automation_router)
app.include_router(h6_agent_router)
app.include_router(sarah_agents_router)
app.include_router(sarah_copilot_router)
app.include_router(s5_explanation_router)
app.include_router(s6_recall_router)
app.include_router(c1_router)
app.include_router(c2_supervisor_router)
app.include_router(s3_geospatial_router)
app.include_router(s4_resilience_router)
app.include_router(h1_router)
app.include_router(sarah_h1_router)
app.include_router(h2_router)
app.include_router(sarah_h2_router)
app.include_router(h3_router)
app.include_router(sarah_h3_router)
app.include_router(h4_router)
app.include_router(h5_router)


@app.post("/api/auth/login")
def login(body: dict = Body(...)):
    login_id = str(body.get("login", "")).strip().lower()
    account = accounts_for_login().get(login_id)
    if not account or not hmac.compare_digest(str(body.get("password", "")), account[0]):
        raise HTTPException(status_code=401, detail="Employee ID/email or password is incorrect.")
    user = {**account[1], "email": login_id}
    return {"access_token": issue_token(user), "user": user}


@app.get("/")
def root():
    return {
        "service": "Care Compass API",
        "status": "running",
    }


@app.get("/api/health")
def health():
    try:
        with pool.connection() as connection:
            connection.execute("SELECT 1")

        return {
            "status": "ok",
            "database": "connected",
            "service": "Care Compass API",
        }

    except Exception:
        raise HTTPException(
            status_code=503,
            detail={
                "status": "error",
                "message": "Database unavailable",
            },
        )


@app.get("/api/agent-health")
def agent_health():
    return health()
