// HubCam's screen: the live picture (tap it to focus there, as in the Camera app), the address, and the key.
import AVFoundation
import SwiftUI

@main
struct HubCamApp: App {
    var body: some Scene { WindowGroup { ContentView() } }
}

final class Model: ObservableObject {
    let server = CameraServer()
    @Published var key = UserDefaults.standard.string(forKey: "key") ?? "" {
        didSet { UserDefaults.standard.set(key, forKey: "key") }
    }
    init() {
        UIApplication.shared.isIdleTimerDisabled = true      // the phone must not lock while it is the camera
        AVCaptureDevice.requestAccess(for: .video) { ok in if ok { self.server.start() } }
    }
}

struct Preview: UIViewRepresentable {
    let session: AVCaptureSession
    let tap: (CGPoint) -> Void
    func makeUIView(context: Context) -> PreviewView {
        let v = PreviewView()
        v.layer.session = session
        v.layer.videoGravity = .resizeAspect
        v.onTap = tap
        return v
    }
    func updateUIView(_ v: PreviewView, context: Context) {}
}

final class PreviewView: UIView {
    override class var layerClass: AnyClass { AVCaptureVideoPreviewLayer.self }
    override var layer: AVCaptureVideoPreviewLayer { super.layer as! AVCaptureVideoPreviewLayer }
    var onTap: ((CGPoint) -> Void)?
    override init(frame: CGRect) {
        super.init(frame: frame)
        addGestureRecognizer(UITapGestureRecognizer(target: self, action: #selector(tapped(_:))))
    }
    required init?(coder: NSCoder) { fatalError() }
    @objc func tapped(_ g: UITapGestureRecognizer) {
        onTap?(layer.captureDevicePointConverted(fromLayerPoint: g.location(in: self)))
    }
}

struct ContentView: View {
    @StateObject var model = Model()
    var body: some View {
        VStack(spacing: 8) {
            Preview(session: model.server.session) { p in
                var r = URLRequest(url: URL(string: "http://127.0.0.1:8081/focus?x=\(p.x)&y=\(p.y)&key=\(model.key)")!)
                r.timeoutInterval = 5
                URLSession.shared.dataTask(with: r).resume()
            }
            HStack {
                Text("HubCam  port 8081").font(.footnote.monospaced())
                TextField("key (optional)", text: $model.key).textFieldStyle(.roundedBorder)
                    .autocorrectionDisabled().textInputAutocapitalization(.never)
            }.padding(.horizontal)
        }.background(Color.black)
    }
}
