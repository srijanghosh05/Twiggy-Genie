"""The app refuses to start (lifespan) with a weak JWT secret, but importing and
building the app never fails."""
import pytest
from fastapi.testclient import TestClient

from app.config import DEFAULT_JWT_SECRET, Settings, check_secrets


@pytest.mark.parametrize("secret", [DEFAULT_JWT_SECRET, "x" * 31, ""])
def test_weak_secret_refuses_to_start(test_db, settings_env, secret):
    from app.main import create_app

    settings_env(JWT_SECRET=secret)
    app = create_app()  # building the app is fine...
    with pytest.raises(RuntimeError, match="Set a long random JWT_SECRET in backend/.env"):
        with TestClient(app):  # ...starting it is not
            pass


def test_32_char_secret_starts(test_db, settings_env):
    from app.main import create_app

    settings_env(JWT_SECRET="y" * 32)
    with TestClient(create_app()) as c:
        assert c.get("/health").status_code == 200


def test_check_secrets_unit():
    check_secrets(Settings(jwt_secret="z" * 40))
    with pytest.raises(RuntimeError):
        check_secrets(Settings(jwt_secret=DEFAULT_JWT_SECRET))


def test_error_message_does_not_echo_the_secret(settings_env):
    weak = "short-secret-value"
    with pytest.raises(RuntimeError) as e:
        check_secrets(Settings(jwt_secret=weak))
    assert weak not in str(e.value)
