import SwiftUI

struct RootView: View {
    @EnvironmentObject var model: AppModel

    var body: some View {
        Group {
            if !model.settings.onboardingDone {
                OnboardingView()
            } else {
                TabView {
                    RecordView().tabItem { Label("Record", systemImage: "video") }
                    TripsView().tabItem { Label("Trips", systemImage: "map") }
                    UploadsView().tabItem { Label("Uploads", systemImage: "arrow.up.circle") }
                    SettingsView().tabItem { Label("Settings", systemImage: "gear") }
                }
                .overlay {
                    if model.recording {
                        RecordingView()
                    }
                }
            }
        }
    }
}

struct OnboardingView: View {
    @EnvironmentObject var model: AppModel
    @State private var pairingCode = ""
    @State private var restorePhrase = ""
    @State private var savedPhrase = false
    @State private var restored = false
    @State private var step = 0

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                if step == 0 {
                    Text("Skycar").font(.largeTitle.bold())
                    Text("Start while parked. Keep Skycar open on the phone. Navigate on CarPlay. Recordings stay in Skycar until every required destination confirms, then they are deleted from the phone. They are never saved to Photos.")
                    Button("Continue") { step = 1 }
                } else if step == 1 {
                    Text("Permissions").font(.title.bold())
                    Text("Skycar asks for Camera, Location, and Local Network. It never asks for Photo Library access. Microphone stays off unless you later enable cabin audio, and it stays off while CarPlay is connected.")
                    Button("Allow access and continue") {
                        Task {
                            await model.requestSetupPermissions()
                            step = 2
                        }
                    }
                } else if step == 2 {
                    Text("Archive key").font(.title.bold())
                    Text("Create a new archive key, or restore one from a recovery phrase written down earlier.")
                    Button("Create archive key") {
                        model.createArchiveKey()
                        restored = false
                        step = 3
                    }
                    TextField("Recovery phrase", text: $restorePhrase, axis: .vertical)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                    Button("Restore from phrase") {
                        if model.restoreArchive(phrase: restorePhrase) {
                            restored = true
                            savedPhrase = true
                            step = 3
                        }
                    }
                    if !model.statusMessage.isEmpty {
                        Text(model.statusMessage).font(.footnote)
                    }
                } else {
                    if restored {
                        Text("Archive restored").font(.title.bold())
                        Text("This phone can open clips sealed with that recovery phrase. The phrase is not stored in the trip list.")
                    } else {
                        Text("Recovery phrase").font(.title.bold())
                        Text("Write this down once. It is the only way to decrypt the archive on a new phone. It is not stored on the server.")
                        Text(model.recoveryPhrase ?? "Creating…")
                            .font(.system(.body, design: .monospaced))
                            .textSelection(.enabled)
                        Toggle("I wrote this recovery phrase down", isOn: $savedPhrase)
                    }
                    TextField("Pairing code from the home server console", text: $pairingCode)
                        .textInputAutocapitalization(.characters)
                    TextField("Home server URL", text: $model.settings.homeServerURL)
                        .textInputAutocapitalization(.never)
                    Text("Placeholder example: https://skycar.home.arpa")
                        .font(.footnote)
                    Button("Pair this phone") {
                        Task { await model.pair(code: pairingCode) }
                    }
                    .disabled(pairingCode.isEmpty)
                    Button("Finish setup") {
                        Task { await model.finishOnboarding(pairingCode: pairingCode) }
                    }
                    .disabled(!savedPhrase || (!restored && (model.recoveryPhrase ?? "").split(separator: " ").count != 24))
                    if !model.recordedPin.isEmpty {
                        Text("TLS pin \(model.recordedPin)")
                            .font(.system(.footnote, design: .monospaced))
                            .textSelection(.enabled)
                        Text("Compare this pin with the SPKI pin printed by the home server.")
                            .font(.footnote)
                    }
                    if !model.statusMessage.isEmpty {
                        Text(model.statusMessage).font(.footnote)
                    }
                }
            }
            .padding()
        }
    }
}
