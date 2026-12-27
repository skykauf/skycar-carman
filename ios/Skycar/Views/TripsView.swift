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
                    TripMapView(trip: trip)
                        .frame(height: 220)
                        .listRowInsets(EdgeInsets())
                    Text("\(trip.chunks.reduce(0) { $0 + $1.pointCount }) points · \(trip.videoGapCount) video gaps")
                    ForEach(gapMarkers(trip)) { gap in
                        Text("Video gap at \(gap.at.formatted(date: .omitted, time: .standard))")
                            .font(.caption)
                            .foregroundStyle(.orange)
                    }
                    if trip.uploadState == .deletedLocal {
                        Text("Local files were deleted after every required destination confirmed.")
                    }
                    if trip.chunks.contains(where: { $0.uploadState != .deletedLocal }), let url = model.gpxURL(for: trip) {
                        ShareLink(item: url) { Text("Export GPX") }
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
                            NavigationLink(clip.uploadState == .deletedLocal ? "Play destination copy" : "Play local clip") {
                                LocalPlayerView(tripId: trip.tripId, clip: clip)
                            }
                            if clip.uploadState != .deletedLocal, let url = shareURL(trip: trip, clip: clip) {
                                ShareLink(item: url) { Text("Export clip") }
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

    private func gapMarkers(_ trip: TripRecord) -> [TripEvent] {
        trip.events.filter { $0.kind == "camera_gap_start" }
    }
}

struct TripMapView: View {
    @EnvironmentObject var model: AppModel
    let trip: TripRecord

    var body: some View {
        let points = model.trackPoints(for: trip)
        let coords = points.map { CLLocationCoordinate2D(latitude: $0.lat, longitude: $0.lon) }
        let gaps = gapCoordinates(points: points)
        if coords.isEmpty {
            Text("No track points are available for this trip yet.")
                .font(.footnote)
                .padding()
        } else {
            Map {
                MapPolyline(coordinates: coords)
                    .stroke(.blue, lineWidth: 4)
                ForEach(Array(gaps.enumerated()), id: \.offset) { _, item in
                    Marker("Gap", coordinate: item)
                        .tint(.orange)
                }
            }
        }
    }

    private func gapCoordinates(points: [TrackPoint]) -> [CLLocationCoordinate2D] {
        trip.events.filter { $0.kind == "camera_gap_start" }.compactMap { event in
            guard let nearest = points.min(by: { abs($0.at.timeIntervalSince(event.at)) < abs($1.at.timeIntervalSince(event.at)) }) else {
                return nil
            }
            return CLLocationCoordinate2D(latitude: nearest.lat, longitude: nearest.lon)
        }
    }
}

struct LocalPlayerView: View {
    @EnvironmentObject var model: AppModel
    let tripId: UUID
    let clip: ClipRecord
    @State private var player: AVPlayer?
    @State private var failed = false

    var trip: TripRecord? { model.trips.first { $0.tripId == tripId } }

    var body: some View {
        Group {
            if let player {
                VideoPlayer(player: player)
            } else if failed {
                Text("This clip could not be opened. Destination playback needs the archive key on this phone.")
            } else {
                Text("Decrypting…")
            }
        }
        .task { await open() }
    }

    private func open() async {
        guard let trip else { failed = true; return }
        guard let url = await model.decryptedClipURL(trip: trip, clip: clip) else {
            failed = true
            return
        }
        player = AVPlayer(url: url)
    }
}
