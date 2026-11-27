"""Secret storage: the AI key lives in Windows Credential Manager (via keyring), never in a plain file,
the database or a log. Tests switch to an in-memory store so they never touch the real Credential Manager."""
SERVICE = "lunitiAI"
USE_KEYRING = True
_memory: dict[str, str] = {}


class SecretStoreError(Exception):
    pass


def get(name: str) -> str | None:
    if not USE_KEYRING:
        return _memory.get(name)
    try:
        import keyring
        return keyring.get_password(SERVICE, name)
    except Exception:
        return None


def set(name: str, value: str) -> None:
    if not USE_KEYRING:
        _memory[name] = value
        return
    try:
        import keyring
        keyring.set_password(SERVICE, name, value)
    except Exception as e:
        raise SecretStoreError("lunitiAI couldn't store the key safely in Windows Credential Manager.") from e


def delete(name: str) -> None:
    if not USE_KEYRING:
        _memory.pop(name, None)
        return
    try:
        import keyring
        keyring.delete_password(SERVICE, name)
    except Exception:
        pass
