# Security and privacy

OpenVacMap can start a physical appliance. Confirm the selected device and floor before sending a command. Keep the area clear and use the physical controls if communication fails. The map can be stale. An unacknowledged command might already have run.

## Report a security issue

On GitHub, use **Security → Report a vulnerability** if the repository has private vulnerability reporting enabled. If it is unavailable, ask a maintainer for a private channel without disclosing any vulnerability details. Never put sensitive information or exploit details in a public issue.

Send the version, macOS version, model family, the expected behavior and what happened. Use the demo or synthetic test data. Do not send login codes, account identifiers, saved sessions, hardware identifiers, network addresses, raw device responses, home maps or screenshots of a real home. An error label such as `RR-MQTT-CONNECT` is usually enough to start triage.

## What runs on your Mac

- A sandboxed Swift process loads packaged web resources in a nonpersistent WKWebView. A separate Python helper communicates with the device and Roborock services. The processes exchange structured messages over private pipes. The app does not run a local HTTP server.
- The web interface cannot supply a password, a network endpoint for direct IP mode, or a destination path for an exported file. The native app validates commands and uses system dialogs for authentication and file selection.
- An optional saved sign-in contains encrypted session credentials. Secure Enclave protects the local key. Use **Forget saved sign-in** to remove the local record. Ending a session does not revoke a token at Roborock.
- The app does not automatically write floor plans or raw cleaning history to disk. Preset names, local settings, identifiers derived from devices, rooms and routes, and exported reports can remain. Avoid addresses or personal details in preset names. OS snapshots, swap and backups may retain information.
- Report export uses the macOS user-selected file entitlement. A PNG contains monthly totals and activity dates. Treat it as personal data even though it omits maps, names and credentials.
- Optional notifications use status updates and omit room and device names. They can still reveal when the robot is in use.

## Trust boundaries

Account sign-in and map retrieval need Roborock services. The home Wi-Fi setting limits how the app sends commands. Other requests may still use the internet. Changing cloud permission does not cancel commands already sent. The package uses the unofficial python-roborock library. Server behavior and firmware can change.

Local builds use ad hoc signing. This checks package integrity but does not authenticate a publisher. The embedded Python helper disables library validation to load its bundled native dependencies. Review the build scripts, dependency hashes and entitlements. Do not disable system security features to run a downloaded build.

## Release checks

Build from a clean checkout. Review the entire outgoing Git history and all files in the release, including metadata, screenshots and nested archives. Exclude local environment files, private signing identities, credentials, real device fixtures and build outputs from source archives. Binary distribution requires its own license review, signature and privacy checks.
