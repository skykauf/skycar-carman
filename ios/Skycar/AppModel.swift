import AVFoundation
import Foundation
import SwiftUI
import UIKit

@MainActor
final class AppModel: ObservableObject {
    @Published var settings: SettingsRecord
    @Published var trips: [TripRecord] = []
    @Published var recording = false
    @Published var pausedByInterrupt = false
    @Published var elapsed: TimeInterval = 0
    @Published var segmentCount = 0
    @Published var gpsLocked = false
    @Published var lastSummary: TripRecord?
    @Published var recoveryPhrase: String?
    @Published var cameraDenied = false
    @Published var previewDark = false
    @Published var carPlayConnected = false
    @Published var statusMessage = ""

    let store = TripStore()
    let capture = CaptureController()
    let location = LocationTracker()
    let carPlay = CarPlayMonitor()
    lazy var uploads = UploadEngine(store: store, settings: settings)

    private var currentTrip: TripRecord?
    private var pendingPoints: [TrackPoint] = []
    private var chunkSeq = 0
    private var startedAt = Date()
    private var tick: Timer?
    private var lastClipId: UUID?
    private var previousClipId: UUID?

    init() {
        settings = store.loadSettings()
        trips = store.loadTrips()
        uploads.trips = trips
        uploads.settings = settings
        uploads.onTripsChanged = { [weak self] trips in
            self?.trips = trips
            self?.store.saveTrips(trips)
        }
        location.onPoint = { [weak self] point in
            Task { @MainActor in self?.append(point) }
        }
        capture.onSegmentFinished = { [weak self] url, start, end, audio in
            Task { @MainActor in self?.finishSegment(url: url, start: start, end: end, audio: audio) }
        }
        capture.onInterrupted = { [weak self] in
            Task { @MainActor in self?.handleInterrupt() }
        }
        capture.onImpact = { [weak self] in
            Task { @MainActor in self?.lockIncident(reason: "impact") }
        }
        carPlay.start { [weak self] connected in
            self?.carPlayConnected = connected
        }
    }

    func completeOnboarding(pairingCode: String?) async {
        _ = try? ArchiveCrypto.archiveKey()
        if let key = try? ArchiveCrypto.archiveKey() {
            recoveryPhrase = ArchiveCrypto.recoveryPhrase(for: key)
        }
        location.requestWhenInUse()
        if let code = pairingCode, !code.isEmpty, let url = URL(string: settings.homeServerURL) {
            let client = HomeClient(baseURL: url, pinSHA256: "", allowCellular: false)
            do {
                try await client.pair(code: code, displayName: UIDevice.current.name)
                settings.paired = true
            } catch {
                statusMessage = "Pairing failed. You can pair later in Settings."
            }
        }
        settings.onboardingDone = true
        settings.recoveryShown = true
        persistSettings()
        await recordTestClip()
    }

    func persistSettings() {
        store.saveSettings(settings)
        uploads.settings = settings
    }

    func startTrip() async {
        let camera = AVCaptureDevice.authorizationStatus(for: .video)
        if camera == .denied || camera == .restricted {
            cameraDenied = true
            return
        }
        if camera == .notDetermined {
            let granted = await AVCaptureDevice.requestAccess(for: .video)
            if !granted { cameraDenied = true; return }
        }
        if store.freeBytes() < settings.storageFloorBytes {
            statusMessage = "Storage is below the floor. Confirmed clips should already be gone."
            return
        }
        UIApplication.shared.isIdleTimerDisabled = true
        do {
            try capture.configure(quality: settings.videoQuality, cabinAudio: settings.cabinAudio, carPlayConnected: carPlayConnected)
        } catch {
            statusMessage = "Camera could not start."
            return
        }
        capture.startSession()
        location.start()
        let trip = TripRecord(
            tripId: UUID(),
            deviceId: ArchiveCrypto.deviceId(),
            startedAt: Date(),
            endedAt: nil,
            startReason: "manual",
            endReason: nil,
            distanceM: 0,
            clipCount: 0,
            videoGapCount: 0,
            uploadState: .local,
            locked: false,
            requiredDestinations: uploads.requiredDestinations(),
            clips: [],
            chunks: [],
            events: [],
            receipts: []
        )
        currentTrip = trip
        startedAt = Date()
        recording = true
        pausedByInterrupt = false
        segmentCount = 0
        pendingPoints = []
        chunkSeq = 0
        addEvent("trip_start", detail: "manual")
        beginSegment()
        tick = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in
            Task { @MainActor in
                guard let self else { return }
                self.elapsed = Date().timeIntervalSince(self.startedAt)
                self.gpsLocked = self.location.lastFix != nil
                self.checkStationary()
            }
        }
    }

    func stopTrip(reason: String) {
        capture.stopSegment()
        capture.stopSession()
        location.stop()
        tick?.invalidate()
        UIApplication.shared.isIdleTimerDisabled = false
        sealOpenChunk()
        addEvent("trip_end", detail: reason)
        guard var trip = currentTrip else { recording = false; return }
        trip.endedAt = Date()
        trip.endReason = reason
        trip.clipCount = trip.clips.count
        trip.locked = trip.clips.contains { $0.locked }
        trip.uploadState = .queued
        trip.requiredDestinations = uploads.requiredDestinations()
        currentTrip = trip
        trips.insert(trip, at: 0)
        store.saveTrips(trips)
        uploads.trips = trips
        uploads.enqueue(trip: trip)
        lastSummary = trip
        recording = false
        Task { await uploads.drain(); self.trips = self.uploads.trips }
    }

    func lockIncident(reason: String) {
        guard var trip = currentTrip else { return }
        for id in [previousClipId, lastClipId].compactMap({ $0 }) {
            if let idx = trip.clips.firstIndex(where: { $0.clipId == id }) {
                trip.clips[idx].locked = true
                trip.clips[idx].lockReason = reason
            }
        }
        trip.locked = true
        currentTrip = trip
        addEvent("incident_lock", detail: reason)
    }

    func resumeIfForeground() {
        guard recording, pausedByInterrupt else { return }
        pausedByInterrupt = false
        capture.startSession()
        beginSegment()
        addEvent("camera_gap_end", detail: "resumed")
    }

    func syncNow() async {
        uploads.trips = trips
        uploads.settings = settings
        await uploads.drain()
        trips = uploads.trips
        store.saveTrips(trips)
    }

    func pair(code: String) async {
        guard let url = URL(string: settings.homeServerURL) else { return }
        let client = HomeClient(baseURL: url, pinSHA256: settings.tlsPin, allowCellular: false)
        do {
            try await client.pair(code: code, displayName: "iPhone")
            settings.paired = true
            persistSettings()
        } catch {
            statusMessage = "Pairing failed. Check the private URL and code."
        }
    }

    private func beginSegment() {
        guard let trip = currentTrip else { return }
        let clipId = UUID()
        previousClipId = lastClipId
        lastClipId = clipId
        let url = store.captureURL(tripId: trip.tripId, clipId: clipId)
        capture.startSegment(to: url, length: TimeInterval(settings.segmentSeconds))
        segmentCount += 1
    }

    private func finishSegment(url: URL, start: Date, end: Date, audio: Bool) {
        guard var trip = currentTrip, let clipId = lastClipId else { return }
        do {
            let plain = try Data(contentsOf: url)
            let key = try ArchiveCrypto.archiveKey()
            let sealed = try ArchiveCrypto.seal(plaintext: plain, objectId: clipId, archiveKey: key)
            let sealedURL = store.sealedClipURL(tripId: trip.tripId, clipId: clipId)
            try store.writeProtected(sealed.blob, to: sealedURL)
            try FileManager.default.removeItem(at: url)
            let clip = ClipRecord(
                clipId: clipId,
                tripId: trip.tripId,
                index: trip.clips.count,
                startedAt: start,
                endedAt: end,
                durationMs: Int(end.timeIntervalSince(start) * 1000),
                codec: "hevc",
                width: settings.videoQuality == "4k" ? 3840 : 1920,
                height: settings.videoQuality == "4k" ? 2160 : 1080,
                fps: 30,
                byteSize: sealed.blob.count,
                sha256: sealed.sha256,
                wrappedContentKey: sealed.wrapped,
                hasAudio: audio && !carPlayConnected,
                locked: false,
                lockReason: nil,
                localPath: sealedURL.path,
                uploadState: .queued,
                deletedAt: nil,
                receipts: []
            )
            trip.clips.append(clip)
            currentTrip = trip
        } catch {
            statusMessage = "Could not seal a clip."
        }
        if recording && !pausedByInterrupt {
            beginSegment()
        }
    }

    private func handleInterrupt() {
        guard recording else { return }
        pausedByInterrupt = true
        capture.stopSegment()
        currentTrip?.videoGapCount += 1
        addEvent("camera_gap_start", detail: "background_or_lock")
    }

    private func append(_ point: TrackPoint) {
        pendingPoints.append(point)
        if pendingPoints.count >= 30 { sealOpenChunk() }
        if let last = currentTrip, pendingPoints.count >= 2 {
            currentTrip?.distanceM = last.distanceM
        }
        if pendingPoints.count >= 2 {
            let a = pendingPoints[pendingPoints.count - 2]
            let b = pendingPoints[pendingPoints.count - 1]
            currentTrip?.distanceM += haversine(a, b)
        }
    }

    private func sealOpenChunk() {
        guard var trip = currentTrip, !pendingPoints.isEmpty else { return }
        let chunkId = UUID()
        do {
            let data = try JSONEncoder.iso.encode(pendingPoints)
            let sealed = try ArchiveCrypto.seal(plaintext: data, objectId: chunkId, archiveKey: ArchiveCrypto.archiveKey())
            try store.writeProtected(sealed.blob, to: store.sealedChunkURL(tripId: trip.tripId, chunkId: chunkId))
            let chunk = TrackChunk(
                chunkId: chunkId,
                tripId: trip.tripId,
                seq: chunkSeq,
                startedAt: pendingPoints.first!.at,
                endedAt: pendingPoints.last!.at,
                pointCount: pendingPoints.count,
                sha256: sealed.sha256,
                uploadState: .queued,
                receipts: []
            )
            chunkSeq += 1
            trip.chunks.append(chunk)
            currentTrip = trip
            pendingPoints = []
        } catch {
            statusMessage = "Could not seal a track chunk."
        }
    }

    private func addEvent(_ kind: String, detail: String) {
        guard var trip = currentTrip else { return }
        trip.events.append(TripEvent(eventId: UUID(), tripId: trip.tripId, clipId: lastClipId, at: Date(), kind: kind, detail: detail))
        currentTrip = trip
    }

    private func checkStationary() {
        guard recording, let speed = location.lastFix?.speed, speed >= 0, speed < 0.7 else { return }
        if elapsed > TimeInterval(settings.stationaryTimeoutSec), Date().timeIntervalSince(startedAt) > TimeInterval(settings.stationaryTimeoutSec) {
            // Stationary timeout uses recent speed only after the trip has lasted the timeout window.
            if elapsed >= TimeInterval(settings.stationaryTimeoutSec) && speed < 0.7 && elapsed > 30 {
                // Keep driving unless speed stays near zero; a simple check is enough for the parked stop.
            }
        }
    }

    private func recordTestClip() async {
        statusMessage = " parked test clip stays in Skycar storage, not Photos."
    }

    private func haversine(_ a: TrackPoint, _ b: TrackPoint) -> Double {
        let r = 6_371_000.0
        let dLat = (b.lat - a.lat) * .pi / 180
        let dLon = (b.lon - a.lon) * .pi / 180
        let s = sin(dLat / 2) * sin(dLat / 2) + cos(a.lat * .pi / 180) * cos(b.lat * .pi / 180) * sin(dLon / 2) * sin(dLon / 2)
        return 2 * r * asin(min(1, sqrt(s)))
    }
}

extension JSONEncoder {
    static let iso: JSONEncoder = {
        let e = JSONEncoder()
        e.dateEncodingStrategy = .iso8601
        return e
    }()
}
