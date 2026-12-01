from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

StatCategory = Literal[
    "Game Outcome",
    "Passing Yards",
    "Rushing Yards",
    "Receiving Yards",
    "TDs",
    "Passing TDs",
]


class PropCreate(BaseModel):
    game_id: int
    player_name: str
    stat_category: StatCategory
    line: float = Field(allow_inf_nan=False)

    @field_validator("player_name")
    @classmethod
    def validate_player_name(cls, v: str) -> str:
        clean = v.strip()
        if len(clean) < 1 or len(clean) > 100:
            raise ValueError("Player name must be between 1 and 100 characters")
        return clean

    @model_validator(mode="after")
    def validate_line(self):
        v = self.line
        doubled = v * 2
        if self.stat_category == "Game Outcome":
            if not 0 <= v <= 100000 or not doubled.is_integer():
                raise ValueError("Spread margin must be nonnegative in 0.5 increments")
        elif not 0 < v <= 100000 or not doubled.is_integer() or int(doubled) % 2 == 0:
            raise ValueError(
                f"Line must be a positive number ending in .5 (e.g. 299.5), got {v:g}"
            )
        return self


class PropResponse(BaseModel):
    id: int
    game_id: int
    player_name: str
    stat_category: str
    line: float
    status: str
    is_deleted: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# Mirror frontend/src/types.ts
class PlayerPropResponse(BaseModel):
    id: str
    player: str
    category: str
    line: str
    matchup: str
    time: str


class GamePropsResponse(BaseModel):
    id: str
    matchup: str
    kickoff: str
    props: list[PlayerPropResponse]


class DateGroupResponse(BaseModel):
    date: str
    games: list[GamePropsResponse]
