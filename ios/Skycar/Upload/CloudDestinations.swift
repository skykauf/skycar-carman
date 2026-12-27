import CryptoKit
import Foundation

protocol CloudDestination {
    func probe() async -> Bool
    func put(objectId: UUID, sha256: String, file: URL, allowCellular: Bool) async throws -> Receipt
}

struct CloudCredentials: Codable {
    var accessKey: String
    var secretKey: String
    var token: String
}

final class S3Destination: CloudDestination {
    let endpoint: URL
    let bucket: String
    let region: String
    let destinationId: String

    init(endpoint: URL, bucket: String, region: String, destinationId: String) {
        self.endpoint = endpoint
        self.bucket = bucket
        self.region = region
        self.destinationId = destinationId
    }

    func probe() async -> Bool {
        guard credentials() != nil else { return false }
        var request = URLRequest(url: endpoint)
        request.httpMethod = "HEAD"
        request.timeoutInterval = 8
        do {
            _ = try await URLSession.shared.data(for: request)
            return true
        } catch {
            return false
        }
    }

    func put(objectId: UUID, sha256: String, file: URL, allowCellular: Bool) async throws -> Receipt {
        guard let creds = credentials() else { throw URLError(.userAuthenticationRequired) }
        let data = try Data(contentsOf: file)
        let key = "\(objectId.uuidString.lowercased()).sealed"
        let url = endpoint.appendingPathComponent(bucket).appendingPathComponent(key)
        var request = URLRequest(url: url)
        request.httpMethod = "PUT"
        request.httpBody = data
        request.allowsCellularAccess = allowCellular
        sign(&request, body: data, access: creds.accessKey, secret: creds.secretKey, sha256: sha256)
        let config = URLSessionConfiguration.ephemeral
        config.allowsCellularAccess = allowCellular
        let (_, response) = try await URLSession(configuration: config).data(for: request)
        let code = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(code) else { throw URLError(.badServerResponse) }
        let local = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        guard local == sha256 else { throw URLError(.cannotDecodeContentData) }
        return Receipt(
            receiptId: UUID(),
            destinationId: destinationId,
            objectKind: "clip",
            objectId: objectId,
            sha256: sha256,
            storedAt: ISO8601DateFormatter().string(from: Date())
        )
    }

    private func credentials() -> CloudCredentials? {
        guard let data = KeychainStore.get(account: ArchiveCrypto.cloudAccount) else { return nil }
        return try? JSONDecoder().decode(CloudCredentials.self, from: data)
    }

    private func sign(_ request: inout URLRequest, body: Data, access: String, secret: String, sha256: String) {
        let now = Date()
        let formatter = DateFormatter()
        formatter.timeZone = TimeZone(secondsFromGMT: 0)
        formatter.dateFormat = "yyyyMMdd'T'HHmmss'Z'"
        let amzDate = formatter.string(from: now)
        formatter.dateFormat = "yyyyMMdd"
        let dateStamp = formatter.string(from: now)
        let payloadHash = SHA256.hash(data: body).map { String(format: "%02x", $0) }.joined()
        let host = request.url?.host ?? ""
        request.setValue(host, forHTTPHeaderField: "Host")
        request.setValue(payloadHash, forHTTPHeaderField: "x-amz-content-sha256")
        request.setValue(amzDate, forHTTPHeaderField: "x-amz-date")
        request.setValue(sha256, forHTTPHeaderField: "x-amz-meta-sha256")
        request.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
        let canonicalURI = request.url?.path ?? "/"
        let signedHeaders = "content-type;host;x-amz-content-sha256;x-amz-date;x-amz-meta-sha256"
        let canonicalHeaders = "content-type:application/octet-stream\nhost:\(host)\nx-amz-content-sha256:\(payloadHash)\nx-amz-date:\(amzDate)\nx-amz-meta-sha256:\(sha256)\n"
        let canonical = "PUT\n\(canonicalURI)\n\n\(canonicalHeaders)\n\(signedHeaders)\n\(payloadHash)"
        let scope = "\(dateStamp)/\(region)/s3/aws4_request"
        let stringToSign = "AWS4-HMAC-SHA256\n\(amzDate)\n\(scope)\n\(SHA256.hash(data: Data(canonical.utf8)).map { String(format: "%02x", $0) }.joined())"
        let signingKey = awsKey(secret: secret, date: dateStamp, region: region)
        let signature = HMAC<SHA256>.authenticationCode(for: Data(stringToSign.utf8), using: SymmetricKey(data: signingKey)).map { String(format: "%02x", $0) }.joined()
        request.setValue("AWS4-HMAC-SHA256 Credential=\(access)/\(scope), SignedHeaders=\(signedHeaders), Signature=\(signature)", forHTTPHeaderField: "Authorization")
    }

    private func awsKey(secret: String, date: String, region: String) -> Data {
        func hmac(_ key: Data, _ msg: String) -> Data {
            Data(HMAC<SHA256>.authenticationCode(for: Data(msg.utf8), using: SymmetricKey(data: key)))
        }
        let kDate = hmac(Data("AWS4\(secret)".utf8), date)
        let kRegion = hmac(kDate, region)
        let kService = hmac(kRegion, "s3")
        return hmac(kService, "aws4_request")
    }
}

final class DriveDestination: CloudDestination {
    let folderURL: URL
    let destinationId: String

    init(folderURL: URL, destinationId: String) {
        self.folderURL = folderURL
        self.destinationId = destinationId
    }

    func probe() async -> Bool {
        var request = URLRequest(url: folderURL)
        request.httpMethod = "HEAD"
        request.timeoutInterval = 8
        if let token = KeychainStore.get(account: ArchiveCrypto.cloudAccount).flatMap({ String(data: $0, encoding: .utf8) }), !token.isEmpty {
            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        }
        do {
            let (_, response) = try await URLSession.shared.data(for: request)
            let code = (response as? HTTPURLResponse)?.statusCode ?? 0
            return (200..<500).contains(code)
        } catch {
            return false
        }
    }

    func put(objectId: UUID, sha256: String, file: URL, allowCellular: Bool) async throws -> Receipt {
        let data = try Data(contentsOf: file)
        let local = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        guard local == sha256 else { throw URLError(.cannotDecodeContentData) }
        var request = URLRequest(url: folderURL.appendingPathComponent("\(objectId.uuidString.lowercased()).sealed"))
        request.httpMethod = "PUT"
        request.httpBody = data
        request.allowsCellularAccess = allowCellular
        request.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
        request.setValue(sha256, forHTTPHeaderField: "X-Skycar-SHA256")
        if let raw = KeychainStore.get(account: ArchiveCrypto.cloudAccount),
           let creds = try? JSONDecoder().decode(CloudCredentials.self, from: raw) {
            request.setValue("Bearer \(creds.token)", forHTTPHeaderField: "Authorization")
        }
        let config = URLSessionConfiguration.ephemeral
        config.allowsCellularAccess = allowCellular
        let (_, response) = try await URLSession(configuration: config).data(for: request)
        let code = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(code) else { throw URLError(.badServerResponse) }
        return Receipt(
            receiptId: UUID(),
            destinationId: destinationId,
            objectKind: "clip",
            objectId: objectId,
            sha256: sha256,
            storedAt: ISO8601DateFormatter().string(from: Date())
        )
    }
}
