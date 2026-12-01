from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
)
from sqlalchemy import UniqueConstraint, func, true, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

if TYPE_CHECKING:
    from app.models.game import Game


STAT_CATEGORIES = (
    "Game Outcome",
    "Passing Yards",
    "Rushing Yards",
    "Receiving Yards",
    "TDs",  # Legacy: do not relabel ambiguous existing records.
    "Passing TDs",
)
PROP_STATUSES = ("draft", "published", "locked", "settled", "cancelled")


def _sql_in_list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


class Prop(Base):
    __tablename__ = "props"
    __table_args__ = (
        UniqueConstraint("game_id", "provider_key", name="uq_props_provider_market"),
        UniqueConstraint(
            "game_id",
            "player_name",
            "stat_category",
            name="uq_props_game_player_category",
        ),
        CheckConstraint(
            f"stat_category IN ({_sql_in_list(STAT_CATEGORIES)})",
            name="ck_props_stat_category",
        ),
        CheckConstraint(
            f"status IN ({_sql_in_list(PROP_STATUSES)})",
            name="ck_props_status",
        ),
        CheckConstraint(
            "line >= 0 AND line <= 100000 AND line * 2 = CAST(line * 2 AS INTEGER) "
            "AND (stat_category = 'Game Outcome' OR "
            "(line > 0 AND CAST(line * 2 AS INTEGER) % 2 <> 0))",
            name="ck_props_line_half_increment",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    game_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("games.id", name="fk_props_game_id"),
        nullable=False,
        index=True,
    )
    # Player name, or team name for "Game Outcome" props
    player_name: Mapped[str] = mapped_column(String(100), nullable=False)
    stat_category: Mapped[str] = mapped_column(String(30), nullable=False)
    # Float is exact for .5 values
    line: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="draft",
        server_default="draft",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Null provider_key identifies a manual prop. Importer never edits its fields.
    provider_key: Mapped[str | None] = mapped_column(String(200))
    provider_market_id: Mapped[str | None] = mapped_column(String(200))
    provider_player_id: Mapped[str | None] = mapped_column(String(100))
    provider_team_id: Mapped[str | None] = mapped_column(String(100))
    source_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    imported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_available: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true()
    )
    import_selected: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true()
    )
    manual_override: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )
    import_disabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )
    is_deleted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )

    game: Mapped["Game"] = relationship(back_populates="props")

    def is_open_for_picks(self, now: datetime | None = None) -> bool:
        """Whether picks are allowed: published, game scheduled, before kickoff."""
        return (
            not self.is_deleted
            and self.status == "published"
            and (
                not self.provider_key
                or (
                    not self.import_disabled
                    and (
                        self.manual_override
                        or (self.source_available and self.import_selected)
                    )
                )
            )
            and self.game.status == "scheduled"
            and not self.game.has_kicked_off(now)
        )
