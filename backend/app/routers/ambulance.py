
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.ambulance import Ambulance
from app.models.user import User
from app.schemas.ambulance import (
    AmbulanceCreate,
    AmbulanceResponse,
    AmbulanceStatusUpdate,
)
from app.core.dependencies import get_current_user


router = APIRouter(
    prefix="/ambulances",
    tags=["Ambulances"],
)


@router.post(
    "/",
    response_model=AmbulanceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_ambulance(
    data: AmbulanceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    existing = (
        db.query(Ambulance)
        .filter(Ambulance.ambulance_number == data.ambulance_number)
        .first()
    )

    if existing:
        raise HTTPException(
            status_code=409,
            detail="Ambulance number already exists",
        )

    ambulance = Ambulance(
        ambulance_number=data.ambulance_number,
        driver_name=data.driver_name,
        status=data.status,
        operator_id=current_user.id,
    )

    db.add(ambulance)
    db.commit()
    db.refresh(ambulance)

    return ambulance


@router.get("/", response_model=list[AmbulanceResponse])
def list_ambulances(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return db.query(Ambulance).order_by(Ambulance.id).all()


@router.get("/{ambulance_id}", response_model=AmbulanceResponse)
def get_ambulance(
    ambulance_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ambulance = db.query(Ambulance).filter(
        Ambulance.id == ambulance_id
    ).first()

    if not ambulance:
        raise HTTPException(
            status_code=404,
            detail="Ambulance not found",
        )

    return ambulance


@router.patch("/{ambulance_id}/status", response_model=AmbulanceResponse)
def update_ambulance_status(
    ambulance_id: int,
    data: AmbulanceStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    allowed_statuses = {"AVAILABLE", "ON_DUTY", "IN_EMERGENCY", "MAINTENANCE"}

    if data.status not in allowed_statuses:
        raise HTTPException(
            status_code=422,
            detail=f"Status must be one of: {', '.join(sorted(allowed_statuses))}",
        )

    ambulance = db.query(Ambulance).filter(
        Ambulance.id == ambulance_id
    ).first()

    if not ambulance:
        raise HTTPException(
            status_code=404,
            detail="Ambulance not found",
        )

    ambulance.status = data.status
    db.commit()
    db.refresh(ambulance)

    return ambulance
