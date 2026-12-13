"""Passkeys (WebAuthn): just enough to register a phone's passkey and check its signatures.

A passkey lives in the phone's secure hardware. Registering it gives this computer a public
key; each later check is a signature over a fresh random challenge, made only after the
fingerprint or face check on the phone. Nothing secret is ever sent.

What is checked, for both registration and sign-in:
  * clientDataJSON: the type (webauthn.create / webauthn.get), the challenge we issued,
    the page's origin (exactly the secure address of this computer), not cross-origin
  * authenticatorData: the hash of our relying-party id (the host name), the user-present
    flag, the user-verified flag when asked for, and the sign counter (it must go up when
    the phone keeps one; a counter that goes back means a copied key and is refused)
  * the signature, with the public key saved at registration (ES256 on P-256, EdDSA on
    Ed25519, or RS256)

Attestation (proof of which make of phone made the key) is not checked: we ask the browser for
"none", and accept whatever statement comes back without relying on it.

Passkeys only work on a secure page: https with a real name (the secure tunnel, or a
certificate the user set up). On plain http over the home Wi-Fi the phone uses its paired device
key plus a 6-digit authenticator code instead.

Licensed under the Apache License, Version 2.0.
"""
import base64
import hashlib
import hmac
import json
import struct

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa

ES256, EDDSA, RS256 = -7, -8, -257
ALGS = (ES256, EDDSA, RS256)

FLAG_UP, FLAG_UV, FLAG_AT, FLAG_ED = 0x01, 0x04, 0x40, 0x80


class WebAuthnError(Exception):
    """A registration or sign-in that must be refused. The message is plain words for logs."""


def b64u(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def unb64u(s):
    if isinstance(s, (bytes, bytearray)):
        s = s.decode()
    s = str(s).strip()
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


# ---------------------------------------------------------------- a small CBOR (RFC 8949) reader and writer
class _Reader:
    def __init__(self, data):
        self.d = bytes(data)
        self.i = 0

    def take(self, n):
        if n < 0 or self.i + n > len(self.d):
            raise WebAuthnError("CBOR data ends too early")
        b = self.d[self.i:self.i + n]
        self.i += n
        return b

    def arg(self, info):
        if info < 24:
            return info
        if info == 24:
            return self.take(1)[0]
        if info == 25:
            return struct.unpack(">H", self.take(2))[0]
        if info == 26:
            return struct.unpack(">I", self.take(4))[0]
        if info == 27:
            return struct.unpack(">Q", self.take(8))[0]
        raise WebAuthnError("CBOR length form not supported")

    def item(self, depth=0):
        if depth > 16:
            raise WebAuthnError("CBOR nested too deep")
        ib = self.take(1)[0]
        major, info = ib >> 5, ib & 0x1F
        if major == 7:
            if info == 20:
                return False
            if info == 21:
                return True
            if info in (22, 23):
                return None
            if info == 25:
                return _half(struct.unpack(">H", self.take(2))[0])
            if info == 26:
                return struct.unpack(">f", self.take(4))[0]
            if info == 27:
                return struct.unpack(">d", self.take(8))[0]
            if info < 24:
                return None
            raise WebAuthnError("CBOR simple value not supported")
        if info == 31:
            raise WebAuthnError("CBOR indefinite length not supported")
        n = self.arg(info)
        if major == 0:
            return n
        if major == 1:
            return -1 - n
        if major == 2:
            return self.take(n)
        if major == 3:
            return self.take(n).decode("utf-8")
        if major == 4:
            if n > 10000:
                raise WebAuthnError("CBOR array too long")
            return [self.item(depth + 1) for _ in range(n)]
        if major == 5:
            if n > 10000:
                raise WebAuthnError("CBOR map too long")
            out = {}
            for _ in range(n):
                k = self.item(depth + 1)
                if isinstance(k, (list, dict)):
                    raise WebAuthnError("CBOR map key not supported")
                out[k] = self.item(depth + 1)
            return out
        if major == 6:
            return self.item(depth + 1)      # tags: the tagged value is enough here
        raise WebAuthnError("CBOR item not supported")


def _half(h):
    s, e, f = (h >> 15) & 1, (h >> 10) & 0x1F, h & 0x3FF
    if e == 0:
        v = f * 2 ** -24
    elif e == 31:
        v = float("inf") if f == 0 else float("nan")
    else:
        v = (1 + f / 1024) * 2 ** (e - 15)
    return -v if s else v


def cbor_decode(data, allow_rest=False):
    """Decode one CBOR item. With allow_rest=True returns (item, bytes used)."""
    r = _Reader(data)
    v = r.item()
    if allow_rest:
        return v, r.i
    if r.i != len(r.d):
        raise WebAuthnError("CBOR data has extra bytes")
    return v


def _head(major, n):
    if n < 24:
        return bytes([(major << 5) | n])
    if n < 256:
        return bytes([(major << 5) | 24, n])
    if n < 65536:
        return bytes([(major << 5) | 25]) + struct.pack(">H", n)
    if n < 2 ** 32:
        return bytes([(major << 5) | 26]) + struct.pack(">I", n)
    return bytes([(major << 5) | 27]) + struct.pack(">Q", n)


def cbor_encode(v):
    """Encode ints, bytes, text, lists, dicts, bool and None (used by the tests and for storage)."""
    if v is True:
        return b"\xf5"
    if v is False:
        return b"\xf4"
    if v is None:
        return b"\xf6"
    if isinstance(v, int):
        return _head(0, v) if v >= 0 else _head(1, -1 - v)
    if isinstance(v, (bytes, bytearray)):
        return _head(2, len(v)) + bytes(v)
    if isinstance(v, str):
        b = v.encode()
        return _head(3, len(b)) + b
    if isinstance(v, (list, tuple)):
        return _head(4, len(v)) + b"".join(cbor_encode(x) for x in v)
    if isinstance(v, dict):
        return _head(5, len(v)) + b"".join(cbor_encode(k) + cbor_encode(x) for k, x in v.items())
    raise TypeError("cannot encode " + type(v).__name__)


# ---------------------------------------------------------------- COSE keys
def cose_to_key(cose):
    """A COSE public key (dict) -> (alg, a JSON-safe dict to store)."""
    if not isinstance(cose, dict):
        raise WebAuthnError("public key is not a COSE map")
    kty, alg = cose.get(1), cose.get(3)
    if kty == 2 and alg == ES256:
        x, y = cose.get(-2), cose.get(-3)
        if cose.get(-1) != 1 or not isinstance(x, bytes) or not isinstance(y, bytes) or len(x) != 32 or len(y) != 32:
            raise WebAuthnError("only P-256 keys are supported for ES256")
        ec.EllipticCurvePublicNumbers(int.from_bytes(x, "big"), int.from_bytes(y, "big"), ec.SECP256R1()).public_key()
        return ES256, {"kty": "EC2", "alg": ES256, "x": b64u(x), "y": b64u(y)}
    if kty == 1 and alg == EDDSA:
        x = cose.get(-2)
        if cose.get(-1) != 6 or not isinstance(x, bytes) or len(x) != 32:
            raise WebAuthnError("only Ed25519 keys are supported for EdDSA")
        ed25519.Ed25519PublicKey.from_public_bytes(x)
        return EDDSA, {"kty": "OKP", "alg": EDDSA, "x": b64u(x)}
    if kty == 3 and alg == RS256:
        n, e = cose.get(-1), cose.get(-2)
        if not isinstance(n, bytes) or not isinstance(e, bytes) or len(n) < 256:
            raise WebAuthnError("RSA key too short")
        rsa.RSAPublicNumbers(int.from_bytes(e, "big"), int.from_bytes(n, "big")).public_key()
        return RS256, {"kty": "RSA", "alg": RS256, "n": b64u(n), "e": b64u(e)}
    raise WebAuthnError("this kind of passkey is not supported (use ES256, EdDSA or RS256)")


def _verify_sig(key, sig, data):
    alg = key.get("alg")
    try:
        if alg == ES256:
            pk = ec.EllipticCurvePublicNumbers(int.from_bytes(unb64u(key["x"]), "big"),
                                               int.from_bytes(unb64u(key["y"]), "big"), ec.SECP256R1()).public_key()
            pk.verify(sig, data, ec.ECDSA(hashes.SHA256()))
        elif alg == EDDSA:
            ed25519.Ed25519PublicKey.from_public_bytes(unb64u(key["x"])).verify(sig, data)
        elif alg == RS256:
            pk = rsa.RSAPublicNumbers(int.from_bytes(unb64u(key["e"]), "big"), int.from_bytes(unb64u(key["n"]), "big")).public_key()
            pk.verify(sig, data, padding.PKCS1v15(), hashes.SHA256())
        else:
            raise WebAuthnError("unknown key type")
    except (InvalidSignature, ValueError, KeyError, TypeError) as e:
        raise WebAuthnError("the signature does not match") from e


# ---------------------------------------------------------------- parts
def parse_client_data(raw, want_type, challenge, origin):
    try:
        cd = json.loads(bytes(raw).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise WebAuthnError("clientDataJSON is not JSON") from e
    if not isinstance(cd, dict):
        raise WebAuthnError("clientDataJSON is not an object")
    if cd.get("type") != want_type:
        raise WebAuthnError("wrong ceremony type")
    try:
        got = unb64u(cd.get("challenge") or "")
    except (ValueError, TypeError) as e:
        raise WebAuthnError("challenge is not base64url") from e
    if not challenge or not hmac.compare_digest(got, bytes(challenge)):
        raise WebAuthnError("the challenge does not match")
    if cd.get("origin") != origin:
        raise WebAuthnError("the page address (origin) does not match")
    if cd.get("crossOrigin") is True:
        raise WebAuthnError("cross-origin use is refused")
    return cd


def parse_auth_data(ad):
    ad = bytes(ad)
    if len(ad) < 37:
        raise WebAuthnError("authenticatorData too short")
    out = {"rp_id_hash": ad[:32], "flags": ad[32], "sign_count": struct.unpack(">I", ad[33:37])[0]}
    rest = ad[37:]
    if out["flags"] & FLAG_AT:
        if len(rest) < 18:
            raise WebAuthnError("attested credential data too short")
        out["aaguid"] = rest[:16]
        n = struct.unpack(">H", rest[16:18])[0]
        if n < 16 or n > 1023 or len(rest) < 18 + n:
            raise WebAuthnError("credential id length is wrong")
        out["cred_id"] = rest[18:18 + n]
        cose, used = cbor_decode(rest[18 + n:], allow_rest=True)
        out["cose"] = cose
        rest = rest[18 + n + used:]
    if out["flags"] & FLAG_ED:
        _ext, used = cbor_decode(rest, allow_rest=True)
        rest = rest[used:]
    if rest:
        raise WebAuthnError("authenticatorData has extra bytes")
    return out


def _check_flags(a, rp_id, require_uv):
    if not hmac.compare_digest(a["rp_id_hash"], hashlib.sha256(rp_id.encode()).digest()):
        raise WebAuthnError("the passkey is for another site (rpId)")
    if not a["flags"] & FLAG_UP:
        raise WebAuthnError("nobody was present at the phone (user-present flag missing)")
    if require_uv and not a["flags"] & FLAG_UV:
        raise WebAuthnError("the fingerprint or face check was not done (user-verified flag missing)")


# ---------------------------------------------------------------- ceremonies
def verify_registration(client_data_json, attestation_object, challenge, origin, rp_id, require_uv=True):
    """Check a new passkey. Returns {"cred_id": b64u, "key": {...}, "alg", "sign_count", "aaguid"}."""
    parse_client_data(client_data_json, "webauthn.create", challenge, origin)
    att = cbor_decode(attestation_object)
    if not isinstance(att, dict) or not isinstance(att.get("authData"), bytes):
        raise WebAuthnError("attestationObject has no authData")
    if not isinstance(att.get("fmt"), str):
        raise WebAuthnError("attestationObject has no format")
    a = parse_auth_data(att["authData"])
    _check_flags(a, rp_id, require_uv)
    if "cred_id" not in a:
        raise WebAuthnError("no new credential in the registration")
    alg, key = cose_to_key(a["cose"])
    return {"cred_id": b64u(a["cred_id"]), "key": key, "alg": alg, "sign_count": a["sign_count"],
            "aaguid": a["aaguid"].hex(), "fmt": att["fmt"]}


def verify_assertion(cred, client_data_json, authenticator_data, signature, challenge, origin, rp_id, require_uv=True):
    """Check a sign-in signature from a saved passkey (cred: what verify_registration returned,
    with its latest sign_count). Returns the new sign count to save."""
    parse_client_data(client_data_json, "webauthn.get", challenge, origin)
    a = parse_auth_data(authenticator_data)
    _check_flags(a, rp_id, require_uv)
    _verify_sig(cred["key"], bytes(signature), bytes(authenticator_data) + hashlib.sha256(bytes(client_data_json)).digest())
    old, new = int(cred.get("sign_count") or 0), a["sign_count"]
    if (old or new) and new <= old:
        raise WebAuthnError("the sign counter went back: this passkey may have been copied")
    return new


def creation_options(rp_id, rp_name, user_id, user_name, challenge, exclude=()):
    """publicKey options for navigator.credentials.create (binary parts as base64url text)."""
    return {"rp": {"id": rp_id, "name": rp_name},
            "user": {"id": b64u(user_id), "name": user_name, "displayName": user_name},
            "challenge": b64u(challenge),
            "pubKeyCredParams": [{"type": "public-key", "alg": a} for a in ALGS],
            "timeout": 120000, "attestation": "none",
            "authenticatorSelection": {"userVerification": "required", "residentKey": "preferred"},
            "excludeCredentials": [{"type": "public-key", "id": c} for c in exclude]}


def request_options(rp_id, challenge, allow=()):
    """publicKey options for navigator.credentials.get."""
    return {"rpId": rp_id, "challenge": b64u(challenge), "timeout": 120000, "userVerification": "required",
            "allowCredentials": [{"type": "public-key", "id": c} for c in allow]}
