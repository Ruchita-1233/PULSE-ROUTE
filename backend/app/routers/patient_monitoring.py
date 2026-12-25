
import random
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.models.patient import Patient
from app.models.patient_vital import PatientVital
from app.schemas.patient_vital import (
    PatientVitalCreate,
    PatientVitalResponse,
)

router = APIRouter(
    prefix="/patient-monitoring",
    tags=["Patient Monitoring"],
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def classify_severity(heart_rate, spo2, temperature, respiratory_rate):
    # Demonstration rules only; not a clinical assessment.
    if (
        heart_rate < 50
        or heart_rate > 120
        or spo2 < 92
        or temperature >= 39
        or temperature < 35
        or respiratory_rate < 10
        or respiratory_rate > 24
    ):
        return "HIGH"

    if (
        heart_rate < 60
        or heart_rate > 100
        or spo2 < 95
        or temperature >= 38
        or respiratory_rate < 12
        or respiratory_rate > 20
    ):
        return "MEDIUM"

    return "NORMAL"


@router.post("/simulate/{patient_id}", response_model=PatientVitalResponse)
def simulate_patient_vitals(
    patient_id: int,
    db: Session = Depends(get_db),
):
    patient = db.query(Patient).filter(
        Patient.id == patient_id
    ).first()

    if patient is None:
        raise HTTPException(
            status_code=404,
            detail="Patient not found. Create a patient first.",
        )

    heart_rate = random.randint(65, 125)
    spo2 = round(random.uniform(89, 100), 1)
    temperature = round(random.uniform(36.0, 39.5), 1)
    respiratory_rate = random.randint(12, 28)

    severity = classify_severity(
        heart_rate,
        spo2,
        temperature,
        respiratory_rate,
    )

    vital = PatientVital(
        patient_id=patient_id,
        heart_rate=heart_rate,
        spo2=spo2,
        temperature=temperature,
        respiratory_rate=respiratory_rate,
        ecg_status="REVIEW_REQUIRED" if severity == "HIGH" else "SIMULATED",
        severity=severity,
        recorded_at=datetime.utcnow(),
    )

    patient.severity = severity
    patient.priority = (
        "HIGH" if severity == "HIGH"
        else "MEDIUM" if severity == "MEDIUM"
        else "LOW"
    )

    db.add(vital)
    db.commit()
    db.refresh(vital)

    return vital


@router.post("/readings", response_model=PatientVitalResponse)
def create_patient_reading(
    reading: PatientVitalCreate,
    db: Session = Depends(get_db),
):
    patient = db.query(Patient).filter(
        Patient.id == reading.patient_id
    ).first()

    if patient is None:
        raise HTTPException(
            status_code=404,
            detail="Patient not found.",
        )

    severity = classify_severity(
        reading.heart_rate,
        reading.spo2,
        reading.temperature,
        reading.respiratory_rate,
    )

    vital = PatientVital(
        patient_id=reading.patient_id,
        heart_rate=reading.heart_rate,
        spo2=reading.spo2,
        temperature=reading.temperature,
        respiratory_rate=reading.respiratory_rate,
        ecg_status=reading.ecg_status,
        severity=severity,
    )

    patient.severity = severity
    patient.priority = (
        "HIGH" if severity == "HIGH"
        else "MEDIUM" if severity == "MEDIUM"
        else "LOW"
    )

    db.add(vital)
    db.commit()
    db.refresh(vital)

    return vital


@router.get("/{patient_id}/history", response_model=list[PatientVitalResponse])
def get_patient_vital_history(
    patient_id: int,
    db: Session = Depends(get_db),
):
    patient = db.query(Patient).filter(
        Patient.id == patient_id
    ).first()

    if patient is None:
        raise HTTPException(
            status_code=404,
            detail="Patient not found.",
        )

    return (
        db.query(PatientVital)
        .filter(PatientVital.patient_id == patient_id)
        .order_by(PatientVital.recorded_at.desc())
        .all()
    )
