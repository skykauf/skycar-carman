import AVKit
import MapKit
import SwiftUI

struct TripsView: View {
    @EnvironmentObject var model: AppModel
    @State private var filter = "all"

    var body: some View {
        NavigationStack {
            List(filtered) { trip in
                NavigationLink {
                    TripDetailView(tripId: trip.tripId)
                } label: {
                    VStack(alignment: .leading) {
                        Text(trip.startedAt.formatted())
                        Text("\(Int(trip.distanceM)) m · \(trip.clips.count) clips · \(trip.uploadState.rawValue)")
                            .font(.footnote)
                        if trip.locked { Text("Incident locked").font(.caption).foregroundStyle(.red) }
                    }
                }
            }
            .navigationTitle("Trips")
            .toolbar {
                Picker("Filter", selection: $filter) {
                    Text("All").tag("all")
                    Text("Open").tag("open")
                    Text("Incidents").tag("incidents")
                }
            }
        }
    }

    private var filtered: [TripRecord] {
        model.trips.filter { trip in
            switch filter {
            case "open": return trip.uploadState != .deletedLocal
            case "incidents": return trip.locked
            default: return true
            }
        }
    }
}

struct TripDetailView: View {
    @EnvironmentObject var model: AppModel
    let tripId: UUID

    var trip: TripRecord? { model.trips.first { $0.tripId == tripId } }

    var body: some View {
        if let trip {
            List {
                Section("Track") {
                    Text("\(trip.chunks.reduce(0) { $0 + $1.pointCount }) points · \(trip.videoGapCount) video gaps")
                    if trip.uploadState == .deletedLocal {
                        Text("Local files were deleted after every required destination confirmed.")
                    }
                }
                Section("Clips") {
                    ForEach(trip.clips) { clip in
                        VStack(alignment: .leading) {
                            Text("Clip \(clip.index) · \(clip.durationMs) ms · \(clip.uploadState.rawValue)")
                            if clip.locked { Text("Locked \(clip.lockReason ?? "")") }
                            ForEach(clip.receipts, id: \.receiptId) { receipt in
                                Text("\(receipt.destinationId) \(receipt.sha256.prefix(12))…")
                                    .font(.caption)
                            }
                            if clip.uploadState != .deletedLocal {
                                NavigationLink("Play local clip") {
                                    LocalPlayerView(tripId: trip.tripId, clip: clip)
                                }
                                if let url = shareURL(trip: trip, clip: clip) {
                                    ShareLink(item: url) { Text("Export clip") }
                                }
                            }
                        }
                    }
                }
            }
            .navigationTitle("Trip")
        } else {
            Text("Trip missing")
        }
    }

    private func shareURL(trip: TripRecord, clip: ClipRecord) -> URL? {
        let sealed = model.store.sealedClipURL(tripId: trip.tripId, clipId: clip.clipId)
        guard FileManager.default.fileExists(atPath: sealed.path) else { return nil }
        return sealed
    }
}

struct LocalPlayerView: View {
    @EnvironmentObject var model: AppModel
    let tripId: UUID
    let clip: ClipRecord
    @State private var player: AVPlayer?

    var body: some View {
        Group {
            if let player {
                VideoPlayer(player: player)
            } else {
                Text("Decrypting…")
            }
        }
        .onAppear(perform: open)
    }

    private func open() {
        let sealedURL = model.store.sealedClipURL(tripId: tripId, clipId: clip.clipId)
        guard let blob = try? Data(contentsOf: sealedURL),
              let key = try? ArchiveCrypto.archiveKey(),
              let plain = try? ArchiveCrypto.open(blob: blob, archiveKey: key) else { return }
        let tmp = FileManager.default.temporaryDirectory.appendingPathComponent("\(clip.clipId.uuidString).mov")
        try? plain.write(to: tmp, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
        player = AVPlayer(url: tmp)
    }
}
