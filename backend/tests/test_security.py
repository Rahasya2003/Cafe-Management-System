import pytest

from app.core.config import Settings
from app.core.security import (
    create_local_access_token,
    decrypt_qr_token,
    encrypt_qr_token,
    generate_qr_token,
    verify_access_token,
)


def test_qr_token_round_trip_and_uniqueness():
    t1 = generate_qr_token()
    t2 = generate_qr_token()
    assert t1 != t2
    assert len(t1) >= 24
    enc = encrypt_qr_token(t1)
    assert enc != t1
    assert decrypt_qr_token(enc) == t1


def test_local_jwt_round_trip():
    token = create_local_access_token(subject="u1", role="OWNER", email="owner@cafe.local", session_id="s1")
    claims = verify_access_token(token)
    assert claims["sub"] == "u1"
    assert claims["role"] == "OWNER"
    assert claims["sid"] == "s1"


def test_production_refuses_dev_default_secrets():
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(environment="production")
