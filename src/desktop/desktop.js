import RFB from "/core/rfb.js";

const byId = id => document.getElementById(id);
const screen = byId("screen"), state = byId("state"), hint = byId("hint");
const command = byId("command"), watch = byId("watch"), spotlight = byId("spotlight");
const token = location.hash.slice(1);
history.replaceState(null, "", location.pathname);
let desktop, retry, held = false, viewOnly = false;

function release() {
    if (held) desktop.sendKey(0xffeb, "MetaLeft", false);
    held = false;
    command.setAttribute("aria-pressed", "false");
}
function buttons(online) {
    watch.disabled = !online;
    command.disabled = spotlight.disabled = !online || viewOnly;
}
function connect() {
    clearTimeout(retry);
    if (desktop || document.hidden) return;
    screen.replaceChildren();
    desktop = new RFB(screen, "ws://" + location.host + "/screen", {wsProtocols: ["macbox." + token]});
    desktop.scaleViewport = true;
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
        hint.textContent = "Waiting for the VM. If MacBox restarted, open the new private link.";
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
if (/^[a-zA-Z0-9_-]{43}$/.test(token)) {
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
