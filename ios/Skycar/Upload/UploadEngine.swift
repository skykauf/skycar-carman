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
        let destinations = trip.requiredDestinations.isEmpty ? requiredDestinations() : trip.requiredDestinations
        func add(kind: ObjectKind, id: UUID, sha: String, size: Int) {
            for dest in destinations {
                if dest == "cloud" && settings.cloudReplicationByHome && destinations.contains("home") && destinations.contains("cloud") {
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
        for chunk in trip.chunks where chunk.uploadState != .deletedLocal {
            add(kind: .trackChunk, id: chunk.chunkId, sha: chunk.sha256, size: chunk.byteSize)
        }
        if let events = trip.eventBatch, events.uploadState != .deletedLocal {
            add(kind: .eventBatch, id: events.objectId, sha: events.sha256, size: events.byteSize)
        }
        if let manifest = trip.manifest, manifest.uploadState != .deletedLocal {
            add(kind: .tripManifest, id: manifest.objectId, sha: manifest.sha256, size: manifest.byteSize)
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

    func refreshProbes() async {
        await probe()
    }

    func retryFailed() async {
        for i in jobs.indices where jobs[i].state == .failed {
            jobs[i].state = .queued
            jobs[i].lastError = nil
        }
        store.saveQueue(jobs)
        await drain()
    }

    func dropJobs(objectId: UUID) {
        jobs.removeAll { $0.objectId == objectId }
        store.saveQueue(jobs)
    }

    private func probe() async {
        if requiredDestinations().contains("home"), let url = URL(string: settings.overlayEnabled && !settings.overlayURL.isEmpty ? settings.overlayURL : settings.homeServerURL) {
            guard !settings.tlsPin.isEmpty else {
                homeReachable = false
                lastError = "Pair this phone so the TLS pin can be stored before a home upload."
                if requiredDestinations().contains("cloud") && !(settings.cloudReplicationByHome && settings.destinationPolicy == .homeAndCloud) {
                    cloudReachable = await cloudDestination()?.probe() ?? false
                }
                return
            }
            let client = HomeClient(baseURL: url, pinSHA256: settings.tlsPin, allowCellular: settings.allowCellularHome)
            homeReachable = await client.health()
        } else {
            homeReachable = false
        }
        if requiredDestinations().contains("cloud") && !(settings.cloudReplicationByHome && settings.destinationPolicy == .homeAndCloud) {
            cloudReachable = await cloudDestination()?.probe() ?? false
        } else {
            cloudReachable = false
        }
    }

    private func run(jobIndex: Int) async {
        var job = jobs[jobIndex]
        do {
            if job.destinationId == "home" {
                guard homeReachable else { return }
                guard !settings.tlsPin.isEmpty else { throw URLError(.serverCertificateUntrusted) }
                guard let url = URL(string: settings.overlayEnabled && !settings.overlayURL.isEmpty ? settings.overlayURL : settings.homeServerURL) else { return }
                let client = HomeClient(baseURL: url, pinSHA256: settings.tlsPin, allowCellular: settings.allowCellularHome)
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
                guard cloudReachable, let dest = cloudDestination() else { return }
                let file = fileURL(for: job)
                job.state = .uploading
                jobs[jobIndex] = job
                let receipt = try await dest.put(objectKind: job.objectKind.rawValue, objectId: job.objectId, sha256: job.sha256, file: file, allowCellular: settings.allowCellularCloud)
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
        if job.objectKind == .eventBatch, var batch = trips[tIndex].eventBatch, batch.objectId == job.objectId {
            if !batch.receipts.contains(where: { $0.destinationId == receipt.destinationId && $0.sha256 == receipt.sha256 }) {
                batch.receipts.append(receipt)
                trips[tIndex].eventBatch = batch
            }
        }
        if job.objectKind == .tripManifest, var batch = trips[tIndex].manifest, batch.objectId == job.objectId {
            if !batch.receipts.contains(where: { $0.destinationId == receipt.destinationId && $0.sha256 == receipt.sha256 }) {
                batch.receipts.append(receipt)
                trips[tIndex].manifest = batch
            }
        }
        onTripsChanged?(trips)
    }

    private func confirmAndDelete() {
        for tIndex in trips.indices {
            let needed = trips[tIndex].requiredDestinations.isEmpty ? requiredDestinations() : trips[tIndex].requiredDestinations
            for cIndex in trips[tIndex].clips.indices {
                var clip = trips[tIndex].clips[cIndex]
                if clip.uploadState == .deletedLocal { continue }
                guard TripRules.receiptsMatch(needed: needed, receipts: clip.receipts, sha256: clip.sha256) else { continue }
                clip.uploadState = .deletePending
                do {
                    try store.deleteLocalClip(trip: trips[tIndex], clip: clip)
                    clip.uploadState = .deletedLocal
                    clip.deletedAt = Date()
                    clip.localPath = ""
                    clip.wrappedContentKey = ""
                } catch {
                    clip.uploadState = .deletePending
                }
                trips[tIndex].clips[cIndex] = clip
            }
            for cIndex in trips[tIndex].chunks.indices {
                var chunk = trips[tIndex].chunks[cIndex]
                if chunk.uploadState == .deletedLocal { continue }
                guard TripRules.receiptsMatch(needed: needed, receipts: chunk.receipts, sha256: chunk.sha256) else { continue }
                chunk.uploadState = .deletePending
                store.deleteLocalChunk(tripId: trips[tIndex].tripId, chunkId: chunk.chunkId)
                chunk.uploadState = .deletedLocal
                chunk.deletedAt = Date()
                chunk.localPath = ""
                trips[tIndex].chunks[cIndex] = chunk
            }
            if var batch = trips[tIndex].eventBatch, batch.uploadState != .deletedLocal,
               TripRules.receiptsMatch(needed: needed, receipts: batch.receipts, sha256: batch.sha256) {
                store.deleteLocalBatch(batch)
                batch.uploadState = .deletedLocal
                batch.deletedAt = Date()
                batch.localPath = ""
                trips[tIndex].eventBatch = batch
            }
            if var batch = trips[tIndex].manifest, batch.uploadState != .deletedLocal,
               TripRules.receiptsMatch(needed: needed, receipts: batch.receipts, sha256: batch.sha256) {
                store.deleteLocalBatch(batch)
                batch.uploadState = .deletedLocal
                batch.deletedAt = Date()
                batch.localPath = ""
                trips[tIndex].manifest = batch
            }
            let clipsGone = trips[tIndex].clips.allSatisfy { $0.uploadState == .deletedLocal }
            let chunksGone = trips[tIndex].chunks.allSatisfy { $0.uploadState == .deletedLocal }
            let eventsGone = trips[tIndex].eventBatch?.uploadState == .deletedLocal || trips[tIndex].eventBatch == nil
            let manifestGone = trips[tIndex].manifest?.uploadState == .deletedLocal || trips[tIndex].manifest == nil
            if clipsGone && chunksGone && eventsGone && manifestGone {
                trips[tIndex].uploadState = .deletedLocal
            } else if trips[tIndex].clips.contains(where: { $0.uploadState == .deletedLocal }) {
                trips[tIndex].uploadState = .partial
            }
        }
        store.saveTrips(trips)
        onTripsChanged?(trips)
        jobs.removeAll { $0.state == .confirmed }
        store.saveQueue(jobs)
    }

    private func fileURL(for job: UploadJob) -> URL {
        switch job.objectKind {
        case .clip:
            return store.sealedClipURL(tripId: job.tripId, clipId: job.objectId)
        case .trackChunk:
            return store.sealedChunkURL(tripId: job.tripId, chunkId: job.objectId)
        case .eventBatch:
            return store.sealedEventsURL(tripId: job.tripId, objectId: job.objectId)
        case .tripManifest:
            return store.sealedManifestURL(tripId: job.tripId, objectId: job.objectId)
        }
    }

    func cloudDestination() -> CloudDestination? {
        if settings.cloudKind == "drive", let url = URL(string: settings.cloudEndpoint), !settings.cloudEndpoint.isEmpty {
            return DriveDestination(folderURL: url, destinationId: "cloud")
        }
        if let url = URL(string: settings.cloudEndpoint), !settings.cloudFolder.isEmpty {
            return S3Destination(endpoint: url, bucket: settings.cloudFolder, region: settings.cloudRegion, destinationId: "cloud")
        }
        return nil
    }
}
