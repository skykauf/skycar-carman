import AVFoundation
import CryptoKit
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
    @Published var recordedPin = ""
    @Published var testClipSaved = false

    let store = TripStore()
    let capture = CaptureController()
    let location = LocationTracker()
    let carPlay = CarPlayMonitor()
    let localNetwork = LocalNetworkGate()
    lazy var uploads = UploadEngine(store: store, settings: settings)

    private var currentTrip: TripRecord?
    private var pendingPoints: [TrackPoint] = []
    private var chunkSeq = 0
    private var startedAt = Date()
    private var tick: Timer?
    private var lastClipId: UUID?
    private var previousClipId: UUID?
    private var stationarySince: Date?
    private var testClipWaiter: CheckedContinuation<Void, Never>?
    private var recordingTestClip = false
    private var stoppingTrip = false
    private var segmentStopWaiter: CheckedContinuation<Void, Never>?

    init() {
        settings = store.loadSettings()
        if settings.tlsPin.isEmpty, let data = KeychainStore.get(account: ArchiveCrypto.pinAccount) {
            settings.tlsPin = String(decoding: data, as: UTF8.self)
        }
        trips = store.loadTrips()
        uploads.trips = trips
        uploads.settings = settings
        recoverInterruptedTrip()
        recoverLooseFinishedCaptures()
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
        capture.onPreviewLuma = { [weak self] luma in
            Task { @MainActor in
                self?.previewDark = luma < 0.12
            }
        }
        carPlay.start { [weak self] connected in
            self?.carPlayConnected = connected
        }
    }

    func requestSetupPermissions() async {
        let camera = AVCaptureDevice.authorizationStatus(for: .video)
        if camera == .notDetermined {
            _ = await AVCaptureDevice.requestAccess(for: .video)
        }
        location.requestWhenInUse()
        localNetwork.request()
    }

    func createArchiveKey() {
        do {
            let key = try ArchiveCrypto.archiveKey()
            recoveryPhrase = ArchiveCrypto.recoveryPhrase(for: key)
        } catch {
            statusMessage = "Could not create the archive key."
        }
    }

    func restoreArchive(phrase: String) -> Bool {
        do {
            try ArchiveCrypto.restoreArchiveKey(phrase: phrase)
            recoveryPhrase = nil
            statusMessage = "Archive key restored from the recovery phrase."
            return true
        } catch {
            statusMessage = "That recovery phrase is not valid."
            return false
        }
    }

    func finishOnboarding(pairingCode: String?) async {
        settings.recoveryShown = recoveryPhrase != nil || settings.recoveryShown
        recoveryPhrase = nil
        if let code = pairingCode, !code.isEmpty, !settings.paired {
            await pair(code: code)
        }
        settings.onboardingDone = true
        persistSettings()
        await recordTestClip()
    }

    func persistSettings() {
        store.saveSettings(settings)
        uploads.settings = settings
        if !settings.tlsPin.isEmpty {
            try? KeychainStore.set(Data(settings.tlsPin.utf8), account: ArchiveCrypto.pinAccount)
        }
    }

    func preparePreview() async {
        let camera = AVCaptureDevice.authorizationStatus(for: .video)
        if camera == .denied || camera == .restricted {
            cameraDenied = true
            return
        }
        if camera == .notDetermined {
            let granted = await AVCaptureDevice.requestAccess(for: .video)
            if !granted { cameraDenied = true; return }
        }
        do {
            try capture.configure(quality: settings.videoQuality, cabinAudio: settings.cabinAudio, carPlayConnected: carPlayConnected)
            capture.startSession()
        } catch {
            statusMessage = "Camera could not start."
        }
        localNetwork.request()
        await uploads.refreshProbes()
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
        evictUnlockedIfNeeded()
        if store.freeBytes() < settings.storageFloorBytes {
            statusMessage = "Storage is below the floor. Confirmed clips should already be gone, and locked clips were kept."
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
        await capture.waitUntilRunning()
        guard capture.session.isRunning else {
            statusMessage = "Camera could not start."
            UIApplication.shared.isIdleTimerDisabled = false
            return
        }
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
        persistInProgress()
        store.savePendingPoints(tripId: trip.tripId, points: [])
        startedAt = Date()
        recording = true
        pausedByInterrupt = false
        segmentCount = 0
        pendingPoints = []
        chunkSeq = 0
        stationarySince = nil
        addEvent("trip_start", detail: "manual")
        beginSegment()
        tick = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in
            Task { @MainActor in
                guard let self else { return }
                self.elapsed = Date().timeIntervalSince(self.startedAt)
                self.gpsLocked = self.location.lastFix != nil
                self.checkStationary()
                self.checkStorageDuringTrip()
            }
        }
    }

    func stopTrip(reason: String) {
        Task { await finishStop(reason: reason) }
    }

    private func finishStop(reason: String) async {
        guard recording, !stoppingTrip else { return }
        stoppingTrip = true
        tick?.invalidate()
        location.stop()
        UIApplication.shared.isIdleTimerDisabled = false
        await stopCurrentSegmentAndWait()
        capture.stopSession()
        sealOpenChunk()
        addEvent("trip_end", detail: reason)
        sealOpenChunk()
        guard var trip = currentTrip else {
            recording = false
            stoppingTrip = false
            return
        }
        trip.endedAt = Date()
        trip.endReason = reason
        trip.clipCount = trip.clips.count
        trip.locked = trip.clips.contains { $0.locked }
        trip.uploadState = .queued
        trip.requiredDestinations = uploads.requiredDestinations()
        do {
            trip = try sealTripObjects(trip)
        } catch {
            statusMessage = "Could not seal the trip manifest or events."
        }
        currentTrip = trip
        trips.insert(trip, at: 0)
        store.saveTrips(trips)
        store.savePendingPoints(tripId: trip.tripId, points: [])
        store.clearInProgress()
        uploads.trips = trips
        uploads.enqueue(trip: trip)
        lastSummary = trip
        recording = false
        pausedByInterrupt = false
        currentTrip = nil
        stoppingTrip = false
        await uploads.drain()
        trips = uploads.trips
        await preparePreview()
    }

    private func stopCurrentSegmentAndWait() async {
        if capture.isRecording {
            await withCheckedContinuation { continuation in
                segmentStopWaiter = continuation
                capture.stopSegment()
                Task { @MainActor in
                    try? await Task.sleep(nanoseconds: 5_000_000_000)
                    self.resumeSegmentStopWaiter()
                }
            }
        } else {
            capture.stopSegment()
        }
        sealLeftoverCurrentCaptures()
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
        persistInProgress()
        store.writeClipSidecars(trip)
        addEvent("incident_lock", detail: reason)
    }

    func trackPoints(for trip: TripRecord) -> [TrackPoint] {
        store.loadTrackPoints(trip: trip)
    }

    func gpxURL(for trip: TripRecord) -> URL? {
        let points = trackPoints(for: trip)
        guard !points.isEmpty else { return nil }
        var lines = [
            #"<?xml version="1.0" encoding="UTF-8"?>"#,
            #"<gpx version="1.1" creator="Skycar">"#,
            "<trk><name>\(trip.tripId.uuidString)</name><trkseg>"
        ]
        let formatter = ISO8601DateFormatter()
        for point in points {
            var body = "<trkpt lat=\"\(point.lat)\" lon=\"\(point.lon)\"><time>\(formatter.string(from: point.at))</time>"
            if let altitude = point.altitudeM { body += "<ele>\(altitude)</ele>" }
            body += "</trkpt>"
            lines.append(body)
        }
        lines.append("</trkseg></trk></gpx>")
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("\(trip.tripId.uuidString).gpx")
        try? lines.joined(separator: "\n").write(to: url, atomically: true, encoding: .utf8)
        return url
    }

    func decryptedClipURL(trip: TripRecord, clip: ClipRecord) async -> URL? {
        let local = store.sealedClipURL(tripId: trip.tripId, clipId: clip.clipId)
        var blob = try? Data(contentsOf: local)
        if blob == nil {
            blob = await fetchDestinationClip(trip: trip, clip: clip)
        }
        guard let blob, let key = try? ArchiveCrypto.archiveKey(), let plain = try? ArchiveCrypto.open(blob: blob, archiveKey: key) else {
            return nil
        }
        let tmp = FileManager.default.temporaryDirectory.appendingPathComponent("\(clip.clipId.uuidString).mov")
        try? plain.write(to: tmp, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
        return tmp
    }

    private func fetchDestinationClip(trip: TripRecord, clip: ClipRecord) async -> Data? {
        if trip.requiredDestinations.contains("home") || settings.destinationPolicy != .cloud,
           let url = URL(string: settings.overlayEnabled && !settings.overlayURL.isEmpty ? settings.overlayURL : settings.homeServerURL),
           !settings.tlsPin.isEmpty {
            let client = HomeClient(baseURL: url, pinSHA256: settings.tlsPin, allowCellular: settings.allowCellularHome)
            if let data = try? await client.fetchObject(clip.clipId) { return data }
        }
        if let dest = uploads.cloudDestination() {
            return try? await dest.fetch(objectId: clip.clipId, sha256: clip.sha256, allowCellular: settings.allowCellularCloud)
        }
        return nil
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
        localNetwork.request()
        await uploads.drain()
        trips = uploads.trips
        store.saveTrips(trips)
    }

    func pair(code: String) async {
        let trimmed = code.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        persistSettings()
        guard !trimmed.isEmpty else {
            statusMessage = "Enter the pairing code from the home server."
            return
        }
        guard let url = URL(string: settings.homeServerURL), url.scheme == "https", url.host != nil else {
            statusMessage = "Enter an https home server URL before pairing."
            return
        }
        statusMessage = "Pairing with \(url.host ?? "the home server")…"
        localNetwork.request()
        let client = HomeClient(
            baseURL: url,
            pinSHA256: "",
            allowCellular: true,
            allowUnpinnedPairing: true,
            waitsForConnectivity: false
        )
        do {
            let pin = try await client.pair(code: trimmed, displayName: UIDevice.current.name)
            settings.paired = true
            settings.tlsPin = pin
            recordedPin = pin
            persistSettings()
            statusMessage = "Paired. Compare the stored TLS pin with the SPKI pin printed by the home server."
        } catch {
            statusMessage = "Pairing failed: \(error.localizedDescription)"
        }
    }

    func unpair() {
        settings.paired = false
        settings.tlsPin = ""
        recordedPin = ""
        KeychainStore.delete(account: ArchiveCrypto.tokenAccount)
        KeychainStore.delete(account: ArchiveCrypto.pinAccount)
        persistSettings()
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
        if recordingTestClip {
            sealTestClip(url: url)
            recordingTestClip = false
            testClipWaiter?.resume()
            testClipWaiter = nil
            return
        }
        let clipId = UUID(uuidString: url.deletingPathExtension().lastPathComponent) ?? lastClipId
        guard var trip = currentTrip, let clipId else {
            resumeSegmentStopWaiter()
            return
        }
        if trip.clips.contains(where: { $0.clipId == clipId }) {
            resumeSegmentStopWaiter()
            return
        }
        do {
            try sealCapture(url: url, trip: &trip, clipId: clipId, start: start, end: end, audio: audio)
            currentTrip = trip
            persistInProgress()
            if statusMessage == "Could not seal a clip." { statusMessage = "" }
        } catch {
            statusMessage = "Could not seal a clip."
        }
        resumeSegmentStopWaiter()
        if recording && !pausedByInterrupt && !stoppingTrip {
            beginSegment()
        }
    }

    private func resumeSegmentStopWaiter() {
        segmentStopWaiter?.resume()
        segmentStopWaiter = nil
    }

    private func sealLeftoverCurrentCaptures() {
        guard var trip = currentTrip else { return }
        for captureURL in store.leftoverCaptures(tripId: trip.tripId) {
            let clipId = UUID(uuidString: captureURL.deletingPathExtension().lastPathComponent) ?? UUID()
            if trip.clips.contains(where: { $0.clipId == clipId }) { continue }
            do {
                try sealCapture(url: captureURL, trip: &trip, clipId: clipId, start: trip.startedAt, end: Date(), audio: false)
                currentTrip = trip
            } catch {
                statusMessage = "Could not seal a clip."
            }
        }
    }

    private func recoverLooseFinishedCaptures() {
        var changed = false
        for index in trips.indices {
            var trip = trips[index]
            let before = trip.clips.count
            for captureURL in store.leftoverCaptures(tripId: trip.tripId) {
                let clipId = UUID(uuidString: captureURL.deletingPathExtension().lastPathComponent) ?? UUID()
                if trip.clips.contains(where: { $0.clipId == clipId }) { continue }
                do {
                    try sealCapture(url: captureURL, trip: &trip, clipId: clipId, start: trip.endedAt ?? trip.startedAt, end: trip.endedAt ?? Date(), audio: false)
                } catch {
                    statusMessage = "A leftover clip from an earlier trip could not be sealed."
                }
            }
            if trip.clips.count != before {
                trip.clipCount = trip.clips.count
                trips[index] = trip
                changed = true
            }
        }
        if changed {
            store.saveTrips(trips)
            uploads.trips = trips
            for trip in trips {
                uploads.enqueue(trip: trip)
            }
            statusMessage = "A leftover clip from an earlier trip was sealed."
        }
    }

    private func sealCapture(url: URL, trip: inout TripRecord, clipId: UUID, start: Date, end: Date, audio: Bool) throws {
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
        store.writeClipSidecars(trip)
    }

    private func handleInterrupt() {
        guard recording, !pausedByInterrupt, !stoppingTrip else { return }
        pausedByInterrupt = true
        capture.stopSegment()
        currentTrip?.videoGapCount += 1
        persistInProgress()
        addEvent("camera_gap_start", detail: "background_or_lock")
    }

    private func append(_ fix: TrackPoint) {
        var point = fix
        let peaks = capture.takeMotionPeaks()
        point.peakAccelG = peaks.accelG
        point.peakRotationDps = peaks.rotationDps
        pendingPoints.append(point)
        if let trip = currentTrip {
            store.savePendingPoints(tripId: trip.tripId, points: pendingPoints)
        }
        if pendingPoints.count >= 30 { sealOpenChunk() }
        if pendingPoints.count >= 2 {
            let a = pendingPoints[pendingPoints.count - 2]
            let b = pendingPoints[pendingPoints.count - 1]
            currentTrip?.distanceM += haversine(a, b)
        }
        if let speed = point.speedMps, speed >= TripRules.stationarySpeedMps {
            stationarySince = nil
        } else if stationarySince == nil {
            stationarySince = point.at
        }
    }

    private func sealOpenChunk() {
        guard var trip = currentTrip, !pendingPoints.isEmpty else { return }
        let chunkId = UUID()
        do {
            let data = try JSONEncoder.iso.encode(pendingPoints)
            let sealed = try ArchiveCrypto.seal(plaintext: data, objectId: chunkId, archiveKey: ArchiveCrypto.archiveKey())
            let url = store.sealedChunkURL(tripId: trip.tripId, chunkId: chunkId)
            try store.writeProtected(sealed.blob, to: url)
            let chunk = TrackChunk(
                chunkId: chunkId,
                tripId: trip.tripId,
                seq: chunkSeq,
                startedAt: pendingPoints.first!.at,
                endedAt: pendingPoints.last!.at,
                pointCount: pendingPoints.count,
                sha256: sealed.sha256,
                byteSize: sealed.blob.count,
                localPath: url.path,
                uploadState: .queued,
                receipts: []
            )
            chunkSeq += 1
            trip.chunks.append(chunk)
            currentTrip = trip
            pendingPoints = []
            store.savePendingPoints(tripId: trip.tripId, points: [])
            persistInProgress()
        } catch {
            statusMessage = "Could not seal a track chunk."
        }
    }

    private func addEvent(_ kind: String, detail: String) {
        guard var trip = currentTrip else { return }
        trip.events.append(TripEvent(eventId: UUID(), tripId: trip.tripId, clipId: lastClipId, at: Date(), kind: kind, detail: detail))
        currentTrip = trip
        persistInProgress()
    }

    private func persistInProgress() {
        guard let trip = currentTrip else { return }
        store.saveInProgress(trip)
    }

    private func checkStationary() {
        let speed = location.lastFix.flatMap { $0.speed >= 0 ? $0.speed : nil }
        let held = stationarySince.map { Date().timeIntervalSince($0) }
        if TripRules.shouldStopForStationary(
            elapsed: elapsed,
            timeout: TimeInterval(settings.stationaryTimeoutSec),
            stationaryFor: held,
            speedMps: speed
        ) {
            stopTrip(reason: "stationary")
        }
    }

    private func checkStorageDuringTrip() {
        guard recording else { return }
        evictUnlockedIfNeeded()
        if store.freeBytes() < settings.storageFloorBytes {
            addEvent("storage_floor", detail: "loop")
            stopTrip(reason: "storage")
        }
    }

    private func evictUnlockedIfNeeded() {
        var guardCount = 0
        while store.freeBytes() < settings.storageFloorBytes, guardCount < 200 {
            guardCount += 1
            if var trip = currentTrip, let idx = trip.clips.firstIndex(where: { !$0.locked && $0.uploadState != .deletedLocal && !$0.localPath.isEmpty }) {
                let clip = trip.clips[idx]
                try? store.deleteLocalClip(trip: trip, clip: clip)
                trip.clips[idx].uploadState = .deletedLocal
                trip.clips[idx].deletedAt = Date()
                trip.clips[idx].localPath = ""
                trip.clips[idx].wrappedContentKey = ""
                currentTrip = trip
                persistInProgress()
                continue
            }
            guard let victim = TripRules.oldestUnlockedClip(in: trips) else { break }
            if let tIndex = trips.firstIndex(where: { $0.tripId == victim.tripId }),
               let cIndex = trips[tIndex].clips.firstIndex(where: { $0.clipId == victim.clip.clipId }) {
                try? store.deleteLocalClip(trip: trips[tIndex], clip: victim.clip)
                trips[tIndex].clips[cIndex].uploadState = .deletedLocal
                trips[tIndex].clips[cIndex].deletedAt = Date()
                trips[tIndex].clips[cIndex].localPath = ""
                trips[tIndex].clips[cIndex].wrappedContentKey = ""
                store.saveTrips(trips)
                uploads.dropJobs(objectId: victim.clip.clipId)
            } else {
                break
            }
        }
    }

    private func recordTestClip() async {
        statusMessage = "Recording a parked test clip into Skycar storage."
        await preparePreview()
        if cameraDenied {
            statusMessage = "Camera was denied, so the parked test clip did not run. Clips still stay out of Photos."
            return
        }
        let url = store.testCaptureURL()
        recordingTestClip = true
        await capture.waitUntilRunning()
        capture.startSegment(to: url, length: 3)
        await withCheckedContinuation { continuation in
            testClipWaiter = continuation
        }
        capture.stopSession()
        await preparePreview()
    }

    private func sealTestClip(url: URL) {
        do {
            let plain = try Data(contentsOf: url)
            let objectId = UUID()
            let sealed = try ArchiveCrypto.seal(plaintext: plain, objectId: objectId, archiveKey: ArchiveCrypto.archiveKey())
            try store.writeProtected(sealed.blob, to: store.testClipURL)
            try FileManager.default.removeItem(at: url)
            testClipSaved = true
            statusMessage = "Parked test clip is in Skycar storage. Confirm it does not appear in Photos."
        } catch {
            statusMessage = "The parked test clip could not be sealed."
        }
    }

    private func recoverInterruptedTrip() {
        guard var trip = store.loadInProgress() else { return }
        for capture in store.leftoverCaptures(tripId: trip.tripId) {
            let clipId = UUID(uuidString: capture.deletingPathExtension().lastPathComponent) ?? UUID()
            if trip.clips.contains(where: { $0.clipId == clipId }) { continue }
            do {
                try sealCapture(url: capture, trip: &trip, clipId: clipId, start: trip.startedAt, end: Date(), audio: false)
            } catch {
                statusMessage = "A leftover capture from an interrupted trip could not be sealed."
            }
        }
        recoverLooseSealedClips(&trip)
        recoverPendingPoints(&trip)
        recoverLooseSealedChunks(&trip)
        if trip.events.contains(where: { $0.kind == "trip_end" }) == false {
            trip.events.append(TripEvent(eventId: UUID(), tripId: trip.tripId, clipId: trip.clips.last?.clipId, at: Date(), kind: "trip_end", detail: "interruption"))
        }
        trip.endedAt = Date()
        trip.endReason = trip.endReason ?? "interruption"
        trip.clipCount = trip.clips.count
        trip.locked = trip.clips.contains { $0.locked }
        trip.uploadState = .queued
        trip.requiredDestinations = trip.requiredDestinations.isEmpty ? uploads.requiredDestinations() : trip.requiredDestinations
        if let sealed = try? sealTripObjects(trip) {
            trip = sealed
        }
        if !trips.contains(where: { $0.tripId == trip.tripId }) {
            trips.insert(trip, at: 0)
        }
        store.saveTrips(trips)
        store.savePendingPoints(tripId: trip.tripId, points: [])
        store.clearInProgress()
        uploads.trips = trips
        uploads.enqueue(trip: trip)
        lastSummary = trip
        statusMessage = "An interrupted trip was recovered from sealed files on this phone."
    }

    private func recoverLooseSealedClips(_ trip: inout TripRecord) {
        for url in store.leftoverSealedClips(tripId: trip.tripId) {
            guard let clipId = UUID(uuidString: url.deletingPathExtension().lastPathComponent) else { continue }
            if trip.clips.contains(where: { $0.clipId == clipId }) { continue }
            guard let blob = try? Data(contentsOf: url) else { continue }
            let digest = SHA256.hash(data: blob).map { String(format: "%02x", $0) }.joined()
            trip.clips.append(ClipRecord(
                clipId: clipId,
                tripId: trip.tripId,
                index: trip.clips.count,
                startedAt: trip.startedAt,
                endedAt: Date(),
                durationMs: 0,
                codec: "hevc",
                width: settings.videoQuality == "4k" ? 3840 : 1920,
                height: settings.videoQuality == "4k" ? 2160 : 1080,
                fps: 30,
                byteSize: blob.count,
                sha256: digest,
                wrappedContentKey: "",
                hasAudio: false,
                locked: false,
                lockReason: nil,
                localPath: url.path,
                uploadState: .queued,
                deletedAt: nil,
                receipts: []
            ))
        }
    }

    private func recoverPendingPoints(_ trip: inout TripRecord) {
        let pending = store.loadPendingPoints(tripId: trip.tripId)
        guard !pending.isEmpty else { return }
        let chunkId = UUID()
        do {
            let data = try JSONEncoder.iso.encode(pending)
            let sealed = try ArchiveCrypto.seal(plaintext: data, objectId: chunkId, archiveKey: ArchiveCrypto.archiveKey())
            let url = store.sealedChunkURL(tripId: trip.tripId, chunkId: chunkId)
            try store.writeProtected(sealed.blob, to: url)
            trip.chunks.append(TrackChunk(
                chunkId: chunkId,
                tripId: trip.tripId,
                seq: trip.chunks.count,
                startedAt: pending.first!.at,
                endedAt: pending.last!.at,
                pointCount: pending.count,
                sha256: sealed.sha256,
                byteSize: sealed.blob.count,
                localPath: url.path,
                uploadState: .queued,
                receipts: []
            ))
        } catch {
            statusMessage = "Pending track points from an interrupted trip could not be sealed."
        }
    }

    private func recoverLooseSealedChunks(_ trip: inout TripRecord) {
        for url in store.leftoverSealedChunks(tripId: trip.tripId) {
            guard let chunkId = UUID(uuidString: url.deletingPathExtension().lastPathComponent) else { continue }
            if trip.chunks.contains(where: { $0.chunkId == chunkId }) { continue }
            guard let blob = try? Data(contentsOf: url) else { continue }
            let digest = SHA256.hash(data: blob).map { String(format: "%02x", $0) }.joined()
            trip.chunks.append(TrackChunk(
                chunkId: chunkId,
                tripId: trip.tripId,
                seq: trip.chunks.count,
                startedAt: trip.startedAt,
                endedAt: Date(),
                pointCount: 0,
                sha256: digest,
                byteSize: blob.count,
                localPath: url.path,
                uploadState: .queued,
                receipts: []
            ))
        }
    }

    private func sealTripObjects(_ trip: TripRecord) throws -> TripRecord {
        var next = trip
        let key = try ArchiveCrypto.archiveKey()
        let eventId = next.eventBatch?.objectId ?? UUID()
        let eventData = try JSONEncoder.iso.encode(next.events)
        let sealedEvents = try ArchiveCrypto.seal(plaintext: eventData, objectId: eventId, archiveKey: key)
        let eventURL = store.sealedEventsURL(tripId: next.tripId, objectId: eventId)
        try store.writeProtected(sealedEvents.blob, to: eventURL)
        next.eventBatch = SealedBatch(
            objectId: eventId,
            sha256: sealedEvents.sha256,
            byteSize: sealedEvents.blob.count,
            localPath: eventURL.path,
            uploadState: .queued,
            deletedAt: nil,
            receipts: next.eventBatch?.receipts ?? []
        )
        let manifestId = next.manifest?.objectId ?? UUID()
        let manifestBody: [String: Any] = [
            "trip_id": next.tripId.uuidString.lowercased(),
            "clips": next.clips.map { ["id": $0.clipId.uuidString.lowercased(), "sha256": $0.sha256, "locked": $0.locked] },
            "track_chunks": next.chunks.map { ["id": $0.chunkId.uuidString.lowercased(), "sha256": $0.sha256] },
            "events": [["id": eventId.uuidString.lowercased(), "sha256": sealedEvents.sha256]]
        ]
        let manifestData = try JSONSerialization.data(withJSONObject: manifestBody, options: [.sortedKeys])
        let sealedManifest = try ArchiveCrypto.seal(plaintext: manifestData, objectId: manifestId, archiveKey: key)
        let manifestURL = store.sealedManifestURL(tripId: next.tripId, objectId: manifestId)
        try store.writeProtected(sealedManifest.blob, to: manifestURL)
        next.manifest = SealedBatch(
            objectId: manifestId,
            sha256: sealedManifest.sha256,
            byteSize: sealedManifest.blob.count,
            localPath: manifestURL.path,
            uploadState: .queued,
            deletedAt: nil,
            receipts: next.manifest?.receipts ?? []
        )
        return next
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

