from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utc_now() -> datetime:
    """Return timezone-aware current UTC datetime."""
    return datetime.now(timezone.utc)


class Organism(Base):
    """Bacterial organism reference entity."""

    __tablename__ = "organisms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    gram_stain: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)

    isolates: Mapped[list["Isolate"]] = relationship("Isolate", back_populates="organism")

    def __repr__(self) -> str:
        return f"<Organism(code='{self.code}', name='{self.name}')>"


class Antibiotic(Base):
    """Antimicrobial agent reference entity."""

    __tablename__ = "antibiotics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    category: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)

    results: Mapped[list["SusceptibilityResult"]] = relationship(
        "SusceptibilityResult", back_populates="antibiotic"
    )

    def __repr__(self) -> str:
        return f"<Antibiotic(code='{self.code}', name='{self.name}')>"


class Isolate(Base):
    """
    Culture and sensitivity isolate record.

    PRIVACY CONSTRAINT:
    Stores a pseudonymous patient code ONLY (e.g. 'PT-01234').
    NEVER store patient names, phone numbers, home addresses, or dates of birth.
    """

    __tablename__ = "isolates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_code: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    collection_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    specimen_type: Mapped[str] = mapped_column(String(50), nullable=False)
    facility_ward: Mapped[str] = mapped_column(String(100), nullable=False)
    organism_id: Mapped[int] = mapped_column(
        ForeignKey("organisms.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)

    organism: Mapped["Organism"] = relationship("Organism", back_populates="isolates")
    results: Mapped[list["SusceptibilityResult"]] = relationship(
        "SusceptibilityResult", back_populates="isolate", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("idx_isolate_dedup", "patient_code", "organism_id", "collection_date"),
    )

    def __repr__(self) -> str:
        return (
            f"<Isolate(id={self.id}, patient='{self.patient_code}', "
            f"date={self.collection_date}, org_id={self.organism_id})>"
        )


class SusceptibilityResult(Base):
    """
    Antibiotic susceptibility test interpretation result.
    Values: S (Susceptible), I (Intermediate), R (Resistant).
    """

    __tablename__ = "susceptibility_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    isolate_id: Mapped[int] = mapped_column(
        ForeignKey("isolates.id", ondelete="CASCADE"), nullable=False, index=True
    )
    antibiotic_id: Mapped[int] = mapped_column(
        ForeignKey("antibiotics.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    interpretation: Mapped[str] = mapped_column(String(1), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)

    isolate: Mapped["Isolate"] = relationship("Isolate", back_populates="results")
    antibiotic: Mapped["Antibiotic"] = relationship("Antibiotic", back_populates="results")

    __table_args__ = (
        UniqueConstraint("isolate_id", "antibiotic_id", name="uq_isolate_antibiotic"),
        CheckConstraint("interpretation IN ('S', 'I', 'R')", name="chk_valid_interpretation"),
    )

    def __repr__(self) -> str:
        return (
            f"<SusceptibilityResult(isolate_id={self.isolate_id}, "
            f"abx_id={self.antibiotic_id}, val='{self.interpretation}')>"
        )
