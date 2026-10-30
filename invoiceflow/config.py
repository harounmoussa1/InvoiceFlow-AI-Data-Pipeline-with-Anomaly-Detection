import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv('DATABASE_URL', '')
    ollama_base_url: str = os.getenv('OLLAMA_BASE_URL', 'http://localhost:11434')
    ollama_model: str = os.getenv('OLLAMA_MODEL', 'qwen2.5:3b')
    inbox_dir: str = os.getenv('INBOX_DIR', 'data/inbox')
    processed_dir: str = os.getenv('PROCESSED_DIR', 'data/processed')


settings = Settings()
