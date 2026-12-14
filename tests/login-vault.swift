// Use only synthetic values and temporary software keys. Never access
// the Keychain, Secure Enclave, app data, a device or the network.
import CryptoKit
import Darwin
import Foundation

private func check(_ passed: Bool, _ message: String) {
    precondition(passed, message)
}

private func mustFail<T>(_ message: String, _ operation: () throws -> T) {
    do { _ = try operation() }
    catch { return }
    preconditionFailure(message)
}

// In the test sandbox Foundation sometimes returns false even when
// the Time Machine flag is set. Check the files created here.
private func excludedFromBackup(_ url: URL) throws -> Bool {
    if try url.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup == true { return true }
    var bytes = [UInt8](repeating: 0, count: 512)
    let size = getxattr(url.path, "com.apple.metadata:com_apple_backup_excludeItem", &bytes, bytes.count, 0, XATTR_NOFOLLOW)
    guard size > 0 else { return false }
    let marker = try PropertyListSerialization.propertyList(from: Data(bytes.prefix(size)), format: nil)
    return marker as? String == "com.apple.backupd"
}

@main private enum LoginVaultTest {
    static func main() throws {
        let receiver = P256.KeyAgreement.PrivateKey()
        let fake = Data("Синтетическое содержимое для теста входа".utf8)
        let handle = Data("Вымышленный идентификатор ключа".utf8)
        func seal(_ data: Data) throws -> LoginVault.Envelope {
            try .init(sealing: data, wrapped: handle, publicKey: receiver.publicKey)
        }
        func decrypt(_ encrypted: LoginVault.Envelope) throws -> Data {
            try encrypted.open { _, peer in try receiver.sharedSecretFromKeyAgreement(with: peer) }
        }
        let original = try seal(fake)
        try check(decrypt(original) == fake, "Decrypted data differs from the original")
        mustFail("A different key decrypted the payload") {
            try original.open { _, peer in try P256.KeyAgreement.PrivateKey().sharedSecretFromKeyAgreement(with: peer) }
        }
        mustFail("Size limit was not enforced") { try seal(Data(repeating: 1, count: 16000)) }

        let bytes = try JSONEncoder().encode(original)
        let fields = try JSONSerialization.jsonObject(with: bytes) as! [String: Any]
        for field in ["wrapped", "peer", "box", "version"] {
            var changed = fields
            if field == "version" { changed[field] = 1 }
            else {
                var part = Data(base64Encoded: fields[field] as! String)!
                part[part.count - 1] ^= 1
                changed[field] = part.base64EncodedString()
            }
            let bad = try JSONDecoder().decode(LoginVault.Envelope.self,
                                               from: JSONSerialization.data(withJSONObject: changed))
            mustFail("Accepted a modified field named " + field) { try decrypt(bad) }
        }
        print("Verified encryption and rejection of altered keys, versions and payload fields.")

        let fm = FileManager.default
        let parent = URL(fileURLWithPath: fm.currentDirectoryPath, isDirectory: true).appendingPathComponent("drafts")
        let root = parent.appendingPathComponent("vault-test-" + UUID().uuidString)
        try fm.createDirectory(at: root, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        let vault = LoginVault(in: root)
        try check(vault.read() == nil, "Expected nil for a missing record")
        try vault.write(original)
        let folder = try fm.contentsOfDirectory(at: root, includingPropertiesForKeys: nil).first!
        let file = try fm.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil).first!
        for (url, mode) in [(folder, 0o700), (file, 0o600)] {
            let info = try fm.attributesOfItem(atPath: url.path)
            check((info[.posixPermissions] as? NSNumber)?.intValue == mode, "Unexpected file permissions")
            try check(excludedFromBackup(url), "Missing backup exclusion — " + url.lastPathComponent)
        }
        let record = try Data(contentsOf: file)
        check(record.range(of: fake) == nil && record.range(of: fake.base64EncodedData()) == nil, "Found plaintext in the file")
        try check(decrypt(vault.read()!) == fake, "Failed to read the record")
        let next = Data("Другой тестовый вход".utf8)
        try vault.write(seal(next))
        try check(decrypt(vault.read()!) == next, "Failed to update the record")
        try check(fm.contentsOfDirectory(atPath: folder.path).count == 1, "Temporary files remain")
        try fm.setAttributes([.posixPermissions: 0o644], ofItemAtPath: file.path)
        mustFail("Read a world-readable file") { try vault.read() }
        try fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: file.path)
        try Data("???".utf8).write(to: file)
        mustFail("Treated a corrupt record as missing") { try vault.read() }
        try Data(repeating: 1, count: 65537).write(to: file)
        mustFail("Read an oversized file") { try vault.read() }
        try check(vault.forget(), "Failed to delete the test record")
        try check(vault.read() == nil, "Deleted record still exists")
        try check(!vault.forget(), "Failed to recognize a missing record")
        try fm.createSymbolicLink(at: file, withDestinationURL: root.appendingPathComponent("absent"))
        mustFail("Treated a symbolic link as a missing record") { try vault.read() }
        try check(vault.forget(), "Failed to remove the test symlink")
        print("Verified permissions, backup exclusion, updates, corruption handling, size limits, symlinks and deletion.")
    }
}
