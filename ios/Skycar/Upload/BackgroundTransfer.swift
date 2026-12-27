import Foundation

final class BackgroundTransfer: NSObject, URLSessionDelegate, URLSessionTaskDelegate, URLSessionDataDelegate {
    static let shared = BackgroundTransfer()
    static let sessionIdentifier = "app.skycar.sealed-upload"
    static let cellularSessionIdentifier = "app.skycar.sealed-upload.cellular"

    var pinSHA256 = ""
    var pinnedHost = ""
    var allowUnpinned = false
    var recordedPin = ""
    var backgroundCompletion: (() -> Void)?

    private var session: URLSession!
    private var cellularSession: URLSession!
    private var waiters: [Int: CheckedContinuation<(Data, URLResponse), Error>] = [:]
    private var buffers: [Int: Data] = [:]
    private let lock = NSLock()

    private override init() {
        super.init()
        reconnect()
    }

    func reconnect() {
        if session == nil {
            session = makeSession(identifier: Self.sessionIdentifier, allowCellular: false)
        }
        if cellularSession == nil {
            cellularSession = makeSession(identifier: Self.cellularSessionIdentifier, allowCellular: true)
        }
    }

    private func makeSession(identifier: String, allowCellular: Bool) -> URLSession {
        let config = URLSessionConfiguration.background(withIdentifier: identifier)
        config.sessionSendsLaunchEvents = true
        config.isDiscretionary = false
        config.waitsForConnectivity = true
        config.allowsCellularAccess = allowCellular
        config.tlsMinimumSupportedProtocolVersion = .TLSv13
        return URLSession(configuration: config, delegate: self, delegateQueue: nil)
    }

    func upload(request: URLRequest, from file: URL, allowCellular: Bool = false) async throws -> (Data, URLResponse) {
        reconnect()
        var uploadRequest = request
        uploadRequest.httpBody = nil
        uploadRequest.allowsCellularAccess = allowCellular
        let active = allowCellular ? cellularSession! : session!
        return try await withCheckedThrowingContinuation { continuation in
            let task = active.uploadTask(with: uploadRequest, fromFile: file)
            lock.lock()
            waiters[task.taskIdentifier] = continuation
            buffers[task.taskIdentifier] = Data()
            lock.unlock()
            task.resume()
        }
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        lock.lock()
        buffers[dataTask.taskIdentifier, default: Data()].append(data)
        lock.unlock()
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        lock.lock()
        let waiter = waiters.removeValue(forKey: task.taskIdentifier)
        let body = buffers.removeValue(forKey: task.taskIdentifier) ?? Data()
        lock.unlock()
        guard let waiter else { return }
        if let error {
            waiter.resume(throwing: error)
            return
        }
        guard let response = task.response else {
            waiter.resume(throwing: URLError(.badServerResponse))
            return
        }
        waiter.resume(returning: (body, response))
    }

    func urlSessionDidFinishEvents(forBackgroundURLSession session: URLSession) {
        DispatchQueue.main.async {
            self.backgroundCompletion?()
            self.backgroundCompletion = nil
        }
    }

    func urlSession(
        _ session: URLSession,
        didReceive challenge: URLAuthenticationChallenge,
        completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void
    ) {
        let host = challenge.protectionSpace.host
        if pinnedHost.isEmpty || host.caseInsensitiveCompare(pinnedHost) != .orderedSame {
            completionHandler(.performDefaultHandling, nil)
            return
        }
        Pinning.evaluate(
            challenge: challenge,
            pinSHA256: pinSHA256,
            allowUnpinned: allowUnpinned,
            recordedPin: { [weak self] pin in self?.recordedPin = pin },
            completionHandler: completionHandler
        )
    }
}

enum Pinning {
    static func evaluate(
        challenge: URLAuthenticationChallenge,
        pinSHA256: String,
        allowUnpinned: Bool,
        recordedPin: (String) -> Void,
        completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void
    ) {
        guard challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
              let trust = challenge.protectionSpace.serverTrust,
              let chain = SecTrustCopyCertificateChain(trust) as? [SecCertificate],
              let leaf = chain.first,
              let hash = TLSPin.sha256Hex(certificate: leaf) else {
            completionHandler(.cancelAuthenticationChallenge, nil)
            return
        }
        recordedPin(hash)
        if pinSHA256.isEmpty {
            if allowUnpinned {
                completionHandler(.useCredential, URLCredential(trust: trust))
            } else {
                completionHandler(.cancelAuthenticationChallenge, nil)
            }
            return
        }
        if hash == pinSHA256.lowercased() {
            completionHandler(.useCredential, URLCredential(trust: trust))
        } else {
            completionHandler(.cancelAuthenticationChallenge, nil)
        }
    }
}
