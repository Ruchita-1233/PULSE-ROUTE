
from datetime import datetime

from sqlalchemy import Integer, String, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class AmbulanceAssignment(Base):
    __tablename__ = "ambulance_assignments"

    id: Mapped[int] = mapped_column(
        primary_key=True,
        index=True,
    )

    ambulance_id: Mapped[int] = mapped_column(
        ForeignKey("ambulances.id"),
        nullable=False,
        index=True,
    )

    patient_id: Mapped[int] = mapped_column(
        ForeignKey("patients.id"),
        nullable=False,
        index=True,
    )

    hospital_id: Mapped[int | None] = mapped_column(
        ForeignKey("hospitals.id"),
        nullable=True,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        default="ACTIVE",
        nullable=False,
    )

    assigned_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )
