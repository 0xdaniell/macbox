(() => {
    window.__SELKIES_DEFER_INITIALIZATION = true;
    const embedded = new URLSearchParams(location.search).get("fullscreen") === "0";
    const suffix = embedded ? "?fullscreen=0" : "";
    const root = document.documentElement;
    const enter = root.requestFullscreen || root.webkitRequestFullscreen;
    const av1 = location.pathname === "/video/av1/";
    const fallback = () => location.replace((av1 ? "/video/" : "/video/ws/") + suffix);

    function leaveIfHidden() {
        if (document.hidden) location.replace("/" + suffix);
    }
    document.addEventListener("visibilitychange", leaveIfHidden);
    if (document.hidden) return leaveIfHidden();

    if (enter && !embedded && document.fullscreenEnabled !== false) {
        const first = new AbortController();
        const options = {capture: true, signal: first.signal};
        function fullscreen(event) {
            if (first.signal.aborted || event?.key === "Escape" || event?.isTrusted === false) return;
            if (document.fullscreenElement || document.webkitFullscreenElement) return first.abort();
            try {
                Promise.resolve(enter.call(root, {navigationUI: "hide"}))
                    .then(() => first.abort(), () => {});
            } catch {}
        }
        window.addEventListener("click", fullscreen, options);
        window.addEventListener("keydown", fullscreen, options);
        navigator.permissions?.query({name: "fullscreen", allowWithoutGesture: true})
            .then(permission => { if (permission.state === "granted") fullscreen(); })
            .catch(() => {});
    }

    const prefix = (location.origin + location.pathname).replace(/[^a-zA-Z0-9._-]/g, "_");
    try {
        localStorage.setItem(prefix + "_framerate", "display");
        for (const key of ["manual_resolution", "manual_width", "manual_height", "useCssScaling",
                           "encoder", "forceSoftwareDecode", "video_fullcolor", "video_10bit", "use_cpu"]) {
            localStorage.removeItem(prefix + "_" + key);
        }
    } catch {}

    if (av1 || location.pathname === "/video/") {
        if (!window.RTCPeerConnection) return fallback();
        if (av1 && window.RTCRtpReceiver?.getCapabilities) {
            const codecs = RTCRtpReceiver.getCapabilities("video")?.codecs;
            if (codecs && !codecs.some(c => c.mimeType.toLowerCase() === "video/av1")) return fallback();
        }
        const timer = setTimeout(() => {
            if (!document.hidden && ![...document.querySelectorAll("video")].some(v => v.videoWidth)) fallback();
        }, 12000);
        document.addEventListener("playing", event => {
            if (event.target instanceof HTMLVideoElement && event.target.videoWidth) clearTimeout(timer);
        }, true);
    }
})();
