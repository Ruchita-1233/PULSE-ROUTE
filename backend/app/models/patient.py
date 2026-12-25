from sqlalchemy import String, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class Patient(Base):
    __tablename__ = "patients"

    id: Mapped[int] = mapped_column(
        primary_key=True,
        index=True
    )

    patient_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False
    )

    age: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True
    )

    gender: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True
    )

    severity: Mapped[str] = mapped_column(
        String(30),
        default="NORMAL"
    )

    priority: Mapped[str] = mapped_column(
        String(30),
        default="LOW"
    )