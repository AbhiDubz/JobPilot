"""JobPilot — job ingestion today, agentic applications in progress."""
from .config import Settings, get_settings
from .models import Job, SaveResult
from .sources import REGISTRY, get_source
from .storage import JobRepository, get_repository, save

__version__ = "0.3.0"
__all__ = [
    "Job",
    "JobRepository",
    "REGISTRY",
    "SaveResult",
    "Settings",
    "get_repository",
    "get_settings",
    "get_source",
    "save",
    "__version__",
]
