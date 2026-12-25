
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.models.patient import Patient

router = APIRouter(prefix="/patients", tags=["Patients"])


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class PatientCreate(BaseModel):
    patient_name: str = Field(min_length=1, max_length=100)
    age: int | None = Field(default=None, ge=0, le=120)
    gender: str | None = None


@router.post("/")
def create_patient(
    data: PatientCreate,
    db: Session = Depends(get_db),
):
    patient = Patient(
        patient_name=data.patient_name,
        age=data.age,
        gender=data.gender,
        severity="NORMAL",
        priority="LOW",
    )

    db.add(patient)
    db.commit()
    db.refresh(patient)

    return {
        "id": patient.id,
        "patient_name": patient.patient_name,
        "age": patient.age,
        "gender": patient.gender,
        "severity": patient.severity,
        "priority": patient.priority,
    }


@router.get("/")
def list_patients(db: Session = Depends(get_db)):
    return db.query(Patient).order_by(Patient.id).all()


@router.get("/{patient_id}")
def get_patient(
    patient_id: int,
    db: Session = Depends(get_db),
):
    patient = db.query(Patient).filter(
        Patient.id == patient_id
    ).first()

    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")

    return patient
