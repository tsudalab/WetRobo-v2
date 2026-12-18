# HubCam - an iPhone camera the hub can focus

Replaces IP Camera Lite on the microscope's iPhone (operator, 2026-12-15): the same MJPEG stream on the same
port (8081), plus the camera's own focus and exposure over HTTP - tap-to-focus at a point, lock, lens position.
Endpoints are listed at the top of `HubCam/CameraServer.swift`.

## Build on the Mac (Xcode)

1. Xcode -> File -> New -> Project -> iOS App. Product name `HubCam`, interface SwiftUI, language Swift.
2. Delete the generated `ContentView.swift` and `HubCamApp.swift`; drag in the two files from `HubCam/`.
3. Target -> Info: add `Privacy - Camera Usage Description` = "The hub sees the microscope through this camera."
4. Target -> Signing & Capabilities: Team = your Apple ID (Xcode -> Settings -> Accounts adds it).
5. Plug the iPhone in, pick it as the destination, Run. The first time: on the iPhone, Settings -> General ->
   VPN & Device Management -> trust your developer certificate.
6. Close IP Camera Lite on the phone, open HubCam, keep it in front (Guided Access, as before).

With a free Apple ID the app stops opening after 7 days: plug in and Run again from Xcode.

## From the hub

    curl 'http://127.0.0.1:18091/status'
    curl 'http://127.0.0.1:18091/focus?x=0.5&y=0.5'     # tap at the centre; answers when the lens has settled
    curl 'http://127.0.0.1:18091/focus/lock'
    curl 'http://127.0.0.1:18091/focus/lens?p=0.83'

If a key is typed in the app, add `&key=<key>` (or header `X-Key`). The `microscope` entry in
site/registry/devices.json streams `/` as before; its auth_file was for IP Camera Lite's login.
