import SwiftUI

@main
struct SkycarApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @StateObject private var model = AppModel()
    @Environment(\.scenePhase) private var scenePhase

    var body: some Scene {
        WindowGroup {
            RootView()
                .environmentObject(model)
                .onChange(of: scenePhase) { _, phase in
                    if phase == .active {
                        model.resumeIfForeground()
                        Task { await model.syncNow() }
                    } else if phase == .background, model.recording {
                        model.capture.onInterrupted?()
                    }
                }
        }
    }
}
