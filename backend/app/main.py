from pathlib import Path
from dotenv import load_dotenv

# Load backend/.env before database and Ollama configuration are imported.
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.db.database import engine, Base
from app import models as _registered_models  # register ORM tables before create_all
from app.routers.auth import router as auth_router
from app.core.dependencies import get_current_user
from app.models.user import User
from fastapi import Depends
from app.routers.ambulance import router as ambulance_router
from app.routers.hospitals import router as hospitals_router
from app.routers.routes import router as routes_router
from app.routers.gps import router as gps_router
from app.routers.movement import router as movement_router
from app.routers.patients import router as patients_router
from app.routers.patient_monitoring import router as patient_monitoring_router
from app.routers.assignments import router as assignments_router
from app.routers.emergency import router as emergency_router
from app.routers.hospital_directory import router as hospital_directory_router
from app.pulseroute_api import router as pulseroute_router

app = FastAPI(
    title="Smart Ambulance Management System",
    description="Intelligent Ambulance Routing, Traffic Priority and Patient-Aware Emergency Management System",
    version="1.0.0"
)

# Development CORS: allow the local Vite app to call FastAPI.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(auth_router)
app.include_router(ambulance_router)
app.include_router(hospitals_router)
app.include_router(routes_router)
app.include_router(gps_router)
app.include_router(movement_router)
app.include_router(patients_router)
app.include_router(patient_monitoring_router)
app.include_router(assignments_router)
app.include_router(emergency_router)
app.include_router(hospital_directory_router)
app.include_router(pulseroute_router)

# Create local demo tables automatically; use DATABASE_URL to opt into PostgreSQL.
Base.metadata.create_all(bind=engine)



@app.get("/")
def root():
    return {
        "message": "Smart Ambulance Management System API is running"
    }


@app.get("/health")
def health_check():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))

        return {
            "status": "healthy",
            "database": "connected"
        }

    except Exception as e:
        return {
            "status": "unhealthy",
            "database": "connection failed",
            "error": str(e)
        }
@app.get("/protected")
def protected_route(
    current_user: User = Depends(get_current_user)
):
    return {
        "message": "You are authenticated",
        "user_id": current_user.id,
        "email": current_user.email,
        "role": current_user.role
    }