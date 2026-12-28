import AVFoundation
import CoreMotion
import CoreVideo
import Foundation
import UIKit

final class CaptureController: NSObject, AVCaptureFileOutputRecordingDelegate, AVCaptureVideoDataOutputSampleBufferDelegate {
    let session = AVCaptureSession()
    private let movieOutput = AVCaptureMovieFileOutput()
    private let videoOutput = AVCaptureVideoDataOutput()
    private let motion = CMMotionManager()
    private let sessionQueue = DispatchQueue(label: "app.skycar.capture")
    private var rotateTimer: Timer?
    var onSegmentFinished: ((URL, Date, Date, Bool) -> Void)?
    var onInterrupted: (() -> Void)?
    var onImpact: (() -> Void)?
    var onPreviewLuma: ((Double) -> Void)?
    private(set) var isRecording = false
    private var peakAccelG: Double?
    private var peakRotationDps: Double?
    private(set) var isConfigured = false
    private var segmentStarted = Date()
    private var includeAudio = false
    private var currentURL: URL?
    private var lastLumaAt = Date.distantPast
    private var configuredQuality: String?
    private var configuredCabinAudio = false
    private var configuredCarPlay = false

    func configure(quality: String, cabinAudio: Bool, carPlayConnected: Bool) throws {
        if isConfigured,
           configuredQuality == quality,
           configuredCabinAudio == cabinAudio,
           configuredCarPlay == carPlayConnected,
           session.inputs.isEmpty == false {
            return
        }
        NotificationCenter.default.removeObserver(self, name: .AVCaptureSessionWasInterrupted, object: session)
        if session.isRunning { session.stopRunning() }
        session.beginConfiguration()
        session.inputs.forEach { session.removeInput($0) }
        session.outputs.forEach { session.removeOutput($0) }
        session.sessionPreset = quality == "4k" ? .hd4K3840x2160 : .hd1920x1080
        guard let camera = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: .back) else {
            session.commitConfiguration()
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
        videoOutput.alwaysDiscardsLateVideoFrames = true
        videoOutput.videoSettings = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_420YpCbCr8BiPlanarFullRange]
        videoOutput.setSampleBufferDelegate(self, queue: sessionQueue)
        if session.canAddOutput(videoOutput) { session.addOutput(videoOutput) }
        if let connection = movieOutput.connection(with: .video), connection.isVideoOrientationSupported {
            connection.videoOrientation = .landscapeRight
        }
        session.commitConfiguration()
        NotificationCenter.default.addObserver(self, selector: #selector(interrupted), name: .AVCaptureSessionWasInterrupted, object: session)
        isConfigured = session.inputs.isEmpty == false
        configuredQuality = quality
        configuredCabinAudio = cabinAudio
        configuredCarPlay = carPlayConnected
        if !isConfigured { throw CaptureError.noCamera }
    }

    func startSession() {
        guard isConfigured else { return }
        sessionQueue.async { [weak self] in
            guard let self, !self.session.isRunning else { return }
            self.session.startRunning()
        }
        startImpactMonitor()
        startMotionLog()
    }

    func waitUntilRunning() async {
        for _ in 0..<30 {
            if session.isRunning { return }
            try? await Task.sleep(nanoseconds: 100_000_000)
        }
    }

    func stopSession() {
        if movieOutput.isRecording { movieOutput.stopRecording() }
        sessionQueue.async { [weak self] in
            self?.session.stopRunning()
        }
        rotateTimer?.invalidate()
        motion.stopAccelerometerUpdates()
        motion.stopDeviceMotionUpdates()
        isRecording = false
    }

    func startSegment(to url: URL, length: TimeInterval) {
        currentURL = url
        segmentStarted = Date()
        if !session.isRunning { session.startRunning() }
        guard !movieOutput.isRecording else { return }
        movieOutput.startRecording(to: url, recordingDelegate: self)
        isRecording = true
        rotateTimer?.invalidate()
        rotateTimer = Timer.scheduledTimer(withTimeInterval: length, repeats: false) { [weak self] _ in
            self?.stopSegment()
        }
    }

    func stopSegment() {
        rotateTimer?.invalidate()
        if movieOutput.isRecording { movieOutput.stopRecording() }
    }

    func fileOutput(_ output: AVCaptureFileOutput, didFinishRecordingTo outputFileURL: URL, from connections: [AVCaptureConnection], error: Error?) {
        isRecording = false
        let finished = onSegmentFinished
        let start = segmentStarted
        let audio = includeAudio
        DispatchQueue.main.async {
            finished?(outputFileURL, start, Date(), audio)
        }
    }

    func captureOutput(_ output: AVCaptureOutput, didOutput sampleBuffer: CMSampleBuffer, from connection: AVCaptureConnection) {
        let now = Date()
        guard now.timeIntervalSince(lastLumaAt) >= 0.8 else { return }
        lastLumaAt = now
        guard let luma = Self.averageLuma(sampleBuffer) else { return }
        DispatchQueue.main.async { [weak self] in
            self?.onPreviewLuma?(luma)
        }
    }

    @objc private func interrupted() {
        onInterrupted?()
    }

    /// Peaks since the last call, then reset. Call on the main thread.
    func takeMotionPeaks() -> (accelG: Double?, rotationDps: Double?) {
        defer {
            peakAccelG = nil
            peakRotationDps = nil
        }
        return (peakAccelG, peakRotationDps)
    }

    private func startMotionLog() {
        guard motion.isDeviceMotionAvailable else { return }
        motion.deviceMotionUpdateInterval = 0.05
        motion.startDeviceMotionUpdates(to: .main) { [weak self] data, _ in
            guard let self, let data else { return }
            let a = data.userAcceleration
            let r = data.rotationRate
            let accel = sqrt(a.x * a.x + a.y * a.y + a.z * a.z)
            let rotation = sqrt(r.x * r.x + r.y * r.y + r.z * r.z) * 180 / .pi
            self.peakAccelG = max(self.peakAccelG ?? 0, accel)
            self.peakRotationDps = max(self.peakRotationDps ?? 0, rotation)
        }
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

    static func averageLuma(_ sampleBuffer: CMSampleBuffer) -> Double? {
        guard let buffer = CMSampleBufferGetImageBuffer(sampleBuffer) else { return nil }
        CVPixelBufferLockBaseAddress(buffer, .readOnly)
        defer { CVPixelBufferUnlockBaseAddress(buffer, .readOnly) }
        guard let base = CVPixelBufferGetBaseAddressOfPlane(buffer, 0) else { return nil }
        let width = CVPixelBufferGetWidthOfPlane(buffer, 0)
        let height = CVPixelBufferGetHeightOfPlane(buffer, 0)
        let stride = CVPixelBufferGetBytesPerRowOfPlane(buffer, 0)
        guard width > 0, height > 0 else { return nil }
        let ptr = base.assumingMemoryBound(to: UInt8.self)
        var total = 0
        var count = 0
        let stepX = max(1, width / 32)
        let stepY = max(1, height / 18)
        for y in strideY(height, stepY) {
            for x in strideX(width, stepX) {
                total += Int(ptr[y * stride + x])
                count += 1
            }
        }
        guard count > 0 else { return nil }
        return Double(total) / Double(count) / 255.0
    }

    private static func strideX(_ width: Int, _ step: Int) -> StrideTo<Int> { stride(from: 0, to: width, by: step) }
    private static func strideY(_ height: Int, _ step: Int) -> StrideTo<Int> { stride(from: 0, to: height, by: step) }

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
