// HubCam: an iPhone camera the hub can see and focus.
//
// Operator, 2026-12-15: the microscope's iPhone ran IP Camera Lite, which streams but cannot be focused from the
// hub ("the ordinary Camera app focuses with one tap - can't we use that?"). This app streams MJPEG like it did, on
// the same port (8081, so hub/usbfwd.py and the `microscope` netcam entry keep working), and takes the camera's own
// focus and exposure commands over HTTP:
//
//   GET /  or /stream.mjpg          MJPEG stream
//   GET /photo.jpg                  one full-quality JPEG
//   GET /status                     JSON: focus mode, lens position, adjusting, ISO, exposure, size
//   GET /focus?x=0.5&y=0.5          tap-to-focus at that point (0..1 of the picture), waits until it settles
//   GET /focus/continuous           continuous autofocus
//   GET /focus/lock                 keep the lens where it is
//   GET /focus/lens?p=0.83          lock the lens at a position (0 near .. 1 far)
//   GET /exposure?x=0.5&y=0.5       expose for that point
//
// Every request needs ?key=<key> (or header X-Key) when a key is set in the app.
import AVFoundation
import CoreImage
import Network
import UIKit

final class CameraServer: NSObject, AVCaptureVideoDataOutputSampleBufferDelegate {
    let session = AVCaptureSession()
    private var device: AVCaptureDevice?
    private let output = AVCaptureVideoDataOutput()
    private let queue = DispatchQueue(label: "hubcam.camera")
    private let netQueue = DispatchQueue(label: "hubcam.net")
    private let ci = CIContext()
    private var listener: NWListener?
    private var streams: [NWConnection] = []
    private var lastJPEG = Data()
    private var lastSent = Date.distantPast
    private var size = CGSize.zero
    var key: String { UserDefaults.standard.string(forKey: "key") ?? "" }
    var fps: Double = 10
    var port: UInt16 = 8081

    func start() {
        queue.async { self.configure(); self.session.startRunning() }
        let params = NWParameters.tcp
        params.allowLocalEndpointReuse = true
        listener = try? NWListener(using: params, on: NWEndpoint.Port(rawValue: port)!)
        listener?.newConnectionHandler = { [weak self] c in self?.accept(c) }
        listener?.start(queue: netQueue)
    }

    private func configure() {
        session.beginConfiguration()
        session.sessionPreset = .hd1920x1080
        guard let cam = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: .back),
              let input = try? AVCaptureDeviceInput(device: cam), session.canAddInput(input) else {
            session.commitConfiguration(); return
        }
        session.addInput(input)
        device = cam
        output.videoSettings = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA]
        output.alwaysDiscardsLateVideoFrames = true
        output.setSampleBufferDelegate(self, queue: queue)
        if session.canAddOutput(output) { session.addOutput(output) }
        session.commitConfiguration()
    }

    // MARK: frames
    func captureOutput(_ output: AVCaptureOutput, didOutput buffer: CMSampleBuffer, from c: AVCaptureConnection) {
        guard Date().timeIntervalSince(lastSent) >= 1.0 / fps,
              let pixels = CMSampleBufferGetImageBuffer(buffer) else { return }
        lastSent = Date()
        let image = CIImage(cvPixelBuffer: pixels)
        size = image.extent.size
        guard let space = CGColorSpace(name: CGColorSpace.sRGB),
              let jpeg = ci.jpegRepresentation(of: image, colorSpace: space,
                                                options: [kCGImageDestinationLossyCompressionQuality as CIImageRepresentationOption: 0.75])
        else { return }
        netQueue.async {
            self.lastJPEG = jpeg
            let part = "--frame\r\nContent-Type: image/jpeg\r\nContent-Length: \(jpeg.count)\r\n\r\n".data(using: .utf8)! + jpeg
                + "\r\n".data(using: .utf8)!
            for c in self.streams {
                c.send(content: part, completion: .contentProcessed { [weak self] err in
                    if err != nil { self?.drop(c) }
                })
            }
        }
    }

    private func drop(_ c: NWConnection) {
        netQueue.async { self.streams.removeAll { $0 === c }; c.cancel() }
    }

    // MARK: HTTP
    private func accept(_ c: NWConnection) {
        c.start(queue: netQueue)
        c.receive(minimumIncompleteLength: 1, maximumLength: 16384) { [weak self] data, _, _, _ in
            guard let self, let data, let text = String(data: data, encoding: .utf8),
                  let line = text.split(separator: "\r\n").first else { c.cancel(); return }
            let parts = line.split(separator: " ")
            guard parts.count >= 2, let url = URLComponents(string: String(parts[1])) else { c.cancel(); return }
            var query: [String: String] = [:]
            for item in url.queryItems ?? [] { query[item.name] = item.value ?? "" }
            let header = text.split(separator: "\r\n").first { $0.lowercased().hasPrefix("x-key:") }
            let given = query["key"] ?? header.map { String($0.dropFirst(6)).trimmingCharacters(in: .whitespaces) } ?? ""
            if !self.key.isEmpty && given != self.key { self.reply(c, 403, ["error": "key"]); return }
            self.route(url.path, query, c)
        }
    }

    private func route(_ path: String, _ q: [String: String], _ c: NWConnection) {
        switch path {
        case "/", "/stream.mjpg", "/video":
            let head = "HTTP/1.1 200 OK\r\nContent-Type: multipart/x-mixed-replace; boundary=frame\r\n"
                + "Cache-Control: no-cache\r\nConnection: close\r\n\r\n"
            c.send(content: head.data(using: .utf8), completion: .contentProcessed { _ in })
            streams.append(c)
        case "/photo.jpg", "/shot.jpg":
            let body = lastJPEG
            let head = "HTTP/1.1 200 OK\r\nContent-Type: image/jpeg\r\nContent-Length: \(body.count)\r\nConnection: close\r\n\r\n"
            c.send(content: head.data(using: .utf8)! + body, completion: .contentProcessed { _ in c.cancel() })
        case "/status":
            reply(c, 200, status())
        case "/focus":
            let p = CGPoint(x: Double(q["x"] ?? "0.5") ?? 0.5, y: Double(q["y"] ?? "0.5") ?? 0.5)
            adjust { d in
                if d.isFocusPointOfInterestSupported { d.focusPointOfInterest = p }
                if d.isFocusModeSupported(.autoFocus) { d.focusMode = .autoFocus }
            }
            settleThenReply(c)
        case "/focus/continuous":
            adjust { d in if d.isFocusModeSupported(.continuousAutoFocus) { d.focusMode = .continuousAutoFocus } }
            reply(c, 200, status())
        case "/focus/lock":
            adjust { d in if d.isFocusModeSupported(.locked) { d.focusMode = .locked } }
            reply(c, 200, status())
        case "/focus/lens":
            let p = Float(q["p"] ?? "") ?? -1
            guard (0...1).contains(p) else { reply(c, 400, ["error": "p must be 0..1"]); return }
            queue.async {
                guard let d = self.device, (try? d.lockForConfiguration()) != nil else { return }
                d.setFocusModeLocked(lensPosition: p) { _ in
                    d.unlockForConfiguration()
                    self.netQueue.async { self.reply(c, 200, self.status()) }
                }
            }
        case "/exposure":
            let p = CGPoint(x: Double(q["x"] ?? "0.5") ?? 0.5, y: Double(q["y"] ?? "0.5") ?? 0.5)
            adjust { d in
                if d.isExposurePointOfInterestSupported { d.exposurePointOfInterest = p }
                if d.isExposureModeSupported(.autoExpose) { d.exposureMode = .autoExpose }
            }
            reply(c, 200, status())
        default:
            reply(c, 404, ["error": "unknown path", "paths": "/stream.mjpg /photo.jpg /status /focus?x=&y= "
                           + "/focus/continuous /focus/lock /focus/lens?p= /exposure?x=&y="])
        }
    }

    private func adjust(_ change: @escaping (AVCaptureDevice) -> Void) {
        queue.sync {
            guard let d = device, (try? d.lockForConfiguration()) != nil else { return }
            change(d)
            d.unlockForConfiguration()
        }
    }

    private func settleThenReply(_ c: NWConnection, tries: Int = 0) {
        netQueue.asyncAfter(deadline: .now() + 0.15) {
            if (self.device?.isAdjustingFocus ?? false) && tries < 30 {
                self.settleThenReply(c, tries: tries + 1)
            } else {
                self.reply(c, 200, self.status())
            }
        }
    }

    private func status() -> [String: Any] {
        guard let d = device else { return ["error": "no camera"] }
        let modes: [AVCaptureDevice.FocusMode: String] = [.locked: "locked", .autoFocus: "auto",
                                                         .continuousAutoFocus: "continuous"]
        return ["focus_mode": modes[d.focusMode] ?? "?", "lens_position": d.lensPosition,
                "adjusting": d.isAdjustingFocus, "iso": d.iso, "exposure_s": d.exposureDuration.seconds,
                "focus_point": [d.focusPointOfInterest.x, d.focusPointOfInterest.y],
                "size": [Int(size.width), Int(size.height)], "fps": fps]
    }

    private func reply(_ c: NWConnection, _ code: Int, _ body: [String: Any]) {
        let json = (try? JSONSerialization.data(withJSONObject: body)) ?? Data()
        let head = "HTTP/1.1 \(code) \(code == 200 ? "OK" : "Error")\r\nContent-Type: application/json\r\n"
            + "Content-Length: \(json.count)\r\nConnection: close\r\n\r\n"
        c.send(content: head.data(using: .utf8)! + json, completion: .contentProcessed { _ in c.cancel() })
    }
}
