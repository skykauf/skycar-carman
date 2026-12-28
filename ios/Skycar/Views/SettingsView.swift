import SwiftUI

struct SettingsView: View {
    @EnvironmentObject var model: AppModel
    @State private var pairingCode = ""
    @State private var restorePhrase = ""
    @State private var cloudAccess = ""
    @State private var cloudSecret = ""
    @State private var cloudToken = ""

    var body: some View {
        NavigationStack {
            Form {
                Section("Destinations") {
                    Picker("Policy", selection: $model.settings.destinationPolicy) {
                        Text("Home only").tag(DestinationPolicy.home)
                        Text("Cloud only").tag(DestinationPolicy.cloud)
                        Text("Home and cloud").tag(DestinationPolicy.homeAndCloud)
                    }
                    TextField("Home server URL", text: $model.settings.homeServerURL)
                        .textInputAutocapitalization(.never)
                    Text("Placeholder example: https://skycar.home.arpa")
                        .font(.footnote)
                    Toggle("Overlay path", isOn: $model.settings.overlayEnabled)
                    TextField("Overlay endpoint", text: $model.settings.overlayURL)
                        .textInputAutocapitalization(.never)
                    TextField("Pairing code", text: $pairingCode)
                        .textInputAutocapitalization(.characters)
                        .autocorrectionDisabled()
                    Button(model.settings.paired ? "Pair again" : "Pair this phone") {
                        Task { await model.pair(code: pairingCode) }
                    }
                    if !model.statusMessage.isEmpty {
                        Text(model.statusMessage).font(.footnote)
                    }
                    if !model.settings.tlsPin.isEmpty {
                        Text("TLS pin \(model.settings.tlsPin)")
                            .font(.system(.footnote, design: .monospaced))
                            .textSelection(.enabled)
                    }
                    Button("Unpair") {
                        model.unpair()
                    }
                }
                Section("Cloud") {
                    Picker("Kind", selection: $model.settings.cloudKind) {
                        Text("S3-compatible").tag("s3")
                        Text("Drive folder").tag("drive")
                    }
                    TextField("Endpoint", text: $model.settings.cloudEndpoint)
                        .textInputAutocapitalization(.never)
                    TextField("Bucket or folder", text: $model.settings.cloudFolder)
                    TextField("S3 region", text: $model.settings.cloudRegion)
                        .textInputAutocapitalization(.never)
                    Toggle("Home server replicates to cloud", isOn: $model.settings.cloudReplicationByHome)
                    Toggle("Allow cellular upload to home", isOn: $model.settings.allowCellularHome)
                    Toggle("Allow cellular upload to cloud", isOn: $model.settings.allowCellularCloud)
                    Text("Cellular upload stays off unless you turn it on for that destination.")
                        .font(.footnote)
                    SecureField("Access key", text: $cloudAccess)
                    SecureField("Secret key", text: $cloudSecret)
                    SecureField("Drive token", text: $cloudToken)
                    Button("Save cloud credentials in Keychain") {
                        let creds = CloudCredentials(accessKey: cloudAccess, secretKey: cloudSecret, token: cloudToken)
                        if let data = try? JSONEncoder().encode(creds) {
                            try? KeychainStore.set(data, account: ArchiveCrypto.cloudAccount)
                        }
                    }
                    Text("Apple Photos and Google Photos are not destinations.")
                        .font(.footnote)
                }
                Section("Capture") {
                    Picker("Quality", selection: $model.settings.videoQuality) {
                        Text("1080p HEVC").tag("1080p")
                        Text("4K").tag("4k")
                    }
                    Stepper("Segment \(model.settings.segmentSeconds) s", value: $model.settings.segmentSeconds, in: 15...180, step: 15)
                    Toggle("Cabin audio", isOn: $model.settings.cabinAudio)
                    Text("Cabin audio stays off while CarPlay is connected, even if this is on.")
                        .font(.footnote)
                    Text("Confirmed uploads are deleted from the phone. That is not a toggle.")
                        .font(.footnote)
                }
                Section("Recovery") {
                    Text("The recovery phrase is shown at setup and is not stored in the trip list.")
                        .font(.footnote)
                    TextField("Restore from recovery phrase", text: $restorePhrase, axis: .vertical)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                    Button("Restore archive key") {
                        _ = model.restoreArchive(phrase: restorePhrase)
                        restorePhrase = ""
                    }
                    if !model.statusMessage.isEmpty {
                        Text(model.statusMessage).font(.footnote)
                    }
                }
                Section("About") {
                    Text("Device \(ArchiveCrypto.deviceId().uuidString)")
                    Text("Version 0.1.0")
                    Button("Save settings") { model.persistSettings() }
                }
            }
            .navigationTitle("Settings")
        }
    }
}
