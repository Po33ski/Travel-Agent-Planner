"""Travel Planner web back end (FastAPI) for the concierge agents.

The code shared with the agents repository (classes/, utils/, config.yaml) lives in the web_app root, one level
above backend/. It is put on sys.path here, before any module of the app imports it, the same way the run
scripts of the repository do it (execution/concierge_agent.py).
"""

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
