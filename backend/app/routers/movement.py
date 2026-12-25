
from fastapi import APIRouter, Depends, HTTPException

from app.core.dependencies import get_current_user
from app.models.user import User
from app.schemas.movement import MovementRequest, MovementResponse
from app.services.movement import (
    simulate_ambulance_movement,
    advance_ambulance_movement,
)
from app.models.patient import Patient
from app.models.patient_vital import PatientVital
from app.services.movement import generate_hospital_pre_alert
from app.models.ambulance_assignment import AmbulanceAssignment
from app.models.gps_location import GPSLocation
from app.services.routing import find_real_world_route
from app.services.movement import (
    start_real_world_movement,
    advance_real_world_movement,
)
router = APIRouter(
    prefix="/movement",
    tags=["Ambulance Movement"],
)
from app.services.movement import (
    simulate_ambulance_movement,
    advance_ambulance_movement,
    get_green_corridor_status,
)
from app.db.database import SessionLocal
from app.models.alert import Alert
from app.models.hospital import Hospital

@router.post("/simulate", response_model=MovementResponse)
def simulate_movement(
    data: MovementRequest,
    current_user: User = Depends(get_current_user),
):
    try:
        return simulate_ambulance_movement(
            ambulance_id=data.ambulance_id,
            start="AMBULANCE_START",
            destination=data.destination,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.post("/advance", response_model=MovementResponse)
def advance_movement(
    data: MovementRequest,
    current_user: User = Depends(get_current_user),
):
    try:
        return advance_ambulance_movement(data.ambulance_id)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))

@router.get("/green-corridor/{ambulance_id}")
def green_corridor_status(
    ambulance_id: int,
    current_user: User = Depends(get_current_user),
):
    try:
        return get_green_corridor_status(ambulance_id)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))




@router.post("/hospital-pre-alert/{ambulance_id}/{hospital_id}")
def hospital_pre_alert(
    ambulance_id: int,
    hospital_id: int,
    current_user: User = Depends(get_current_user),
):
    db = SessionLocal()

    try:
        # 1. Check that the hospital exists.
        hospital = (
            db.query(Hospital)
            .filter(Hospital.id == hospital_id)
            .first()
        )

        if hospital is None:
            raise HTTPException(
                status_code=404,
                detail="Hospital not found",
            )

        # 2. Find the ambulance's active assignment.
        assignment = (
            db.query(AmbulanceAssignment)
            .filter(
                AmbulanceAssignment.ambulance_id == ambulance_id,
                AmbulanceAssignment.status == "ACTIVE",
            )
            .order_by(AmbulanceAssignment.assigned_at.desc())
            .first()
        )

        if assignment is None:
            raise HTTPException(
                status_code=404,
                detail="No active assignment found for this ambulance.",
            )

        # 3. Ensure the assignment is for the requested hospital.
        if (
            assignment.hospital_id is not None
            and assignment.hospital_id != hospital_id
        ):
            raise HTTPException(
                status_code=400,
                detail="The active assignment is linked to a different hospital.",
            )

        patient_id = assignment.patient_id

        # 4. Find the assigned patient.
        patient = (
            db.query(Patient)
            .filter(Patient.id == patient_id)
            .first()
        )

        if patient is None:
            raise HTTPException(
                status_code=404,
                detail="Assigned patient not found.",
            )

        # 5. Get the patient's latest vital readings.
        vital = (
            db.query(PatientVital)
            .filter(PatientVital.patient_id == patient_id)
            .order_by(PatientVital.recorded_at.desc())
            .first()
        )

        if vital is None:
            raise HTTPException(
                status_code=400,
                detail="No patient vital readings found. Generate a reading first.",
            )

        # 6. Generate the existing ambulance pre-alert.
        result = generate_hospital_pre_alert(
            ambulance_id,
            hospital_id,
        )

        # 7. Include the assigned patient's information.
        result["patient"] = {
            "patient_id": patient.id,
            "patient_name": patient.patient_name,
            "severity": patient.severity,
            "priority": patient.priority,
            "heart_rate": vital.heart_rate,
            "spo2": vital.spo2,
            "temperature": vital.temperature,
            "respiratory_rate": vital.respiratory_rate,
            "ecg_status": vital.ecg_status,
            "vitals_recorded_at": vital.recorded_at.isoformat(),
        }

        # 8. Save the alert to PostgreSQL.
        alert = Alert(
            ambulance_id=result["ambulance_id"],
            hospital_id=result["hospital_id"],
            alert_type=result["alert_type"],
            current_node=result["current_node"],
            remaining_distance_km=result["remaining_distance_km"],
            estimated_time_minutes=result["estimated_time_minutes"],
            alert_status=result["alert_status"],
        )

        db.add(alert)
        db.commit()
        db.refresh(alert)

        result["alert_id"] = alert.id
        result["hospital_name"] = hospital.hospital_name
        result["created_at"] = alert.created_at.isoformat()

        return result

    except HTTPException:
        db.rollback()
        raise

    except ValueError as error:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=str(error),
        )

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


@router.get("/hospital-alerts")
def get_hospital_alerts(
    current_user: User = Depends(get_current_user),
):
    db = SessionLocal()
    try:
        alerts = (
            db.query(Alert)
            .order_by(Alert.created_at.desc())
            .all()
        )

        return [
            {
                "alert_id": alert.id,
                "ambulance_id": alert.ambulance_id,
                "hospital_id": alert.hospital_id,
                "alert_type": alert.alert_type,
                "current_node": alert.current_node,
                "remaining_distance_km": alert.remaining_distance_km,
                "estimated_time_minutes": alert.estimated_time_minutes,
                "alert_status": alert.alert_status,
                "created_at": alert.created_at.isoformat(),
            }
            for alert in alerts
        ]
    finally:
        db.close()

@router.get("/real-world-route/{ambulance_id}/{hospital_id}")
def get_real_world_route(
    ambulance_id: int,
    hospital_id: int,
    current_user: User = Depends(get_current_user),
):
    db = SessionLocal()

    try:
        gps = (
            db.query(GPSLocation)
            .filter(GPSLocation.ambulance_id == ambulance_id)
            .first()
        )

        if gps is None:
            raise HTTPException(
                status_code=404,
                detail="No GPS location found for this ambulance.",
            )

        hospital = (
            db.query(Hospital)
            .filter(Hospital.id == hospital_id)
            .first()
        )

        if hospital is None:
            raise HTTPException(
                status_code=404,
                detail="Hospital not found.",
            )

        route = find_real_world_route(
            start_latitude=gps.latitude,
            start_longitude=gps.longitude,
            destination_latitude=hospital.latitude,
            destination_longitude=hospital.longitude,
        )

        return {
            "ambulance_id": ambulance_id,
            "hospital_id": hospital.id,
            "hospital_name": hospital.hospital_name,
            "start": {
                "latitude": gps.latitude,
                "longitude": gps.longitude,
            },
            "destination": {
                "latitude": hospital.latitude,
                "longitude": hospital.longitude,
            },
            **route,
        }

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        )

    finally:
        db.close()

@router.post("/real-world-start/{ambulance_id}/{hospital_id}")
def start_real_world_ambulance_movement(
    ambulance_id: int,
    hospital_id: int,
    current_user: User = Depends(get_current_user),
):
    db = SessionLocal()

    try:
        gps = (
            db.query(GPSLocation)
            .filter(GPSLocation.ambulance_id == ambulance_id)
            .first()
        )
        if gps is None:
            raise HTTPException(
                status_code=404,
                detail="No GPS location found for this ambulance.",
            )

        hospital = (
            db.query(Hospital)
            .filter(Hospital.id == hospital_id)
            .first()
        )
        if hospital is None:
            raise HTTPException(
                status_code=404,
                detail="Hospital not found.",
            )

        return start_real_world_movement(
            ambulance_id=ambulance_id,
            hospital_id=hospital_id,
            start_latitude=gps.latitude,
            start_longitude=gps.longitude,
            destination_latitude=hospital.latitude,
            destination_longitude=hospital.longitude,
        )

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    finally:
        db.close()


@router.post("/real-world-advance/{ambulance_id}")
def advance_real_world_ambulance_movement(
    ambulance_id: int,
    current_user: User = Depends(get_current_user),
):
    try:
        return advance_real_world_movement(ambulance_id)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
