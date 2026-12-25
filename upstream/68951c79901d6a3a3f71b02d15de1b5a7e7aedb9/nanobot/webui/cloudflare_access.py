"""Validate Cloudflare Access application JWTs at the WebUI origin."""

from functools import lru_cache
from time import monotonic

import jwt


@lru_cache(maxsize=16)
def _signing_keys(issuer: str, refresh_interval: int) -> tuple[jwt.PyJWK, ...]:
    # Cache empty results as well, so a key-service outage cannot trigger a fetch per request.
    try:
        client = jwt.PyJWKClient(f"{issuer}/cdn-cgi/access/certs", timeout=2)
        return tuple(client.get_signing_keys())
    except (jwt.PyJWTError, OSError, ValueError, TypeError):
        return ()


def valid_access_token(token: str, team_name: str, audience: str) -> bool:
    issuer = f"https://{team_name}.cloudflareaccess.com"
    try:
        header = jwt.get_unverified_header(token)
        key_id = header.get("kid")
        if header.get("alg") != "RS256" or not isinstance(key_id, str) or not key_id:
            return False
        # An unknown key ID does not force a network request from untrusted input.
        keys = _signing_keys(issuer, int(monotonic() // 60))
        key = next((key for key in keys if key.key_id == key_id and key.algorithm_name == "RS256"), None)
        if key is None:
            return False
        jwt.decode(
            token,
            key.key,
            algorithms=["RS256"],
            issuer=issuer,
            audience=audience,
            options={"require": ["iss", "aud", "exp"]},
        )
    except (jwt.PyJWTError, ValueError, TypeError):
        return False
    return True
