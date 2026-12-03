# This file is part of wger Workout Manager.
#
# wger Workout Manager is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# wger Workout Manager is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License

# Standard Library
import json
from base64 import urlsafe_b64encode

# Third Party
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm


def _b64_jwk(jwk: dict) -> str:
    return urlsafe_b64encode(json.dumps(jwk).encode()).decode()


def generate_jwt_keys(kid: str, key_size: int) -> tuple[str, str]:
    """
    Generate a fresh RS256 keypair for JWT signing

    Returns the private and the public key as base64-wrapped JWKs, the format
    JWT_PRIVATE_KEY and JWT_PUBLIC_KEY expect.
    """
    rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=key_size)
    priv_jwk = json.loads(RSAAlgorithm.to_jwk(rsa_key))
    priv_jwk['alg'] = 'RS256'
    priv_jwk['kid'] = kid

    # Public JWK keeps only the public components.
    pub_jwk = {k: priv_jwk[k] for k in ('kty', 'n', 'e', 'alg', 'kid')}

    return _b64_jwk(priv_jwk), _b64_jwk(pub_jwk)
