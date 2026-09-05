"""
App configuration, loaded from environment variables (and a local .env file
for development, via python-dotenv). See .env.example for the variables a
deployment needs to set.
"""
import os

from dotenv import load_dotenv

load_dotenv()

TMDB_API_KEY = os.getenv("TMDB_API_KEY")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
SCHEDULER_INTERVAL_MINUTES = int(os.getenv("SCHEDULER_INTERVAL_MINUTES", "60"))
