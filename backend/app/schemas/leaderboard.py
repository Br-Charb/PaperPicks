from pydantic import BaseModel


class LeaderboardEntry(BaseModel):
    rank: int
    username: str
    balance: int
    is_current_user: bool


class LeaderboardResponse(BaseModel):
    entries: list[LeaderboardEntry]
    current_user: LeaderboardEntry
