"""
Model registry — import all models here so SQLAlchemy can resolve
foreign-key relationships and back-references across all tables.

Any module that needs to work with the ORM should import from here
(or from the individual model files directly).
"""

from app.models.base import Base
from app.models.job_description import JobDescription
from app.models.skill_gap import SkillGap
from app.models.user import User

__all__ = ["Base", "JobDescription", "SkillGap", "User"]
