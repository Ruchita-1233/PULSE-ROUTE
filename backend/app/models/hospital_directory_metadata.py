from datetime import datetime
from sqlalchemy import String, Integer, DateTime, ForeignKey, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.database import Base


class HospitalDirectoryMetadata(Base):
    """OpenStreetMap provenance and tags kept separately from the core hospital table."""
    __tablename__ = "hospital_directory_metadata"
    __table_args__ = (
        UniqueConstraint("osm_type", "osm_id", name="uq_hospital_directory_osm_object"),
        UniqueConstraint("hospital_id", name="uq_hospital_directory_hospital"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    osm_type: Mapped[str] = mapped_column(String(16), nullable=False)
    osm_id: Mapped[str] = mapped_column(String(40), nullable=False)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    healthcare: Mapped[str | None] = mapped_column(String(120), nullable=True)
    specialities: Mapped[str | None] = mapped_column(String(500), nullable=True)
    tags_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    source: Mapped[str] = mapped_column(String(50), nullable=False, default="OpenStreetMap")
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=datetime.utcnow)
