import Foundation
import Network

final class LocalNetworkGate {
    private var browser: NWBrowser?

    func request() {
        browser?.cancel()
        let parameters = NWParameters.tcp
        parameters.includePeerToPeer = true
        let browser = NWBrowser(for: .bonjour(type: "_skycar._tcp", domain: nil), using: parameters)
        browser.stateUpdateHandler = { _ in }
        browser.browseResultsChangedHandler = { _, _ in }
        browser.start(queue: .main)
        self.browser = browser
        DispatchQueue.main.asyncAfter(deadline: .now() + 4) { [weak self] in
            self?.browser?.cancel()
            self?.browser = nil
        }
    }
}
