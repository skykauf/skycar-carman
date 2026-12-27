import SwiftUI

struct UploadsView: View {
    @EnvironmentObject var model: AppModel

    var body: some View {
        NavigationStack {
            List {
                Section("Queue") {
                    Text("Jobs \(model.uploads.jobs.count)")
                    Text("Bytes remaining \(model.uploads.jobs.reduce(0) { $0 + max($1.byteSize - $1.uploadOffset, 0) })")
                    Text(model.uploads.homeReachable ? "Home path: reachable" : "Home path: none")
                    Text(model.uploads.cloudReachable ? "Cloud path: reachable" : "Cloud path: none")
                    Text(cellularSummary)
                    if let err = model.uploads.lastError {
                        Text("Last integrity or upload error: \(err)").foregroundStyle(.red)
                    }
                }
                Section("Items") {
                    ForEach(model.uploads.jobs) { job in
                        VStack(alignment: .leading) {
                            Text("\(job.objectKind.rawValue) \(job.objectId.uuidString.prefix(8))")
                            Text("\(job.destinationId) · \(job.state.rawValue) · offset \(job.uploadOffset)")
                                .font(.footnote)
                        }
                    }
                }
            }
            .navigationTitle("Uploads")
            .toolbar {
                Button(model.uploads.paused ? "Resume" : "Pause") {
                    model.uploads.paused.toggle()
                    if !model.uploads.paused { Task { await model.syncNow() } }
                }
                Button("Retry failed") { Task { await model.uploads.retryFailed() } }
            }
            .task { await model.syncNow() }
        }
    }

    private var cellularSummary: String {
        let home = model.settings.allowCellularHome ? "on" : "off"
        let cloud = model.settings.allowCellularCloud ? "on" : "off"
        return "Cellular upload: home \(home), cloud \(cloud)."
    }
}
