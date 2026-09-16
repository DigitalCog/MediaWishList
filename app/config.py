"""
App configuration, loaded from environment variables (and a local .env file
for development, via python-dotenv). See .env.example for the variables a
deployment needs to set.
"""
import os

from dotenv import load_dotenv

load_dotenv()

TMDB_API_KEY = os.getenv("TMDB_API_KEY")

# All optional - None if unset. Each media server is independent; the app
# works fine with neither, either, or both configured.
#
# Plex host/port are split (rather than one PLEX_URL) so Unraid's Docker
# template can expose them as separate, individually-documented fields -
# see unraid-templates/mediawishlist.xml. PLEX_URL itself is derived, not
# read directly from the environment; PLEX_PORT defaults to Plex's own
# default port so most setups only need to set PLEX_HOST.
PLEX_HOST = os.getenv("PLEX_HOST")
PLEX_PORT = os.getenv("PLEX_PORT", "32400")
PLEX_URL = f"http://{PLEX_HOST}:{PLEX_PORT}" if PLEX_HOST else None
PLEX_TOKEN = os.getenv("PLEX_TOKEN")
JELLYFIN_URL = os.getenv("JELLYFIN_URL")
JELLYFIN_API_KEY = os.getenv("JELLYFIN_API_KEY")

DEFAULT_LOG_LEVEL = "INFO"
DEFAULT_SCHEDULER_INTERVAL_MINUTES = 60
DEFAULT_ASSET_DIR = "./assets"
DEFAULT_NAV_ORDER = ["wishlist", "library", "search", "settings"]

# None means "not explicitly set" - distinct from a default value, so
# app.services.get_settings can tell an env-configured value (which should
# always win and lock the field in the Settings UI) apart from a value
# that's free to be edited there.
LOG_LEVEL = os.getenv("LOG_LEVEL")
_raw_interval = os.getenv("SCHEDULER_INTERVAL_MINUTES")
SCHEDULER_INTERVAL_MINUTES = int(_raw_interval) if _raw_interval else None
ASSET_DIR = os.getenv("ASSET_DIR")
