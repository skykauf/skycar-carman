"""Linux checks for the Skycar iPhone app. These do not compile UIKit or talk to a phone."""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from protocol_vectors import (
    oldest_unlocked_clip,
    receipts_match,
    recovery_decode,
    recovery_encode,
    should_stop_for_stationary,
    spki_pin_from_der,
)

ROOT = Path(__file__).resolve().parents[2]
IOS = ROOT / "ios"
APP = IOS / "Skycar"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def bip39_words() -> list[str]:
    text = read(APP / "Crypto" / "BIP39Words.swift")
    return re.findall(r'"([a-z]+)"', text)


class ProjectLayoutTests(unittest.TestCase):
    def test_every_swift_file_is_in_the_xcode_project(self):
        pbx = read(IOS / "Skycar.xcodeproj" / "project.pbxproj")
        swift_files = sorted(path.relative_to(APP).as_posix() for path in APP.rglob("*.swift"))
        self.assertTrue(swift_files)
        for relative in swift_files:
            name = Path(relative).name
            self.assertIn(name, pbx, f"{relative} is missing from project.pbxproj")
            self.assertTrue((APP / relative).is_file())

    def test_shared_scheme_exists(self):
        scheme = IOS / "Skycar.xcodeproj" / "xcshareddata" / "xcschemes" / "Skycar.xcscheme"
        self.assertTrue(scheme.is_file())
        self.assertIn("Skycar.app", read(scheme))

    def test_record_view_imports_uikit(self):
        text = read(APP / "Views" / "RecordView.swift")
        self.assertIn("import UIKit", text)
        self.assertIn("UIApplication", text)
        self.assertIn("UIScreen", text)
        self.assertIn("UIView", text)

    def test_preview_starts_after_configure(self):
        record = read(APP / "Views" / "RecordView.swift")
        model = read(APP / "AppModel.swift")
        capture = read(APP / "Capture" / "CaptureController.swift")
        self.assertNotIn("onAppear { model.capture.startSession() }", record)
        self.assertIn("preparePreview()", record)
        self.assertIn("try capture.configure", model)
        self.assertIn("capture.startSession()", model)
        self.assertIn("guard isConfigured else { return }", capture)
        self.assertIn('phase == .background, model.recording', read(APP / "SkycarApp.swift"))
        self.assertIn("brightness = 0.45", record)

    def test_photos_apis_are_absent(self):
        forbidden = [
            "NSPhotoLibraryUsageDescription",
            "NSPhotoLibraryAddUsageDescription",
            "PHPhotoLibrary",
            "PHAssetCreationRequest",
            "UISaveVideoAtPathToSavedPhotosAlbum",
            "UIImageWriteToSavedPhotosAlbum",
        ]
        blob = []
        for path in list(APP.rglob("*")) + [IOS / "Skycar" / "Info.plist"]:
            if path.is_file() and path.suffix in {".swift", ".plist", ".xcprivacy"}:
                blob.append(read(path))
        joined = "\n".join(blob)
        for item in forbidden:
            self.assertNotIn(item, joined)

    def test_setup_shows_phrase_and_restore(self):
        root = read(APP / "Views" / "RootView.swift")
        settings = read(APP / "Views" / "SettingsView.swift")
        model = read(APP / "AppModel.swift")
        self.assertIn("I wrote this recovery phrase down", root)
        self.assertIn("Restore from phrase", root)
        self.assertIn("Restore archive key", settings)
        self.assertIn("func createArchiveKey()", model)
        self.assertIn("func finishOnboarding", model)
        self.assertNotIn("settings.onboardingDone = true\n        settings.recoveryShown = true", model)
        create = model.split("func createArchiveKey()", 1)[1].split("func restoreArchive", 1)[0]
        self.assertNotIn("onboardingDone = true", create)

    def test_local_network_is_requested(self):
        model = read(APP / "AppModel.swift")
        gate = read(APP / "Network" / "LocalNetworkGate.swift")
        plist = read(APP / "Info.plist")
        self.assertIn("localNetwork.request()", model)
        self.assertIn("_skycar._tcp", gate)
        self.assertIn("NSLocalNetworkUsageDescription", plist)
        self.assertIn("NWBrowser", gate)

    def test_pairing_stores_spki_pin(self):
        home = read(APP / "Upload" / "HomeClient.swift")
        model = read(APP / "AppModel.swift")
        pin = read(APP / "Network" / "TLSPin.swift")
        self.assertIn("settings.tlsPin = pin", model)
        self.assertIn("allowUnpinnedPairing: true", model)
        self.assertIn("waitsForConnectivity: false", model)
        self.assertIn("Pairing failed:", model)
        settings = read(APP / "Views" / "SettingsView.swift")
        self.assertIn("textInputAutocapitalization(.characters)", settings)
        self.assertIn("model.statusMessage", settings)
        self.assertIn("TLSPin.sha256Hex", home + read(APP / "Upload" / "BackgroundTransfer.swift"))
        self.assertIn("subjectPublicKeyInfo", pin)
        self.assertNotIn("SecKeyCopyExternalRepresentation", home)
        signer = read(APP / "Crypto" / "ArchiveCrypto.swift")
        self.assertIn("SecKeyCopyPublicKey(key)", signer)
        self.assertIn("SecKeyCopyExternalRepresentation(publicKey", signer)
        engine = read(APP / "Upload" / "UploadEngine.swift")
        self.assertIn("settings.tlsPin.isEmpty", engine)

    def test_background_upload_session(self):
        transfer = read(APP / "Upload" / "BackgroundTransfer.swift")
        delegate = read(APP / "AppDelegate.swift")
        home = read(APP / "Upload" / "HomeClient.swift")
        self.assertIn("URLSessionConfiguration.background", transfer)
        self.assertIn("uploadTask(with:", transfer)
        self.assertIn("handleEventsForBackgroundURLSession", delegate)
        self.assertIn("BackgroundTransfer.shared.upload", home)
        self.assertIn("waitsForConnectivity = true", transfer)
        self.assertIn("allowsCellularAccess = allowCellular", transfer)
        self.assertIn("allowCellular: false", transfer)

    def test_sealed_events_manifests_and_chunk_delete(self):
        model = read(APP / "AppModel.swift")
        engine = read(APP / "Upload" / "UploadEngine.swift")
        self.assertIn("eventBatch", model)
        self.assertIn("tripManifest", engine)
        self.assertIn("eventBatch", engine)
        self.assertIn("deleteLocalChunk", engine)
        self.assertIn("TripRules.receiptsMatch", engine)
        self.assertIn("in-progress.json", read(APP / "Storage" / "TripStore.swift"))
        self.assertIn("recoverInterruptedTrip", model)
        self.assertIn("recordTestClip", model)
        self.assertIn('stopTrip(reason: "stationary")', model)
        self.assertIn("evictUnlockedIfNeeded", model)
        self.assertIn('stopTrip(reason: "storage")', model)
        self.assertIn("stopCurrentSegmentAndWait()", model)
        self.assertIn("recoverLooseFinishedCaptures()", model)

    def test_trip_detail_map_gaps_and_destination_playback(self):
        trips = read(APP / "Views" / "TripsView.swift")
        model = read(APP / "AppModel.swift")
        home = read(APP / "Upload" / "HomeClient.swift")
        self.assertIn("MapPolyline", trips)
        self.assertIn("camera_gap_start", trips)
        self.assertIn("Play destination copy", trips)
        self.assertIn("Export GPX", trips)
        self.assertIn("func decryptedClipURL", model)
        self.assertIn("fetchObject", home)
        self.assertIn("/v1/objects/", home)

    def test_cloud_clients_and_cellular_policy(self):
        cloud = read(APP / "Upload" / "CloudDestinations.swift")
        engine = read(APP / "Upload" / "UploadEngine.swift")
        settings = read(APP / "Views" / "SettingsView.swift")
        transfer = read(APP / "Upload" / "BackgroundTransfer.swift")
        self.assertIn("func fetch(objectId:", cloud)
        self.assertIn("AWS4-HMAC-SHA256", cloud)
        self.assertIn("x-amz-security-token", cloud)
        self.assertIn("CloudStore.sha256Hex(stored) == sha256", cloud)
        self.assertIn("allowCellularCloud", engine)
        self.assertIn("allowCellularHome", engine)
        self.assertIn("Allow cellular upload to home", settings)
        self.assertIn("Allow cellular upload to cloud", settings)
        self.assertIn("allowCellular: Bool = false", transfer)
        self.assertIn("requiredDestinations.isEmpty ? requiredDestinations()", engine)

    def test_crash_safe_trip_state_and_layout_files(self):
        store = read(APP / "Storage" / "TripStore.swift")
        model = read(APP / "AppModel.swift")
        self.assertIn("pending.json", store)
        self.assertIn("writeClipSidecars", store)
        self.assertIn("savePendingPoints", model)
        self.assertIn("recoverPendingPoints", model)
        self.assertIn("recoverLooseSealedClips", model)
        self.assertIn('clips/\\(clipId.uuidString).json', store)

    def test_home_upload_sends_analysis_fields(self):
        home = read(APP / "Upload" / "HomeClient.swift")
        self.assertIn('"duration_ms"', home)
        self.assertIn('"video_gap_count"', home)
        self.assertIn('"clip_id"', home)
        self.assertIn('"end_reason"', home)
        self.assertIn('"locked"', home)

    def test_app_icon_is_opaque_and_wired(self):
        icon = IOS / "Skycar" / "Assets.xcassets" / "AppIcon.appiconset" / "AppIcon.png"
        pbx = read(IOS / "Skycar.xcodeproj" / "project.pbxproj")
        self.assertTrue(icon.is_file())
        data = icon.read_bytes()
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(data[25], 2)  # RGB, no alpha
        width = int.from_bytes(data[16:20], "big")
        height = int.from_bytes(data[20:24], "big")
        self.assertEqual((width, height), (1024, 1024))
        self.assertIn("Assets.xcassets", pbx)
        self.assertIn("ASSETCATALOG_COMPILER_APPICON_NAME = AppIcon", pbx)

    def test_signing_team_stays_local(self):
        pbx = read(IOS / "Skycar.xcodeproj" / "project.pbxproj")
        self.assertNotIn("DEVELOPMENT_TEAM", pbx)
        self.assertIn("Signing.xcconfig", pbx)
        self.assertIn("ios/Local.xcconfig", read(ROOT / ".gitignore"))

    def test_repo_stays_free_of_secrets_and_real_addresses(self):
        scanned = []
        for path in ROOT.rglob("*"):
            if not path.is_file():
                continue
            if any(part in {".git", "DerivedData", "__pycache__", "node_modules", ".next"} for part in path.parts):
                continue
            if path.suffix.lower() in {".png", ".stl", ".npz", ".jpg"}:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            scanned.append(text)
            self.assertNotRegex(text, r"https://(?!skycar\.home\.arpa|s3\.example\.invalid)[a-z0-9.-]+\.(ts\.net|local)")
            for match in re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", text):
                self.assertEqual(match, "127.0.0.1", f"{path} contains a non-placeholder address")
        joined = "\n".join(scanned)
        self.assertIn("https://skycar.home.arpa", joined)


class ProtocolVectorTests(unittest.TestCase):
    def test_spki_pin_matches_server_print(self):
        key = ec.generate_private_key(ec.SECP256R1())
        subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "skycar.home.arpa")])
        cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(datetime.now(timezone.utc) - timedelta(minutes=1))
            .not_valid_after(datetime.now(timezone.utc) + timedelta(days=2))
            .sign(key, hashes.SHA256())
        )
        der = cert.public_bytes(serialization.Encoding.DER)
        spki = cert.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        expected = hashlib.sha256(spki).hexdigest()
        self.assertEqual(spki_pin_from_der(der), expected)
        raw_key = cert.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.assertNotEqual(hashlib.sha256(raw_key).hexdigest(), expected)
        self.assertNotEqual(hashlib.sha256(der).hexdigest(), expected)

        pem = cert.public_bytes(serialization.Encoding.PEM)
        with tempfile.TemporaryDirectory() as tmp:
            pem_path = Path(tmp) / "tls.crt"
            pem_path.write_bytes(pem)
            server_pin = hashlib.sha256(spki).hexdigest()
            self.assertEqual(spki_pin_from_der(der), server_pin)

    def test_recovery_phrase_roundtrip(self):
        words = bip39_words()
        self.assertEqual(len(words), 2048)
        entropy = bytes(range(32))
        phrase = recovery_encode(entropy, words)
        self.assertEqual(len(phrase.split()), 24)
        self.assertEqual(recovery_decode(phrase, words), entropy)
        bad = phrase.split()
        bad[-1] = words[(words.index(bad[-1]) + 1) % 2048]
        with self.assertRaises(ValueError):
            recovery_decode(" ".join(bad), words)

    def test_receipt_rule_and_stationary_and_loop(self):
        sha = "ab" * 32
        receipts = [{"destinationId": "home", "sha256": sha}]
        self.assertTrue(receipts_match(["home"], receipts, sha))
        self.assertFalse(receipts_match(["home", "cloud"], receipts, sha))
        self.assertFalse(receipts_match(["home"], receipts, "cd" * 32))
        self.assertTrue(should_stop_for_stationary(400, 300, 300, 0.2))
        self.assertFalse(should_stop_for_stationary(400, 300, 20, 0.2))
        self.assertFalse(should_stop_for_stationary(400, 300, 300, 4.0))
        trips = [
            {
                "clips": [
                    {"startedAt": 2, "locked": False, "uploadState": "queued", "localPath": "/b"},
                    {"startedAt": 1, "locked": True, "uploadState": "queued", "localPath": "/a"},
                    {"startedAt": 0, "locked": False, "uploadState": "deleted_local", "localPath": ""},
                ]
            }
        ]
        victim = oldest_unlocked_clip(trips)
        self.assertIsNotNone(victim)
        self.assertEqual(victim["localPath"], "/b")


class ServerPinParityTests(unittest.TestCase):
    def test_python_server_spki_helper_matches_phone_parser(self):
        import sys

        sys.path.insert(0, str(ROOT / "server"))
        from skycar.crypto import spki_pin

        key = ec.generate_private_key(ec.SECP256R1())
        subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "skycar.home.arpa")])
        cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(datetime.now(timezone.utc) - timedelta(minutes=1))
            .not_valid_after(datetime.now(timezone.utc) + timedelta(days=2))
            .sign(key, hashes.SHA256())
        )
        pem = cert.public_bytes(serialization.Encoding.PEM)
        der = cert.public_bytes(serialization.Encoding.DER)
        self.assertEqual(spki_pin(pem), spki_pin_from_der(der))


if __name__ == "__main__":
    unittest.main()
