# Skycar iOS app

Open `Skycar.xcodeproj` in Xcode on a Mac and run it on a physical iPhone. The Linux build environment cannot compile or install this target.

The app records dashcam video and GPS tracks into Application Support only. It does not include Photo Library usage strings and does not save to Apple Photos or Google Photos. CarPlay is left to Maps and audio apps. Skycar records while it is the foreground app.

Pairing, the home server URL, and cloud credentials are entered on the phone. The placeholder URL is `https://skycar.home.arpa`. Do not commit a real address, token, or recovery phrase.
