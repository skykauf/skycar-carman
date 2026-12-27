# Security model

Home-server upload is a private archive path. The server may be reachable only on a home LAN or a Tailscale-style overlay. It does not need a public DNS name or a port forwarded to the internet.

This repository is public. It documents the protocol. It never holds the secrets that make the protocol work.

## Transport

All ingest traffic uses TLS 1.3. TLS 1.2 is refused. Plain HTTP is refused, including on the LAN.

The phone trusts the server in one of these ways, chosen at pairing:

| Path | Server identity | Phone check |
| --- | --- | --- |
| Home LAN | Owner-operated certificate, or a certificate from a public CA for a name that resolves only on the LAN | Pin the server public key recorded at pairing. A later key change requires a new pairing. |
| Tailscale or similar overlay | Overlay HTTPS name, for example a `*.ts.net` name | TLS to that name, plus the pin recorded at pairing. The overlay authenticates the peer before the request is sent. |
| Cloud destination | The provider's public certificate | System trust is enough for the provider. Clip bytes are already ciphertext, so the provider stores opaque objects. |

The phone does not fall back to HTTP if TLS fails. A failed pin aborts the upload and leaves the local file in place.

ATS stays enabled. There is no arbitrary-loads exception.

## Device authentication

Pairing happens only on the trusted path, in the foreground.

1. The server shows a one-time pairing code on its local console. The code expires in ten minutes and works once.
2. The phone creates a P-256 signing key. On a Secure Enclave device the private key stays in the enclave. The public key is what the server stores.
3. The phone sends the pairing code, `device_id`, and public key over TLS.
4. The server binds that public key to the device and returns a device id confirmation. It does not return a long-lived bearer secret as the only credential.
5. Later requests carry a short-lived access token issued after the phone signs a challenge, plus a request signature from the device key.

The access token lives in the Keychain with `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`. It is not written to trip files, logs, or iCloud Keychain sync unless the owner explicitly enables a recovery export, which this design does not include.

Unpair, or a lost phone, revokes the device public key on the server. Revocation rejects new tokens immediately.

Admin actions use a separate local admin credential. That credential is not the device key and is not shipped in the app.

## Encryption in transit

TLS protects the connection. Clip, track, and manifest bodies are also encrypted before they enter the TLS session:

- Each object gets a random 256-bit content key.
- The object is sealed with AES-256-GCM. The nonce is unique per object. The object id and destination id are authenticated data.
- The content key is wrapped to the archive key.
- The upload carries ciphertext, the wrapped content key, the nonce, and the GCM tag.

A TLS terminator, a cloud provider, or a mistaken proxy therefore sees ciphertext. The home server stores that ciphertext. It does not need the archive key to accept an upload.

SHA-256 in the manifest is the hash of the ciphertext object, so the server can verify what it stored without decrypting.

## Encryption at rest

| Place | What is protected | How |
| --- | --- | --- |
| Phone | Clips, tracks, wrapped keys | iOS Data Protection, plus AES-256-GCM under the archive key. Files use `completeUntilFirstUserAuthentication` so a background upload can read them after the first unlock following boot. |
| Home server disk | Stored objects and the index | Objects remain client-sealed. The server also encrypts its data volume, or the object directory, with a server storage key held by the host OS keystore or a root-only key file. |
| Cloud destination | Objects in the bucket or drive | Same client-sealed ciphertext. Provider-side encryption is extra, not the control Skycar relies on. |

The archive key is created on the phone at setup and stored in the Keychain. The owner is shown a recovery phrase once. The phrase is the only way to decrypt the archive on a new phone. The phrase is not stored on the server and not stored in this repo.

The server storage key protects a stolen disk if someone copies files the server already holds. It does not replace client sealing. Playback on a computer requires the recovery phrase or a paired phone that can unwrap keys.

## Key handling

- Device signing key: Secure Enclave when available, otherwise Keychain. Never exported.
- Access token: Keychain, rotated, revoked with the device.
- Archive key: Keychain on the phone. Recovery phrase shown once to the owner.
- Content keys: random per object, stored only wrapped.
- Server storage key: created at install on the server host. File mode `0600`, owned by the service user.
- Server TLS private key: created at install on the server host. Same file mode.
- Pairing code: memory or a local admin page, never a file in the repo.
- Cloud provider credentials: Keychain on the phone if the phone uploads directly, or a root-only file on the home server if the server replicates. See [storage.md](storage.md).

Key rotation: a new archive key can be created, and new objects use it. Old objects keep their wrapped keys until the owner rewraps them with a paired phone. Compromised device: revoke the device key, then rotate the archive key if the phone itself is untrusted.

## Replay protection

Every authenticated request includes:

- `X-Skycar-Timestamp`: UTC seconds
- `X-Skycar-Nonce`: 128-bit random value
- `X-Skycar-Signature`: device signature over method, path, timestamp, nonce, and body hash

The server rejects a timestamp more than five minutes from its clock, and rejects a nonce it has already seen for that device inside a ten-minute window. Upload completion is idempotent on object id plus ciphertext hash, so a retry of the same completed object returns the existing receipt instead of storing a second copy. A replay with a different body hash is rejected.

Pairing codes are single use. Challenge nonces for token issue are single use.

## Upload when the server is not on the public internet

The home server listens on the LAN, on the overlay, or on both. It does not listen on a public interface.

1. The phone finishes a trip and keeps the queue locally.
2. Sync starts only when the configured private endpoint answers `GET /v1/health` over TLS and the pin matches.
3. On home Wi-Fi, that endpoint is the LAN name or address the owner entered at pairing.
4. Away from home, the same server can still be reached if the phone is on the owner's overlay and the owner enabled that path. Overlay traffic is private to that overlay. It is not an open internet ingest port.
5. If neither path answers, nothing is uploaded to the home server. Files stay on the phone.
6. A cloud destination is separate. It can succeed on ordinary internet Wi-Fi even when the home server is unreachable. Cellular upload stays off unless the owner turns it on for that destination.

The health probe sends no device key, no token, and no footage. A lookalike health response cannot pull files: upload still requires the device signature, the pin, and TLS.

Local Network permission is requested in the foreground before the first LAN probe. Overlay and cloud hosts are not LAN addresses; they still follow the cellular policy for that destination.

## What the public repository must never contain

- Device private keys, access tokens, pairing codes, admin passwords, recovery phrases
- Archive keys, content keys, server storage keys, TLS private keys, certificate files
- Cloud access keys, OAuth client secrets, refresh tokens, bucket credentials
- Real home hostnames, LAN addresses, overlay node keys, Wi-Fi passwords
- Captured clips, tracks, or server databases

Placeholders such as `https://skycar.home.arpa` are allowed. Real values belong in the phone Keychain, the server host, or a gitignored local config.

## Phone library boundary

Recordings are written only inside the app container. The security model depends on that, because a file copied into the system photo library is outside Skycar's delete and encryption rules. The capture and delete rules are in [storage.md](storage.md).
