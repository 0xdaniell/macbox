---
name: macbox27
description: Use for the shared macOS 27 MacBox VM on Linux. Start the Mac, use Xcode and Mac apps, transfer files and take screenshots or short recordings through macbox27 MCP without a browser.
---

This Mac has one desktop. Use the installed `macbox27` launcher and MCP server for the same VM. Do not start another VM from a checkout. For a simulator task use the platform's device tools.

1. Call `list_vms` or `vm_status` with VM `macbox27`. From a shell use `macbox27 status`. An idle connection does not turn it on. If stopped, use `start_vm` with just `vm` or `macbox27 on`. Inspect any startup hold. Preserve suspended or interrupted guests.
2. Take a fresh `screenshot`. Check who is using the Mac. Coordinate with a human viewer before typing. Use the returned view number and picture coordinates. A running process may still be booting. Wait for the login screen, desktop or app and verify the result of each uncertain action.
3. Only at the local user's **focused, masked login password field**, with no other viewer, use `release_control` and then `macbox27 type-password` if a local credential is configured. It only types. Check focus and press Return separately. Never print the credential, use it for an Apple Account or enter it into a dialog supplied by an app. Leave personal sign-ins, terms and verification codes to the owner.
4. Use `click`, `drag`, `move`, `scroll`, `press_keys`, `type_text` and `wait`. For predictable intermediate actions set `picture: false` and `wait: false`. Take one picture at the decision point. Prefer direct MCP to an open browser or repeated polling. Check the actual output in the app.
5. Only when requested, use `record` or `do` with `record` to capture a short private animated PNG. The current Reims recorder has no audio or pointer and a limit of 10 fps and 60 seconds. Use an absolute, unused path in a private directory. Do not record credentials or private windows. For authorized files use `send_files` or `receive_files` if supported by this guest. Verify delivery on both sides.
6. MCP reserves input and file transfers on first use. If busy, wait for the other agent. Call `release_control` on completion or handoff, even after viewing. It frees the picture cache. Take a new screenshot when you resume. Release is automatic on disconnect or after 45 seconds without input. Browser and direct shell operators are outside this lock.
7. Leave other people's work alone. Do not stop the shared Mac on disconnect. Only when the owner wants shutdown, confirm work is saved, the browser is disconnected and other users are done. Use `stop_vm` without forced options. Resolve save prompts and verify `vm_status`. Use `macbox27 stats 15` for passive VM counters.

### Xcode and tests

Check `xcode-select -p`, `xcodebuild -version` and `xcodebuild -checkFirstLaunchStatus` inside the Mac. Use the project's scheme and `xcodebuild -scheme NAME -showdestinations` to check for an eligible iPhone. A simulator SDK or a generic destination alone cannot run XCTest.

Use a fresh working directory for each build. Files sent to the guest are read-only. Copy the project to writable storage first. Check commands before Return and verify the exit code and test count. During heavy disk activity Terminal input can lose characters. Prefer transferring a reviewed script to retyping long commands.

For interactive iPhone control use the platform's device tools. For unattended CI use a dedicated guest. The shared Mac contains the owner's desktop and account data.

### Screenshots

- The managed server returns stills up to 1600 pixels wide. Check the returned picture and display sizes. On an older server, pass `max_width: 1600` explicitly.
- For text, UI details or repeated checks of one window, request `screenshot` with `area: {x, y, width, height}` in **display pixels**. Include its origin when mapping from an earlier crop. Click using the new view and coordinates within that picture.
- To deliver a native PNG, use `save` with a new absolute private path. Limit it to the relevant area. Use `picture: false` if only the file is needed. Never share sensitive windows.
