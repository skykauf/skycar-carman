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
    /// Largest user acceleration (gravity removed) since the previous fix.
    var peakAccelG: Double?
    var peakRotationDps: Double?
}

struct TrackChunk: Codable, Identifiable {
    var chunkId: UUID
    var tripId: UUID
    var seq: Int
    var startedAt: Date
    var endedAt: Date
    var pointCount: Int
    var sha256: String
    var byteSize: Int
    var localPath: String
    var uploadState: UploadState
    var deletedAt: Date?
    var receipts: [Receipt]
    var id: UUID { chunkId }

    init(
        chunkId: UUID,
        tripId: UUID,
        seq: Int,
        startedAt: Date,
        endedAt: Date,
        pointCount: Int,
        sha256: String,
        byteSize: Int = 0,
        localPath: String = "",
        uploadState: UploadState,
        deletedAt: Date? = nil,
        receipts: [Receipt]
    ) {
        self.chunkId = chunkId
        self.tripId = tripId
        self.seq = seq
        self.startedAt = startedAt
        self.endedAt = endedAt
        self.pointCount = pointCount
        self.sha256 = sha256
        self.byteSize = byteSize
        self.localPath = localPath
        self.uploadState = uploadState
        self.deletedAt = deletedAt
        self.receipts = receipts
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        chunkId = try c.decode(UUID.self, forKey: .chunkId)
        tripId = try c.decode(UUID.self, forKey: .tripId)
        seq = try c.decode(Int.self, forKey: .seq)
        startedAt = try c.decode(Date.self, forKey: .startedAt)
        endedAt = try c.decode(Date.self, forKey: .endedAt)
        pointCount = try c.decode(Int.self, forKey: .pointCount)
        sha256 = try c.decode(String.self, forKey: .sha256)
        byteSize = try c.decodeIfPresent(Int.self, forKey: .byteSize) ?? 0
        localPath = try c.decodeIfPresent(String.self, forKey: .localPath) ?? ""
        uploadState = try c.decode(UploadState.self, forKey: .uploadState)
        deletedAt = try c.decodeIfPresent(Date.self, forKey: .deletedAt)
        receipts = try c.decodeIfPresent([Receipt].self, forKey: .receipts) ?? []
    }
}

struct SealedBatch: Codable, Hashable {
    var objectId: UUID
    var sha256: String
    var byteSize: Int
    var localPath: String
    var uploadState: UploadState
    var deletedAt: Date?
    var receipts: [Receipt]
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
    var eventBatch: SealedBatch?
    var manifest: SealedBatch?
    var id: UUID { tripId }

    init(
        tripId: UUID,
        deviceId: UUID,
        startedAt: Date,
        endedAt: Date?,
        startReason: String,
        endReason: String?,
        distanceM: Double,
        clipCount: Int,
        videoGapCount: Int,
        uploadState: UploadState,
        locked: Bool,
        requiredDestinations: [String],
        clips: [ClipRecord],
        chunks: [TrackChunk],
        events: [TripEvent],
        receipts: [Receipt],
        eventBatch: SealedBatch? = nil,
        manifest: SealedBatch? = nil
    ) {
        self.tripId = tripId
        self.deviceId = deviceId
        self.startedAt = startedAt
        self.endedAt = endedAt
        self.startReason = startReason
        self.endReason = endReason
        self.distanceM = distanceM
        self.clipCount = clipCount
        self.videoGapCount = videoGapCount
        self.uploadState = uploadState
        self.locked = locked
        self.requiredDestinations = requiredDestinations
        self.clips = clips
        self.chunks = chunks
        self.events = events
        self.receipts = receipts
        self.eventBatch = eventBatch
        self.manifest = manifest
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        tripId = try c.decode(UUID.self, forKey: .tripId)
        deviceId = try c.decode(UUID.self, forKey: .deviceId)
        startedAt = try c.decode(Date.self, forKey: .startedAt)
        endedAt = try c.decodeIfPresent(Date.self, forKey: .endedAt)
        startReason = try c.decode(String.self, forKey: .startReason)
        endReason = try c.decodeIfPresent(String.self, forKey: .endReason)
        distanceM = try c.decode(Double.self, forKey: .distanceM)
        clipCount = try c.decode(Int.self, forKey: .clipCount)
        videoGapCount = try c.decode(Int.self, forKey: .videoGapCount)
        uploadState = try c.decode(UploadState.self, forKey: .uploadState)
        locked = try c.decode(Bool.self, forKey: .locked)
        requiredDestinations = try c.decode([String].self, forKey: .requiredDestinations)
        clips = try c.decode([ClipRecord].self, forKey: .clips)
        chunks = try c.decode([TrackChunk].self, forKey: .chunks)
        events = try c.decode([TripEvent].self, forKey: .events)
        receipts = try c.decodeIfPresent([Receipt].self, forKey: .receipts) ?? []
        eventBatch = try c.decodeIfPresent(SealedBatch.self, forKey: .eventBatch)
        manifest = try c.decodeIfPresent(SealedBatch.self, forKey: .manifest)
    }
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
    var cloudRegion: String
    var allowCellularHome: Bool
    var allowCellularCloud: Bool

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
        recoveryShown: false,
        cloudRegion: "us-east-1",
        allowCellularHome: false,
        allowCellularCloud: false
    )

    init(
        destinationPolicy: DestinationPolicy,
        homeServerURL: String,
        overlayURL: String,
        overlayEnabled: Bool,
        cloudKind: String,
        cloudFolder: String,
        cloudEndpoint: String,
        videoQuality: String,
        segmentSeconds: Int,
        cabinAudio: Bool,
        storageFloorBytes: Int64,
        stationaryTimeoutSec: Int,
        cloudReplicationByHome: Bool,
        paired: Bool,
        tlsPin: String,
        onboardingDone: Bool,
        recoveryShown: Bool,
        cloudRegion: String,
        allowCellularHome: Bool,
        allowCellularCloud: Bool
    ) {
        self.destinationPolicy = destinationPolicy
        self.homeServerURL = homeServerURL
        self.overlayURL = overlayURL
        self.overlayEnabled = overlayEnabled
        self.cloudKind = cloudKind
        self.cloudFolder = cloudFolder
        self.cloudEndpoint = cloudEndpoint
        self.videoQuality = videoQuality
        self.segmentSeconds = segmentSeconds
        self.cabinAudio = cabinAudio
        self.storageFloorBytes = storageFloorBytes
        self.stationaryTimeoutSec = stationaryTimeoutSec
        self.cloudReplicationByHome = cloudReplicationByHome
        self.paired = paired
        self.tlsPin = tlsPin
        self.onboardingDone = onboardingDone
        self.recoveryShown = recoveryShown
        self.cloudRegion = cloudRegion
        self.allowCellularHome = allowCellularHome
        self.allowCellularCloud = allowCellularCloud
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        destinationPolicy = try c.decodeIfPresent(DestinationPolicy.self, forKey: .destinationPolicy) ?? .home
        homeServerURL = try c.decodeIfPresent(String.self, forKey: .homeServerURL) ?? "https://skycar.home.arpa"
        overlayURL = try c.decodeIfPresent(String.self, forKey: .overlayURL) ?? ""
        overlayEnabled = try c.decodeIfPresent(Bool.self, forKey: .overlayEnabled) ?? false
        cloudKind = try c.decodeIfPresent(String.self, forKey: .cloudKind) ?? "s3"
        cloudFolder = try c.decodeIfPresent(String.self, forKey: .cloudFolder) ?? ""
        cloudEndpoint = try c.decodeIfPresent(String.self, forKey: .cloudEndpoint) ?? ""
        videoQuality = try c.decodeIfPresent(String.self, forKey: .videoQuality) ?? "1080p"
        segmentSeconds = try c.decodeIfPresent(Int.self, forKey: .segmentSeconds) ?? 60
        cabinAudio = try c.decodeIfPresent(Bool.self, forKey: .cabinAudio) ?? false
        storageFloorBytes = try c.decodeIfPresent(Int64.self, forKey: .storageFloorBytes) ?? 1_500_000_000
        stationaryTimeoutSec = try c.decodeIfPresent(Int.self, forKey: .stationaryTimeoutSec) ?? 300
        cloudReplicationByHome = try c.decodeIfPresent(Bool.self, forKey: .cloudReplicationByHome) ?? false
        paired = try c.decodeIfPresent(Bool.self, forKey: .paired) ?? false
        tlsPin = try c.decodeIfPresent(String.self, forKey: .tlsPin) ?? ""
        onboardingDone = try c.decodeIfPresent(Bool.self, forKey: .onboardingDone) ?? false
        recoveryShown = try c.decodeIfPresent(Bool.self, forKey: .recoveryShown) ?? false
        cloudRegion = try c.decodeIfPresent(String.self, forKey: .cloudRegion) ?? "us-east-1"
        allowCellularHome = try c.decodeIfPresent(Bool.self, forKey: .allowCellularHome) ?? false
        allowCellularCloud = try c.decodeIfPresent(Bool.self, forKey: .allowCellularCloud) ?? false
    }
}
