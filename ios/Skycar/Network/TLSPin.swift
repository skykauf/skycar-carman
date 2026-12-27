import CryptoKit
import Foundation
import Security

enum TLSPin {
    static func sha256Hex(certificate: SecCertificate) -> String? {
        sha256Hex(certificateDER: SecCertificateCopyData(certificate) as Data)
    }

    static func sha256Hex(certificateDER: Data) -> String? {
        guard let spki = subjectPublicKeyInfo(fromCertificate: certificateDER) else { return nil }
        return SHA256.hash(data: spki).map { String(format: "%02x", $0) }.joined()
    }

    static func subjectPublicKeyInfo(fromCertificate der: Data) -> Data? {
        var offset = 0
        guard let certificate = readTLV(der, offset: &offset), certificate.tag == 0x30 else { return nil }
        var certOffset = certificate.valueStart
        guard let tbs = readTLV(der, offset: &certOffset), tbs.tag == 0x30 else { return nil }
        var tbsOffset = tbs.valueStart
        let tbsEnd = tbs.valueStart + tbs.length
        if tbsOffset < tbsEnd, der[tbsOffset] == 0xA0 {
            guard readTLV(der, offset: &tbsOffset) != nil else { return nil }
        }
        for _ in 0..<5 {
            guard tbsOffset < tbsEnd, readTLV(der, offset: &tbsOffset) != nil else { return nil }
        }
        guard tbsOffset < tbsEnd, let spki = readTLV(der, offset: &tbsOffset), spki.tag == 0x30 else { return nil }
        let start = spki.headerStart
        let end = spki.valueStart + spki.length
        guard end <= der.count else { return nil }
        return der.subdata(in: start..<end)
    }

    private struct TLV {
        var tag: UInt8
        var headerStart: Int
        var valueStart: Int
        var length: Int
    }

    private static func readTLV(_ data: Data, offset: inout Int) -> TLV? {
        let headerStart = offset
        guard offset < data.count else { return nil }
        let tag = data[offset]
        offset += 1
        guard offset < data.count else { return nil }
        let first = data[offset]
        offset += 1
        var length = 0
        if first & 0x80 == 0 {
            length = Int(first)
        } else {
            let count = Int(first & 0x7F)
            guard count > 0, count <= 4, offset + count <= data.count else { return nil }
            for _ in 0..<count {
                length = (length << 8) | Int(data[offset])
                offset += 1
            }
        }
        guard length >= 0, offset + length <= data.count else { return nil }
        let valueStart = offset
        offset += length
        return TLV(tag: tag, headerStart: headerStart, valueStart: valueStart, length: length)
    }
}
