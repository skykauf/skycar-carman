import CryptoKit
import Foundation

final class HomeClient: NSObject, URLSessionDelegate {
    var baseURL: URL
    var pinSHA256: String
    var allowCellular: Bool
    var allowUnpinnedPairing: Bool
    var waitsForConnectivity: Bool
    private(set) var recordedPin = ""
    private let signer = DeviceSigner()
    private var session: URLSession!

    init(
        baseURL: URL,
        pinSHA256: String,
        allowCellular: Bool,
        allowUnpinnedPairing: Bool = false,
        waitsForConnectivity: Bool = true
    ) {
        self.baseURL = baseURL
        self.pinSHA256 = pinSHA256.lowercased()
        self.allowCellular = allowCellular
        self.allowUnpinnedPairing = allowUnpinnedPairing
        self.waitsForConnectivity = waitsForConnectivity
        super.init()
        let config = URLSessionConfiguration.ephemeral
        config.waitsForConnectivity = waitsForConnectivity
        config.allowsCellularAccess = allowCellular
        config.timeoutIntervalForRequest = waitsForConnectivity ? 60 : 15
        config.timeoutIntervalForResource = waitsForConnectivity ? 120 : 20
        config.tlsMinimumSupportedProtocolVersion = .TLSv13
        self.session = URLSession(configuration: config, delegate: self, delegateQueue: nil)
        BackgroundTransfer.shared.pinSHA256 = self.pinSHA256
        BackgroundTransfer.shared.pinnedHost = baseURL.host ?? ""
        BackgroundTransfer.shared.allowUnpinned = allowUnpinnedPairing
    }

    func health() async -> Bool {
        var request = URLRequest(url: baseURL.appendingPathComponent("v1/health"))
        request.httpMethod = "GET"
        request.timeoutInterval = waitsForConnectivity ? 60 : 15
        do {
            let (_, response) = try await session.data(for: request)
            return (response as? HTTPURLResponse)?.statusCode == 200
        } catch {
            return false
        }
    }

    func pair(code: String, displayName: String) async throws -> String {
        let body: [String: Any] = [
            "device_id": ArchiveCrypto.deviceId().uuidString.lowercased(),
            "pairing_code": code,
            "device_public_key": try signer.publicKeyPayload(),
            "display_name": displayName
        ]
        _ = try await send(method: "POST", path: "/v1/pair", json: body, token: nil, signed: false)
        let pin = recordedPin.isEmpty ? BackgroundTransfer.shared.recordedPin : recordedPin
        guard !pin.isEmpty else { throw URLError(.serverCertificateUntrusted) }
        return pin
    }

    func sessionToken() async throws -> String {
        let device = ArchiveCrypto.deviceId().uuidString.lowercased()
        let challengeResp = try await send(method: "POST", path: "/v1/session", json: ["device_id": device], token: nil, signed: false)
        guard let challenge = challengeResp["challenge"] as? String else { throw URLError(.cannotParseResponse) }
        let message = Data("SESSION\n\(device)\n\(challenge)".utf8)
        let tokenResp = try await send(
            method: "POST",
            path: "/v1/session",
            json: [
                "device_id": device,
                "challenge": challenge,
                "signature": try signer.sign(message)
            ],
            token: nil,
            signed: false
        )
        guard let token = tokenResp["access_token"] as? String else { throw URLError(.userAuthenticationRequired) }
        try KeychainStore.set(Data(token.utf8), account: ArchiveCrypto.tokenAccount)
        return token
    }

    func currentToken() async throws -> String {
        if let data = KeychainStore.get(account: ArchiveCrypto.tokenAccount) {
            return String(decoding: data, as: UTF8.self)
        }
        return try await sessionToken()
    }

    func putTrip(_ trip: TripRecord) async throws {
        let token = try await currentToken()
        let iso = ISO8601DateFormatter()
        var payload: [String: Any] = [
            "trip_id": trip.tripId.uuidString.lowercased(),
            "device_id": trip.deviceId.uuidString.lowercased(),
            "started_at": iso.string(from: trip.startedAt),
            "start_reason": trip.startReason,
            "distance_m": trip.distanceM,
            "clip_count": trip.clipCount,
            "video_gap_count": trip.videoGapCount,
            "upload_state": trip.uploadState.rawValue,
            "locked": trip.locked,
            "required_destinations": trip.requiredDestinations,
            "clips": trip.clips.map { clip -> [String: Any] in
                var row: [String: Any] = [
                    "clip_id": clip.clipId.uuidString.lowercased(),
                    "trip_id": clip.tripId.uuidString.lowercased(),
                    "index": clip.index,
                    "started_at": iso.string(from: clip.startedAt),
                    "duration_ms": clip.durationMs,
                    "codec": clip.codec,
                    "width": clip.width,
                    "height": clip.height,
                    "fps": clip.fps,
                    "byte_size": clip.byteSize,
                    "sha256": clip.sha256,
                    "has_audio": clip.hasAudio,
                    "locked": clip.locked,
                    "upload_state": clip.uploadState.rawValue
                ]
                if let ended = clip.endedAt { row["ended_at"] = iso.string(from: ended) }
                if let reason = clip.lockReason { row["lock_reason"] = reason }
                return row
            },
            "events": trip.events.map { event -> [String: Any] in
                var row: [String: Any] = [
                    "event_id": event.eventId.uuidString.lowercased(),
                    "trip_id": event.tripId.uuidString.lowercased(),
                    "kind": event.kind,
                    "detail": event.detail,
                    "at": iso.string(from: event.at)
                ]
                if let clipId = event.clipId { row["clip_id"] = clipId.uuidString.lowercased() }
                return row
            }
        ]
        if let ended = trip.endedAt { payload["ended_at"] = iso.string(from: ended) }
        if let reason = trip.endReason { payload["end_reason"] = reason }
        _ = try await send(method: "PUT", path: "/v1/trips/\(trip.tripId.uuidString.lowercased())", json: payload, token: token, signed: true)
    }

    func putManifest(trip: TripRecord) async throws {
        let token = try await currentToken()
        var payload: [String: Any] = [
            "clips": trip.clips.map { ["id": $0.clipId.uuidString.lowercased(), "sha256": $0.sha256, "locked": $0.locked] },
            "track_chunks": trip.chunks.map { ["id": $0.chunkId.uuidString.lowercased(), "sha256": $0.sha256] }
        ]
        if let events = trip.eventBatch {
            payload["events"] = [["id": events.objectId.uuidString.lowercased(), "sha256": events.sha256]]
        }
        if let manifest = trip.manifest {
            payload["manifest"] = ["id": manifest.objectId.uuidString.lowercased(), "sha256": manifest.sha256]
        }
        _ = try await send(method: "PUT", path: "/v1/trips/\(trip.tripId.uuidString.lowercased())/manifest", json: payload, token: token, signed: true)
    }

    func putEvents(trip: TripRecord) async throws {
        let token = try await currentToken()
        let events = trip.events.map { event -> [String: Any] in
            var row: [String: Any] = [
                "event_id": event.eventId.uuidString.lowercased(),
                "trip_id": event.tripId.uuidString.lowercased(),
                "kind": event.kind,
                "detail": event.detail,
                "at": ISO8601DateFormatter().string(from: event.at)
            ]
            if let clipId = event.clipId {
                row["clip_id"] = clipId.uuidString.lowercased()
            }
            return row
        }
        _ = try await send(method: "PUT", path: "/v1/trips/\(trip.tripId.uuidString.lowercased())/events", json: ["events": events], token: token, signed: true)
    }

    func fetchObject(_ objectId: UUID) async throws -> Data {
        let token = try await currentToken()
        let path = "/v1/objects/\(objectId.uuidString.lowercased())"
        var request = URLRequest(url: URL(string: path, relativeTo: baseURL)!)
        request.httpMethod = "GET"
        try sign(&request, token: token, path: path, body: Data())
        let (data, response) = try await session.data(for: request)
        let code = (response as? HTTPURLResponse)?.statusCode ?? 0
        if code == 401 {
            let fresh = try await sessionToken()
            return try await fetchObjectRetry(objectId, token: fresh)
        }
        guard code == 200 else { throw URLError(.badServerResponse) }
        return data
    }

    private func fetchObjectRetry(_ objectId: UUID, token: String) async throws -> Data {
        let path = "/v1/objects/\(objectId.uuidString.lowercased())"
        var request = URLRequest(url: URL(string: path, relativeTo: baseURL)!)
        request.httpMethod = "GET"
        try sign(&request, token: token, path: path, body: Data())
        let (data, response) = try await session.data(for: request)
        let code = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard code == 200 else { throw URLError(.badServerResponse) }
        return data
    }

    func upload(objectKind: ObjectKind, objectId: UUID, tripId: UUID, sha256: String, file: URL, offset: Int) async throws -> (Receipt?, Int) {
        let token = try await currentToken()
        let size = (try FileManager.default.attributesOfItem(atPath: file.path)[.size] as? NSNumber)?.intValue ?? 0
        let begin = try await send(
            method: "POST",
            path: "/v1/uploads",
            json: [
                "object_kind": objectKind.rawValue,
                "object_id": objectId.uuidString.lowercased(),
                "trip_id": tripId.uuidString.lowercased(),
                "sha256": sha256,
                "byte_size": size
            ],
            token: token,
            signed: true
        )
        if let stored = begin["stored"] as? Bool, stored, let receiptJSON = begin["receipt"] as? [String: Any] {
            return (parseReceipt(receiptJSON), size)
        }
        guard let uploadId = begin["upload_id"] as? String else { throw URLError(.cannotParseResponse) }
        var cursor = (begin["offset"] as? Int) ?? offset
        let handle = try FileHandle(forReadingFrom: file)
        defer { try? handle.close() }
        try handle.seek(toOffset: UInt64(cursor))
        while cursor < size {
            let chunk = try handle.read(upToCount: 256 * 1024) ?? Data()
            if chunk.isEmpty { break }
            try await patch(uploadId: uploadId, offset: cursor, body: chunk, token: token)
            cursor += chunk.count
        }
        let complete = try await send(method: "POST", path: "/v1/uploads/\(uploadId)/complete", json: [:], token: token, signed: true)
        return (parseReceipt(complete), cursor)
    }

    func tripDetail(_ tripId: UUID) async throws -> [String: Any] {
        let token = try await currentToken()
        return try await send(method: "GET", path: "/v1/trips/\(tripId.uuidString.lowercased())", json: nil, token: token, signed: true)
    }

    private func patch(uploadId: String, offset: Int, body: Data, token: String) async throws {
        let path = "/v1/uploads/\(uploadId)"
        var request = URLRequest(url: URL(string: path, relativeTo: baseURL)!)
        request.httpMethod = "PATCH"
        request.setValue(String(offset), forHTTPHeaderField: "Upload-Offset")
        request.setValue("application/offset+octet-stream", forHTTPHeaderField: "Content-Type")
        try sign(&request, token: token, path: path, body: body)
        let temp = FileManager.default.temporaryDirectory.appendingPathComponent("skycar-patch-\(UUID().uuidString)")
        try body.write(to: temp, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
        defer { try? FileManager.default.removeItem(at: temp) }
        let (_, response) = try await BackgroundTransfer.shared.upload(request: request, from: temp, allowCellular: allowCellular)
        let code = (response as? HTTPURLResponse)?.statusCode ?? 0
        if code == 401 { _ = try await sessionToken(); return try await patch(uploadId: uploadId, offset: offset, body: body, token: try await currentToken()) }
        guard code == 204 else { throw URLError(.badServerResponse) }
    }

    private func send(method: String, path: String, json: [String: Any]?, token: String?, signed: Bool) async throws -> [String: Any] {
        var request = URLRequest(url: URL(string: path, relativeTo: baseURL)!)
        request.httpMethod = method
        request.timeoutInterval = waitsForConnectivity ? 60 : 15
        var body = Data()
        if let json {
            body = try JSONSerialization.data(withJSONObject: json)
            request.httpBody = body
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        if signed, let token { try sign(&request, token: token, path: path, body: body) }
        let (data, response) = try await session.data(for: request)
        let code = (response as? HTTPURLResponse)?.statusCode ?? 0
        if code == 401, signed {
            let fresh = try await sessionToken()
            return try await send(method: method, path: path, json: json, token: fresh, signed: true)
        }
        guard (200..<300).contains(code) else { throw URLError(.badServerResponse) }
        if data.isEmpty { return [:] }
        return (try JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
    }

    private func sign(_ request: inout URLRequest, token: String, path: String, body: Data) throws {
        let timestamp = String(Int(Date().timeIntervalSince1970))
        let nonce = UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()
        let digest = SHA256.hash(data: body).map { String(format: "%02x", $0) }.joined()
        let message = Data("\(request.httpMethod ?? "GET")\n\(path)\n\(timestamp)\n\(nonce)\n\(digest)".utf8)
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        request.setValue(timestamp, forHTTPHeaderField: "X-Skycar-Timestamp")
        request.setValue(nonce, forHTTPHeaderField: "X-Skycar-Nonce")
        request.setValue(try signer.sign(message), forHTTPHeaderField: "X-Skycar-Signature")
    }

    private func parseReceipt(_ json: [String: Any]) -> Receipt? {
        guard let objectId = json["object_id"] as? String,
              let sha = json["sha256"] as? String,
              let stored = json["stored_at"] as? String,
              let uuid = UUID(uuidString: objectId) else { return nil }
        return Receipt(
            receiptId: UUID(uuidString: json["receipt_id"] as? String ?? "") ?? UUID(),
            destinationId: json["destination_id"] as? String ?? "home",
            objectKind: json["object_kind"] as? String ?? "clip",
            objectId: uuid,
            sha256: sha,
            storedAt: stored
        )
    }

    func urlSession(_ session: URLSession, didReceive challenge: URLAuthenticationChallenge, completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        Pinning.evaluate(
            challenge: challenge,
            pinSHA256: pinSHA256,
            allowUnpinned: allowUnpinnedPairing,
            recordedPin: { [weak self] pin in
                self?.recordedPin = pin
                BackgroundTransfer.shared.recordedPin = pin
            },
            completionHandler: completionHandler
        )
    }
}
