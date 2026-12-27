import CryptoKit
import Foundation

protocol CloudDestination {
    func probe() async -> Bool
    func put(objectKind: String, objectId: UUID, sha256: String, file: URL, allowCellular: Bool) async throws -> Receipt
    func fetch(objectId: UUID, sha256: String, allowCellular: Bool) async throws -> Data
}

struct CloudCredentials: Codable {
    var accessKey: String
    var secretKey: String
    var token: String
}

enum CloudStore {
    static func credentials() -> CloudCredentials? {
        guard let data = KeychainStore.get(account: ArchiveCrypto.cloudAccount) else { return nil }
        if let decoded = try? JSONDecoder().decode(CloudCredentials.self, from: data) {
            return decoded
        }
        if let token = String(data: data, encoding: .utf8), !token.isEmpty {
            return CloudCredentials(accessKey: "", secretKey: "", token: token)
        }
        return nil
    }

    static func sha256Hex(_ data: Data) -> String {
        SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
    }
}

final class S3Destination: CloudDestination {
    let endpoint: URL
    let bucket: String
    let region: String
    let destinationId: String

    init(endpoint: URL, bucket: String, region: String, destinationId: String) {
        self.endpoint = endpoint
        self.bucket = bucket
        self.region = region.isEmpty ? "us-east-1" : region
        self.destinationId = destinationId
    }

    func probe() async -> Bool {
        guard CloudStore.credentials() != nil else { return false }
        do {
            var request = URLRequest(url: bucketURL())
            request.httpMethod = "HEAD"
            request.timeoutInterval = 8
            try sign(&request, method: "HEAD", body: Data(), sha256: CloudStore.sha256Hex(Data()))
            let config = URLSessionConfiguration.ephemeral
            config.timeoutIntervalForRequest = 8
            let (_, response) = try await URLSession(configuration: config).data(for: request)
            let code = (response as? HTTPURLResponse)?.statusCode ?? 0
            return (200..<400).contains(code)
        } catch {
            return false
        }
    }

    func put(objectKind: String, objectId: UUID, sha256: String, file: URL, allowCellular: Bool) async throws -> Receipt {
        let data = try Data(contentsOf: file)
        let local = CloudStore.sha256Hex(data)
        guard local == sha256 else { throw URLError(.cannotDecodeContentData) }
        var request = URLRequest(url: objectURL(objectId))
        request.httpMethod = "PUT"
        request.allowsCellularAccess = allowCellular
        try sign(&request, method: "PUT", body: data, sha256: sha256)
        let (_, response) = try await BackgroundTransfer.shared.upload(request: request, from: file, allowCellular: allowCellular)
        let code = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(code) else { throw URLError(.badServerResponse) }
        let stored = try await fetch(objectId: objectId, sha256: sha256, allowCellular: allowCellular)
        guard CloudStore.sha256Hex(stored) == sha256 else { throw URLError(.cannotDecodeContentData) }
        return Receipt(
            receiptId: UUID(),
            destinationId: destinationId,
            objectKind: objectKind,
            objectId: objectId,
            sha256: sha256,
            storedAt: ISO8601DateFormatter().string(from: Date())
        )
    }

    func fetch(objectId: UUID, sha256: String, allowCellular: Bool) async throws -> Data {
        var request = URLRequest(url: objectURL(objectId))
        request.httpMethod = "GET"
        request.allowsCellularAccess = allowCellular
        try sign(&request, method: "GET", body: Data(), sha256: CloudStore.sha256Hex(Data()))
        let config = URLSessionConfiguration.ephemeral
        config.allowsCellularAccess = allowCellular
        let (data, response) = try await URLSession(configuration: config).data(for: request)
        let code = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(code) else { throw URLError(.badServerResponse) }
        guard CloudStore.sha256Hex(data) == sha256 else { throw URLError(.cannotDecodeContentData) }
        return data
    }

    private func bucketURL() -> URL {
        endpoint.appendingPathComponent(bucket)
    }

    private func objectURL(_ objectId: UUID) -> URL {
        bucketURL().appendingPathComponent("\(objectId.uuidString.lowercased()).sealed")
    }

    private func sign(_ request: inout URLRequest, method: String, body: Data, sha256: String) throws {
        guard let creds = CloudStore.credentials(), !creds.accessKey.isEmpty, !creds.secretKey.isEmpty else {
            throw URLError(.userAuthenticationRequired)
        }
        let now = Date()
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(secondsFromGMT: 0)
        formatter.dateFormat = "yyyyMMdd'T'HHmmss'Z'"
        let amzDate = formatter.string(from: now)
        formatter.dateFormat = "yyyyMMdd"
        let dateStamp = formatter.string(from: now)
        let payloadHash = CloudStore.sha256Hex(body)
        let host = request.url?.host ?? ""
        request.setValue(host, forHTTPHeaderField: "Host")
        request.setValue(payloadHash, forHTTPHeaderField: "x-amz-content-sha256")
        request.setValue(amzDate, forHTTPHeaderField: "x-amz-date")
        request.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
        if method == "PUT" {
            request.setValue(sha256, forHTTPHeaderField: "x-amz-meta-sha256")
        }
        if !creds.token.isEmpty {
            request.setValue(creds.token, forHTTPHeaderField: "x-amz-security-token")
        }
        var signedHeaderNames = ["content-type", "host", "x-amz-content-sha256", "x-amz-date"]
        if method == "PUT" {
            signedHeaderNames.append("x-amz-meta-sha256")
        }
        if !creds.token.isEmpty {
            signedHeaderNames.append("x-amz-security-token")
        }
        signedHeaderNames.sort()
        let signedHeaders = signedHeaderNames.joined(separator: ";")
        let headerLines = signedHeaderNames.map { name -> String in
            switch name {
            case "content-type": return "content-type:application/octet-stream"
            case "host": return "host:\(host)"
            case "x-amz-content-sha256": return "x-amz-content-sha256:\(payloadHash)"
            case "x-amz-date": return "x-amz-date:\(amzDate)"
            case "x-amz-meta-sha256": return "x-amz-meta-sha256:\(sha256)"
            case "x-amz-security-token": return "x-amz-security-token:\(creds.token)"
            default: return "\(name):"
            }
        }.joined(separator: "\n") + "\n"
        let canonicalURI = request.url?.path.isEmpty == false ? request.url!.path : "/"
        let canonical = "\(method)\n\(canonicalURI)\n\n\(headerLines)\n\(signedHeaders)\n\(payloadHash)"
        let scope = "\(dateStamp)/\(region)/s3/aws4_request"
        let stringToSign = "AWS4-HMAC-SHA256\n\(amzDate)\n\(scope)\n\(CloudStore.sha256Hex(Data(canonical.utf8)))"
        let signingKey = awsKey(secret: creds.secretKey, date: dateStamp, region: region)
        let signature = HMAC<SHA256>.authenticationCode(for: Data(stringToSign.utf8), using: SymmetricKey(data: signingKey)).map { String(format: "%02x", $0) }.joined()
        request.setValue("AWS4-HMAC-SHA256 Credential=\(creds.accessKey)/\(scope), SignedHeaders=\(signedHeaders), Signature=\(signature)", forHTTPHeaderField: "Authorization")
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
        guard let token = CloudStore.credentials()?.token, !token.isEmpty else { return false }
        var request = URLRequest(url: folderURL)
        request.httpMethod = "HEAD"
        request.timeoutInterval = 8
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        do {
            let (_, response) = try await URLSession.shared.data(for: request)
            let code = (response as? HTTPURLResponse)?.statusCode ?? 0
            return (200..<400).contains(code)
        } catch {
            return false
        }
    }

    func put(objectKind: String, objectId: UUID, sha256: String, file: URL, allowCellular: Bool) async throws -> Receipt {
        let data = try Data(contentsOf: file)
        let local = CloudStore.sha256Hex(data)
        guard local == sha256 else { throw URLError(.cannotDecodeContentData) }
        guard let token = CloudStore.credentials()?.token, !token.isEmpty else {
            throw URLError(.userAuthenticationRequired)
        }
        var request = URLRequest(url: objectURL(objectId))
        request.httpMethod = "PUT"
        request.allowsCellularAccess = allowCellular
        request.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
        request.setValue(sha256, forHTTPHeaderField: "X-Skycar-SHA256")
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        let (_, response) = try await BackgroundTransfer.shared.upload(request: request, from: file, allowCellular: allowCellular)
        let code = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(code) else { throw URLError(.badServerResponse) }
        let stored = try await fetch(objectId: objectId, sha256: sha256, allowCellular: allowCellular)
        guard CloudStore.sha256Hex(stored) == sha256 else { throw URLError(.cannotDecodeContentData) }
        return Receipt(
            receiptId: UUID(),
            destinationId: destinationId,
            objectKind: objectKind,
            objectId: objectId,
            sha256: sha256,
            storedAt: ISO8601DateFormatter().string(from: Date())
        )
    }

    func fetch(objectId: UUID, sha256: String, allowCellular: Bool) async throws -> Data {
        guard let token = CloudStore.credentials()?.token, !token.isEmpty else {
            throw URLError(.userAuthenticationRequired)
        }
        var request = URLRequest(url: objectURL(objectId))
        request.httpMethod = "GET"
        request.allowsCellularAccess = allowCellular
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        let config = URLSessionConfiguration.ephemeral
        config.allowsCellularAccess = allowCellular
        let (data, response) = try await URLSession(configuration: config).data(for: request)
        let code = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(code) else { throw URLError(.badServerResponse) }
        guard CloudStore.sha256Hex(data) == sha256 else { throw URLError(.cannotDecodeContentData) }
        return data
    }

    private func objectURL(_ objectId: UUID) -> URL {
        folderURL.appendingPathComponent("\(objectId.uuidString.lowercased()).sealed")
    }
}
