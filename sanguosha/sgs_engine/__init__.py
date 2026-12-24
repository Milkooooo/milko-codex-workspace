"""三国杀牌局引擎。对外用 api.handle（字典进、字典出）或 session.Session。"""
from .api import VERSION, handle
from .session import Session, SgsError

__all__ = ["Session", "SgsError", "VERSION", "handle"]
