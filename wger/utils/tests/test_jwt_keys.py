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
from base64 import urlsafe_b64decode

# Django
from django.test import SimpleTestCase

# Third Party
import jwt
from jwt.algorithms import RSAAlgorithm

# wger
from wger.utils.jwt_keys import generate_jwt_keys


def decode(b64_jwk: str) -> dict:
    return json.loads(urlsafe_b64decode(b64_jwk))


class GenerateJwtKeysTestCase(SimpleTestCase):
    """
    Tests generating the JWT signing keys
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.private_key, cls.public_key = generate_jwt_keys('test-kid', 1024)

    def test_key_metadata(self):
        """Both keys carry the key ID, RS256 and the requested size"""
        for key in (self.private_key, self.public_key):
            jwk = decode(key)
            self.assertEqual(jwk['kid'], 'test-kid')
            self.assertEqual(jwk['alg'], 'RS256')
            self.assertEqual(RSAAlgorithm.from_jwk(jwk).key_size, 1024)

    def test_public_key_has_no_private_parts(self):
        """The public key only has the public components of the private one"""
        private, public = decode(self.private_key), decode(self.public_key)

        self.assertEqual(set(public), {'kty', 'n', 'e', 'alg', 'kid'})
        self.assertEqual(public['n'], private['n'])
        self.assertIn('d', private)

    def test_public_key_verifies_signature(self):
        """A token signed with the private key is verified with the public key"""
        token = jwt.encode(
            {'sub': '1'},
            RSAAlgorithm.from_jwk(decode(self.private_key)),
            algorithm='RS256',
        )

        payload = jwt.decode(
            token,
            RSAAlgorithm.from_jwk(decode(self.public_key)),
            algorithms=['RS256'],
        )
        self.assertEqual(payload, {'sub': '1'})
