# Sealed object format

This is the on-disk envelope the analysis suite opens. It matches the security model: a random content key, AES-256-GCM, a unique nonce, and the object id plus destination id as authenticated data. The home server can store these bytes without the archive key.

All integers are big-endian.

| Offset | Size | Field |
| --- | --- | --- |
| 0 | 4 | Magic `SKYC` |
| 4 | 1 | Version `1` |
| 5 | 16 | Object id, UUID bytes |
| 21 | 16 | Destination id, UUID bytes. All zero if the object was sealed before a destination was chosen. |
| 37 | 12 | GCM nonce for the object body |
| 49 | 2 | Length of the wrapped content key |
| 51 | varies | Wrapped content key |
| after | rest | Ciphertext and 16-byte GCM tag |

The content key is 32 random bytes. It is wrapped with AES-256-GCM under the archive key. The wrap blob is `nonce (12) || ciphertext || tag`, and the wrap authenticates the object id.

The object body authenticates `object id || destination id`.

SHA-256 in the trip manifest remains the hash of these sealed bytes, so a destination can verify storage without decrypting.

The archive key, recovery phrase, and unwrapped content keys do not belong in this repository.
