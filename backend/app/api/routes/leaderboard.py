from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.leaderboard import LeaderboardEntry, LeaderboardResponse

router = APIRouter()

ACTIVE = User.account_status == "active"


def _rank_of(db: Session, balance: int) -> int:
    # Ties share a rank: 1 + number of active users with a higher balance
    higher = db.scalar(select(func.count()).where(ACTIVE, User.balance > balance))
    return higher + 1


@router.get("", response_model=LeaderboardResponse)
def get_leaderboard(
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Active users sorted by balance, highest first. Suspended accounts are left out."""
    users = db.scalars(
        select(User)
        .where(ACTIVE)
        .order_by(User.balance.desc(), User.username.asc())
        .limit(limit)
    ).all()

    entries: list[LeaderboardEntry] = []
    for position, user in enumerate(users, start=1):
        if entries and user.balance == entries[-1].balance:
            rank = entries[-1].rank
        else:
            rank = position
        entries.append(
            LeaderboardEntry(
                rank=rank,
                username=user.username,
                balance=user.balance,
                is_current_user=user.id == current_user.id,
            )
        )

    # Sent separately so the UI can show your rank even when you're outside the top list
    me = LeaderboardEntry(
        rank=_rank_of(db, current_user.balance),
        username=current_user.username,
        balance=current_user.balance,
        is_current_user=True,
    )

    return LeaderboardResponse(entries=entries, current_user=me)
