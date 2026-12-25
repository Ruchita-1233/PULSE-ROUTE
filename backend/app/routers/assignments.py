
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.models.ambulance import Ambulance
from app.models.ambulance_assignment import AmbulanceAssignment
from app.models.hospital import Hospital
from app.models.patient import Patient

router = APIRouter(
    prefix="/assignments",
    tags=["Ambulance Assignments"],
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class AssignmentCreate(BaseModel):
    ambulance_id: int
    patient_id: int
    hospital_id: int | None = None


@router.post("/")
def create_assignment(
    data: AssignmentCreate,
    db: Session = Depends(get_db),
):
    ambulance = db.query(Ambulance).filter(
        Ambulance.id == data.ambulance_id
    ).first()

    if ambulance is None:
        raise HTTPException(
            status_code=404,
            detail="Ambulance not found",
        )

    patient = db.query(Patient).filter(
        Patient.id == data.patient_id
    ).first()

    if patient is None:
        raise HTTPException(
            status_code=404,
            detail="Patient not found",
        )

    if data.hospital_id is not None:
        hospital = db.query(Hospital).filter(
            Hospital.id == data.hospital_id
        ).first()

        if hospital is None:
            raise HTTPException(
                status_code=404,
                detail="Hospital not found",
            )

    active_assignment = db.query(AmbulanceAssignment).filter(
        AmbulanceAssignment.ambulance_id == data.ambulance_id,
        AmbulanceAssignment.status == "ACTIVE",
    ).first()

    if active_assignment is not None:
        raise HTTPException(
            status_code=409,
            detail="This ambulance already has an active assignment",
        )

    assignment = AmbulanceAssignment(
        ambulance_id=data.ambulance_id,
        patient_id=data.patient_id,
        hospital_id=data.hospital_id,
        status="ACTIVE",
    )

    db.add(assignment)
    db.commit()
    db.refresh(assignment)

    return {
        "assignment_id": assignment.id,
        "ambulance_id": assignment.ambulance_id,
        "patient_id": assignment.patient_id,
        "hospital_id": assignment.hospital_id,
        "status": assignment.status,
        "assigned_at": assignment.assigned_at.isoformat(),
    }


@router.get("/")
def list_assignments(
    db: Session = Depends(get_db),
):
    assignments = (
        db.query(AmbulanceAssignment)
        .order_by(AmbulanceAssignment.assigned_at.desc())
        .all()
    )

    return [
        {
            "assignment_id": item.id,
            "ambulance_id": item.ambulance_id,
            "patient_id": item.patient_id,
            "hospital_id": item.hospital_id,
            "status": item.status,
            "assigned_at": item.assigned_at.isoformat(),
        }
        for item in assignments
    ]


@router.post("/{assignment_id}/complete")
def complete_assignment(
    assignment_id: int,
    db: Session = Depends(get_db),
):
    assignment = db.query(AmbulanceAssignment).filter(
        AmbulanceAssignment.id == assignment_id
    ).first()

    if assignment is None:
        raise HTTPException(
            status_code=404,
            detail="Assignment not found",
        )

    if assignment.status != "ACTIVE":
        raise HTTPException(
            status_code=409,
            detail="Assignment is not active",
        )

    assignment.status = "COMPLETED"
    db.commit()
    db.refresh(assignment)

    return {
        "message": "Ambulance assignment completed",
        "assignment_id": assignment.id,
        "status": assignment.status,
    }
