# Sealed object format

The phone writes this envelope. Analysis opens it only on the owner's machine, with the archive key. The home server can store the bytes without that key.

## Phone envelope `SKY1`

| Field | Size |
| --- | --- |
| Magic `SKY1` | 4 |
| Object id | 16 UUID bytes |
| Object nonce | 12 |
| Wrap nonce | 12 |
| Wrapped content key | 32 ciphertext + 16 tag |
| Object body | ciphertext + 16 tag |

The content key is 32 random bytes. Both AES-256-GCM operations authenticate the object id. The manifest SHA-256 is the hash of this client-sealed blob.

## Home-server wrap `SKYS`

The ingest server stores `SKYS || nonce (12) || AES-256-GCM(storage key, client blob)`, authenticating the magic `SKYS`. Analysis of a server archive needs that local storage key as well as the archive key. The storage key stays on the server host and is not committed.

The archive key, recovery phrase, storage key, and unwrapped content keys do not belong in this repository.
