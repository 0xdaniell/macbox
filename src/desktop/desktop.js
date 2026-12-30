const byId = id => document.getElementById(id);
const screen = byId("screen"), state = byId("state"), hint = byId("hint");
const command = byId("command"), watch = byId("watch"), spotlight = byId("spotlight");
const token = location.hash.slice(1);
const portal = location.protocol === "https:";
const stages = {
    kernel: ["Waiting for Linux", "MacBox needs Linux 7.3.9 or later. After reboot it will check storage and memory, then connect automatically."],
    storage: ["Waiting for storage", "The host needs more physical disk space before the Mac can start."],
    memory: ["Waiting for memory", "MacBox will check again when more memory is available."],
    rights: ["Restore on hold", "Confirm that this host is licensed for macOS before installing."],
    checking: ["Checking the host", "Checking the GPU, virtual machine and restore image…"],
    restoring: ["Restoring macOS 27", "Keep this tab open to connect as soon as the screen is ready."],
    starting: ["Starting macOS 27", "First boot can restart the Mac while it prepares the disk."],
    suspended: ["Suspended", "Resume the saved Mac from the host."],
    failed: ["Startup paused", "Check the MacBox recovery log on the host."],
    ready: ["Display offline", "Waiting for the Mac to reconnect."],
    waiting: ["Waiting for the host", "The desktop will connect automatically when it is ready."],
};
const recovery = portal && location.search === "?recovery";
const header = document.querySelector("header");
header.hidden = portal && !recovery;
if (!portal) history.replaceState(null, "", location.pathname);
let desktop, retry, checking = false, held = false, viewOnly = false;

function release() {
    if (held) desktop.sendKey(0xffeb, "MetaLeft", false);
    held = false;
    command.setAttribute("aria-pressed", "false");
}
function buttons(online) {
    watch.disabled = !online;
    command.disabled = spotlight.disabled = !online || viewOnly;
}
async function connect() {
    clearTimeout(retry);
    if (desktop || document.hidden || checking) return;
    if (portal) {
        checking = true;
        let status;
        try {
            const response = await fetch("/status", {signal: AbortSignal.timeout(5000)});
            if (response.ok) status = await response.json();
        } catch { /* Atlas or its network may be restarting. */ }
        checking = false;
        if (document.hidden) return;
        if (status?.video && !recovery) {
            location.replace("/video/" + (location.search === "?fullscreen=0" ? location.search : ""));
            return;
        }
        if (!status?.online || (status.video_configured && !recovery)) {
            screen.replaceChildren();
            [state.textContent, hint.textContent] = stages[status?.stage] || stages.waiting;
            if (status?.online) hint.textContent = "Waiting for hardware video. Open /?recovery for VNC.";
            header.hidden = !recovery && !!status?.online;
            hint.hidden = false;
            retry = setTimeout(connect, ["restoring", "starting", "ready"].includes(status?.stage) ? 1500 : 10000);
            return;
        }
    }
    header.hidden = false;
    // A hardware video session and the waiting page never need the VNC module tree.
    checking = true;
    let RFB;
    try {
        RFB = (await import("/core/rfb.js")).default;
    } catch {
        state.textContent = "Display unavailable";
        hint.textContent = "Reload this tab when the host is available.";
        return;
    } finally {
        checking = false;
    }
    if (document.hidden) return;
    screen.replaceChildren();
    const socket = (portal ? "wss://" : "ws://") + location.host + "/screen";
    desktop = new RFB(screen, socket, {wsProtocols: [portal ? "macbox.serve" : "macbox." + token]});
    desktop.scaleViewport = true;
    desktop.qualityLevel = 9;
    desktop.viewOnly = viewOnly;
    desktop.addEventListener("connect", () => {
        state.textContent = "Connected";
        state.dataset.live = "";
        hint.hidden = true;
        buttons(true);
        desktop.focus();
    });
    desktop.addEventListener("disconnect", () => {
        release();
        desktop = null;
        buttons(false);
        delete state.dataset.live;
        state.textContent = "Disconnected";
        hint.hidden = false;
        screen.replaceChildren();
        hint.textContent = portal ? "Reconnecting to the Mac…" :
            "Waiting for the VM. If MacBox restarted, open the new private link.";
        if (!document.hidden) retry = setTimeout(connect, 2000);
    });
}
command.onclick = () => {
    if (held) release();
    else {
        desktop.sendKey(0xffeb, "MetaLeft", true);
        held = true;
        command.setAttribute("aria-pressed", "true");
    }
    desktop.focus();
};
screen.addEventListener("keyup", release, true);
window.addEventListener("blur", release);
spotlight.onclick = () => {
    release();
    desktop.sendKey(0xffeb, "MetaLeft", true);
    desktop.sendKey(0x20, "Space");
    desktop.sendKey(0xffeb, "MetaLeft", false);
    desktop.focus();
};
watch.onclick = () => {
    release();
    viewOnly = desktop.viewOnly = !viewOnly;
    watch.setAttribute("aria-pressed", String(viewOnly));
    buttons(true);
    desktop.focus();
};
byId("full").onclick = () => document.body.requestFullscreen();
document.addEventListener("fullscreenchange", () => desktop?.focus());
if (portal || /^[a-zA-Z0-9_-]{43}$/.test(token)) {
    // A connected VNC viewer asks QEMU to keep reading frames, even in a hidden tab.
    document.addEventListener("visibilitychange", () => {
        if (!document.hidden) return connect();
        release();
        desktop?.disconnect();
    });
    connect();
} else {
    state.textContent = "No session";
    hint.textContent = "Open the private link printed by macbox desktop in your terminal.";
}
