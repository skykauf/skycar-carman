import Foundation

final class TripStore {
    let root: URL
    private let encoder: JSONEncoder = {
        let e = JSONEncoder()
        e.dateEncodingStrategy = .iso8601
        e.outputFormatting = [.prettyPrinted, .sortedKeys]
        return e
    }()
    private let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.dateDecodingStrategy = .iso8601
        return d
    }()

    init() {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        root = base.appendingPathComponent("Skycar", isDirectory: true)
        try? FileManager.default.createDirectory(at: root.appendingPathComponent("trips"), withIntermediateDirectories: true)
        excludeFromBackup(root)
    }

    var settingsURL: URL { root.appendingPathComponent("settings.json") }
    var queueURL: URL { root.appendingPathComponent("queue.json") }
    var tripsIndexURL: URL { root.appendingPathComponent("trips.json") }
    var inProgressURL: URL { root.appendingPathComponent("in-progress.json") }
    var testClipURL: URL { root.appendingPathComponent("test-clip.sealed") }

    func tripDir(_ tripId: UUID) -> URL {
        let dir = root.appendingPathComponent("trips/\(tripId.uuidString)", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir.appendingPathComponent("clips"), withIntermediateDirectories: true)
        try? FileManager.default.createDirectory(at: dir.appendingPathComponent("tracks"), withIntermediateDirectories: true)
        try? FileManager.default.createDirectory(at: dir.appendingPathComponent("events"), withIntermediateDirectories: true)
        excludeFromBackup(dir)
        return dir
    }

    func captureURL(tripId: UUID, clipId: UUID) -> URL {
        tripDir(tripId).appendingPathComponent("clips/\(clipId.uuidString).capture")
    }

    func sealedClipURL(tripId: UUID, clipId: UUID) -> URL {
        tripDir(tripId).appendingPathComponent("clips/\(clipId.uuidString).sealed")
    }

    func sealedChunkURL(tripId: UUID, chunkId: UUID) -> URL {
        tripDir(tripId).appendingPathComponent("tracks/\(chunkId.uuidString).sealed")
    }

    func sealedEventsURL(tripId: UUID, objectId: UUID) -> URL {
        tripDir(tripId).appendingPathComponent("events/\(objectId.uuidString).sealed")
    }

    func sealedManifestURL(tripId: UUID, objectId: UUID) -> URL {
        tripDir(tripId).appendingPathComponent("\(objectId.uuidString).manifest.sealed")
    }

    func testCaptureURL() -> URL {
        root.appendingPathComponent("test-clip.capture")
    }

    func loadSettings() -> SettingsRecord {
        guard let data = try? Data(contentsOf: settingsURL),
              let settings = try? decoder.decode(SettingsRecord.self, from: data) else {
            return .default
        }
        return settings
    }

    func saveSettings(_ settings: SettingsRecord) {
        if let data = try? encoder.encode(settings) {
            try? data.write(to: settingsURL, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
            excludeFromBackup(settingsURL)
        }
    }

    func saveInProgress(_ trip: TripRecord) {
        if let data = try? encoder.encode(trip) {
            try? data.write(to: inProgressURL, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
            excludeFromBackup(inProgressURL)
        }
        let url = tripDir(trip.tripId).appendingPathComponent("trip.json")
        if let data = try? encoder.encode(trip) {
            try? data.write(to: url, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
        }
    }

    func loadInProgress() -> TripRecord? {
        guard let data = try? Data(contentsOf: inProgressURL) else { return nil }
        return try? decoder.decode(TripRecord.self, from: data)
    }

    func clearInProgress() {
        try? FileManager.default.removeItem(at: inProgressURL)
    }

    func leftoverCaptures(tripId: UUID) -> [URL] {
        let dir = tripDir(tripId).appendingPathComponent("clips")
        let items = (try? FileManager.default.contentsOfDirectory(at: dir, includingPropertiesForKeys: nil)) ?? []
        return items.filter { $0.pathExtension == "capture" }
    }

    func loadTrips() -> [TripRecord] {
        guard let data = try? Data(contentsOf: tripsIndexURL),
              let trips = try? decoder.decode([TripRecord].self, from: data) else { return [] }
        return trips.sorted { $0.startedAt > $1.startedAt }
    }

    func saveTrips(_ trips: [TripRecord]) {
        if let data = try? encoder.encode(trips) {
            try? data.write(to: tripsIndexURL, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
            excludeFromBackup(tripsIndexURL)
        }
        for trip in trips {
            let url = tripDir(trip.tripId).appendingPathComponent("trip.json")
            if let data = try? encoder.encode(trip) {
                try? data.write(to: url, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
            }
            let events = trip.events.map { event -> String in
                let data = try? encoder.encode(event)
                return data.flatMap { String(data: $0, encoding: .utf8) } ?? ""
            }.filter { !$0.isEmpty }
            try? events.joined(separator: "\n").write(to: tripDir(trip.tripId).appendingPathComponent("events.jsonl"), atomically: true, encoding: .utf8)
        }
    }

    func loadQueue() -> [UploadJob] {
        guard let data = try? Data(contentsOf: queueURL),
              let file = try? decoder.decode(QueueFile.self, from: data) else { return [] }
        return file.jobs
    }

    func saveQueue(_ jobs: [UploadJob]) {
        if let data = try? encoder.encode(QueueFile(jobs: jobs)) {
            try? data.write(to: queueURL, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
            excludeFromBackup(queueURL)
        }
    }

    func writeProtected(_ data: Data, to url: URL) throws {
        try data.write(to: url, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
        excludeFromBackup(url)
    }

    func deleteLocalClip(trip: TripRecord, clip: ClipRecord) throws {
        let sealed = sealedClipURL(tripId: trip.tripId, clipId: clip.clipId)
        let capture = captureURL(tripId: trip.tripId, clipId: clip.clipId)
        try? FileManager.default.removeItem(at: sealed)
        try? FileManager.default.removeItem(at: capture)
    }

    func deleteLocalChunk(tripId: UUID, chunkId: UUID) {
        try? FileManager.default.removeItem(at: sealedChunkURL(tripId: tripId, chunkId: chunkId))
    }

    func deleteLocalBatch(_ batch: SealedBatch) {
        if !batch.localPath.isEmpty {
            try? FileManager.default.removeItem(at: URL(fileURLWithPath: batch.localPath))
        }
    }

    func freeBytes() -> Int64 {
        let values = try? root.resourceValues(forKeys: [.volumeAvailableCapacityForImportantUsageKey])
        return Int64(values?.volumeAvailableCapacityForImportantUsage ?? 0)
    }

    private func excludeFromBackup(_ url: URL) {
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        var mutable = url
        try? mutable.setResourceValues(values)
    }
}
