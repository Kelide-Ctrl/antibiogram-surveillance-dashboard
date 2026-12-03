import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# Database configuration
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./antibiogram.db")

# Path to reference data seed file
SEEDS_FILE = Path(os.getenv("SEEDS_FILE", BASE_DIR / "seeds" / "reference_data.json"))

# Calculation and Antibiogram defaults
MIN_ISOLATE_THRESHOLD = int(os.getenv("MIN_ISOLATE_THRESHOLD", "30"))
TREND_FLAG_THRESHOLD = float(os.getenv("TREND_FLAG_THRESHOLD", "10.0"))  # percentage points drop

# Application metadata
APP_NAME = "Antibiogram Surveillance Tool"
FOOTER_TAG = "SYNTHETIC DATA - Prototype for demonstration only"
