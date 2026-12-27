import Foundation

enum DestinationPolicy: String, Codable, CaseIterable {
    case home
    case cloud
    case homeAndCloud = "home_and_cloud"
}

enum UploadState: String, Codable {
    case local, queued, uploading, verifying, confirmed, failed
    case deletePending = "delete_pending"
    case deletedLocal = "deleted_local"
    case partial
}

enum ObjectKind: String, Codable {
    case clip
    case trackChunk = "track_chunk"
    case eventBatch = "event_batch"
    case tripManifest = "trip_manifest"
}

struct Destination: Codable, Identifiable, Hashable {
    var destinationId: UUID
    var kind: String
    var displayName: String
    var networkPolicy: String
    var credentialRef: String
    var allowCellular: Bool
    var id: UUID { destinationId }
}

struct Receipt: Codable, Hashable {
    var receiptId: UUID
    var destinationId: String
    var objectKind: String
    var objectId: UUID
    var sha256: String
    var storedAt: String
}

struct ClipRecord: Codable, Identifiable {
    var clipId: UUID
    var tripId: UUID
    var index: Int
    var startedAt: Date
    var endedAt: Date?
    var durationMs: Int
    var codec: String
    var width: Int
    var height: Int
    var fps: Int
    var byteSize: Int
    var sha256: String
    var wrappedContentKey: String
    var hasAudio: Bool
    var locked: Bool
    var lockReason: String?
    var localPath: String
    var uploadState: UploadState
    var deletedAt: Date?
    var receipts: [Receipt]
    var id: UUID { clipId }
}

struct TrackPoint: Codable {
    var at: Date
    var lat: Double
    var lon: Double
    var speedMps: Double?
    var courseDeg: Double?
    var hAccuracyM: Double
    var altitudeM: Double?
}

struct TrackChunk: Codable, Identifiable {
    var chunkId: UUID
    var tripId: UUID
    var seq: Int
    var startedAt: Date
    var endedAt: Date
    var pointCount: Int
    var sha256: String
    var uploadState: UploadState
    var receipts: [Receipt]
    var id: UUID { chunkId }
}

struct TripEvent: Codable, Identifiable {
    var eventId: UUID
    var tripId: UUID
    var clipId: UUID?
    var at: Date
    var kind: String
    var detail: String
    var id: UUID { eventId }
}

struct TripRecord: Codable, Identifiable {
    var tripId: UUID
    var deviceId: UUID
    var startedAt: Date
    var endedAt: Date?
    var startReason: String
    var endReason: String?
    var distanceM: Double
    var clipCount: Int
    var videoGapCount: Int
    var uploadState: UploadState
    var locked: Bool
    var requiredDestinations: [String]
    var clips: [ClipRecord]
    var chunks: [TrackChunk]
    var events: [TripEvent]
    var receipts: [Receipt]
    var id: UUID { tripId }
}

struct UploadJob: Codable, Identifiable {
    var jobId: UUID
    var destinationId: String
    var objectKind: ObjectKind
    var objectId: UUID
    var tripId: UUID
    var sha256: String
    var byteSize: Int
    var state: UploadState
    var uploadOffset: Int
    var attempt: Int
    var lastError: String?
    var nextAttemptAt: Date?
    var id: UUID { jobId }
}

struct QueueFile: Codable {
    var jobs: [UploadJob]
}

struct SettingsRecord: Codable {
    var destinationPolicy: DestinationPolicy
    var homeServerURL: String
    var overlayURL: String
    var overlayEnabled: Bool
    var cloudKind: String
    var cloudFolder: String
    var cloudEndpoint: String
    var videoQuality: String
    var segmentSeconds: Int
    var cabinAudio: Bool
    var storageFloorBytes: Int64
    var stationaryTimeoutSec: Int
    var cloudReplicationByHome: Bool
    var paired: Bool
    var tlsPin: String
    var onboardingDone: Bool
    var recoveryShown: Bool

    static let `default` = SettingsRecord(
        destinationPolicy: .home,
        homeServerURL: "https://skycar.home.arpa",
        overlayURL: "",
        overlayEnabled: false,
        cloudKind: "s3",
        cloudFolder: "",
        cloudEndpoint: "",
        videoQuality: "1080p",
        segmentSeconds: 60,
        cabinAudio: false,
        storageFloorBytes: 1_500_000_000,
        stationaryTimeoutSec: 300,
        cloudReplicationByHome: false,
        paired: false,
        tlsPin: "",
        onboardingDone: false,
        recoveryShown: false
    )
}
