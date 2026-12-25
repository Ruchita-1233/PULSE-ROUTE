
from datetime import datetime

from sqlalchemy import (
    Integer,
    Float,
    String,
    DateTime,
    ForeignKey,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class PatientVital(Base):
    __tablename__ = "patient_vitals"

    id: Mapped[int] = mapped_column(
        primary_key=True,
        index=True,
    )

    patient_id: Mapped[int] = mapped_column(
        ForeignKey("patients.id"),
        nullable=False,
        index=True,
    )

    heart_rate: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    spo2: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )

    temperature: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )

    respiratory_rate: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    ecg_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="NORMAL",
    )

    severity: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="NORMAL",
    )

    recorded_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )
