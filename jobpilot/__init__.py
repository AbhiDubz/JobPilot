"""JobPilot — a small, extensible job-posting scraper."""
from .models import Job
from .sources import REGISTRY, get_source
from .storage import save

__version__ = "0.1.0"
__all__ = ["Job", "REGISTRY", "get_source", "save", "__version__"]
