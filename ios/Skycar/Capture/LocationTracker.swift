import CoreLocation
import Foundation

final class LocationTracker: NSObject, CLLocationManagerDelegate {
    private let manager = CLLocationManager()
    private var backgroundSession: CLBackgroundActivitySession?
    var onPoint: ((TrackPoint) -> Void)?
    private(set) var lastFix: CLLocation?

    override init() {
        super.init()
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyBestForNavigation
        manager.activityType = .automotiveNavigation
        manager.pausesLocationUpdatesAutomatically = false
        manager.allowsBackgroundLocationUpdates = true
        manager.showsBackgroundLocationIndicator = true
    }

    func requestWhenInUse() {
        manager.requestWhenInUseAuthorization()
    }

    func requestAlwaysIfNeeded() {
        manager.requestAlwaysAuthorization()
    }

    func start() {
        if #available(iOS 17.0, *) {
            backgroundSession = CLBackgroundActivitySession()
        }
        manager.startUpdatingLocation()
        manager.startUpdatingHeading()
    }

    func stop() {
        manager.stopUpdatingLocation()
        backgroundSession?.invalidate()
        backgroundSession = nil
    }

    func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        guard let loc = locations.last else { return }
        lastFix = loc
        let point = TrackPoint(
            at: loc.timestamp,
            lat: loc.coordinate.latitude,
            lon: loc.coordinate.longitude,
            speedMps: loc.speed >= 0 ? loc.speed : nil,
            courseDeg: loc.course >= 0 ? loc.course : nil,
            hAccuracyM: loc.horizontalAccuracy,
            altitudeM: loc.verticalAccuracy >= 0 ? loc.altitude : nil
        )
        onPoint?(point)
    }
}
