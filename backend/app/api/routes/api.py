from fastapi import APIRouter

from app.api.routes import admin, admin_props, auth, balance, bets, leaderboard, props

router = APIRouter()
router.include_router(auth.router, prefix="/auth", tags=["auth"])
router.include_router(admin.router, prefix="/admin", tags=["admin"])
router.include_router(admin_props.router, prefix="/admin/props", tags=["admin"])
router.include_router(props.router, prefix="/props", tags=["props"])
router.include_router(balance.router, prefix="/balance", tags=["balance"])
router.include_router(bets.router, prefix="/bets", tags=["bets"])
router.include_router(leaderboard.router, prefix="/leaderboard", tags=["leaderboard"])
