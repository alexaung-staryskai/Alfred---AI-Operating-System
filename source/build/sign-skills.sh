#!/bin/bash
# Sign the OS skills at build time: skills/MANIFEST lists "sha256 name" for each SKILL.md,
# MANIFEST.sig is its ed25519 signature, keys/trusted/agent-os.pem the public key shipped in the ISO.
# The private key stays on the build machine (AIOS_SIGN_KEY, default ~/aios/keys/agent-os.key) and never goes in the ISO.
set -eu
# Two builds (amd64 and arm64) can run at once and both write MANIFEST: take turns.
exec 9>/tmp/aios-sign-skills.lock; flock 9
SRC="$(cd "$(dirname "$0")/.." && pwd)"
KEY="${AIOS_SIGN_KEY:-/home/user/aios/keys/agent-os.key}"
[ -f "$KEY" ] || { mkdir -p "$(dirname "$KEY")"; openssl genpkey -algorithm ed25519 -out "$KEY"; chmod 600 "$KEY"; }
mkdir -p "$SRC/keys/trusted"
openssl pkey -in "$KEY" -pubout -out "$SRC/keys/trusted/agent-os.pem"
cd "$SRC/skills"
: > MANIFEST
for d in */; do d="${d%/}"; [ -f "$d/SKILL.md" ] && echo "$(sha256sum "$d/SKILL.md" | cut -d' ' -f1) $d/SKILL.md" >> MANIFEST; done
openssl pkeyutl -sign -inkey "$KEY" -rawin -in MANIFEST -out MANIFEST.sig
openssl pkeyutl -verify -pubin -inkey "$SRC/keys/trusted/agent-os.pem" -rawin -in MANIFEST -sigfile MANIFEST.sig
echo "signed $(wc -l < MANIFEST) skills"
