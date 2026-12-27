import AVFoundation
import CoreMotion
import Foundation
import UIKit

final class CaptureController: NSObject, AVCaptureFileOutputRecordingDelegate {
    let session = AVCaptureSession()
    private let movieOutput = AVCaptureMovieFileOutput()
    private let motion = CMMotionManager()
    private var rotateTimer: Timer?
    var onSegmentFinished: ((URL, Date, Date, Bool) -> Void)?
    var onInterrupted: (() -> Void)?
    var onImpact: (() -> Void)?
    private(set) var isRecording = false
    private var segmentStarted = Date()
    private var includeAudio = false
    private var currentURL: URL?

    func configure(quality: String, cabinAudio: Bool, carPlayConnected: Bool) throws {
        session.beginConfiguration()
        session.inputs.forEach { session.removeInput($0) }
        session.outputs.forEach { session.removeOutput($0) }
        session.sessionPreset = quality == "4k" ? .hd4K3840x2160 : .hd1920x1080
        guard let camera = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: .back) else {
            throw CaptureError.noCamera
        }
        let videoInput = try AVCaptureDeviceInput(device: camera)
        if session.canAddInput(videoInput) { session.addInput(videoInput) }
        includeAudio = cabinAudio && !carPlayConnected
        if includeAudio, let mic = AVCaptureDevice.default(for: .audio) {
            let audioInput = try AVCaptureDeviceInput(device: mic)
            if session.canAddInput(audioInput) { session.addInput(audioInput) }
        }
        if session.canAddOutput(movieOutput) { session.addOutput(movieOutput) }
        if let connection = movieOutput.connection(with: .video), connection.isVideoOrientationSupported {
            connection.videoOrientation = .landscapeRight
        }
        session.commitConfiguration()
        NotificationCenter.default.addObserver(self, selector: #selector(interrupted), name: .AVCaptureSessionWasInterrupted, object: session)
    }

    func startSession() {
        DispatchQueue.global(qos: .userInitiated).async { self.session.startRunning() }
        startImpactMonitor()
    }

    func stopSession() {
        if movieOutput.isRecording { movieOutput.stopRecording() }
        session.stopRunning()
        rotateTimer?.invalidate()
        motion.stopAccelerometerUpdates()
        isRecording = false
    }

    func startSegment(to url: URL, length: TimeInterval) {
        currentURL = url
        segmentStarted = Date()
        movieOutput.startRecording(to: url, recordingDelegate: self)
        isRecording = true
        rotateTimer?.invalidate()
        rotateTimer = Timer.scheduledTimer(withTimeInterval: length, repeats: false) { [weak self] _ in
            self?.movieOutput.stopRecording()
        }
    }

    func stopSegment() {
        rotateTimer?.invalidate()
        if movieOutput.isRecording { movieOutput.stopRecording() }
    }

    func fileOutput(_ output: AVCaptureFileOutput, didFinishRecordingTo outputFileURL: URL, from connections: [AVCaptureConnection], error: Error?) {
        isRecording = false
        onSegmentFinished?(outputFileURL, segmentStarted, Date(), includeAudio)
    }

    @objc private func interrupted() {
        onInterrupted?()
    }

    private func startImpactMonitor() {
        guard motion.isAccelerometerAvailable else { return }
        motion.accelerometerUpdateInterval = 0.05
        motion.startAccelerometerUpdates(to: .main) { [weak self] data, _ in
            guard let a = data?.acceleration else { return }
            let mag = sqrt(a.x * a.x + a.y * a.y + a.z * a.z)
            if mag > 2.6 { self?.onImpact?() }
        }
    }

    enum CaptureError: Error { case noCamera }
}

final class CarPlayMonitor {
    var connected: Bool {
        AVAudioSession.sharedInstance().currentRoute.outputs.contains { $0.portType == .carAudio }
    }

    func start(_ handler: @escaping (Bool) -> Void) {
        NotificationCenter.default.addObserver(forName: AVAudioSession.routeChangeNotification, object: nil, queue: .main) { _ in
            handler(AVAudioSession.sharedInstance().currentRoute.outputs.contains { $0.portType == .carAudio })
        }
        try? AVAudioSession.sharedInstance().setCategory(.playback, mode: .default, options: [])
        try? AVAudioSession.sharedInstance().setActive(true)
        handler(connected)
    }
}
