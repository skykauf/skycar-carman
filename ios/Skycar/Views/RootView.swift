import SwiftUI

struct RootView: View {
    @EnvironmentObject var model: AppModel

    var body: some View {
        Group {
            if !model.settings.onboardingDone {
                OnboardingView()
            } else if model.recording {
                RecordingView()
            } else {
                TabView {
                    RecordView().tabItem { Label("Record", systemImage: "video") }
                    TripsView().tabItem { Label("Trips", systemImage: "map") }
                    UploadsView().tabItem { Label("Uploads", systemImage: "arrow.up.circle") }
                    SettingsView().tabItem { Label("Settings", systemImage: "gear") }
                }
            }
        }
    }
}

struct OnboardingView: View {
    @EnvironmentObject var model: AppModel
    @State private var pairingCode = ""
    @State private var step = 0

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            if step == 0 {
                Text("Skycar").font(.largeTitle.bold())
                Text("Start while parked. Keep Skycar open on the phone. Navigate on CarPlay. Recordings stay in Skycar until every required destination confirms, then they are deleted from the phone. They are never saved to Photos.")
                Button("Continue") { step = 1 }
            } else if step == 1 {
                Text("Permissions").font(.title.bold())
                Text("Skycar asks for Camera, Location, and Local Network. It never asks for Photo Library access. Microphone stays off unless you later enable cabin audio, and it stays off while CarPlay is connected.")
                Button("Create archive key") {
                    step = 2
                    Task { await model.completeOnboarding(pairingCode: nil) }
                }
            } else {
                Text("Recovery phrase").font(.title.bold())
                Text("Write this down once. It is the only way to decrypt the archive on a new phone. It is not stored on the server.")
                Text(model.recoveryPhrase ?? "Creating…").font(.system(.body, design: .monospaced))
                TextField("Pairing code from the home server console", text: $pairingCode)
                    .textInputAutocapitalization(.characters)
                TextField("Home server URL", text: $model.settings.homeServerURL)
                    .textInputAutocapitalization(.never)
                Button("Finish setup") {
                    Task { await model.completeOnboarding(pairingCode: pairingCode) }
                }
            }
            Spacer()
        }
        .padding()
    }
}
