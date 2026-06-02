"""Konfiguracja aplikacji wczytywana ze zmiennych środowiskowych."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Połączenie z bazą — psycopg akceptuje URL postgresql://...
    database_url: str = "postgresql://app:app@localhost:5432/monitor"

    # Plik z listą monitorowanych targetów (montowany w kontenerze).
    targets_file: str = "targets.yml"

    # Resend HTTP API — wysyłka alertów mailowych.
    resend_api_key: str = ""
    resend_from: str = "onboarding@resend.dev"
    alert_to: str = ""

    # Bazowy URL używany w linkach w treści maili (np. do strony targetu).
    public_base_url: str = "http://localhost:8080"


settings = Settings()
