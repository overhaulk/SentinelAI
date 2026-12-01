"""Local demo identity provider. Each configured credential belongs to one user."""
import os
import secrets

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from models import User


def bearer_auth(users: dict[str, User]):
    tokens = {}
    for user_id in users:
        token = os.getenv(f"SENTINEL_{user_id.upper()}_TOKEN")
        if not token:
            continue
        if not token.isascii() or any(c.isspace() for c in token) or token in tokens.values():
            raise ValueError("Configure distinct ASCII bearer tokens without whitespace.")
        tokens[user_id] = token

    scheme = HTTPBearer(auto_error=False, description="Enter the local demo token for Sam, Mira, or Lee.")

    def authenticate(credentials: HTTPAuthorizationCredentials | None = Depends(scheme)) -> User:
        if credentials and credentials.credentials.isascii():
            for user_id, token in tokens.items():
                if secrets.compare_digest(credentials.credentials, token):
                    return users[user_id]
        raise HTTPException(401, "Valid bearer token required.", headers={"WWW-Authenticate": "Bearer"})

    return authenticate
