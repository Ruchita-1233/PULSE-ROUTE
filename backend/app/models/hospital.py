from datetime import datetime
from sqlalchemy import String, Float, Boolean, Integer, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from app.db.database import Base


class Hospital(Base):
    __tablename__ = "hospitals"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    hospital_name: Mapped[str] = mapped_column(String(150), nullable=False)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    emergency_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    accepts_emergencies: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    available_doctors_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    emergency_beds_available: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
