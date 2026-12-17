"""從環境變數 / .env 讀取設定。"""
import sys
import secrets
from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = BASE_DIR / "web"

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", extra="ignore")
    app_password: str = ""
    app_secret: str = ""
    api_key: str = ""
    vapid_subject: str = ""
    token_ttl_days: int = 180
    tz: str = "Asia/Taipei"
    data_dir: Path = (Path.home() / "Library/Application Support/TrainingRecord" if sys.platform == "darwin" else Path.home() / ".local/share/TrainingRecord")
    backup_dir: Path | None = None
    health_dir: Path | None = None  # HealthAll 的「原始資料」資料夾（唯讀掛載）

    @property
    def db_path(self) -> Path:
        return self.data_dir / "training.db"

    @property
    def signing_secret(self) -> str:
        if self.app_secret:
            return self.app_secret
        path = self.data_dir / ".app_secret"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("x") as f:
                path.chmod(0o600)
                f.write(secrets.token_urlsafe(48))
        except FileExistsError:
            pass
        return path.read_text().strip()

@lru_cache
def get_settings() -> Settings:
    return Settings()
