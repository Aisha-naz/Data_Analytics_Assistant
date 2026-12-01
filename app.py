"""Root Streamlit entrypoint: run with `streamlit run app.py`."""

import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from analytics_assistant.ui.streamlit_app import render_app

if __name__ == "__main__":
    render_app()
