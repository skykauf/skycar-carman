import AVFoundation
import SwiftUI
import UIKit

struct CameraPreview: UIViewRepresentable {
    let session: AVCaptureSession

    func makeUIView(context: Context) -> PreviewView {
        let view = PreviewView()
        view.previewLayer.session = session
        view.previewLayer.videoGravity = .resizeAspectFill
        return view
    }

    func updateUIView(_ uiView: PreviewView, context: Context) {
        uiView.previewLayer.session = session
    }

    final class PreviewView: UIView {
        override class var layerClass: AnyClass { AVCaptureVideoPreviewLayer.self }
        var previewLayer: AVCaptureVideoPreviewLayer { layer as! AVCaptureVideoPreviewLayer }
    }
}

struct RecordView: View {
    @EnvironmentObject var model: AppModel

    var body: some View {
        VStack(spacing: 12) {
            if model.cameraDenied {
                Text("Camera access is off. Open Settings to allow Skycar to record.")
                Button("Open Settings") {
                    if let url = URL(string: UIApplication.openSettingsURLString) {
                        UIApplication.shared.open(url)
                    }
                }
            } else {
                CameraPreview(session: model.capture.session)
                    .overlay(alignment: .center) {
                        Rectangle().fill(.white.opacity(0.35)).frame(height: 1)
                    }
                    .frame(maxHeight: 280)
                Text(model.previewDark ? "Window looks dark or blocked. Check the dock before starting." : "Horizon guide on. Rear camera preview.")
                    .font(.footnote)
                Text("Free space \(ByteCountFormatter.string(fromByteCount: model.store.freeBytes(), countStyle: .file)) · about \(TripRules.estimatedMinutes(freeBytes: model.store.freeBytes(), quality: model.settings.videoQuality)) min")
                Text(model.uploads.homeReachable ? "Home reachable" : "Home queued only")
                if model.settings.destinationPolicy != .home {
                    Text(model.uploads.cloudReachable ? "Cloud reachable" : "Cloud queued only")
                }
                Text("CarPlay stays on the car screen. Leave Skycar in the foreground while driving.")
                    .font(.footnote)
                Button("Start trip") {
                    Task { await model.startTrip() }
                }
                .buttonStyle(.borderedProminent)
                if let summary = model.lastSummary {
                    TripSummaryView(trip: summary)
                }
            }
            if !model.statusMessage.isEmpty {
                Text(model.statusMessage).font(.footnote)
            }
        }
        .padding()
        .navigationTitle("Record")
        .task { await model.preparePreview() }
    }
}

struct RecordingView: View {
    @EnvironmentObject var model: AppModel
    @State private var confirmStop = false

    var body: some View {
        ZStack {
            CameraPreview(session: model.capture.session)
                .ignoresSafeArea()
            Color.black.opacity(0.28).ignoresSafeArea()
            VStack(spacing: 20) {
                if model.pausedByInterrupt {
                    Text("Recording paused").font(.largeTitle.bold())
                    Text("Track may still be logging. Resume only when parked and it is safe to use the phone.")
                    Button("Resume") { model.resumeIfForeground() }
                } else {
                    Text(timeString(model.elapsed)).font(.system(size: 44, weight: .bold, design: .monospaced))
                    Text(model.gpsLocked ? "GPS lock" : "Waiting for GPS")
                    Text("Segments \(model.segmentCount)")
                    Button("Lock incident") { model.lockIncident(reason: "manual") }
                        .font(.title.bold())
                        .padding()
                        .background(.red)
                        .foregroundStyle(.white)
                        .clipShape(RoundedRectangle(cornerRadius: 16))
                    Button("Stop") { confirmStop = true }
                }
            }
            .padding()
            .foregroundStyle(.white)
            .shadow(radius: 6)
        }
        .statusBarHidden(true)
        .confirmationDialog("Stop this trip?", isPresented: $confirmStop) {
            Button("Stop trip", role: .destructive) { model.stopTrip(reason: "manual") }
        }
        .onAppear { UIScreen.main.brightness = 0.45 }
        .onDisappear { UIScreen.main.brightness = 0.5 }
    }

    private func timeString(_ t: TimeInterval) -> String {
        let s = Int(t)
        return String(format: "%02d:%02d:%02d", s / 3600, (s % 3600) / 60, s % 60)
    }
}

struct TripSummaryView: View {
    @EnvironmentObject var model: AppModel
    let trip: TripRecord

    var body: some View {
        VStack(alignment: .leading) {
            Text("Trip saved in Skycar").font(.headline)
            Text("Duration \(Int((trip.endedAt ?? Date()).timeIntervalSince(trip.startedAt))) s · \(Int(trip.distanceM)) m · \(trip.clips.count) clips")
            if model.uploads.homeReachable || model.uploads.cloudReachable {
                Text("Upload started for reachable destinations.")
            } else {
                Text("This trip is stored only in Skycar on the phone and will upload when a required destination is reachable.")
            }
        }
    }
}
