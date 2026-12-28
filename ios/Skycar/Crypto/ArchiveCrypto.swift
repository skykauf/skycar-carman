import CryptoKit
import Foundation
import Security

enum ArchiveCrypto {
    static let archiveAccount = "archive-key"
    static let deviceAccount = "device-id"
    static let tokenAccount = "access-token"
    static let pinAccount = "tls-pin"
    static let cloudAccount = "cloud-credentials"

    static func deviceId() -> UUID {
        if let data = KeychainStore.get(account: deviceAccount), let id = UUID(uuidString: String(decoding: data, as: UTF8.self)) {
            return id
        }
        let id = UUID()
        try? KeychainStore.set(Data(id.uuidString.utf8), account: deviceAccount)
        return id
    }

    static func archiveKey() throws -> SymmetricKey {
        if let data = KeychainStore.get(account: archiveAccount) {
            return SymmetricKey(data: data)
        }
        let key = SymmetricKey(size: .bits256)
        let data = key.withUnsafeBytes { Data($0) }
        try KeychainStore.set(data, account: archiveAccount)
        return key
    }

    static func recoveryPhrase(for key: SymmetricKey) -> String {
        let data = key.withUnsafeBytes { Data($0) }
        return RecoveryPhrase.encode(data)
    }

    static func restoreArchiveKey(phrase: String) throws {
        let data = try RecoveryPhrase.decode(phrase)
        try KeychainStore.set(data, account: archiveAccount)
    }

    static func seal(plaintext: Data, objectId: UUID, archiveKey: SymmetricKey) throws -> (blob: Data, wrapped: String, sha256: String) {
        let content = SymmetricKey(size: .bits256)
        let nonce = AES.GCM.Nonce()
        let aad = uuidData(objectId)
        let sealed = try AES.GCM.seal(plaintext, using: content, nonce: nonce, authenticating: aad)
        let wrapNonce = AES.GCM.Nonce()
        let contentData = content.withUnsafeBytes { Data($0) }
        let wrapped = try AES.GCM.seal(contentData, using: archiveKey, nonce: wrapNonce, authenticating: aad)
        var blob = Data("SKY1".utf8)
        blob.append(aad)
        blob.append(contentsOf: nonce)
        blob.append(contentsOf: wrapNonce)
        blob.append(wrapped.ciphertext)
        blob.append(wrapped.tag)
        blob.append(sealed.ciphertext)
        blob.append(sealed.tag)
        let digest = SHA256.hash(data: blob).map { String(format: "%02x", $0) }.joined()
        return (blob, wrapped.combined!.base64EncodedString(), digest)
    }

    static func open(blob: Data, archiveKey: SymmetricKey) throws -> Data {
        guard blob.count > 4 + 16 + 12 + 12 + 32 + 16 + 16, blob.prefix(4) == Data("SKY1".utf8) else {
            throw CryptoError.badBlob
        }
        var offset = 4
        let aad = blob.subdata(in: offset..<(offset + 16)); offset += 16
        let nonceData = blob.subdata(in: offset..<(offset + 12)); offset += 12
        let wrapNonceData = blob.subdata(in: offset..<(offset + 12)); offset += 12
        let wrappedCipher = blob.subdata(in: offset..<(offset + 32)); offset += 32
        let wrappedTag = blob.subdata(in: offset..<(offset + 16)); offset += 16
        let tag = blob.suffix(16)
        let ciphertext = blob.subdata(in: offset..<(blob.count - 16))
        let wrapBox = try AES.GCM.SealedBox(nonce: AES.GCM.Nonce(data: wrapNonceData), ciphertext: wrappedCipher, tag: wrappedTag)
        let contentData = try AES.GCM.open(wrapBox, using: archiveKey, authenticating: aad)
        let box = try AES.GCM.SealedBox(nonce: AES.GCM.Nonce(data: nonceData), ciphertext: ciphertext, tag: tag)
        return try AES.GCM.open(box, using: SymmetricKey(data: contentData), authenticating: aad)
    }

    static func uuidData(_ id: UUID) -> Data {
        withUnsafeBytes(of: id.uuid) { Data($0) }
    }

    enum CryptoError: Error { case badBlob, badPhrase, missingPublicKey }
}

enum RecoveryPhrase {
    static func encode(_ entropy: Data) -> String {
        precondition(entropy.count == 32)
        var bits = entropy.flatMap { byte in (0..<8).map { (byte >> (7 - $0)) & 1 } }
        let hash = SHA256.hash(data: entropy)
        let checksum = Array(hash)[0]
        bits.append(contentsOf: (0..<8).map { (checksum >> (7 - $0)) & 1 })
        var words: [String] = []
        for i in 0..<24 {
            var idx = 0
            for b in 0..<11 { idx = (idx << 1) | Int(bits[i * 11 + b]) }
            words.append(BIP39Words.english[idx])
        }
        return words.joined(separator: " ")
    }

    static func decode(_ phrase: String) throws -> Data {
        let words = phrase.lowercased().split(separator: " ").map(String.init)
        guard words.count == 24 else { throw ArchiveCrypto.CryptoError.badPhrase }
        var bits: [UInt8] = []
        for word in words {
            guard let idx = BIP39Words.english.firstIndex(of: word) else { throw ArchiveCrypto.CryptoError.badPhrase }
            for b in (0..<11).reversed() { bits.append(UInt8((idx >> b) & 1)) }
        }
        var entropy = Data(count: 32)
        for i in 0..<32 {
            var value: UInt8 = 0
            for b in 0..<8 { value = (value << 1) | bits[i * 8 + b] }
            entropy[i] = value
        }
        let hash = SHA256.hash(data: entropy)
        let checksumBits = (0..<8).map { (Array(hash)[0] >> (7 - $0)) & 1 }
        let given = Array(bits[256..<264])
        guard checksumBits.elementsEqual(given) else { throw ArchiveCrypto.CryptoError.badPhrase }
        return entropy
    }
}

final class DeviceSigner {
    private let tag = "app.skycar.device-sign".data(using: .utf8)!

    func publicKeyPayload() throws -> String {
        let key = try loadOrCreate()
        guard let publicKey = SecKeyCopyPublicKey(key) else {
            throw ArchiveCrypto.CryptoError.missingPublicKey
        }
        var error: Unmanaged<CFError>?
        guard let data = SecKeyCopyExternalRepresentation(publicKey, &error) as Data? else {
            throw error!.takeRetainedValue()
        }
        return data.base64EncodedString()
    }

    func sign(_ message: Data) throws -> String {
        let key = try loadOrCreate()
        var error: Unmanaged<CFError>?
        guard let sig = SecKeyCreateSignature(key, .ecdsaSignatureMessageX962SHA256, message as CFData, &error) as Data? else {
            throw error!.takeRetainedValue()
        }
        return sig.base64EncodedString()
    }

    private func loadOrCreate() throws -> SecKey {
        if let existing = load() { return existing }
        var error: Unmanaged<CFError>?
        var privateAttrs: [String: Any] = [
            kSecAttrIsPermanent as String: true,
            kSecAttrApplicationTag as String: tag,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        ]
        var attrs: [String: Any] = [
            kSecAttrKeyType as String: kSecAttrKeyTypeECSECPrimeRandom,
            kSecAttrKeySizeInBits as String: 256,
            kSecPrivateKeyAttrs as String: privateAttrs
        ]
        if SecureEnclave.isAvailable {
            attrs[kSecAttrTokenID as String] = kSecAttrTokenIDSecureEnclave
            privateAttrs[kSecAttrAccessControl as String] = SecAccessControlCreateWithFlags(
                nil,
                kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
                [.privateKeyUsage],
                nil
            ) as Any
            attrs[kSecPrivateKeyAttrs as String] = privateAttrs
        }
        guard let key = SecKeyCreateRandomKey(attrs as CFDictionary, &error) else {
            throw error!.takeRetainedValue()
        }
        return key
    }

    private func load() -> SecKey? {
        let query: [String: Any] = [
            kSecClass as String: kSecClassKey,
            kSecAttrApplicationTag as String: tag,
            kSecAttrKeyType as String: kSecAttrKeyTypeECSECPrimeRandom,
            kSecReturnRef as String: true
        ]
        var item: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &item)
        guard status == errSecSuccess else { return nil }
        return (item as! SecKey)
    }
}

enum SecureEnclave {
    static var isAvailable: Bool {
        #if targetEnvironment(simulator)
        return false
        #else
        return true
        #endif
    }
}
