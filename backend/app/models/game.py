from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, Integer, String, UniqueConstraint
from sqlalchemy import func
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.db import Base

if TYPE_CHECKING:
    from app.models.prop import Prop


class Game(Base):
    __tablename__ = "games"
    __table_args__ = (
        UniqueConstraint("provider_event_id", name="uq_games_provider_event"),
        UniqueConstraint(
            "away_team", "home_team", "kickoff_at", name="uq_games_matchup_kickoff"
        ),
        CheckConstraint("away_team <> home_team", name="ck_games_distinct_teams"),
        CheckConstraint(
            "status IN ('scheduled', 'in_progress', 'final', 'postponed', 'cancelled')",
            name="ck_games_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider_event_id: Mapped[str | None] = mapped_column(String(100))
    home_provider_id: Mapped[str | None] = mapped_column(String(100))
    away_provider_id: Mapped[str | None] = mapped_column(String(100))
    # Team abbreviations, e.g. "BUF" and "KC"
    away_team: Mapped[str] = mapped_column(String(3), nullable=False)
    home_team: Mapped[str] = mapped_column(String(3), nullable=False)
    kickoff_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="scheduled",
        server_default="scheduled",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    props: Mapped[list["Prop"]] = relationship(back_populates="game")

    @property
    def matchup(self) -> str:
        return f"{self.away_team} @ {self.home_team}"

    @validates("kickoff_at")
    def validate_kickoff_at(self, _key: str, value: datetime | None):
        # Store as UTC since SQLite drops the offset
        if value is not None and value.tzinfo is not None:
            return value.astimezone(timezone.utc)
        return value

    def has_kicked_off(self, now: datetime | None = None) -> bool:
        kickoff = self.kickoff_at
        # SQLite returns naive datetimes; they are stored as UTC
        if kickoff.tzinfo is None:
            kickoff = kickoff.replace(tzinfo=timezone.utc)
        return kickoff <= (now or datetime.now(timezone.utc))
