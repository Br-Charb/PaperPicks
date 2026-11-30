from typing import Callable

from fastapi import FastAPI
from loguru import logger
from sqlalchemy.exc import OperationalError
from app.db import Base, engine
from app.models import Bet, BetLeg, Game, Prop, User
from app.seed_props import seed

_APP_ENGINE = engine


def create_start_app_handler(app: FastAPI) -> Callable:
    def start_app() -> None:
        try:
            _ = (User, Game, Prop, Bet, BetLeg)
            Base.metadata.create_all(bind=engine)
            if engine is _APP_ENGINE and engine.url.database != ":memory:":
                seed()
        except OperationalError:
            logger.exception("failed to initialize database")

    return start_app
