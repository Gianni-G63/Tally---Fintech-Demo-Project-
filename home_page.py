"""The Home screen: the landing page that introduces the three tools, shown inside the app. It is the page in landing.html, drawn
in a frame that sizes itself to the page; its pictures and fonts are served from the static folder (enabled in .streamlit/config.toml)."""
from pathlib import Path

import streamlit.components.v1 as components

LANDING = Path(__file__).parent / "landing.html"
ASSET_URL = "/app/static/landing"
START_HEIGHT = 9000          # until the page measures itself; landing.html sets the frame to its real height


def show_home() -> None:
    components.html(LANDING.read_text(encoding="utf-8").replace("{{ASSET}}", ASSET_URL), height=START_HEIGHT, scrolling=False)
