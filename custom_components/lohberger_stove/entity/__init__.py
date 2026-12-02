"""
Entity package for lohberger_stove.

All platform entities inherit from (PlatformEntity, LohbergerStoveEntity) — platform class first. Entities read
coordinator.data and queue writes through the coordinator; they never touch the server directly.
"""

from .base import LohbergerStoveDatapointEntity, LohbergerStoveEntity
from .schedule import LohbergerStoveScheduleEntity

__all__ = ["LohbergerStoveDatapointEntity", "LohbergerStoveEntity", "LohbergerStoveScheduleEntity"]
