import CryptoKit
import Darwin
import Foundation
import LocalAuthentication
import Security

// The app container holds only ciphertext, the ephemeral public key and
// the protected representation of this Mac's Secure Enclave key.
struct LoginVault {
    enum Failure: Error { case unavailable, invalid, storage }
    private static let name = "saved-login-v2"
    private static let limit = 64 * 1024
    private let folder: URL

    init(in support: URL) {
        folder = support.appendingPathComponent("OpenVacMap-Login", isDirectory: true)
    }

    static func local() throws -> Self {
        let support = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                                 appropriateFor: nil, create: true)
        return Self(in: support)
    }

    struct Envelope: Codable {
        private let version: Int
        private let wrapped: Data
        private let peer: Data
        private let box: Data

        private static let purpose = Data("org.openvacmap.app.roborock/saved-login-v2/P256-HKDF-SHA256-AES256GCM".utf8)

        private static func derive(_ secret: SharedSecret, wrapped: Data, peer: Data) -> SymmetricKey {
            secret.hkdfDerivedSymmetricKey(using: SHA256.self, salt: Data(SHA256.hash(data: wrapped)),
                                           sharedInfo: purpose + peer, outputByteCount: 32)
        }

        init(sealing data: Data, wrapped: Data, publicKey: P256.KeyAgreement.PublicKey) throws {
            guard !data.isEmpty, data.count < 16000, !wrapped.isEmpty, wrapped.count <= 16000
            else { throw Failure.invalid }
            version = 2
            self.wrapped = wrapped
            let ephemeral = P256.KeyAgreement.PrivateKey()
            peer = ephemeral.publicKey.x963Representation
            let secret = try ephemeral.sharedSecretFromKeyAgreement(with: publicKey)
            let key = Self.derive(secret, wrapped: wrapped, peer: peer)
            guard let combined = try AES.GCM.seal(data, using: key, authenticating: Self.purpose).combined
            else { throw Failure.invalid }
            box = combined
        }

        func open(agreement: (Data, P256.KeyAgreement.PublicKey) throws -> SharedSecret) throws -> Data {
            guard version == 2, !wrapped.isEmpty, wrapped.count <= 16000, peer.count == 65,
                  box.count > 28, box.count < 16000 + 28 else { throw Failure.invalid }
            let peerKey = try P256.KeyAgreement.PublicKey(x963Representation: peer)
            let secret = try agreement(wrapped, peerKey)
            let key = Self.derive(secret, wrapped: wrapped, peer: peer)
            return try AES.GCM.open(AES.GCM.SealedBox(combined: box), using: key, authenticating: Self.purpose)
        }

        func open(using context: LAContext) throws -> Data {
            guard SecureEnclave.isAvailable, context.interactionNotAllowed else { throw Failure.unavailable }
            return try open { representation, peerKey in
                let key = try SecureEnclave.P256.KeyAgreement.PrivateKey(dataRepresentation: representation,
                                                                        authenticationContext: context)
                return try key.sharedSecretFromKeyAgreement(with: peerKey)
            }
        }
    }

    func save(_ data: Data, using context: LAContext) throws {
        guard SecureEnclave.isAvailable, context.interactionNotAllowed,
              let access = SecAccessControlCreateWithFlags(nil, kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
                                                          [.privateKeyUsage, .userPresence], nil)
        else { throw Failure.unavailable }
        let key = try SecureEnclave.P256.KeyAgreement.PrivateKey(accessControl: access, authenticationContext: context)
        let envelope = try Envelope(sealing: data, wrapped: key.dataRepresentation, publicKey: key.publicKey)
        // Verify that this context can reopen the envelope before replacing the old one.
        guard try envelope.open(using: context) == data else { throw Failure.invalid }
        try write(envelope)
    }

    // Never follow links. Distinguish invalid or unreadable records from missing ones.
    private func directory(create: Bool) throws -> Int32? {
        if create, mkdir(folder.path, 0o700) != 0, errno != EEXIST { throw Failure.storage }
        let fd = Darwin.open(folder.path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        if fd < 0, !create, errno == ENOENT { return nil }
        guard fd >= 0 else { throw Failure.storage }
        var attributes = stat()
        guard fstat(fd, &attributes) == 0, attributes.st_uid == geteuid(), attributes.st_mode & 0o077 == 0
        else { close(fd); throw Failure.storage }
        return fd
    }

    func read() throws -> Envelope? {
        guard let dir = try directory(create: false) else { return nil }
        defer { close(dir) }
        let fd = openat(dir, Self.name, O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK)
        if fd < 0, errno == ENOENT { return nil }
        guard fd >= 0 else { throw Failure.storage }
        defer { close(fd) }
        var info = stat()
        guard fstat(fd, &info) == 0, info.st_uid == geteuid(), info.st_nlink == 1,
              info.st_mode & S_IFMT == S_IFREG, info.st_mode & 0o077 == 0,
              info.st_size > 0, info.st_size <= Self.limit else { throw Failure.invalid }
        let file = FileHandle(fileDescriptor: fd, closeOnDealloc: false)
        guard let bytes = try file.read(upToCount: Self.limit + 1), bytes.count == info.st_size else { throw Failure.invalid }
        return try JSONDecoder().decode(Envelope.self, from: bytes)
    }

    func write(_ envelope: Envelope) throws {
        let bytes = try JSONEncoder().encode(envelope)
        guard bytes.count <= Self.limit, let dir = try directory(create: true) else { throw Failure.storage }
        defer { close(dir) }
        var destination = folder
        var options = URLResourceValues()
        options.isExcludedFromBackup = true
        try destination.setResourceValues(options)
        let temporary = "." + UUID().uuidString
        let fd = openat(dir, temporary, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, 0o600)
        guard fd >= 0 else { throw Failure.storage }
        defer { close(fd) }
        do {
            var fileURL = folder.appendingPathComponent(temporary)
            try fileURL.setResourceValues(options)
            let file = FileHandle(fileDescriptor: fd, closeOnDealloc: false)
            try file.write(contentsOf: bytes)
            try file.synchronize()
            guard renameat(dir, temporary, dir, Self.name) == 0 else { throw Failure.storage }
        } catch {
            unlinkat(dir, temporary, 0)
            throw error
        }
    }

    func forget() throws -> Bool {
        guard let dir = try directory(create: false) else { return false }
        defer { close(dir) }
        if unlinkat(dir, Self.name, 0) == 0 { return true }
        guard errno == ENOENT else { throw Failure.storage }
        return false
    }
}
