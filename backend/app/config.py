from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="IRIS_", env_file=BACKEND_DIR / ".env", extra="ignore")

    # Database. Supabase Postgres in real use; SQLite is only a zero-setup fallback for quick local runs.
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'iris.db').as_posix()}"

    # Supabase Auth. The anon (publishable) key is public by design; never put the service_role key here.
    supabase_url: str = ""
    supabase_anon_key: str = ""

    # Where the web app is served. Used for the redirect links in confirmation and reset emails.
    site_url: str = "http://localhost:5173"

    access_cookie: str = "iris_session"
    refresh_cookie: str = "iris_refresh"
    cookie_secure: bool = False
    refresh_cookie_days: int = 7
    cors_origins: list[str] = ["http://localhost:5173"]
    # One service for the whole site (used by the Docker image): the built website, served by this API server.
    web_dir: str = ""
    # Optional access password in front of everything but the landing and emergency pages (a prototype that is not clinically reviewed).
    access_password: str = ""

    # The ML package (rule layer, decision policy, support wording) lives in the repository's `ml/` folder.
    ml_path: str = str(BACKEND_DIR.parent / "ml")
    message_max_chars: int = 5000
    message_rate_limit_per_minute: int = 20

    # Optional conversational reply for ordinary messages only (see app/services/companion.py). Off unless enabled AND a key is set.
    # The key comes from backend/.env (git-ignored): IRIS_GROQ_API_KEY. Never commit it.
    llm_enabled: bool = False
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = "openai/gpt-oss-120b"
    llm_timeout_seconds: float = 6.0

    # Video calls are direct person-to-doctor (WebRTC). Our backend only passes the set-up messages; no video provider sees the media. STUN lets the
    # two browsers find each other and is the only third party involved; use your own STUN/TURN server for real use (calls can fail on strict networks).
    ice_servers: list[dict] = [{"urls": "stun:stun.l.google.com:19302"}]

    # How long a doctor request may wait before IRIS tells the person plainly that nobody has accepted yet and alerts the team.
    # A GOAL for the team, never a promise to the person: nothing the person reads mentions this number.
    doctor_wait_goal_minutes: int = 5

    consent_version: str = "2026-10"
    checkin_valid_days: int = 14
    checkin_skip_snooze_hours: int = 24


settings = Settings()
