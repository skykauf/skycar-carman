import Foundation

enum TripRules {
    static let stationarySpeedMps = 0.7

    static func receiptsMatch(needed: [String], receipts: [Receipt], sha256: String) -> Bool {
        let required = Set(needed)
        return required.allSatisfy { dest in
            receipts.contains { $0.destinationId == dest && $0.sha256 == sha256 }
        }
    }

    static func shouldStopForStationary(
        elapsed: TimeInterval,
        timeout: TimeInterval,
        stationaryFor: TimeInterval?,
        speedMps: Double?
    ) -> Bool {
        guard timeout > 0, elapsed >= timeout, let stationaryFor, stationaryFor >= timeout else { return false }
        guard let speedMps, speedMps >= 0, speedMps < stationarySpeedMps else { return false }
        return true
    }

    static func oldestUnlockedClip(in trips: [TripRecord]) -> (tripId: UUID, clip: ClipRecord)? {
        var best: (Date, UUID, ClipRecord)?
        for trip in trips {
            for clip in trip.clips where !clip.locked && clip.uploadState != .deletedLocal && !clip.localPath.isEmpty {
                if best == nil || clip.startedAt < best!.0 {
                    best = (clip.startedAt, trip.tripId, clip)
                }
            }
        }
        guard let best else { return nil }
        return (best.1, best.2)
    }

    static func estimatedMinutes(freeBytes: Int64, quality: String) -> Int {
        let bytesPerSecond: Double = quality == "4k" ? 6_000_000 : 1_800_000
        guard freeBytes > 0 else { return 0 }
        return max(0, Int(Double(freeBytes) / bytesPerSecond / 60.0))
    }
}
