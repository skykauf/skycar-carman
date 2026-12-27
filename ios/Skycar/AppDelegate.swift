import UIKit

final class AppDelegate: NSObject, UIApplicationDelegate {
    func application(
        _ application: UIApplication,
        handleEventsForBackgroundURLSession identifier: String,
        completionHandler: @escaping () -> Void
    ) {
        guard identifier == BackgroundTransfer.sessionIdentifier || identifier == BackgroundTransfer.cellularSessionIdentifier else {
            completionHandler()
            return
        }
        BackgroundTransfer.shared.reconnect()
        BackgroundTransfer.shared.backgroundCompletion = completionHandler
    }
}
