from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated, Any

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import (
    ExpiredSignatureError,
    ImmatureSignatureError,
    InvalidAudienceError,
    InvalidSignatureError,
    MissingRequiredClaimError,
    PyJWKClientError,
    PyJWTError,
)

from app.core.config import Settings, get_settings


bearer_scheme = HTTPBearer(auto_error=True)


@dataclass(slots=True)
class AuthenticatedUser:
    oid: str
    name: str
    email: str | None
    scopes: set[str]
    raw_claims: dict[str, Any]


class EntraTokenVerifier:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._jwks_client = jwt.PyJWKClient(settings.azure_ad_jwks_uri)

    def verify(self, token: str) -> AuthenticatedUser:
        try:
            signing_key = self._jwks_client.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],
                audience=self._settings.api_audiences,
                options={
                    "require": ["exp", "iat", "iss", "aud"],
                    "verify_iss": False,
                },
                leeway=60,
            )
        except ExpiredSignatureError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Access token expired. Please sign in again.",
            ) from exc
        except ImmatureSignatureError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Access token is not valid yet (clock skew).",
            ) from exc
        except InvalidAudienceError as exc:
            expected = ", ".join(self._settings.api_audiences)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Invalid token audience. Expected one of: {expected}.",
            ) from exc
        except MissingRequiredClaimError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Token missing required claim: {exc.claim}.",
            ) from exc
        except (InvalidSignatureError, PyJWKClientError) as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token signature validation failed.",
            ) from exc
        except PyJWTError as exc:
            detail = "Invalid access token."
            if self._settings.is_development:
                detail = f"Invalid access token: {exc}"
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=detail,
            ) from exc

        issuer = str(claims.get("iss") or "").strip()
        if issuer not in self._settings.azure_ad_valid_issuers:
            expected = ", ".join(sorted(self._settings.azure_ad_valid_issuers))
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Invalid token issuer. Got: {issuer}. Expected one of: {expected}.",
            )

        scopes = set((claims.get("scp") or "").split())
        required_scopes = self._settings.required_scopes
        if required_scopes and not required_scopes.issubset(scopes):
            missing = ", ".join(sorted(required_scopes - scopes))
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required scope(s): {missing}",
            )

        oid = claims.get("oid") or claims.get("sub")
        if not oid:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User object id is missing from the token.",
            )

        return AuthenticatedUser(
            oid=oid,
            name=claims.get("name") or claims.get("preferred_username") or "Unknown User",
            email=claims.get("preferred_username"),
            scopes=scopes,
            raw_claims=claims,
        )


@lru_cache
def _get_token_verifier_cached() -> EntraTokenVerifier:
    settings = get_settings()
    return EntraTokenVerifier(settings)


def get_token_verifier() -> EntraTokenVerifier:
    return _get_token_verifier_cached()


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer_scheme)],
    verifier: Annotated[EntraTokenVerifier, Depends(get_token_verifier)],
) -> AuthenticatedUser:
    return verifier.verify(credentials.credentials)
