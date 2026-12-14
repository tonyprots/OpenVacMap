import AppKit
import UniformTypeIdentifiers
import ImageIO
import LocalAuthentication
import WebKit
import Security
import UserNotifications

private typealias JSON = [String: Any]
private typealias Reply = (Any?, String?) -> Void

// Use a fixed list of languages. Only read resources from the verified app bundle.
// Never use a value from the page or preferences as a file path.
@MainActor private enum NativeLanguage {
    private static let supported = ["ru", "en", "zh-Hans", "es", "fr", "de", "pt-BR", "hi", "ar", "ja", "id", "bn"]
    private static let preference = "interface-language"
    private static var dictionaries: [String: [String: String]] = [:]
    private static var commandLabels: [String: [String: String]] = [:]
    private(set) static var code = "ru"
    static var locale: Locale { Locale(identifier: code) }

    static func check(_ menu: () -> NSMenu) -> Bool {
        guard code == "ru", systemLanguage("en-US") == "en", systemLanguage("zh_CN") == "zh-Hans",
              systemLanguage("pt-PT") == "pt-BR", systemLanguage("unknown") == "en",
              render("{1} {0}", ["{1}", "X"]) == "X {1}",
              render("{1} {1}", ["a", "b"]) == nil, render("{0}", ["a", "b"]) == nil,
              apply(["op": "language"], checking: true),
              !apply(["op": "language", "value": "en"], checking: true),
              !apply(["op": "language", "value": "../../"], checking: false),
              !apply(["op": "language", "value": "en", "cloud": true], checking: false),
              !apply(["op": "language", "value": true], checking: false),
              !apply(["op": "language", "cloud": true], checking: false) else { return false }
        defer { code = "ru" }
        for language in supported where language == "ru" || dictionaries[language] != nil {
            code = language
            let bar = menu()
            guard bar.numberOfItems == 4, bar.items[1].title == tr("Правка"),
                  bar.items[2].submenu?.items.first?.title == tr("Карта"),
                  bar.items[3].submenu?.items.last?.keyEquivalent == "w" else { return false }
            if language == "en" {
                guard bar.items[1].title == "Edit", bar.items[2].title == "View",
                      tr("Комната №{0}", "42") == "Room 42" else { return false }
            }
        }
        return true
    }

    static func systemLanguage(_ identifier: String) -> String {
        switch identifier.replacingOccurrences(of: "_", with: "-").split(separator: "-").first?.lowercased() {
        case "zh": return "zh-Hans"
        case "pt": return "pt-BR"
        case let language? where supported.contains(language): return language
        default: return "en"
        }
    }

    static func prepare(checking: Bool) {
        guard let root = Bundle.main.resourceURL?.appendingPathComponent("locales") else { return }
        // After startup, switching languages requires no disk access and does not
        // block driver replies. Fall back to English for missing translations.
        for language in supported where language != "ru" {
            var entries = [String: String]()
            for file in ["app", "driver", "native"] {
                let url = root.appendingPathComponent(language).appendingPathComponent(file + ".json")
                guard url.resolvingSymlinksInPath() == url,
                      let size = try? url.resourceValues(forKeys: [.fileSizeKey]).fileSize,
                      size > 0, size < 2 * 1024 * 1024, let data = try? Data(contentsOf: url),
                      let table = try? JSONDecoder().decode([String: String].self, from: data) else { continue }
                let labels = table.filter { !$0.value.isEmpty }
                if file == "native" { dictionaries[language] = labels }
                else { entries.merge(labels) { _, localized in localized } }
            }
            commandLabels[language] = entries
        }
        let stored = UserDefaults.standard.string(forKey: preference)
        code = checking ? "ru" : stored.flatMap { supported.contains($0) ? $0 : nil }
            ?? "en"
    }

    // This request leaves the session, permissions, activity timestamp and command queue unchanged.
    static func apply(_ body: JSON, checking: Bool) -> Bool {
        guard body["op"] as? String == "language" else { return false }
        if body.count == 1 { return true }
        guard !checking, body.count == 2, let value = body["value"] as? String,
              value.utf8.count <= 7, supported.contains(value) else { return false }
        code = value
        UserDefaults.standard.set(value, forKey: preference)
        return true
    }

    // Substitute each argument once. Room and routine names must never become
    // translation keys or new templates.
    static func render(_ format: String, _ arguments: [String]) -> String? {
        let parts = format.split(separator: "{", omittingEmptySubsequences: false)
        guard parts.count == arguments.count + 1 else { return nil }
        var result = String(parts[0])
        var used = Set<Int>()
        for part in parts.dropFirst() {
            guard let end = part.firstIndex(of: "}"), let index = Int(part[..<end]),
                  arguments.indices.contains(index), used.insert(index).inserted else { return nil }
            result += arguments[index]
            result += part[part.index(after: end)...]
        }
        return result
    }

    static func string(_ source: String, _ arguments: [String]) -> String {
        if code != "ru" {
            for language in [code, "en"] {
                if let format = dictionaries[language]?[source],
                   let result = render(format, arguments) { return result }
            }
        }
        return render(source, arguments) ?? source
    }

    static func command(_ source: String) -> String {
        if code == "ru" { return source }
        return commandLabels[code]?[source] ?? commandLabels["en"]?[source] ?? source
    }

    static func timer(_ value: String) -> String {
        value.components(separatedBy: " · ").map { command($0) }.joined(separator: " · ")
    }
}

@MainActor private func tr(_ source: String, _ arguments: String...) -> String {
    NativeLanguage.string(source, arguments)
}

private func failure(_ text: String, disconnected: Bool = false) -> JSON {
    var result: JSON = ["ok": false, "error": text]
    if disconnected { result["disconnected"] = true }
    return result
}

@MainActor private var signedOut: JSON { failure(tr("Сеанс завершён. Войдите заново."), disconnected: true) }
@MainActor private var cancelled: JSON { failure(tr("Действие отменено.")) }
// Build the model list from the pinned SDK version alongside the UI.
// The page cannot select a protocol or change which commands are allowed.
private let models: [String: JSON] = {
    let prefix = "const modelCatalog = "
    guard let url = Bundle.main.url(forResource: "models", withExtension: "js", subdirectory: "ui"),
          let data = try? String(contentsOf: url, encoding: .utf8), data.hasPrefix(prefix),
          let table = try? JSONSerialization.jsonObject(with: Data(data.dropFirst(prefix.count).utf8))
            as? [String: JSON] else { return [:] }
    return table
}()
private let fanModes = [38: "Тихая", 60: "Стандартная", 75: "Турбо", 100: "Максимум",
                        101: "Тихая", 102: "Стандартная", 103: "Турбо", 104: "Максимум", 108: "Макс+"]
private let waterModes = [200: "Выключена", 201: "Мягкая", 202: "Обычная", 203: "Интенсивная",
                          221: "1 из 30", 225: "5 из 30", 230: "10 из 30", 235: "15 из 30",
                          240: "20 из 30", 245: "25 из 30", 250: "30 из 30"]

// Secure Enclave protects new logins. We keep no duplicate in Keychain.
private enum SavedLogin {
    private static let fields: Set<String> = ["version", "base", "api", "mqtt", "token", "u", "s", "h", "k", "region"]

    static func pack(_ raw: Any?) -> Data? {
        guard let session = raw as? JSON, Set(session.keys) == fields,
              number(session["version"], 1...1) == 1,
              session.allSatisfy({ key, value in
                  key == "version" || value is String || (["mqtt", "region"].contains(key) && value is NSNull)
              }),
              let data = try? JSONSerialization.data(withJSONObject: session), data.count < 16000
        else { return nil }
        return data
    }

    enum Read {
        case saved(Data)
        case missing, failed
    }

    static func read(using context: LAContext) async -> Read {
        await Task.detached {
            do {
                if let envelope = try LoginVault.local().read() {
                    return Read.saved(try envelope.open(using: context))
                }
            } catch { return .failed }
            return .missing
        }.value
    }

    static func store(_ data: Data, using context: LAContext) async -> Bool {
        await Task.detached {
            do {
                try LoginVault.local().save(data, using: context)
                return true
            } catch { return false }
        }.value
    }

    enum Removal { case removed, absent, fileFailure }

    static func forget() async -> Removal {
        await Task.detached {
            do {
                return try LoginVault.local().forget() ? .removed : .absent
            } catch { return .fileFailure }
        }.value
    }
}

// Verify resources, every architecture and nested executables locally.
// Check again before launching the helper in case files changed after the
// window opened. An ad hoc signature does not establish who built the app.
private func verifiedBundle(_ url: URL) async -> Bool {
    await Task.detached(priority: .userInitiated) {
        var code: SecStaticCode?
        guard SecStaticCodeCreateWithPath(url as CFURL, [], &code) == errSecSuccess,
              let code else { return false }
        let flags = SecCSFlags(rawValue: kSecCSCheckAllArchitectures | kSecCSCheckNestedCode |
                              kSecCSStrictValidate).union(.noNetworkAccess)
        return SecStaticCodeCheckValidity(code, flags, nil) == errSecSuccess
    }.value
}

private func number(_ value: Any?, _ range: ClosedRange<Int>) -> Int? {
    guard let n = value as? NSNumber, CFGetTypeID(n) != CFBooleanGetTypeID(),
          let value = Int(exactly: n.doubleValue), range.contains(value) else { return nil }
    return value
}

// Keep only two numeric settings. Omit robot, home and access details.
private struct CleaningProfile {
    let fan: Int
    let water: Int
    static let key = "cleaning-profile-v1"
    init?(_ data: JSON) {
        guard let fan = number(data["fan"], 101...108), fanModes[fan] != nil,
              let water = number(data["water"], 200...203)
        else { return nil }
        self.fan = fan
        self.water = water
    }
    var pair: [String: Int] { ["fan": fan, "water": water] }
    static var saved: CleaningProfile? {
        guard let data = UserDefaults.standard.dictionary(forKey: key), data.count == 2 else { return nil }
        return CleaningProfile(data)
    }
}

private let serviceParts = ["brush": "Основная щётка", "side": "Боковая щётка",
                            "filter": "Фильтр", "sensor": "Датчики"]

// Save only the settings, the name chosen by the user and room fingerprints.
// Keep the map and room directory in memory.
private enum Presets {
    static let limit = 12
    static let routeKey = "hide-finished-route"
    static func reference(_ s: String) -> Bool {
        s.utf8.count == 32 && s.utf8.allSatisfy { (48...57).contains($0) || (97...102).contains($0) }
    }
    static func title(_ value: Any?) -> String? {
        guard let s = value as? String, (1...32).contains(s.utf16.count),
              s == s.trimmingCharacters(in: .whitespacesAndNewlines),
              s.unicodeScalars.allSatisfy({ !CharacterSet.controlCharacters.contains($0)
                  && !CharacterSet.newlines.contains($0) }) else { return nil }
        return s
    }
    static func valid(_ record: JSON) -> Bool {
        guard record.count == 5, title(record["name"]) != nil, CleaningProfile(record) != nil,
              let passes = number(record["passes"], 1...3), let refs = record["refs"] as? [String],
              refs.count <= 63, Set(refs).count == refs.count, refs.allSatisfy(reference),
              !refs.isEmpty || passes == 1 else { return false }
        return true
    }
    static func key(_ scope: String) -> String { "cleaning-presets-v2-" + scope }
    static func read(_ scope: String, legacyTitle: String) -> [JSON] {
        if let entries = UserDefaults.standard.array(forKey: key(scope)) {
            return entries.prefix(limit).compactMap { $0 as? JSON }.filter(valid)
        }
        guard let old = CleaningProfile.saved else { return [] }
        return [["name": legacyTitle, "fan": old.fan, "water": old.water, "passes": 1, "refs": [String]()]]
    }
    static func changed(_ records: [JSON], command: Command, references: Set<String>) -> [JSON]? {
        var result = records
        let body = command.body
        if command.op == "deleteProfile" {
            guard let name = title(body["name"]), let index = result.firstIndex(where: { $0["name"] as? String == name })
            else { return nil }
            result.remove(at: index)
        } else {
            guard command.op == "saveProfile", let previous = body["previous"] as? String,
                  let record = body["record"] as? JSON, valid(record),
                  let refs = record["refs"] as? [String], Set(refs).isSubset(of: references) else { return nil }
            if previous.isEmpty { result.append(record) }
            else if let i = result.firstIndex(where: { $0["name"] as? String == previous }) { result[i] = record }
            else { return nil }
        }
        guard result.count <= limit,
              Set(result.compactMap { title($0["name"])?.lowercased() }).count == result.count else { return nil }
        return result
    }
}

private func boolean(_ value: Any?) -> Bool? {
    guard let n = value as? NSNumber, CFGetTypeID(n) == CFBooleanGetTypeID() else { return nil }
    return n.boolValue
}

// Use existing status updates. Robots can recharge mid-run, so the start
// of charging confirms a return to the dock but cannot prove completion.
private struct RobotEvents {
    enum Event { case dock, error }
    private var previous: String?

    mutating func observe(_ value: JSON) -> Event? {
        guard let state = value["state"] as? String,
              let code = number(value["errorCode"], 0...65535),
              state == "error" || code == 0,
              ["charging", "returning", "cleaning", "idle", "paused", "target", "manual", "error"].contains(state)
        else { return nil }
        defer { previous = state }
        guard let previous else { return nil }
        if state == "error", previous != "error" { return .error }
        if state == "charging", previous == "returning" || previous == "cleaning" { return .dock }
        return nil
    }

    static func preference(_ scope: String?) -> String? {
        guard let scope, Presets.reference(scope) else { return nil }
        return "robot-alerts-v1-" + scope
    }

    static func check() -> Bool {
        let a = String(repeating: "a", count: 32), b = String(repeating: "b", count: 32)
        guard let key = preference(a), key != preference(b), preference(nil) == nil,
              preference("address") == nil, preference(a) == key else { return false }
        func changes(_ states: [String]) -> [Event] {
            var events = RobotEvents()
            return states.compactMap { events.observe(["state": $0, "errorCode": $0 == "error" ? 5 : 0]) }
        }
        return changes(["charging", "charging", "idle", "paused", "charging"]).isEmpty &&
            changes(["cleaning", "paused", "idle", "charging"]).isEmpty &&
            changes(["cleaning", "returning", "charging", "charging"]) == [.dock] &&
            changes(["cleaning", "charging", "cleaning", "charging"]) == [.dock, .dock] &&
            changes(["error", "error", "offline", "error"]).isEmpty &&
            changes(["cleaning", "error", "error", "offline", "error", "charging", "error"]) == [.error, .error]
    }
}

@MainActor private final class RobotAlerts: NSObject, UNUserNotificationCenterDelegate {
    private var events = RobotEvents()
    private var preference: String?
    private(set) var revision = 0
    private var identifier: String?
    private var denied = false
    private var status: String { identifier != nil ? "on" : denied ? "denied" : "off" }

    private func stop() {
        revision += 1
        denied = false
        guard let identifier else { return }
        self.identifier = nil
        let center = UNUserNotificationCenter.current()
        center.removePendingNotificationRequests(withIdentifiers: [identifier])
        center.removeDeliveredNotifications(withIdentifiers: [identifier])
    }

    func close() {
        stop()
        events = RobotEvents()
        preference = nil
    }

    private func start() {
        UNUserNotificationCenter.current().delegate = self
        identifier = UUID().uuidString
    }

    func open(_ scope: String?) async {
        close()
        preference = RobotEvents.preference(scope)
        guard let preference, boolean(UserDefaults.standard.object(forKey: preference)) == true else { return }
        // On reconnect, only read the current permission. Without a fingerprint,
        // the setting expires with this session and never carries over to another robot.
        let token = revision
        let settings = await UNUserNotificationCenter.current().notificationSettings()
        guard revision == token else { return }
        if settings.authorizationStatus == .authorized { start() }
        else {
            denied = settings.authorizationStatus == .denied
            UserDefaults.standard.removeObject(forKey: preference)
        }
    }

    func change(_ enabled: Bool) async -> JSON {
        if !enabled {
            stop()
            if let preference { UserDefaults.standard.removeObject(forKey: preference) }
        } else if identifier == nil {
            revision += 1
            let token = revision
            do {
                let allowed = try await UNUserNotificationCenter.current().requestAuthorization(options: [.alert])
                guard token == revision else { return cancelled }
                denied = !allowed
                if allowed {
                    start()
                    if let preference { UserDefaults.standard.set(true, forKey: preference) }
                }
            } catch { return ["ok": false] }
        }
        return ["ok": true, "alerts": status]
    }

    func observe(_ value: inout JSON, scope: String?) {
        if preference != RobotEvents.preference(scope) { close() }
        value["alerts"] = status
        guard let event = events.observe(value), let identifier else { return }
        let content = UNMutableNotificationContent()
        content.title = tr("OpenVacMap")
        content.body = event == .dock ? tr("Робот вернулся на базу") : tr("Робот сообщил об ошибке")
        let center = UNUserNotificationCenter.current()
        let request = UNNotificationRequest(identifier: identifier, content: content, trigger: nil)
        center.add(request) { [weak self] _ in
            Task { @MainActor in
                // The session may have ended while macOS was processing the request.
                if self?.identifier != identifier {
                    UNUserNotificationCenter.current().removeDeliveredNotifications(withIdentifiers: [identifier])
                }
            }
        }
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter,
        willPresent notification: UNNotification) async -> UNNotificationPresentationOptions {
        let id = notification.request.identifier
        return await identifier == id ? [.banner] : []
    }
}

// The deadline starts at authentication and includes fetching the list and picking a robot.
private struct HomeIntent {
    var revision: Int
    let deadline: ContinuousClock.Instant

    init(revision: Int, at now: ContinuousClock.Instant = .now) {
        self.revision = revision
        deadline = now.advanced(by: .seconds(90))
    }

    func valid(_ current: Int, at now: ContinuousClock.Instant = .now) -> Bool {
        current == revision && now < deadline
    }

    // The local connection may come up later. The driver checks the channel
    // before each send. This permission never grants cloud access.
    func allows(_ response: JSON, revision: Int, at now: ContinuousClock.Instant = .now) -> Bool {
        valid(revision, at: now) && boolean(response["ok"]) == true &&
            boolean(response["direct"]) == false && boolean(response["local"]) != nil
    }
}

// Read the schema from the verified bundle. The driver independently checks
// the same constraints and looks up the command code in its own table.
private struct ExtraCommand {
    static let schemas: [String: JSON] = {
        let prefix = "const commandCatalog = "
        guard let url = Bundle.main.url(forResource: "catalog", withExtension: "js", subdirectory: "ui"),
              let data = try? String(contentsOf: url, encoding: .utf8), data.hasPrefix(prefix),
              let table = try? JSONSerialization.jsonObject(with: Data(data.dropFirst(prefix.count).utf8))
                as? [String: JSON] else { return [:] }
        return table
    }()
    let name: String
    let spec: JSON
    let parameters: [(String, String, Int, String)]

    init?(_ data: JSON, writing: Bool) {
        guard data.count == 3, let key = data["name"] as? String, let spec = Self.schemas[key],
              boolean(spec["write"]) == writing, spec["title"] is String,
              let args = data["args"] as? JSON else { return nil }
        let fields = spec["fields"] as? [String: [Any]] ?? [:]
        guard Set(fields.keys) == Set(args.keys) else { return nil }
        var rows: [(String, String, Int, String)] = []
        for field in fields.keys.sorted() {
            let schema = fields[field]!
            guard let label = schema.first as? String else { return nil }
            if schema.count == 3, schema[1] as? String == "text" {
                guard field == "title", let value = args[field] as? String,
                      let length = schema[2] as? Int, (1...length).contains(value.utf8.count),
                      value.first != " ", value.last != " ",
                      value.utf8.allSatisfy({ (65...90).contains($0) || (97...122).contains($0) ||
                                               (48...57).contains($0) || $0 == 32 || $0 == 45 }) else { return nil }
                rows.append((field, label, 0, value))
                continue
            }
            guard let n = number(args[field], -2147483647...2147483647) else { return nil }
            if schema.count == 2, let items = schema[1] as? [String: String], let value = items[String(n)] {
                rows.append((field, label, n, value))
            } else {
                guard schema.count == 3, let low = schema[1] as? Int, let high = schema[2] as? Int,
                      low <= n, n <= high else { return nil }
                rows.append((field, label, n, String(n)))
            }
        }
        name = key
        self.spec = spec
        parameters = rows
    }

    @MainActor func confirmation(_ names: [Int:String], _ choices: [String:String]) -> (String,String,String) {
        var lines = parameters.map { key, label, n, text in
            let value: String
            switch key {
            case "room": value = names[n] ?? tr("Комната №{0}", text)
            case "title": value = text
            case "choice":
                let choice = choices[text] ?? text
                value = spec["source"] as? String == "GET_TIMER" ? NativeLanguage.timer(choice) : choice
            default: value = NativeLanguage.command(text)
            }
            return "\(NativeLanguage.command(label)) — \(value)"
        }
        if let note = spec["note"] as? String, !note.isEmpty { lines.append(NativeLanguage.command(note)) }
        if spec["cloud"] as? String == "write" { lines.append(tr("Команда уйдёт через сервер Roborock.")) }
        return (tr("{0}?", NativeLanguage.command(spec["title"] as! String)), lines.joined(separator: "\n"), tr("Подтвердить"))
    }
}

// Remember the last route viewed for each robot and floor. Only two driver
// fingerprints reach disk. The page acknowledges a snapshot by its single-use
// ID and cannot choose either the preference key or its value.
private struct RouteReceipt {
    private static let key = "viewed-routes-v1"
    private static let limit = 32
    let mapId: String
    let scope: String
    let ref: String

    init?(_ response: inout JSON) {
        let scope = response.removeValue(forKey: "routeScope") as? String
        let ref = response.removeValue(forKey: "routeRef") as? String
        guard let mapId = response["mapId"] as? String, let scope, let ref,
              [mapId, scope, ref].allSatisfy(Presets.reference) else { return nil }
        self.mapId = mapId
        self.scope = scope
        self.ref = ref
    }

    private var entries: [[String]] {
        let rows = UserDefaults.standard.array(forKey: Self.key) as? [[String]] ?? []
        return rows.prefix(Self.limit).filter { $0.count == 2 && $0.allSatisfy(Presets.reference) }
    }
    var seen: Bool { entries.contains([scope, ref]) }

    func updated(_ rows: [[String]]) -> [[String]] {
        let other = rows.filter { $0.first != scope }
        return [[scope, ref]] + Array(other.prefix(Self.limit - 1))
    }

    func record() {
        UserDefaults.standard.set(updated(entries), forKey: Self.key)
    }
}

// Validate every field and reject unexpected keys before queuing the request.
private struct Command {
    let op: String
    let body: JSON
    var rooms: [Int] = []
    private(set) var zones: [[Int]] = []
    var zone: [Int]? { zones.first }
    private(set) var extra: ExtraCommand?

    init?(_ raw: Any) {
        guard let data = raw as? JSON, let name = data["op"] as? String else { return nil }
        op = name
        body = data
        switch name {
        case "login", "restore", "restoreHome", "forgetLogin", "devices", "disconnect", "enable", "enableRemote", "disable", "status", "map", "maintenance",
             "pause", "resume", "stop", "dock", "locate", "homeOnly", "capabilities":
            guard data.count == 1 else { return nil }
        case "recordMap":
            guard data.count == 2, number(data["start"], 946684800...4102444800) != nil else { return nil }
        case "history":
            if data.count != 1 {
                guard data.count == 2, let offset = number(data["offset"], 10...50),
                      offset.isMultiple(of: 10) else { return nil }
            }
        case "select", "selectLocal":
            guard data.count == 2, number(data["index"], 0...65535) != nil else { return nil }
        case "saveProfile":
            guard data.count == 3, let previous = data["previous"] as? String,
                  previous.isEmpty || Presets.title(previous) != nil,
                  let record = data["record"] as? JSON, Presets.valid(record) else { return nil }
        case "deleteProfile":
            guard data.count == 2, Presets.title(data["name"]) != nil else { return nil }
        case "hideFinished":
            guard data.count == 2, boolean(data["value"]) != nil else { return nil }
        case "resetPart":
            guard data.count == 2, let key = data["part"] as? String, serviceParts[key] != nil else { return nil }
        case "setProfile":
            guard data.count == 3, CleaningProfile(data) != nil else { return nil }
        case "setFan":
            guard data.count == 2, let key = number(data["value"], 38...108), fanModes[key] != nil else { return nil }
        case "setWater":
            guard data.count == 2, let key = number(data["value"], 200...250), waterModes[key] != nil else { return nil }
        case "readCommand", "writeCommand":
            guard let entry = ExtraCommand(data, writing: name == "writeCommand") else { return nil }
            extra = entry
        case "start", "goTo":
            guard let scope = data["scope"] as? String,
                  let ids = data["rooms"] as? [Any], ids.count <= 63,
                  data["floor"] is NSNull || number(data["floor"], 0...62) != nil,
                  let passes = number(data["passes"], 1...3) else { return nil }
            if name == "goTo" && (scope != "zone" || passes != 1) { return nil }
            if scope == "zone" {
                guard data.count == 7, ids.isEmpty, !(data["floor"] is NSNull),
                      let mapID = data["mapId"] as? String, mapID.utf8.count == 32,
                      mapID.utf8.allSatisfy({ (48...57).contains($0) || (97...102).contains($0) })
                else { return nil }
                let rectangles: [[Any]]
                if let single = data["zone"] as? [Any] {
                    rectangles = [single]
                } else if name == "start", let group = data["zones"] as? [[Any]], (2...4).contains(group.count) {
                    rectangles = group
                } else { return nil }
                for coordinates in rectangles {
                    let edges = coordinates.compactMap { number($0, 0...1024) }
                    guard coordinates.count == 4, edges.count == 4,
                          edges[2] - edges[0] >= 10, edges[3] - edges[1] >= 10, !zones.contains(edges)
                    else { return nil }
                    zones.append(edges)
                }
                break
            }
            rooms = ids.compactMap { number($0, 1...63) }
            guard data.count == 5, Set(rooms).count == ids.count,
                  (scope == "all" && ids.isEmpty && passes == 1) ||
                    (scope == "rooms" && !ids.isEmpty && !(data["floor"] is NSNull))
            else { return nil }
        default: return nil
        }
    }

    var timeout: TimeInterval {
        if zone != nil || extra != nil || op == "setProfile" || op == "resetPart" { return 45 }
        switch op {
        case "verify", "select", "selectLocal", "login", "restore", "restoreHome", "devices": return 45
        case "history": return 60
        case "recordMap": return 35
        default: return 25
        }
    }

    var readOnly: Bool { ["status", "map", "recordMap", "history", "maintenance", "capabilities", "readCommand"].contains(op) }

    var requiresCloudConnection: Bool { op == "recordMap" || op == "map" || op == "enableRemote" || zone != nil || extra?.spec["cloud"] != nil }

    var controlsRobot: Bool {
        if ["saveProfile", "deleteProfile", "hideFinished", "homeOnly"].contains(op) { return false }
        return !readOnly && !["login", "restore", "restoreHome", "devices", "forgetLogin", "select", "selectLocal", "disconnect", "enable", "enableRemote", "disable"].contains(op)
    }

    @MainActor func confirmation(_ names: [Int: String], choices: [String:String] = [:]) -> (String, String, String)? {
        switch op {
        case "writeCommand": return extra!.confirmation(names, choices)
        case "goTo": return (tr("Отправить робота к точке?"), tr("Пылесос поедет в центр выделенной зоны без уборки. Перед движением «OpenVacMap» проверит карту и свободное место."), tr("Отправить"))
        case "start":
            let count = number(body["passes"], 1...3)!
            if let zone, let floor = number(body["floor"], 0...62) {
                // Bounds use map cells measuring 5 cm on each side.
                let format = FloatingPointFormatStyle<Double>.number
                    .locale(NativeLanguage.locale).precision(.fractionLength(0...2))
                if zones.count > 1 {
                    let list = zones.enumerated().map { index, rect in
                        let width = (Double(rect[2] - rect[0]) / 20).formatted(format)
                        let height = (Double(rect[3] - rect[1]) / 20).formatted(format)
                        return tr("Зона {0} — {1} × {2} м", String(index + 1), width, height)
                    }.joined(separator: "\n")
                    return (tr("Убрать выбранные зоны?"),
                            tr("Карта №{0}. Зон — {1}. Проходов в каждой — {2}.\n{3}\n«OpenVacMap» проверит все зоны по свежей карте Roborock. Если хотя бы одна не пройдёт проверку, уборка не начнётся.", String(floor), String(zones.count), String(count), list),
                            tr("Начать уборку"))
                }
                let width = (Double(zone[2] - zone[0]) / 20).formatted(format)
                let height = (Double(zone[3] - zone[1]) / 20).formatted(format)
                return (tr("Убрать выделенную зону?"),
                        tr("Карта №{0}. Размер зоны — {1} × {2} м. Проходов — {3}.\n«OpenVacMap» сверит план с картой из облака Roborock. Если планы совпадут, пылесос поедет к выделенной зоне.", String(floor), width, height, String(count)),
                        tr("Начать уборку"))
            }
            let whereTo = rooms.isEmpty ? tr("Вся доступная площадь") : rooms.map {
                names[$0].map { name in tr("«{0}»", name) } ?? tr("Комната №{0}", String($0))
            }.joined(separator: ", ")
            let floor = number(body["floor"], 0...65535).map { tr("Карта №{0}", String($0)) } ?? tr("Текущая карта")
            return (tr("Начать уборку?"), tr("{0}\n{1}. Проходов — {2}. Робот начнёт движение.", whereTo, floor, String(count)), tr("Начать"))
        case "resume": return (tr("Продолжить уборку?"), tr("Робот возобновит движение по прерванному маршруту."), tr("Продолжить"))
        case "dock": return (tr("Отправить пылесос на базу?"), tr("Робот прервёт уборку и поедет на зарядку."), tr("На базу"))
        case "locate": return (tr("Найти пылесос?"), tr("Робот подаст звуковой сигнал."), tr("Подать сигнал"))
        case "resetPart":
            let key = body["part"] as! String
            let reason = key == "sensor" ? tr("Сбрасывайте счётчик только после очистки датчиков.") :
                tr("Сбрасывайте счётчик только после замены детали.")
            return (tr("Сбросить счётчик «{0}»?", tr(serviceParts[key]!)),
                    tr("{0} Робот начнёт отсчёт заново. Вернуть прежнее значение нельзя.\n\nОстальные счётчики и история уборок сохранятся.", reason),
                    tr("Сбросить счётчик"))
        case "setProfile":
            let pair = CleaningProfile(body)!
            let wash = waterModes[pair.water]!
            return (tr("Изменить режим уборки?"),
                    tr("Мощность — {0}.\nВлажная уборка — {1}.\n\nНастройки изменятся на роботе. Уборка не начнётся.", tr(fanModes[pair.fan]!), tr(wash)),
                    tr("Применить"))
        case "setFan":
            let title = fanModes[number(body["value"], 38...108)!]!
            return (tr("Изменить мощность всасывания?"), tr("Новый режим — «{0}».", tr(title)), tr("Изменить"))
        case "setWater":
            let level = number(body["value"], 200...250)!
            if level == 200 {
                return (tr("Выключить влажную уборку?"), tr("Пылесос перейдёт в режим сухой уборки. Мощность всасывания не изменится."), tr("Выключить"))
            }
            return (tr("Изменить интенсивность мойки?"), tr("Новый режим — «{0}».", tr(waterModes[level]!)), tr("Изменить"))
        default: return nil
        }
    }
}

// Use one child process per authenticated session.
// Discard the process after a protocol error and never retry the command.
@MainActor private final class Driver {
    // Most commands perform one write. A preset can change two settings,
    // so recheck the session permissions before each write.
    private struct Control {
        let profile: Bool
        let check: () -> Bool
        var sent = 0
        var denied = false

        mutating func authorize() -> Bool {
            guard !denied, sent < (profile ? 2 : 1), check() else {
                denied = true
                return false
            }
            sent += 1
            return true
        }

        func accepts(_ response: JSON) -> Bool {
            if response["ok"] as? Bool == false { return true }
            if denied { return false }
            if response["unchanged"] != nil {
                guard profile, sent == 0, response.count == 2,
                      let flag = response["unchanged"] as? NSNumber else { return false }
                return CFGetTypeID(flag) == CFBooleanGetTypeID() && flag.boolValue
            }
            return sent > 0
        }
    }

    static func checkControlLimits() -> Bool {
        var allowed = true
        var one = Control(profile: false, check: { true })
        var pair = Control(profile: true, check: { true })
        var revoked = Control(profile: true, check: { allowed })
        let unchanged: JSON = ["ok": true, "unchanged": true]
        let success: JSON = ["ok": true]
        guard !one.accepts(unchanged), !one.accepts(success), one.authorize(), one.accepts(success),
              !one.authorize(), !one.accepts(success), pair.accepts(unchanged),
              !pair.accepts(["ok": true, "unchanged": 1]), !pair.accepts(success),
              pair.authorize(), !pair.accepts(unchanged), pair.authorize(), pair.accepts(success),
              !pair.authorize(), revoked.authorize() else { return false }
        allowed = false
        return !revoked.authorize() && !revoked.accepts(success) && revoked.accepts(failure("Отмена"))
    }

    private let process = Process()
    private let input = Pipe()
    private var waiting: CheckedContinuation<JSON, Never>?
    private var timer: DispatchWorkItem?
    private var control: Control?
    private(set) var closed = false
    var onIdleExit: (() -> Void)?

    init(checkLibraries: Bool = false) throws {
        let path = Bundle.main.bundleURL.appendingPathComponent("Contents/Helpers/openvacmap-driver")
        guard path.resolvingSymlinksInPath() == path,
              FileManager.default.isExecutableFile(atPath: path.path) else { throw CocoaError(.fileNoSuchFile) }
        let output = Pipe()
        process.executableURL = path
        process.currentDirectoryURL = path.deletingLastPathComponent()
        process.environment = ["PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8",
                               "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1",
                               "PYTHONUNBUFFERED": "1", "PYINSTALLER_RESET_ENVIRONMENT": "1"]
        if checkLibraries { process.environment?["OPENVACMAP_CHECK_LIBS"] = "1" }
        process.standardInput = input
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        try process.run()
        let pipe = output.fileHandleForReading
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            var buffer = Data()
            while true {
                let part = pipe.availableData
                guard !part.isEmpty, buffer.count + part.count <= 16 * 1024 * 1024 else { break }
                buffer.append(part)
                guard let end = buffer.firstIndex(of: 10) else { continue }
                guard end == buffer.count - 1,
                      let json = try? JSONSerialization.jsonObject(with: buffer.prefix(end)) as? JSON,
                      let ok = json["ok"] as? NSNumber, CFGetTypeID(ok) == CFBooleanGetTypeID(),
                      ok.boolValue || json["error"] is String else { break }
                DispatchQueue.main.async { [weak self] in self?.receive(json) }
                buffer.removeAll(keepingCapacity: false)
            }
            DispatchQueue.main.async { [weak self] in self?.abort() }
        }
    }

    func send(_ body: JSON, timeout: TimeInterval, checkControl: (() -> Bool)? = nil) async -> JSON {
        let limit = body["op"] as? String == "restore" ? 16384 : 4096
        guard !closed, waiting == nil,
              var data = try? JSONSerialization.data(withJSONObject: body), data.count < limit
        else { abort(); return signedOut }
        data.append(10)
        return await withCheckedContinuation { pending in
            waiting = pending
            control = checkControl.map { Control(profile: body["op"] as? String == "setProfile", check: $0) }
            let item = DispatchWorkItem { [weak self] in
                self?.abort(tr("Робот не ответил вовремя. Перед повтором проверьте его состояние в Roborock."))
            }
            timer = item
            DispatchQueue.main.asyncAfter(deadline: .now() + timeout, execute: item)
            // An empty pipe always has room for this single short line.
            do { try input.fileHandleForWriting.write(contentsOf: data) }
            catch { abort() }
        }
    }

    private func receive(_ value: JSON) {
        guard let pending = waiting else { abort(); return }
        // The user may have revoked access while the driver checked rooms, the map
        // and status. This exchange shares the original request and its deadline.
        if let ready = value["controlReady"] {
            guard control != nil, value.count == 2,
                  value["ok"] as? Bool == true, let flag = ready as? NSNumber,
                  CFGetTypeID(flag) == CFBooleanGetTypeID(), flag.boolValue else { abort(); return }
            let allowed = control?.authorize() == true
            let answer = Data((allowed ? "ALLOW\n" : "DENY\n").utf8)
            do { try input.fileHandleForWriting.write(contentsOf: answer) }
            catch { abort() }
            return
        }
        if let control, !control.accepts(value) { abort(); return }
        control = .none
        timer?.cancel()
        timer = nil
        waiting = nil
        pending.resume(returning: value)
    }

    func abort(_ message: String? = nil) {
        guard !closed else { return }
        closed = true
        control = .none
        timer?.cancel()
        try? input.fileHandleForWriting.close()
        if process.isRunning { kill(process.processIdentifier, SIGKILL) }
        if let pending = waiting {
            waiting = nil
            pending.resume(returning: failure(message ?? tr("Связь прервалась. Проверьте состояние робота в Roborock."), disconnected: true))
        } else { onIdleExit?() }
    }
}

private final class LocalView: WKWebView {
    private var mapBounds: CGRect = .zero
    private var mapScroll = false

    // JS sends the visible map bounds in CSS pixels and clears them on other
    // tabs or while a dialog is open. Never pass the bounds to the driver.
    static func viewport(_ body: JSON) -> CGRect? {
        guard body.count == 5, body["op"] as? String == "viewport" else { return nil }
        func coordinate(_ key: String) -> CGFloat? {
            guard let value = body[key] as? NSNumber, CFGetTypeID(value) != CFBooleanGetTypeID(),
                  value.doubleValue.isFinite, abs(value.doubleValue) <= 65536 else { return nil }
            return CGFloat(truncating: value)
        }
        guard let x = coordinate("x"), let y = coordinate("y"),
              let width = coordinate("width"), let height = coordinate("height"),
              width >= 0, height >= 0 else { return nil }
        return CGRect(x: x, y: y, width: width, height: height)
    }

    func updateViewport(_ body: JSON) -> Bool {
        let frame = Self.viewport(body)
        mapBounds = frame ?? .zero
        if mapBounds.isEmpty { mapScroll = false }
        return frame != nil
    }

    // Intercept the event before WebKit subviews can treat it as page scrolling
    // or page zoom.
    func consumeMapGesture(_ event: NSEvent) -> Bool {
        guard event.type == .scrollWheel || event.type == .magnify || event.type == .rotate,
              let window, event.window === window, window.attachedSheet == nil,
              !mapBounds.isEmpty else { return false }
        let point = convert(event.locationInWindow, from: nil)
        let cursor = CGPoint(x: (point.x - bounds.minX) / pageZoom,
                             y: (isFlipped ? point.y - bounds.minY : bounds.maxY - point.y) / pageZoom)
        guard bounds.contains(point), mapBounds.contains(cursor) else {
            if event.type == .scrollWheel { mapScroll = false }
            return false
        }
        let kind: String
        var delta: CGFloat = 0, dx: CGFloat = 0, dy: CGFloat = 0
        switch event.type {
        case .magnify:
            guard event.magnification > -1 else { return true }
            kind = "zoom"
            delta = log1p(event.magnification)
        case .rotate:
            kind = "rotate"
            delta = -CGFloat(event.rotation)
        case .scrollWheel where event.hasPreciseScrollingDeltas:
            // Momentum from scrolling a list must never pan the map.
            if event.phase == .began || event.phase == .mayBegin { mapScroll = true }
            if !event.momentumPhase.isEmpty && !mapScroll { return false }
            if event.momentumPhase == .ended || event.phase == .cancelled { mapScroll = false }
            kind = "pan"
            dx = event.scrollingDeltaX / pageZoom
            dy = event.scrollingDeltaY / pageZoom
        case .scrollWheel:
            kind = "zoom"
            delta = min(0.5, max(-0.5, event.scrollingDeltaY * 0.12))
        default: return false
        }
        guard delta.isFinite, dx.isFinite, dy.isFinite, delta != 0 || dx != 0 || dy != 0 else { return true }
        let gesture: JSON = ["type": kind, "x": cursor.x, "y": cursor.y, "delta": delta, "dx": dx, "dy": dy]
        callAsyncJavaScript("if (!document.querySelector('dialog[open]')) window.mapGesture?.(gesture)",
                            arguments: ["gesture": gesture], in: nil, in: .page)
        return true
    }

    override func menu(for event: NSEvent) -> NSMenu? { nil }
    override func draggingEntered(_ sender: NSDraggingInfo) -> NSDragOperation { [] }
    override func performDragOperation(_ sender: NSDraggingInfo) -> Bool { false }
}

@MainActor private final class OpenVacMap: NSObject, NSApplicationDelegate, WKNavigationDelegate,
                                       WKUIDelegate, WKScriptMessageHandlerWithReply {
    private let checking = CommandLine.arguments.contains("--self-check")
    private let page = Bundle.main.bundleURL.appendingPathComponent("Contents/Resources/ui/index.html")
    private var window: NSWindow!
    private var web: LocalView!
    private var firstLoad = true
    private var driver: Driver?
    private let robotAlerts = RobotAlerts()
    private var names: [Int: String] = [:]
    private var commandChoices: [String: [String:String]] = [:]
    private var presetScope: String?
    private var legacyTitle = ""
    private var routeReceipt: RouteReceipt?
    private var availableRefs: Set<String> = []
    private struct Device {
        let name: String
        let model: String
        let family: String
        var homeSupported: Bool { family == "v1" }
    }
    private var hardware: JSON = [:]
    private var devices: [Int: Device] = [:]
    private var robot: Device?
    private var localCandidate: Int?
    private var pendingHome: (indices: Set<Int>, intent: HomeIntent)?
    private var direct = false
    private var canControl = false
    private var allowCloudCommands = false
    private var unlock: LAContext?
    private var lastInteraction = ProcessInfo.processInfo.systemUptime
    private var idleTimer: Timer?
    private var interactionMonitor: Any?
    private var permissionRevision = 0
    private var queue: [(Command, Reply)] = []
    private var busy = false
    private var generation = 0

    func applicationDidFinishLaunching(_ notification: Notification) {
        if checking {
            DispatchQueue.main.asyncAfter(deadline: .now() + 40) { exit(2) }
        } else {
            interactionMonitor = NSEvent.addLocalMonitorForEvents(
                matching: [.leftMouseDown, .rightMouseDown, .keyDown, .scrollWheel, .magnify, .rotate]
            ) { [weak self] event in
                self?.lastInteraction = ProcessInfo.processInfo.systemUptime
                if self?.web?.consumeMapGesture(event) == true { return nil }
                return event
            }
            idleTimer = Timer.scheduledTimer(timeInterval: 10, target: self,
                                             selector: #selector(checkIdle), userInfo: nil, repeats: true)
            let center = NSWorkspace.shared.notificationCenter
            for name in [NSWorkspace.willSleepNotification, NSWorkspace.screensDidSleepNotification,
                         NSWorkspace.sessionDidResignActiveNotification] {
                center.addObserver(self, selector: #selector(locked), name: name, object: nil)
            }
            DistributedNotificationCenter.default().addObserver(
                self, selector: #selector(locked), name: .init("com.apple.screenIsLocked"), object: nil)
        }
        Task {
            guard await verifiedBundle(Bundle.main.bundleURL) else { loadFailed(); return }
            NativeLanguage.prepare(checking: checking)
            if checking {
                guard NativeLanguage.check(makeMenu) else { exit(1) }
            } else { NSApp.mainMenu = makeMenu() }
            configureWeb()
        }
    }

    private func configureWeb() {
        let rules = """
        [{"trigger":{"url-filter":".*"},"action":{"type":"block"}},
         {"trigger":{"url-filter":"^file:"},"action":{"type":"ignore-previous-rules"}},
         {"trigger":{"url-filter":"^data:"},"action":{"type":"ignore-previous-rules"}}]
        """
        WKContentRuleListStore.default().compileContentRuleList(
            forIdentifier: "OpenVacMapLocalOnly", encodedContentRuleList: rules
        ) { [weak self] list, _ in
            guard let self else { return }
            guard let list else { self.loadFailed(); return }
            self.open(list)
        }
    }

    private func open(_ rules: WKContentRuleList) {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.preferences.javaScriptCanOpenWindowsAutomatically = false
        config.preferences.isFraudulentWebsiteWarningEnabled = false
        config.allowsAirPlayForMediaPlayback = false
        config.mediaTypesRequiringUserActionForPlayback = .all
        config.userContentController.add(rules)
        config.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "openvacmap")
        web = LocalView(frame: .zero, configuration: config)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.allowsBackForwardNavigationGestures = false
        web.allowsLinkPreview = false
        web.isInspectable = false
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1320, height: 860),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        refreshTitle()
        window.isReleasedWhenClosed = false
        window.isRestorable = false
        window.minSize = NSSize(width: 1050, height: 720)
        window.contentView = web
        window.center()
        if !checking {
            window.makeKeyAndOrderFront(nil)
            NSApp.activate()
        }
        web.loadFileURL(page, allowingReadAccessTo: page.deletingLastPathComponent())
    }

    private func refreshTitle() {
        let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String
        window.title = version.map { tr("OpenVacMap · {0}", $0) } ?? tr("OpenVacMap")
    }

    @objc private func showAbout(_ sender: NSMenuItem) {
        NSApp.orderFrontStandardAboutPanel(options: [.applicationName: tr("OpenVacMap")])
    }

    private func makeMenu() -> NSMenu {
        let bar = NSMenu()
        func menu(_ title: String) -> NSMenu {
            let item = bar.addItem(withTitle: title, action: nil, keyEquivalent: "")
            let submenu = NSMenu(title: title)
            item.submenu = submenu
            return submenu
        }
        let app = menu(tr("OpenVacMap"))
        app.addItem(withTitle: tr("Об OpenVacMap"), action: #selector(showAbout(_:)), keyEquivalent: "").target = self
        app.addItem(.separator())
        app.addItem(withTitle: tr("Скрыть OpenVacMap"), action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        app.addItem(withTitle: tr("Завершить OpenVacMap"), action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let edit = menu(tr("Правка"))
        edit.addItem(withTitle: tr("Вырезать"), action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: tr("Скопировать"), action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: tr("Вставить"), action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: tr("Выбрать всё"), action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        let sections = menu(tr("Вид"))
        for (index, name) in [tr("Карта"), tr("История"), tr("Уход"), tr("Доступ")].enumerated() {
            sections.addItem(withTitle: name, action: #selector(navigate(_:)),
                             keyEquivalent: String(index + 1)).target = self
        }
        sections.addItem(.separator())
        sections.addItem(withTitle: tr("Пресеты уборки…"), action: #selector(navigate(_:)), keyEquivalent: "k").target = self
        sections.addItem(withTitle: tr("Обновить данные"), action: #selector(navigate(_:)), keyEquivalent: "r").target = self
        sections.addItem(.separator())
        sections.addItem(withTitle: tr("Приблизить карту"), action: #selector(navigate(_:)), keyEquivalent: "+").target = self
        sections.addItem(withTitle: tr("Отдалить карту"), action: #selector(navigate(_:)), keyEquivalent: "-").target = self
        sections.addItem(withTitle: tr("Исходный вид карты"), action: #selector(navigate(_:)), keyEquivalent: "0").target = self
        let view = menu(tr("Окно"))
        view.addItem(withTitle: tr("Свернуть"), action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        view.addItem(withTitle: tr("На весь экран"), action: #selector(NSWindow.toggleFullScreen(_:)),
                     keyEquivalent: "f").keyEquivalentModifierMask = [.command, .control]
        view.addItem(withTitle: tr("Закрыть"), action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        return bar
    }

    @objc private func navigate(_ sender: NSMenuItem) {
        guard window?.isKeyWindow == true, window.attachedSheet == nil, web?.url == page else { return }
        web.callAsyncJavaScript("window.openvacmapMenu?.(key)", arguments: ["key": sender.keyEquivalent],
                                in: nil, in: .page, completionHandler: nil)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ notification: Notification) {
        idleTimer?.invalidate()
        if let interactionMonitor { NSEvent.removeMonitor(interactionMonitor) }
        endSession()
    }

    @objc private func checkIdle() {
        if driver != nil && ProcessInfo.processInfo.systemUptime - lastInteraction >= 900 { locked() }
    }

    @objc private func locked() {
        endSession()
        web?.evaluateJavaScript("window.sessionClosed?.()")
    }

    private func endSession() {
        generation += 1
        robotAlerts.close()
        disableControl()
        driver?.onIdleExit = nil
        driver?.abort()
        driver = nil
        names.removeAll()
        commandChoices.removeAll()
        presetScope = nil
        routeReceipt = nil
        availableRefs.removeAll()
        devices.removeAll()
        robot = nil
        hardware.removeAll()
        localCandidate = nil
        direct = false
        if let sheet = window?.attachedSheet {
            window.endSheet(sheet, returnCode: .alertSecondButtonReturn)
        }
        let abandoned = queue
        queue.removeAll()
        for (_, reply) in abandoned { reply(signedOut, nil) }
    }

    private func disableControl() {
        pendingHome = nil
        canControl = false
        allowCloudCommands = false
        unlock?.invalidate()
        unlock = nil
        permissionRevision += 1
        if robot != nil, let sheet = window?.attachedSheet {
            window.endSheet(sheet, returnCode: .alertSecondButtonReturn)
        }
    }

    private func loadFailed() {
        endSession()
        if checking { exit(1) }
        let alert = NSAlert()
        alert.messageText = tr("Не удалось открыть OpenVacMap")
        alert.informativeText = tr("Перезапустите приложение. Если ошибка повторится, проверьте целостность сборки.")
        alert.runModal()
        NSApp.terminate(nil)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { loadFailed() }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        loadFailed()
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        loadFailed()
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard firstLoad, action.targetFrame?.isMainFrame == true, !action.shouldPerformDownload,
              action.request.url == page else { decisionHandler(.cancel); return }
        firstLoad = false
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        decisionHandler(response.isForMainFrame && response.response.url == page && response.canShowMIMEType ? .allow : .cancel)
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? { nil }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        completionHandler(nil)
    }

    func webView(_ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin,
                 initiatedByFrame frame: WKFrameInfo, type: WKMediaCaptureType,
                 decisionHandler: @escaping (WKPermissionDecision) -> Void) { decisionHandler(.deny) }

    // Only accept the rendered image. The system save panel supplies the path.
    // Decode the fixed format and re-encode the pixels without the source metadata.
    private func reportImage(_ body: JSON) -> (month: Int, png: Data)? {
        guard body.count == 3, body["op"] as? String == "saveReport",
              let month = number(body["month"], 200001...210012),
              (1...12).contains(month % 100), let encoded = body["png"] as? String,
              (4...4_000_000).contains(encoded.utf8.count), encoded.utf8.count.isMultiple(of: 4),
              let raw = Data(base64Encoded: encoded), raw.base64EncodedString() == encoded,
              let src = CGImageSourceCreateWithData(raw as CFData, nil),
              CGImageSourceGetType(src) as String? == UTType.png.identifier,
              CGImageSourceGetCount(src) == 1, CGImageSourceGetStatus(src) == .statusComplete,
              let meta = CGImageSourceCopyPropertiesAtIndex(src, 0, nil) as? [String: Any],
              number(meta[kCGImagePropertyPixelWidth as String], 1440...1440) != nil,
              number(meta[kCGImagePropertyPixelHeight as String], 1080...1080) != nil,
              let image = CGImageSourceCreateImageAtIndex(src, 0, nil),
              let png = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:])
        else { return nil }
        return (month, png)
    }

    // Render in WebKit using the same code as the real export. This in-memory
    // check opens no panel and requires no files or permissions.
    private func checkReportImage(_ view: WKWebView) async -> Bool {
        let canvasProbe = """
        const canvas = document.createElement('canvas');
        const start = new Date(2026, 0, 15, 12);
        const m = Journal.month(start);
        const period = Journal.period([{start:start.getTime()/1000, area:12, seconds:605, complete:true}], m);
        function encode(width, height) {
            canvas.width = width;
            canvas.height = height;
            drawReport(canvas, m, period, 'ru', true);
            return canvas.toDataURL('image/png').split(',')[1];
        }
        return [encode(1440,1080), encode(1439,1080), encode(1440,1079)];
        """
        guard let samples = try? await view.callAsyncJavaScript(canvasProbe, arguments: [:], in: nil,
                                                               contentWorld: .page) as? [String],
              samples.count == 3 else { return false }
        let body: JSON = ["op": "saveReport", "month": 202601, "png": samples[0]]
        guard let (month, png) = reportImage(body), month == 202601,
              let output = NSBitmapImageRep(data: png), output.pixelsWide == 1440, output.pixelsHigh == 1080
        else { return false }
        let invalid: [JSON] = [
            ["png": samples[1]], ["png": samples[2]], ["png": "YWJj"],
            ["png": "!!!!" + samples[0]], ["png": String(repeating: "A", count: 4_000_004)],
            ["month": 202613], ["month": true], ["path": "report.png"], ["op": "report.png"]
        ]
        return invalid.allSatisfy { fields in reportImage(body.merging(fields) { _, value in value }) == nil }
    }

    func userContentController(_ userContentController: WKUserContentController,
                               didReceive message: WKScriptMessage, replyHandler: @escaping Reply) {
        guard message.name == "openvacmap", message.webView === web, message.frameInfo.isMainFrame,
              message.frameInfo.request.url == page, web.url == page else {
            replyHandler(failure(tr("Недопустимый запрос.")), nil)
            return
        }
        if let body = message.body as? JSON, body["op"] as? String == "language" {
            let previous = NativeLanguage.code
            guard NativeLanguage.apply(body, checking: checking) else {
                replyHandler(failure(tr("Недопустимый запрос.")), nil)
                return
            }
            if previous != NativeLanguage.code {
                NSApp.mainMenu = makeMenu()
                refreshTitle()
            }
            replyHandler(["ok": true, "language": NativeLanguage.code], nil)
            return
        }
        if let body = message.body as? JSON, body["op"] as? String == "saveReport" {
            guard !checking, !busy, robot != nil, window.isKeyWindow, window.attachedSheet == nil,
                  let (month, png) = reportImage(body) else { replyHandler(failure(tr("Недопустимый запрос.")), nil); return }
            let current = generation
            let panel = NSSavePanel()
            panel.allowedContentTypes = [.png]
            panel.canCreateDirectories = true
            panel.nameFieldStringValue = "Roborock-\(month).png"
            panel.beginSheetModal(for: window) { [weak self] response in
                guard let self, self.generation == current, response == .OK, let url = panel.url,
                      url.isFileURL, url.pathExtension.lowercased() == "png" else {
                    replyHandler(["ok": false, "cancelled": true], nil)
                    return
                }
                do {
                    try png.write(to: url, options: .atomic)
                    replyHandler(["ok": true], nil)
                } catch {
                    replyHandler(failure(tr("Не удалось сохранить отчёт.")), nil)
                }
            }
            return
        }
        if let body = message.body as? JSON, body["op"] as? String == "viewport" {
            guard web.updateViewport(body) else {
                replyHandler(failure(tr("Некорректная область карты.")), nil)
                return
            }
            replyHandler(["ok": true], nil)
            return
        }
        if let body = message.body as? JSON, body["op"] as? String == "alerts" {
            guard !checking, body.count == 2, let enabled = boolean(body["value"]),
                  robot != nil, driver?.closed == false,
                  !enabled || (window.isKeyWindow && window.attachedSheet == nil)
            else { replyHandler(cancelled, nil); return }
            let token = robotAlerts.revision
            Task {
                guard token == robotAlerts.revision, robot != nil, driver?.closed == false
                else { replyHandler(cancelled, nil); return }
                replyHandler(await robotAlerts.change(enabled), nil)
            }
            return
        }
        if let body = message.body as? JSON, body["op"] as? String == "routeViewed" {
            guard !checking, body.count == 2, robot != nil, let receipt = routeReceipt,
                  body["mapId"] as? String == receipt.mapId else { replyHandler(cancelled, nil); return }
            routeReceipt = nil
            receipt.record()
            replyHandler(["ok": true], nil)
            return
        }
        guard let command = Command(message.body) else {
            replyHandler(failure(tr("Недопустимый запрос.")), nil)
            return
        }
        if checking {
            guard command.op == "status", !busy else { replyHandler(signedOut, nil); return }
            busy = true
            Task {
                guard await verifiedBundle(Bundle.main.bundleURL) else { exit(1) }
                guard checkDeviceBoundary(), checkMapBoundary(), checkPresetBoundary(), checkCommandCatalog(),
                      RobotEvents.check(), Command(["op": "alerts", "value": true] as JSON) == nil,
                      Command(["op": "recordMap", "start": 1700000000] as JSON)?.readOnly == true,
                      Command(["op": "recordMap", "start": true] as JSON) == nil,
                      Command(["op": "recordMap", "start": 1700000000, "cloud": true] as JSON) == nil,
                      Command(["op": "history", "offset": 10] as JSON)?.controlsRobot == false,
                      Command(["op": "history", "offset": 11] as JSON) == nil,
                      Command(["op": "verify", "code": "000000"]) == nil,
                      Command(["op": "login", "email": ""]) == nil,
                      Command(["op": "login", "remember": true] as JSON) == nil,
                      Command(["op": "restore", "session": "bad"]) == nil,
                      Command(["op": "restore"])?.controlsRobot == false,
                      Command(["op": "restoreHome"])?.controlsRobot == false,
                      Command(["op": "restoreHome", "session": "bad"]) == nil,
                      Command(["op": "restoreHome", "cloud": true] as JSON) == nil,
                      Command(["op": "select", "index": 0, "homeControl": true] as JSON) == nil,
                      Driver.checkControlLimits(),
                      Command(["op": "setProfile", "fan": 102, "water": 200] as JSON)?.controlsRobot == true,
                      Command(["op": "setProfile", "fan": 105, "water": 200] as JSON) == nil,
                      Command(["op": "setProfile", "fan": 101, "water": 203, "cloud": true] as JSON) == nil,
                      Command(["op": "setProfile", "fan": 108, "water": 200] as JSON)?.controlsRobot == true,
                      Command(["op": "setProfile", "fan": 106, "water": 200] as JSON) == nil,
                      Command(["op": "resetPart", "part": "brush"])?.controlsRobot == true,
                      Command(["op": "resetPart", "part": "sensor"])?.confirmation([:]) != nil,
                      Command(["op": "resetPart", "part": "all"]) == nil,
                      Command(["op": "resetPart", "part": "filter", "cloud": true] as JSON) == nil,
                      Command(["op": "capabilities"])?.readOnly == true,
                      Command(["op": "capabilities", "cloud": true] as JSON) == nil,
                      Command(["op": "hideFinished", "value": true] as JSON)?.controlsRobot == false,
                      Command(["op": "hideFinished", "value": 1] as JSON) == nil,
                      Command(["op": "homeOnly", "cloud": true] as JSON) == nil,
                      Command(["op": "saveProfile", "fan": 101, "water": 204] as JSON) == nil,
                      Command(["op": "setFan", "value": 108] as JSON)?.controlsRobot == true,
                      Command(["op": "setFan", "value": 105] as JSON) == nil,
                      Command(["op": "setWater", "value": 200] as JSON)?.controlsRobot == true,
                      Command(["op": "setWater", "value": 204] as JSON) == nil,
                      Command(["op": "setWater", "value": 221] as JSON)?.confirmation([:]) != nil,
                      Command(["op": "setFan", "value": 38] as JSON)?.confirmation([:]) != nil,
                      Command(["op": "setFan", "value": 39] as JSON) == nil,
                      Command(["op": "pause", "body": ""]) == nil,
                      Command(["op": "dock", "cloud": true] as JSON) == nil,
                      Command(["op": "select", "index": false] as JSON) == nil,
                      Command(["op": "selectLocal", "index": 0, "ip": "192.168.0.5"] as JSON) == nil,
                      Command(["op": "selectLocal", "index": 0] as JSON)?.controlsRobot == false,
                      Command(["op": "start", "scope": "rooms", "rooms": [Int](),
                               "passes": 1, "floor": 0] as JSON) == nil,
                      Command(["op": "start", "scope": "rooms", "rooms": [16],
                               "passes": 2, "floor": 0] as JSON)?.controlsRobot == true
                else { exit(1) }
                do { driver = try Driver(checkLibraries: true) } catch { exit(1) }
                let response = await driver!.send(command.body, timeout: command.timeout)
                guard driver?.closed == false, response["ok"] as? Bool == false,
                      response["error"] as? String == "Выберите пылесос Roborock." else { exit(1) }
                replyHandler(["ok": false, "checked": true], nil)
            }
            return
        }
        if command.op == "disconnect" {
            endSession()
            replyHandler(["ok": true], nil)
            return
        }
        if command.op == "disable" {
            disableControl()
            replyHandler(["ok": true], nil)
            return
        }
        // Narrow access immediately. This operation cannot grant new permissions.
        if command.op == "homeOnly" {
            guard canControl, allowCloudCommands, !direct, robot != nil else {
                replyHandler(cancelled, nil)
                return
            }
            allowCloudCommands = false
            permissionRevision += 1
            replyHandler(["ok": true], nil)
            return
        }
        // Reject writes during a pending read or permission request.
        // Sign-out and revocation above take effect immediately regardless of queue state.
        guard !command.controlsRobot || canControl else {
            replyHandler(failure(tr("Сейчас доступен только просмотр. Разрешите управление роботом.")), nil)
            return
        }
        guard command.readOnly || !busy else {
            replyHandler(failure(tr("Предыдущий запрос ещё выполняется. Действие отменено.")), nil)
            return
        }
        guard queue.count < 8 else { replyHandler(failure(tr("Дождитесь завершения предыдущих запросов.")), nil); return }
        queue.append((command, replyHandler))
        drain()
    }

    private func drain() {
        guard !busy, !queue.isEmpty else { return }
        busy = true
        let (command, reply) = queue.removeFirst()
        let current = generation
        let revision = permissionRevision
        Task {
            let result: JSON
            if current != generation { result = signedOut }
            else if !command.readOnly && revision != permissionRevision { result = cancelled }
            else { result = await execute(command, current) }
            if current != generation {
                reply(signedOut, nil)
            } else {
                if driver?.closed == true || result["disconnected"] as? Bool == true { endSession() }
                reply(result, nil)
            }
            busy = false
            drain()
        }
    }

    private func cleanName(_ raw: Any?) -> String? {
        guard let value = raw as? String else { return nil }
        let allowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: " -_()."))
        let text = String(String.UnicodeScalarView(value.unicodeScalars.filter { allowed.contains($0) }.prefix(48)))
        return text.isEmpty ? nil : text
    }

    // Send only the fields needed to choose a robot. Never expose keys, home
    // details or the session field in this list.
    private func presentDevices(_ response: JSON, notice: String? = nil, home: HomeIntent? = nil) -> JSON {
        pendingHome = nil
        devices.removeAll()
        var records = [JSON]()
        var indices = Set<Int>()
        let rows = response["devices"] as? [JSON] ?? []
        let duplicates = Dictionary(grouping: rows.compactMap { number($0["index"], 0...65535) }, by: { $0 })
        for item in rows {
            guard let index = number(item["index"], 0...65535), indices.insert(index).inserted else { continue }
            let model = cleanName(item["model"]) ?? ""
            let title = models[model]?["title"] as? String ?? cleanName(item["title"]) ?? tr("Устройство Roborock")
            let name = cleanName(item["name"]) ?? title
            let vacuum = boolean(item["vacuum"]) == true
            let family = item["protocol"] as? String ?? ""
            let recognised = models[model]?["protocol"] as? String == family
            let unknownFamily: String
            if model.range(of: #"^roborock\.vacuum\.sc[0-9]{2,3}$"#, options: .regularExpression) != nil { unknownFamily = "q7" }
            else if model.range(of: #"^roborock\.vacuum\.ss[0-9]{2,3}$"#, options: .regularExpression) != nil { unknownFamily = "q10" }
            else { unknownFamily = "v1" }
            let generic = models[model] == nil && family == unknownFamily &&
                model.range(of: #"^roborock\.vacuum\.[a-z0-9_-]{1,24}$"#, options: .regularExpression) != nil
            let supported = !models.isEmpty && (recognised || generic) && vacuum && duplicates[index]?.count == 1 &&
                model == item["model"] as? String && boolean(item["supported"]) == true
            if supported {
                devices[index] = Device(name: name == title ? title : "\(name) · \(title)", model: model, family: family)
            }
            let reason = supported ? "" : (item["reason"] as? String ?? tr("Эта модель пока не поддерживается."))
            records.append(["index": index, "model": model, "name": name, "title": title,
                            "protocol": supported ? family : "", "vacuum": vacuum,
                            "supported": supported, "reason": String(reason.prefix(125))])
        }
        let complete = records.count == rows.count && boolean(response["ok"]) == true
        var result: JSON = ["ok": true, "devices": records, "complete": complete]
        let candidates = Set(devices.filter { $0.value.homeSupported }.keys)
        if let home, home.valid(permissionRevision), complete, !candidates.isEmpty {
            pendingHome = (candidates, home)
            result["homeIndices"] = candidates.sorted()
        }
        let warning = response["warning"] as? String ?? ""
        let suffix = " Сеанс доступен только до выхода."
        let message = warning.hasSuffix(suffix)
            ? NativeLanguage.command(String(warning.dropLast(suffix.count))) + " " + NativeLanguage.command(String(suffix.dropFirst()))
            : NativeLanguage.command(warning)
        let warnings = [notice, message].compactMap { $0 }.filter { !$0.isEmpty }
        if !warnings.isEmpty { result["warning"] = warnings.joined(separator: " ") }
        return result
    }

    // Even a failed selection consumes the grant. Refreshing the list or entering
    // an IP address revokes it before the driver receives the request.
    private func takeHome(_ command: Command) -> HomeIntent? {
        defer { pendingHome = nil }
        guard let pendingHome, robot == nil, command.op == "select",
              let index = number(command.body["index"], 0...65535), pendingHome.indices.contains(index),
              pendingHome.intent.valid(permissionRevision) else { return nil }
        return pendingHome.intent
    }

    private func finishAccount(_ context: LAContext) {
        context.invalidate()
        if unlock === context { unlock = nil }
    }

    private func authorizeAccount(_ reason: String, _ current: Int) async -> LAContext? {
        let context = LAContext()
        unlock = context
        let revision = permissionRevision
        do {
            let granted = try await context.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: reason)
            if granted && current == generation && revision == permissionRevision {
                // Reuse this context for the Secure Enclave operation.
                // If it is insufficient, abort without showing another prompt.
                context.interactionNotAllowed = true
                return context
            }
        } catch {}
        finishAccount(context)
        return nil
    }

    // Run the built-in check without accessing Keychain or contacting Roborock.
    private func checkPresetBoundary() -> Bool {
        let ref = String(repeating: "a1", count: 16)
        let recipe: JSON = ["name": "После ужина", "fan": 102, "water": 201, "passes": 2, "refs": [ref]]
        let payload: JSON = ["op": "saveProfile", "previous": "", "record": recipe]
        guard let save = Command(payload), !save.controlsRobot,
              Presets.changed([], command: save, references: []) == nil,
              let saved = Presets.changed([], command: save, references: [ref]), saved.count == 1,
              Presets.changed(saved, command: save, references: [ref]) == nil,
              let remove = Command(["op": "deleteProfile", "name": "После ужина"]), !remove.controlsRobot,
              Presets.changed(saved, command: remove, references: [])?.isEmpty == true else { return false }
        let bad: [JSON] = [["name": ""], ["name": " \n"], ["passes": 4], ["refs": [String]()],
                           ["refs": [ref, ref]], ["refs": ["Комната"]], ["water": true],
                           ["fan": 105], ["cloud": true], ["zone": [1, 2, 12, 14]]]
        return bad.allSatisfy { !Presets.valid(recipe.merging($0) { _, value in value }) }
    }

    private func checkMapBoundary() -> Bool {
        let mapID = String(repeating: "1", count: 32)
        let slot = String(repeating: "2", count: 32)
        let path = String(repeating: "3", count: 32)
        var sample: JSON = ["mapId": mapID, "routeScope": slot, "routeRef": path]
        var malformed: JSON = ["mapId": mapID, "routeScope": slot, "routeRef": [[1, 2]]]
        guard let view = RouteReceipt(&sample), sample.count == 1, sample["mapId"] as? String == mapID,
              RouteReceipt(&malformed) == nil, malformed.count == 1,
              view.updated([[slot, mapID], [path, slot]]) == [[slot, path], [path, slot]],
              view.updated(Array(repeating: [path, mapID], count: 64)).count == 32 else { return false }
        let frame: JSON = ["op": "viewport", "x": 1.5, "y": 2, "width": 412.25, "height": 318]
        guard LocalView.viewport(frame) == CGRect(x: 1.5, y: 2, width: 412.25, height: 318),
              LocalView.viewport(["op": "viewport", "x": 0, "y": 0, "width": 0, "height": 0])?.isEmpty == true,
              LocalView.viewport(["op": "viewport", "x": false, "y": 0, "width": 20, "height": 10]) == nil,
              Command(frame) == nil else { return false }
        let zone: JSON = ["op": "start", "scope": "zone", "rooms": [Int](), "floor": 0,
                          "passes": 3, "zone": [0, 1014, 20, 1024], "mapId": String(repeating: "fa", count: 16)]
        guard let valid = Command(zone), valid.controlsRobot, valid.requiresCloudConnection,
              valid.zone == [0, 1014, 20, 1024], valid.confirmation([:]) != nil else { return false }
        var multi = zone
        multi["zone"] = nil
        let four = [[0, 0, 10, 10], [0, 10, 10, 20], [10, 0, 20, 10], [10, 10, 20, 20]]
        multi["zones"] = four
        guard let group = Command(multi), group.zones == four, group.requiresCloudConnection,
              group.controlsRobot, group.confirmation([:]) != nil else { return false }
        let badGroups: [JSON] = [
            ["zones": [four[0]]], ["zones": four + [[20, 20, 30, 30]]], ["zones": [four[0], four[0]]],
            ["zones": [four[0], [1, 0, 4, 20]]], ["op": "goTo", "passes": 1], ["zone": four[0]]
        ]
        guard badGroups.allSatisfy({ fields in Command(multi.merging(fields) { _, value in value }) == nil })
        else { return false }
        let invalid: [JSON] = [
            ["zone": [0, 1, 9, 40]], ["zone": [0, 0, 12, 9]], ["zone": [10, 0, 0, 20]],
            ["zone": [0, 0, 10, 1025]], ["zone": [0.5, 0, 20, 40]], ["zone": [0, 0, 10]],
            ["floor": NSNull()], ["rooms": [1]], ["passes": 4], ["scope": "all"], ["cloud": true],
            ["mapId": String(repeating: "A", count: 32)], ["mapId": "f"]
        ]
        return invalid.allSatisfy { fields in Command(zone.merging(fields) { _, value in value }) == nil }
    }

    private func checkCommandCatalog() -> Bool {
        guard ExtraCommand.schemas["GET_TIMER"] != nil, ExtraCommand.schemas["SET_TIMER"] != nil,
              ExtraCommand.schemas["APP_DELETE_WIFI"] == nil,
              ExtraCommand.schemas["SET_RIGHT_BRUSH_STRETCH_STATUS"] == nil,
              Command(["op":"readCommand","name":"GET_SERIAL_NUMBER","args":JSON()] as JSON) == nil
        else { return false }
        for (name, spec) in ExtraCommand.schemas {
            var args = JSON()
            for (key, field) in spec["fields"] as? [String: [Any]] ?? [:] {
                if field.count == 3, field[1] as? String == "text" { args[key] = "Home" }
                else if field.count == 3 { args[key] = field[1] }
                else if let values = field[1] as? [String: String], let value = values.keys.first {
                    args[key] = Int(value)
                } else { return false }
            }
            for write in [false, true] {
                let data: JSON = ["op": write ? "writeCommand" : "readCommand", "name": name, "args": args]
                if boolean(spec["write"]) == write {
                    guard let command = Command(data), command.controlsRobot == write, command.readOnly != write,
                          (command.confirmation([:]) != nil) == write else { return false }
                } else if Command(data) != nil { return false }
                guard Command(data.merging(["cloud":true]) { _, v in v }) == nil else { return false }
            }
        }
        return Command(["op":"writeCommand", "name":"CHANGE_SOUND_VOLUME", "args":["value":true]] as JSON) == nil
    }

    private func checkDeviceBoundary() -> Bool {
        defer { devices.removeAll(); pendingHome = nil }
        let token: JSON = ["version": 1, "token": "fake-secret", "base": "test", "api": "test",
                           "region": "ru", "mqtt": "test", "u": "u", "s": "s", "h": "h", "k": "k"]
        var extra = token
        extra["code"] = "000000"
        let rows: [JSON] = [
            ["index": 0, "name": "Пылесос", "model": "roborock.vacuum.a51", "supported": true, "key": "fake-secret", "vacuum": true, "protocol": "v1"],
            ["index": 1, "model": "roborock.vacuum.a15", "supported": true, "vacuum": true, "protocol": "v1"],
            ["index": 2, "model": "roborock.vacuum.unknown", "supported": true],
            ["index": 3, "model": "roborock.vacuum.a51", "supported": false]
        ]
        let empty = presentDevices(["devices": [JSON]()])
        let response = presentDevices(["devices": rows, "session": token])
        guard empty["ok"] as? Bool == true, response["session"] == nil,
              SavedLogin.pack(token) != nil, SavedLogin.pack(extra) == nil,
              let visible = response["devices"] as? [JSON], visible.count == 4,
              visible[0]["key"] == nil, visible[0]["title"] as? String == "Roborock S8",
              visible[2]["supported"] as? Bool == false, devices.keys.sorted() == [0, 1]
        else { return false }
        let now = ContinuousClock.now
        let revision = permissionRevision
        let home = HomeIntent(revision: revision, at: now)
        let one: JSON = ["ok": true, "devices": [rows[0]], "homeIndex": 0]
        let many: JSON = ["ok": true, "devices": [rows[0], rows[1]]]
        let duplicate: JSON = ["ok": true, "devices": [rows[0], rows[0]]]
        let otherFamily: JSON = ["ok": true, "devices": [rows[0].merging(["protocol":"q7"]) { _, new in new }]]
        let unknown: JSON = ["ok": true, "devices": [rows[2]]]
        guard let select = Command(["op": "select", "index": 0] as JSON),
              let wrong = Command(["op": "select", "index": 1] as JSON),
              let byIP = Command(["op": "selectLocal", "index": 0] as JSON),
              presentDevices(one)["homeIndices"] == nil,
              presentDevices(many, home: home)["homeIndices"] as? [Int] == [0, 1],
              takeHome(wrong) != nil, takeHome(select) == nil,
              presentDevices(duplicate, home: home)["homeIndices"] == nil,
              presentDevices(otherFamily, home: home)["homeIndices"] == nil,
              presentDevices(unknown, home: home)["homeIndices"] == nil,
              presentDevices(one, home: HomeIntent(revision: revision + 1))["homeIndices"] == nil,
              presentDevices(one, home: home)["homeIndices"] as? [Int] == [0],
              takeHome(wrong) == nil, takeHome(select) == nil,
              presentDevices(one, home: home)["homeIndices"] as? [Int] == [0],
              takeHome(byIP) == nil, takeHome(select) == nil,
              presentDevices(one, home: home)["homeIndices"] as? [Int] == [0],
              let claimed = takeHome(select), takeHome(select) == nil else { return false }
        let waiting: JSON = ["ok": true, "direct": false, "local": false, "localPending": true]
        return claimed.allows(waiting, revision: revision, at: now.advanced(by: .milliseconds(89999))) &&
            !claimed.allows(waiting, revision: revision, at: now.advanced(by: .seconds(90))) &&
            !claimed.allows(waiting, revision: revision + 1, at: now) &&
            !claimed.allows(["ok": true, "direct": true, "local": true], revision: revision, at: now) &&
            !claimed.allows(["ok": true, "direct": false, "local": 1], revision: revision, at: now)
    }

    private func allowedLevel(_ key: String, _ raw: Any?) -> Bool {
        guard let n = number(raw, 0...250), let values = hardware[key] as? [Any] else { return false }
        return values.contains { number($0, 0...250) == n }
    }

    private func allowedProfile(_ record: JSON) -> Bool {
        boolean(hardware["presets"]) == true &&
            allowedLevel("fans", record["fan"]) && allowedLevel("waters", record["water"])
    }

    private func execute(_ command: Command, _ current: Int) async -> JSON {
        if command.op == "forgetLogin" {
            pendingHome = nil
            guard let context = await authorizeAccount(tr("Удалить сохранённый вход в Roborock с этого Mac? Текущий сеанс останется открытым."), current)
            else { return cancelled }
            defer { finishAccount(context) }
            switch await SavedLogin.forget() {
            case .absent: return ["ok": true, "message": tr("Сохранённого входа на этом Mac нет.")]
            case .removed: return ["ok": true, "message": tr("Сохранённый вход удалён. Текущий сеанс не изменился.")]
            case .fileFailure: return failure(tr("Не удалось удалить сохранённый вход с этого Mac."))
            }
        }
        if command.op == "login" || command.op == "restore" || command.op == "restoreHome" {
            guard driver == nil else { return failure(tr("Сначала завершите текущий сеанс.")) }
            return await login(current, op: command.op)
        }
        guard let driver else { return signedOut }
        var selection: Device?
        var home: HomeIntent?
        var payload = command.body
        let byIP = command.op == "selectLocal"
        if command.op == "select" || byIP || command.op == "devices" {
            home = takeHome(command)
            commandChoices.removeAll()
            if byIP {
                guard let index = number(command.body["index"], 0...65535), localCandidate == index,
                      robot == nil, let candidate = devices[index], candidate.homeSupported else { return cancelled }
                guard let ip = await promptAddress(candidate), generation == current, !driver.closed else {
                    return failure(tr("Подключение по IP отменено. Вы можете снова выбрать робота."))
                }
                payload["ip"] = ip
            } else {
                localCandidate = nil
            }
            disableControl()
            // Resetting state during selection advances the revision. A later revocation
            // must prevent activation, even while we wait for the robot to reply.
            home?.revision = permissionRevision
            robotAlerts.close()
            robot = nil
            hardware.removeAll()
            presetScope = nil
            routeReceipt = nil
            availableRefs.removeAll()
            direct = false
            names.removeAll()
            if command.op == "devices" {
                let result = await driver.send(command.body, timeout: command.timeout)
                guard current == generation, !driver.closed else { return signedOut }
                if result["ok"] as? Bool == true { return presentDevices(result) }
                let message = result["error"] as? String ?? tr("Не удалось обновить список устройств.")
                return failure(message, disconnected: message.hasPrefix("RR-SESSION-EXPIRED"))
            }
            guard let index = number(command.body["index"], 0...65535), let device = devices[index]
            else { return failure(tr("Выберите поддерживаемый пылесос из списка.")) }
            selection = device
        } else {
            guard let robot else { return failure(tr("Сначала выберите пылесос.")) }
            if (command.op == "recordMap" || command.op == "history" && payload["offset"] != nil) &&
                (!robot.homeSupported || boolean(hardware["history"]) != true) {
                return failure(tr("Для этой модели действие не подтверждено."))
            }
            if models[robot.model] == nil {
                let basic = ["status", "enable", "enableRemote", "start", "pause", "stop", "dock", "locate"]
                guard robot.homeSupported ? (basic.contains(command.op) && (command.op != "start" || command.body["scope"] as? String == "all")) : command.op == "status"
                else { return failure(tr("Для этой модели действие не подтверждено.")) }
            }
            if !robot.homeSupported && (command.op == "enable" || command.controlsRobot && !allowCloudCommands) {
                return failure(tr("Для этой модели разрешите управление через Roborock в разделе «Доступ»."))
            }
            if !robot.homeSupported && command.controlsRobot &&
                ((hardware["ops"] as? [String])?.contains(command.op) != true ||
                 (command.op == "start" && command.body["scope"] as? String != "all")) {
                return failure(tr("Робот не поддерживает это действие."))
            }
            if command.op == "hideFinished" {
                UserDefaults.standard.set(command.body["value"], forKey: Presets.routeKey)
                return ["ok": true]
            }
            if command.op == "saveProfile" || command.op == "deleteProfile" {
                guard let scope = presetScope,
                      boolean(hardware["presets"]) == true,
                      command.op == "deleteProfile" || allowedProfile(command.body["record"] as? JSON ?? [:]),
                      let records = Presets.changed(Presets.read(scope, legacyTitle: legacyTitle), command: command, references: availableRefs)
                else { return failure(tr("Не удалось сохранить пресеты. Проверьте название и выбор комнат.")) }
                UserDefaults.standard.set(records, forKey: Presets.key(scope))
                return ["ok": true, "presets": records.filter(allowedProfile)]
            }
            if direct && command.requiresCloudConnection {
                if command.zone != nil { return failure(tr("Для уборки зоны нужна карта. Выберите пылесос через аккаунт Roborock.")) }
                return failure(tr("При подключении по IP доступны только локальные запросы."))
            }
            if command.op == "setFan" && !allowedLevel("fans", command.body["value"]) ||
                command.op == "setWater" && !allowedLevel("waters", command.body["value"]) ||
                command.op == "setProfile" && !allowedProfile(command.body) {
                return failure(tr("Этот режим недоступен на выбранном роботе."))
            }
            let revision = permissionRevision
            if command.op == "enable" || command.op == "enableRemote" {
                let remote = command.op == "enableRemote"
                guard !canControl || (remote && !allowCloudCommands) else { return cancelled }
                let context = LAContext()
                unlock = context
                defer { context.invalidate(); unlock = nil }
                let reason = remote
                    ? tr("Разрешите до конца сеанса управлять «{0}» через серверы Roborock, в том числе вне дома.", robot.name)
                    : tr("Разрешите до конца сеанса управлять «{0}», пока Mac и робот в одной сети Wi-Fi.", robot.name)
                do {
                    guard try await context.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: reason),
                          generation == current, permissionRevision == revision, !driver.closed else { return cancelled }
                } catch {
                    return failure(tr("Доступ не изменился. macOS не подтвердила действие."))
                }
                allowCloudCommands = remote
                canControl = true
                return ["ok": true]
            }
            if command.extra?.spec["cloud"] as? String == "write" && !allowCloudCommands {
                return failure(tr("Для этой команды нужен доступ к управлению вне дома."))
            }
            var choices: [String:String] = [:]
            if let source = command.extra?.spec["source"] as? String {
                guard let list = commandChoices[source], let args = payload["args"] as? JSON,
                      let id = number(args["choice"], 1...2147483647), list[String(id)] != nil
                else { return failure(tr("Обновите список перед выполнением команды.")) }
                choices = list
            }
            if let (title, details, action) = command.confirmation(names, choices: choices) {
                let alert = NSAlert()
                alert.messageText = title
                alert.informativeText = "\(robot.name)\n\(details)"
                let accept = alert.addButton(withTitle: action)
                let cancel = alert.addButton(withTitle: tr("Отмена"))
                accept.keyEquivalent = ""
                cancel.keyEquivalent = "\u{1b}"
                alert.window.defaultButtonCell = cancel.cell as? NSButtonCell
                let result = await alert.beginSheetModal(for: window)
                guard current == generation, revision == permissionRevision else { return cancelled }
                if result == .alertSecondButtonReturn {
                    return ["ok": false, "cancelled": true, "error": tr("Действие отменено.")]
                }
                guard result == .alertFirstButtonReturn else { return cancelled }
            }
            guard !command.controlsRobot || canControl else { return cancelled }
        }
        guard current == generation else { return signedOut }
        // Only macOS grants access. Reject any request from the page that includes a cloud field.
        var checkControl: (() -> Bool)?
        if command.controlsRobot {
            let revision = permissionRevision
            let cloud = allowCloudCommands
            payload["cloud"] = cloud
            checkControl = { [weak self] in
                guard let self else { return false }
                return self.generation == current && self.permissionRevision == revision &&
                    self.canControl && self.allowCloudCommands == cloud && self.robot != nil
            }
        }
        var value = await driver.send(payload, timeout: command.timeout, checkControl: checkControl)
        value.removeValue(forKey: "session")
        value.removeValue(forKey: "homeIndex")
        value.removeValue(forKey: "homeControl")
        let scope = value.removeValue(forKey: "presetScope") as? String
        guard current == generation else { return signedOut }
        if command.op == "map", value["ok"] as? Bool == true {
            routeReceipt = RouteReceipt(&value)
            if let routeReceipt { value["routeSeen"] = routeReceipt.seen }
        }
        if command.op == "select", value["ok"] as? Bool == false,
           let reason = value["error"] as? String,
           ["RR-MQTT-", "RR-STATUS-", "RR-LOCAL-"].contains(where: { reason.hasPrefix($0) }) {
            localCandidate = number(command.body["index"], 0...65535)
        }
        if value["ok"] as? Bool == true {
            if let key = command.extra?.name, ["GET_TIMER","get_scenes"].contains(key) {
                commandChoices[key] = value["details"] as? [String:String]
            }
            if let expected = selection ?? robot, selection != nil || command.op == "status",
               value["model"] as? String != expected.model ||
                (value["hardware"] as? JSON)?["protocol"] as? String != expected.family ||
                (!expected.homeSupported && boolean(value["local"]) != false) ||
                value["direct"] as? Bool != (selection == nil ? direct : byIP) ||
                (value["direct"] as? Bool == true && value["local"] as? Bool != true) {
                disableControl()
                robotAlerts.close()
                robot = nil
                names.removeAll()
                return failure(tr("Не удалось подтвердить модель или способ подключения. Выберите пылесос заново."))
            }
            if selection != nil || command.op == "status" {
                hardware = value["hardware"] as? JSON ?? [:]
            }
            if let selection {
                robot = selection
                presetScope = scope.flatMap { Presets.reference($0) ? $0 : nil }
                await robotAlerts.open(presetScope)
                guard current == generation, !driver.closed else { return signedOut }
                // Keep the old preset name until the device changes, even when switching languages.
                legacyTitle = tr("Мой режим")
                if let presetScope { value["presets"] = Presets.read(presetScope, legacyTitle: legacyTitle).filter(allowedProfile) }
                value["hideFinished"] = UserDefaults.standard.bool(forKey: Presets.routeKey)
                direct = byIP
                localCandidate = nil
                names.removeAll()
                if let home, !driver.closed, home.allows(value, revision: permissionRevision) {
                    canControl = true
                    allowCloudCommands = false
                    value["homeControl"] = true
                }
            }
            if selection != nil || command.op == "status", !driver.closed {
                robotAlerts.observe(&value, scope: scope)
            }
            if let rooms = value["rooms"] as? [JSON] {
                names.removeAll()
                availableRefs.removeAll()
                if scope != nil, scope == presetScope, let refs = value["roomRefs"] as? [String: String] {
                    availableRefs = Set(refs.values.filter(Presets.reference))
                }
                let generated = Set(hardware["generatedRooms"] as? [Int] ?? [])
                for room in rooms {
                    if let id = number(room["id"], 0...65535), !generated.contains(id), let name = cleanName(room["name"]) {
                        names[id] = name
                    }
                }
            }
        }
        return value
    }

    // The owner enters the IP address in a native dialog. The page cannot supply
    // the address or read it from the response.
    private func promptAddress(_ device: Device) async -> String? {
        let alert = NSAlert()
        alert.messageText = tr("Подключить {0} по IP", device.name)
        alert.informativeText = tr("Введите локальный IPv4 пылесоса из списка устройств роутера. Mac и робот должны быть в одной домашней сети. Адрес не сохраняется. Карта в этом режиме недоступна.")
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 330, height: 32))
        field.controlSize = .large
        field.placeholderString = tr("Например, 192.168.1.25")
        field.setAccessibilityLabel(tr("Локальный IPv4 пылесоса"))
        alert.accessoryView = field
        alert.addButton(withTitle: tr("Подключить"))
        alert.addButton(withTitle: tr("Отмена")).keyEquivalent = "\u{1b}"
        alert.window.initialFirstResponder = field
        defer { field.stringValue = "" }
        guard await alert.beginSheetModal(for: window) == .alertFirstButtonReturn else { return nil }
        let address = field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        // Limit the input length before sending it. The driver validates the address.
        return address.utf8.count <= 15 ? address : ""
    }

    private func prompt(code: Bool) async -> (text: String, remember: Bool)? {
        let alert = NSAlert()
        alert.messageText = code ? tr("Код из письма Roborock") : tr("Войти в Roborock")
        alert.informativeText = code
            ? tr("Введите код из письма. После входа Mac предложит разрешить управление по домашней сети. Код не сохраняется.")
            : tr("Укажите почту из приложения Roborock. На неё придёт код. Сеанс закроется при блокировке экрана или через 15 минут бездействия.")
        let field: NSTextField = code ? NSSecureTextField() : NSTextField()
        field.frame = NSRect(x: 0, y: 0, width: 330, height: 32)
        field.controlSize = .large
        field.font = .systemFont(ofSize: 15)
        field.placeholderString = code ? tr("Одноразовый код") : tr("Электронная почта")
        field.setAccessibilityLabel(field.placeholderString)
        alert.accessoryView = field
        if code {
            alert.showsSuppressionButton = true
            alert.suppressionButton?.title = tr("Сохранить вход на этом Mac")
            alert.suppressionButton?.state = .off
        }
        alert.addButton(withTitle: code ? tr("Войти") : tr("Получить код"))
        alert.addButton(withTitle: tr("Отмена")).keyEquivalent = "\u{1b}"
        alert.window.initialFirstResponder = field
        defer { field.stringValue = "" }
        guard await alert.beginSheetModal(for: window) == .alertFirstButtonReturn else { return nil }
        return (field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines),
                code && alert.suppressionButton?.state == .on)
    }

    private func login(_ current: Int, op: String) async -> JSON {
        let revision = permissionRevision
        let restore = op != "login"
        var home: HomeIntent?
        guard await verifiedBundle(Bundle.main.bundleURL) else { loadFailed(); return signedOut }
        guard current == generation else { return signedOut }
        let opening: JSON
        var account: LAContext?
        defer { if let account { finishAccount(account) } }
        if restore {
            let reason = op == "restoreHome"
                ? tr("Войдите в Roborock и разрешите управление выбранным пылесосом по домашней сети до конца сеанса. Для моделей без прямой связи откроется просмотр.")
                : tr("Откройте сохранённый вход в Roborock в режиме просмотра.")
            guard revision == permissionRevision, let context = await authorizeAccount(reason, current)
            else { return cancelled }
            account = context
            if op == "restoreHome" { home = HomeIntent(revision: revision) }
            let result = await SavedLogin.read(using: context)
            guard current == generation else { return signedOut }
            guard revision == permissionRevision else { return cancelled }
            if case .missing = result {
                return failure(tr("Вход не сохранён. Войдите через Roborock и выберите сохранение на этом Mac."))
            }
            guard case let .saved(data) = result, data.count < 16000,
                  let saved = try? JSONSerialization.jsonObject(with: data) as? JSON,
                  SavedLogin.pack(saved) != nil
            else { return failure(tr("Не удалось открыть сохранённый вход. Доступен вход через Roborock.")) }
            finishAccount(context)
            account = nil
            opening = ["op": "restore", "session": saved]
        } else {
            guard let email = await prompt(code: false)?.text, current == generation else { return cancelled }
            guard email.utf8.count <= 254,
                  email.range(of: #"^[^@\s\p{C}]+@[^@\s\p{C}]+\.[^@\s\p{C}]+$"#, options: .regularExpression) != nil
            else { return failure(tr("Проверьте адрес электронной почты.")) }
            opening = ["op": "login", "email": email]
        }
        guard await verifiedBundle(Bundle.main.bundleURL) else { loadFailed(); return signedOut }
        guard current == generation else { return signedOut }
        let helper: Driver
        do { helper = try Driver() } catch { return failure(tr("Не удалось запустить модуль связи."), disconnected: true) }
        driver = helper
        helper.onIdleExit = { [weak self] in self?.locked() }
        var keepSession = false
        defer {
            if !keepSession {
                helper.onIdleExit = nil
                helper.abort()
                if driver === helper { driver = nil }
            }
        }
        var value = await helper.send(opening, timeout: 45)
        guard current == generation, !helper.closed else { return signedOut }
        guard value["ok"] as? Bool == true else { return failure(value["error"] as? String ?? tr("Не удалось войти в Roborock.")) }
        var notice: String?
        if !restore {
            guard let input = await prompt(code: true), current == generation else { return cancelled }
            guard input.text.range(of: #"^[0-9]{6}$"#, options: .regularExpression) != nil
            else { return failure(tr("Введите шесть цифр из письма Roborock.")) }
            var request: JSON = ["op": "verify", "code": input.text]
            if input.remember { request["remember"] = true }
            value = await helper.send(request, timeout: 45)
            guard current == generation, !helper.closed else { return signedOut }
            guard value["ok"] as? Bool == true else { return failure(value["error"] as? String ?? tr("Не удалось войти в Roborock.")) }
            let eligible = (value["devices"] as? [JSON] ?? []).contains {
                boolean($0["supported"]) == true && boolean($0["vacuum"]) == true && $0["protocol"] as? String == "v1"
            }
            let saved = value.removeValue(forKey: "session")
            var reasons = [String]()
            if eligible { reasons.append(tr("Разрешите управление выбранным пылесосом по домашней сети до конца сеанса.")) }
            if input.remember { reasons.append(tr("Сохраните вход в Roborock на этом Mac с защитой Secure Enclave.")) }
            if !reasons.isEmpty, permissionRevision == revision {
                if let context = await authorizeAccount(reasons.joined(separator: " "), current) {
                    defer { finishAccount(context) }
                    if eligible { home = HomeIntent(revision: revision) }
                    if input.remember {
                        notice = tr("Не удалось сохранить вход. Текущий сеанс открыт.")
                        if let data = SavedLogin.pack(saved), await SavedLogin.store(data, using: context) {
                            notice = tr("Вход сохранён. В следующий раз можно войти через Mac.")
                        }
                    }
                } else {
                    notice = input.remember ? tr("Вход не сохранён. Открыт режим просмотра.") : tr("Открыт режим просмотра.")
                }
                guard current == generation, !helper.closed else { return signedOut }
            }
        }
        keepSession = true
        return presentDevices(value, notice: notice, home: home)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard checking else { return }
        let probe = """
        const language = await window.webkit.messageHandlers.openvacmap.postMessage({op:'language'});
        const rejected = await window.webkit.messageHandlers.openvacmap.postMessage({op:'language',value:'../en'});
        const view = await window.webkit.messageHandlers.openvacmap.postMessage({op:'viewport',x:0,y:0,width:0,height:0});
        const result = await window.webkit.messageHandlers.openvacmap.postMessage({op:'status'});
        return language.language === "ru" && language.ok && !rejected.ok && view.ok === true && typeof window.mapGesture === 'function' &&
          typeof window.drawFurniture === 'function' && typeof window.resizeMapPins === 'function' &&
          typeof historyPage === 'function' && typeof Journal === 'object' && typeof selectedZones === 'function' &&
          typeof window.openvacmapMenu === 'function' && typeof resetPart === 'function' &&
          typeof showCapabilities === 'function' && typeof editProfile === 'function' &&
          typeof openPane === 'function' && typeof commandAction === 'function' &&
          Object.keys(tabs).join(',') === 'map,history,care,shield' && validSettings() &&
          result.checked === true && !!document.querySelector('#content h1') &&
          document.styleSheets.length > 0 && !!document.querySelector('link[rel=icon]');
        """
        Task {
            let value = try? await webView.callAsyncJavaScript(probe, arguments: [:], in: nil, contentWorld: .page)
            self.endSession()
            guard value as? Bool == true, await checkReportImage(webView) else { exit(1) }
            print("OpenVacMap: UI loaded. The helper rejected an unauthenticated request.")
            exit(0)
        }
    }
}

signal(SIGPIPE, SIG_IGN)
MainActor.assumeIsolated {
    let app = NSApplication.shared
    let delegate = OpenVacMap()
    app.setActivationPolicy(CommandLine.arguments.contains("--self-check") ? .accessory : .regular)
    app.delegate = delegate
    withExtendedLifetime(delegate) { app.run() }
}
