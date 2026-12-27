from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    # Any OpenAI-compatible chat endpoint: llama.cpp, Ollama, Groq, Gemini or OpenAI.
    llm_base_url: str = "http://localhost:8080/v1"
    llm_api_key: str = "not-needed"
    llm_model: str = "local"
    llm_timeout_seconds: float = 60

    # Used once, by `python -m helpdesk.setup_db`. The running app never needs it.
    database_admin_url: str = "postgresql://postgres@localhost:55432/postgres"
    database_name: str = "helpdesk"
    mcp_database_url: str = "postgresql://helpdesk_mcp:change-me@localhost:55432/helpdesk"

    mcp_url: str = "http://localhost:9000/mcp"
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 9000

    # Empty means an in-memory Qdrant inside the app process.
    qdrant_url: str = ""
    models_dir: Path = ROOT / ".data" / "models"
    policies_dir: Path = ROOT / "policies"
    page_file: Path = ROOT / "helpdesk.yaml"

    # Signs login and MCP tokens.
    auth_secret: str = Field(min_length=32)
    # Lets anyone sign in as any sample employee. For the demo only.
    demo_login: bool = False

    whisper_model: str = "base.en"
    tts_voice: str = "af_heart"


settings = Settings()
