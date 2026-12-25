from pathlib import Path
from dotenv import load_dotenv

# Load backend environment variables.
BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / "backend" / ".env")

from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from sqlalchemy import text

from app.db.database import engine, Base
from app import models as _registered_models
from app.routers.auth import router as auth_router
from app.core.dependencies import get_current_user
from app.models.user import User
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

# Register all existing API routers.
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

# Create database tables.
Base.metadata.create_all(bind=engine)

@app.get("/health")
def health_check():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "healthy", "database": "connected"}
    except Exception:
        return {"status": "unhealthy", "database": "connection failed"}

@app.get("/protected")
def protected_route(current_user: User = Depends(get_current_user)):
    return {
        "message": "You are authenticated",
        "user_id": current_user.id,
        "email": current_user.email,
        "role": current_user.role
    }

# Serve the React frontend built by Vite.
FRONTEND_DIST = BASE_DIR / "frontend" / "dist"
ASSETS_DIR = FRONTEND_DIST / "assets"

if ASSETS_DIR.exists():
    app.mount("/assets", StaticFiles(directory=ASSETS_DIR), name="assets")

@app.get("/{full_path:path}")
def serve_frontend(full_path: str):
    requested_file = (FRONTEND_DIST / full_path).resolve()

    # Only serve files contained inside the frontend build directory.
    if requested_file.is_relative_to(FRONTEND_DIST.resolve()) and requested_file.is_file():
        return FileResponse(requested_file)

    index_file = FRONTEND_DIST / "index.html"
    if index_file.exists():
        return FileResponse(index_file)

    return {"message": "PulseRoute frontend build not found. Build the frontend first."}

