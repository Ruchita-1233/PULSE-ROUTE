from sqlalchemy import String, Boolean, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class Ambulance(Base):
    __tablename__ = "ambulances"

    id: Mapped[int] = mapped_column(
        primary_key=True,
        index=True
    )

    ambulance_number: Mapped[str] = mapped_column(
        String(50),
        unique=True,
        nullable=False
    )

    driver_name: Mapped[str] = mapped_column(
        String(100),
        nullable=True
    )

    status: Mapped[str] = mapped_column(
        String(30),
        default="AVAILABLE"
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True
    )

    operator_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"),
        nullable=True
    )