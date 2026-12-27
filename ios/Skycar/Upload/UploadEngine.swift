import Foundation

@MainActor
final class UploadEngine: ObservableObject {
    @Published var jobs: [UploadJob] = []
    @Published var lastError: String?
    @Published var paused = false
    @Published var homeReachable = false
    @Published var cloudReachable = false

    private let store: TripStore
    var settings: SettingsRecord
    var trips: [TripRecord] = []
    var onTripsChanged: (([TripRecord]) -> Void)?

    init(store: TripStore, settings: SettingsRecord) {
        self.store = store
        self.settings = settings
        self.jobs = store.loadQueue()
    }

    func requiredDestinations() -> [String] {
        switch settings.destinationPolicy {
        case .home: return ["home"]
        case .cloud: return ["cloud"]
        case .homeAndCloud: return ["home", "cloud"]
        }
    }

    func enqueue(trip: TripRecord) {
        var next = jobs
        func add(kind: ObjectKind, id: UUID, sha: String, size: Int) {
            for dest in requiredDestinations() {
                if dest == "cloud" && settings.cloudReplicationByHome && settings.destinationPolicy == .homeAndCloud {
                    continue
                }
                if next.contains(where: { $0.objectId == id && $0.destinationId == dest && $0.sha256 == sha }) { continue }
                next.append(UploadJob(
                    jobId: UUID(),
                    destinationId: dest,
                    objectKind: kind,
                    objectId: id,
                    tripId: trip.tripId,
                    sha256: sha,
                    byteSize: size,
                    state: .queued,
                    uploadOffset: 0,
                    attempt: 0,
                    lastError: nil,
                    nextAttemptAt: nil
                ))
            }
        }
        for clip in trip.clips where clip.uploadState != .deletedLocal {
            add(kind: .clip, id: clip.clipId, sha: clip.sha256, size: clip.byteSize)
        }
        for chunk in trip.chunks {
            add(kind: .trackChunk, id: chunk.chunkId, sha: chunk.sha256, size: 0)
        }
        jobs = next
        store.saveQueue(jobs)
    }

    func drain() async {
        guard !paused else { return }
        await probe()
        for index in jobs.indices {
            if paused { break }
            if jobs[index].state == .confirmed { continue }
            await run(jobIndex: index)
        }
        confirmAndDelete()
    }

    func retryFailed() async {
        for i in jobs.indices where jobs[i].state == .failed {
            jobs[i].state = .queued
            jobs[i].lastError = nil
        }
        store.saveQueue(jobs)
        await drain()
    }

    private func probe() async {
        if requiredDestinations().contains("home"), let url = URL(string: settings.overlayEnabled && !settings.overlayURL.isEmpty ? settings.overlayURL : settings.homeServerURL) {
            let client = HomeClient(baseURL: url, pinSHA256: settings.tlsPin, allowCellular: false)
            homeReachable = await client.health()
        } else {
            homeReachable = false
        }
        if requiredDestinations().contains("cloud") {
            cloudReachable = await cloud()?.probe() ?? false
        }
    }

    private func run(jobIndex: Int) async {
        var job = jobs[jobIndex]
        do {
            if job.destinationId == "home" {
                guard homeReachable else { return }
                guard let url = URL(string: settings.overlayEnabled && !settings.overlayURL.isEmpty ? settings.overlayURL : settings.homeServerURL) else { return }
                let client = HomeClient(baseURL: url, pinSHA256: settings.tlsPin, allowCellular: false)
                if let trip = trips.first(where: { $0.tripId == job.tripId }) {
                    try await client.putTrip(trip)
                    try await client.putEvents(trip: trip)
                    try await client.putManifest(trip: trip)
                }
                let file = fileURL(for: job)
                job.state = .uploading
                jobs[jobIndex] = job
                let (receipt, offset) = try await client.upload(objectKind: job.objectKind, objectId: job.objectId, tripId: job.tripId, sha256: job.sha256, file: file, offset: job.uploadOffset)
                job.uploadOffset = offset
                job.state = .verifying
                guard let receipt, receipt.sha256 == job.sha256 else { throw URLError(.cannotDecodeContentData) }
                if settings.cloudReplicationByHome && settings.destinationPolicy == .homeAndCloud {
                    let detail = try await client.tripDetail(job.tripId)
                    let cloud = detail["cloud_receipts"] as? [[String: Any]] ?? []
                    let match = cloud.contains { ($0["object_id"] as? String)?.lowercased() == job.objectId.uuidString.lowercased() && ($0["sha256"] as? String) == job.sha256 }
                    if !match { throw URLError(.resourceUnavailable) }
                    applyReceipt(Receipt(receiptId: UUID(), destinationId: "cloud", objectKind: job.objectKind.rawValue, objectId: job.objectId, sha256: job.sha256, storedAt: receipt.storedAt), job: job)
                }
                applyReceipt(receipt, job: job)
                job.state = .confirmed
            } else {
                guard cloudReachable, let dest = cloud() else { return }
                let file = fileURL(for: job)
                job.state = .uploading
                jobs[jobIndex] = job
                let receipt = try await dest.put(objectId: job.objectId, sha256: job.sha256, file: file, allowCellular: false)
                guard receipt.sha256 == job.sha256 else { throw URLError(.cannotDecodeContentData) }
                applyReceipt(receipt, job: job)
                job.state = .confirmed
            }
        } catch {
            job.state = .failed
            job.attempt += 1
            job.lastError = error.localizedDescription
            lastError = "\(job.objectId.uuidString): \(error.localizedDescription)"
        }
        jobs[jobIndex] = job
        store.saveQueue(jobs)
    }

    private func applyReceipt(_ receipt: Receipt, job: UploadJob) {
        guard let tIndex = trips.firstIndex(where: { $0.tripId == job.tripId }) else { return }
        if job.objectKind == .clip, let cIndex = trips[tIndex].clips.firstIndex(where: { $0.clipId == job.objectId }) {
            if !trips[tIndex].clips[cIndex].receipts.contains(where: { $0.destinationId == receipt.destinationId && $0.sha256 == receipt.sha256 }) {
                trips[tIndex].clips[cIndex].receipts.append(receipt)
            }
        }
        if job.objectKind == .trackChunk, let cIndex = trips[tIndex].chunks.firstIndex(where: { $0.chunkId == job.objectId }) {
            if !trips[tIndex].chunks[cIndex].receipts.contains(where: { $0.destinationId == receipt.destinationId && $0.sha256 == receipt.sha256 }) {
                trips[tIndex].chunks[cIndex].receipts.append(receipt)
            }
        }
        onTripsChanged?(trips)
    }

    private func confirmAndDelete() {
        let needed = Set(requiredDestinations())
        for tIndex in trips.indices {
            for cIndex in trips[tIndex].clips.indices {
                var clip = trips[tIndex].clips[cIndex]
                if clip.uploadState == .deletedLocal { continue }
                let confirmed = needed.allSatisfy { dest in
                    clip.receipts.contains { $0.destinationId == dest && $0.sha256 == clip.sha256 }
                }
                guard confirmed else { continue }
                clip.uploadState = .deletePending
                do {
                    try store.deleteLocalClip(trip: trips[tIndex], clip: clip)
                    clip.uploadState = .deletedLocal
                    clip.deletedAt = Date()
                    clip.localPath = ""
                    clip.wrappedContentKey = ""
                } catch {
                    clip.uploadState = .deletePending
                    clip.lockReason = clip.lockReason
                }
                trips[tIndex].clips[cIndex] = clip
            }
            let remaining = trips[tIndex].clips.contains { $0.uploadState != .deletedLocal }
            trips[tIndex].uploadState = remaining ? .partial : .deletedLocal
            if trips[tIndex].clips.allSatisfy({ $0.uploadState == .deletedLocal }) {
                trips[tIndex].uploadState = .deletedLocal
            }
        }
        store.saveTrips(trips)
        onTripsChanged?(trips)
        jobs.removeAll { $0.state == .confirmed }
        store.saveQueue(jobs)
    }

    private func fileURL(for job: UploadJob) -> URL {
        if job.objectKind == .clip {
            return store.sealedClipURL(tripId: job.tripId, clipId: job.objectId)
        }
        return store.sealedChunkURL(tripId: job.tripId, chunkId: job.objectId)
    }

    private func cloud() -> CloudDestination? {
        if settings.cloudKind == "drive", let url = URL(string: settings.cloudEndpoint) {
            return DriveDestination(folderURL: url, destinationId: "cloud")
        }
        if let url = URL(string: settings.cloudEndpoint), !settings.cloudFolder.isEmpty {
            return S3Destination(endpoint: url, bucket: settings.cloudFolder, region: "us-east-1", destinationId: "cloud")
        }
        return nil
    }
}
