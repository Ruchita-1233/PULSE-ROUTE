
from datetime import datetime

from sqlalchemy import (
    String,
    Integer,
    Float,
    DateTime,
    ForeignKey,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(
        primary_key=True,
        index=True,
    )

    ambulance_id: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    hospital_id: Mapped[int] = mapped_column(
        ForeignKey("hospitals.id"),
        nullable=False,
    )

    alert_type: Mapped[str] = mapped_column(
        String(50),
        default="AMBULANCE_ARRIVAL",
        nullable=False,
    )

    current_node: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    remaining_distance_km: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )

    estimated_time_minutes: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )

    alert_status: Mapped[str] = mapped_column(
        String(30),
        default="PRE_ALERT",
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )
