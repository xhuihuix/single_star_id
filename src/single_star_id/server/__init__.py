"""SingleStarID Python Web 后端服务包。"""

from .app import create_app, launch_web
from .session import WebSession

__all__ = ["WebSession", "create_app", "launch_web"]
