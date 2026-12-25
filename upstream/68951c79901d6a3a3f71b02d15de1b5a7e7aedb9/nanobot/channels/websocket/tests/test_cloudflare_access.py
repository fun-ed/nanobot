from datetime import datetime, timedelta, timezone

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from nanobot.channels.websocket.runtime import WebSocketConfig
from nanobot.webui import cloudflare_access
from nanobot.webui.http_utils import trusted_proxy_peer


def test_cloudflare_access_requires_valid_application_jwt(monkeypatch):
    config = WebSocketConfig.model_validate({
        "trustedProxyAuth": {
            "trustedPeerCidrs": ["127.0.0.1/32"],
            "assertionHeader": "Cf-Access-Jwt-Assertion",
            "cloudflareAccess": {
                "teamName": "fixture",
                "audience": "nanobot-app",
                "hostname": "nanobot.example.com",
            },
        },
    })
    issuer = "https://fixture.cloudflareaccess.com"
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = jwt.PyJWK.from_dict({
        **jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True),
        "alg": "RS256",
        "kid": "fixture-key",
    })
    monkeypatch.setattr(cloudflare_access, "_signing_keys", lambda *_: (jwk,))
    now = datetime.now(timezone.utc)
    claims = {"iss": issuer, "aud": ["nanobot-app"], "exp": now + timedelta(minutes=5)}

    def issue(changes=None, signing_key=key):
        return jwt.encode({**claims, **(changes or {})}, signing_key, algorithm="RS256", headers={"kid": "fixture-key"})

    def authorize(token, host="nanobot.example.com", ip="127.0.0.1"):
        return trusted_proxy_peer((ip, 12345), {"Host": host, "Cf-Access-Jwt-Assertion": token}, config)

    valid = issue()
    assert authorize(valid)
    assert not authorize(valid, host="localhost:18765")
    assert not authorize(valid, ip="192.0.2.5")
    assert not authorize("invalid")
    assert not authorize(issue({"aud": ["other-app"]}))
    assert not authorize(issue({"iss": "https://other.cloudflareaccess.com"}))
    assert not authorize(issue({"exp": now - timedelta(seconds=1)}))
    wrong_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert not authorize(issue(signing_key=wrong_key))
