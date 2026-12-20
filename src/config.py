"""Load project-root dotenv configuration without displaying credential values."""
import os
from pathlib import Path
from pydantic import BaseModel, Field, SecretStr
from dotenv import load_dotenv, dotenv_values

ROOT = Path(__file__).resolve().parents[1]
DOTENV_PATH = ROOT / ".env"
LLM_VARIABLES = ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY")
DISCLAIMER = "FICTIONAL DATA — possible inconsistency, needs human review. Not evidence of wrongdoing."


class Settings(BaseModel):
    """Runtime settings; credentials are excluded from serialization and repr."""
    base_url: str = ""
    api_key: SecretStr = Field(default=SecretStr(""), exclude=True, repr=False)
    model: str = ""
    timeout: float = Field(default=60, gt=0)
    tpm_budget: int = Field(default=6000, ge=0)
    cache_path: Path = ROOT / ".cache/llm_cache.sqlite"
    offline: bool = False
    time_tolerance_minutes: int = Field(default=15, ge=0)
    quantity_tolerance: float = Field(default=0.25, ge=0, le=1)


class EnvironmentLoad(BaseModel):
    """Non-sensitive dotenv loading metadata; contains names only."""
    found: bool
    loaded_names: tuple[str, ...]


def load_environment() -> EnvironmentLoad:
    """Load root .env with BOM support, overriding existing environment values."""
    found = DOTENV_PATH.is_file()
    loaded = load_dotenv(dotenv_path=DOTENV_PATH, override=True, encoding="utf-8-sig")
    names: tuple[str, ...] = ()
    if found and loaded:
        # Inspect declared names for reporting, never return or log their values.
        declared = dotenv_values(dotenv_path=DOTENV_PATH, encoding="utf-8-sig")
        names = tuple(name for name in LLM_VARIABLES if declared.get(name) is not None)
    return EnvironmentLoad(found=found, loaded_names=names)


def get_settings(*, load_env: bool = True) -> Settings:
    """Read runtime settings after loading the explicitly resolved project .env."""
    if load_env:
        load_environment()
    return Settings(base_url=os.getenv("LLM_BASE_URL", ""),
                    api_key=SecretStr(os.getenv("LLM_API_KEY", "")),
                    model=os.getenv("LLM_MODEL", ""),
                    timeout=float(os.getenv("LLM_TIMEOUT_SECONDS", "60")),
                    tpm_budget=int(os.getenv("LLM_TPM_BUDGET", "6000")),
                    cache_path=Path(os.getenv("CACHE_PATH", str(ROOT / ".cache/llm_cache.sqlite"))),
                    offline=os.getenv("OFFLINE_MODE", "false").lower() == "true")


def configuration_status(*, load_env: bool = True) -> dict[str, str]:
    """Report set/unset only, after dotenv loading unless already loaded by the caller."""
    if load_env:
        load_environment()
    return {name: "set" if os.getenv(name, "").strip() else "unset"
            for name in LLM_VARIABLES}


def redaction_values(settings: Settings | None = None) -> tuple[str, ...]:
    """Supply configuration values solely for removal from diagnostics."""
    values = [os.getenv(name, "") for name in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL")]
    if settings:
        values.extend((settings.api_key.get_secret_value(), settings.base_url, settings.model))
    return tuple(sorted({value for value in values if value}, key=len, reverse=True))
