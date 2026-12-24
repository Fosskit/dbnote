from __future__ import annotations

import json
import os
from pathlib import Path

import keyring
from cryptography.fernet import Fernet

_SERVICE_NAME = "dbnote"
_KEY_ACCOUNT = "master_key"


class SecretVault:
    """Encrypts connection and SSH credentials at rest using Fernet + OS Keyring."""

    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir
        self._secrets_path = data_dir / "secrets.enc"
        self._keyfile_path = data_dir / ".master.key"

    def _get_or_create_master_key(self) -> bytes:
        try:
            existing = keyring.get_password(_SERVICE_NAME, _KEY_ACCOUNT)
            if existing:
                return existing.encode("utf-8")
            generated = Fernet.generate_key().decode("utf-8")
            keyring.set_password(_SERVICE_NAME, _KEY_ACCOUNT, generated)
            return generated.encode("utf-8")
        except Exception as exc:
            if os.environ.get("DBNOTE_ALLOW_KEYFILE") != "1":
                raise RuntimeError(
                    f"OS keyring unavailable ({exc}). Set DBNOTE_ALLOW_KEYFILE=1 only for headless dev."
                ) from exc
            self._data_dir.mkdir(parents=True, exist_ok=True)
            if self._keyfile_path.exists():
                return self._keyfile_path.read_bytes().strip()
            generated_bytes = Fernet.generate_key()
            self._keyfile_path.write_bytes(generated_bytes)
            return generated_bytes

    def _fernet(self) -> Fernet:
        return Fernet(self._get_or_create_master_key())

    def _load_all(self) -> dict[str, dict[str, str]]:
        if not self._secrets_path.exists():
            return {}
        encrypted = self._secrets_path.read_bytes()
        if not encrypted:
            return {}
        decrypted = self._fernet().decrypt(encrypted)
        return json.loads(decrypted.decode("utf-8"))

    def _save_all(self, data: dict[str, dict[str, str]]) -> None:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(data).encode("utf-8")
        encrypted = self._fernet().encrypt(payload)
        tmp = self._secrets_path.with_suffix(".enc.tmp")
        tmp.write_bytes(encrypted)
        tmp.replace(self._secrets_path)

    def set_secret(self, connection_id: str, key: str, value: str) -> None:
        data = self._load_all()
        entry = data.get(connection_id, {})
        entry[key] = value
        data[connection_id] = entry
        self._save_all(data)

    def get_secret(self, connection_id: str, key: str) -> str | None:
        data = self._load_all()
        return data.get(connection_id, {}).get(key)

    def has_secret(self, connection_id: str, key: str) -> bool:
        return self.get_secret(connection_id, key) is not None

    def set_password(self, connection_id: str, password: str) -> None:
        self.set_secret(connection_id, "password", password)

    def get_password(self, connection_id: str) -> str | None:
        return self.get_secret(connection_id, "password")

    def has_password(self, connection_id: str) -> bool:
        return self.has_secret(connection_id, "password")

    def delete_secret(self, connection_id: str) -> None:
        data = self._load_all()
        if connection_id in data:
            del data[connection_id]
            self._save_all(data)
