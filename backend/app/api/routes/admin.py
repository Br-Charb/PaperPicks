from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin
from app.models.user import User
from app.schemas.user import UserResponse

router = APIRouter(dependencies=[Depends(require_admin)])


@router.get("/dashboard")
def get_admin_dashboard(current_admin: User = Depends(require_admin)):
    """Admin dashboard endpoint accessible only to administrators."""
    return {
        "message": "Admin dashboard access granted",
        "admin": current_admin.username,
    }


@router.get("/users", response_model=list[UserResponse])
def list_admin_users(db: Session = Depends(get_db)):
    """Lists player accounts that admins can moderate."""
    return (
        db.query(User)
        .filter(User.role == "member")
        .order_by(User.username, User.id)
        .all()
    )


def _set_player_ban_status(user_id: int, account_status: str, db: Session) -> User:
    user = db.get(User, user_id)
    if user is None or user.role != "member":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Player not found",
        )
    user.account_status = account_status
    db.commit()
    db.refresh(user)
    return user


@router.post("/users/{user_id}/ban", response_model=UserResponse)
def ban_player(user_id: int, db: Session = Depends(get_db)):
    """Suspends a member account so they cannot log in or use the API."""
    return _set_player_ban_status(user_id, "suspended", db)


@router.post("/users/{user_id}/unban", response_model=UserResponse)
def unban_player(user_id: int, db: Session = Depends(get_db)):
    """Restores a suspended member account."""
    return _set_player_ban_status(user_id, "active", db)
