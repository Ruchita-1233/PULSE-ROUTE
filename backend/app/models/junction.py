from sqlalchemy import String, Float, Boolean
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class Junction(Base):
    __tablename__ = "junctions"

    id: Mapped[int] = mapped_column(
        primary_key=True,
        index=True
    )

    junction_name: Mapped[str] = mapped_column(
        String(100),
        unique=True,
        nullable=False
    )

    latitude: Mapped[float] = mapped_column(
        Float,
        nullable=False
    )

    longitude: Mapped[float] = mapped_column(
        Float,
        nullable=False
    )

    signal_status: Mapped[str] = mapped_column(
        String(20),
        default="RED"
    )

    emergency_mode: Mapped[bool] = mapped_column(
        Boolean,
        default=False
    )