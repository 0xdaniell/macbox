(() => {
    const av1 = location.pathname === "/video/av1/";
    const prefix = (location.origin + location.pathname).replace(/[^a-zA-Z0-9._-]/g, "_");
    const send = settings => window.postMessage({type: "settings", settings}, location.origin);

    function budget() {
        const pixels = innerWidth * innerHeight * devicePixelRatio ** 2;
        if (navigator.connection?.saveData) return 2500;
        if (av1) return 3500;
        return pixels < 1400000 ? 3500 : pixels < 2300000 ? 4500 : 5000;
    }

    let rate = budget();
    try {
        localStorage.setItem(prefix + "_video_bitrate", String(rate));
        localStorage.setItem(prefix + "_video_streaming_mode", "true");
        localStorage.setItem(prefix + "_rate_control_mode", "cbr");
    } catch {}

    let resize, stop, current;
    function resizeBudget() {
        clearTimeout(resize);
        resize = setTimeout(() => {
            const next = budget();
            if (next !== rate) {
                rate = next;
                send({video_bitrate: rate});
            }
        }, 750);
    }

    function refine(video) {
        let last = 0, frames = 0, wait, callback;
        let delayed = 0, recoverUntil = 0;
        function watch(now, metadata) {
            callback = video.requestVideoFrameCallback(watch);
            delayed = now - metadata?.captureTime > 100 ? delayed + 1 : 0;
            if (delayed >= 3) recoverUntil = now + 8500;
            frames = now - last < 125 ? frames + 1 : 1;
            last = now;
            if (frames >= 3 && !wait) wait = setTimeout(settle, 160);
        }
        function settle() {
            const now = performance.now();
            const recovering = now < recoverUntil;
            const remaining = (recovering ? 400 : 160) - (now - last);
            if (remaining > 1) {
                wait = setTimeout(settle, remaining);
                return;
            }
            video.cancelVideoFrameCallback(callback);
            send({video_streaming_mode: true});
            wait = setTimeout(rest, recovering ? 5100 : 1050);
        }
        function rest() {
            send({video_streaming_mode: false});
            frames = 0;
            wait = setTimeout(() => {
                wait = null;
                callback = video.requestVideoFrameCallback(watch);
            }, 150);
        }
        wait = setTimeout(rest, 1350);
        return () => {
            clearTimeout(wait);
            if (callback != null) video.cancelVideoFrameCallback(callback);
        };
    }

    function detach() {
        stop?.();
        current?.removeEventListener("resize", resizeBudget);
        current = stop = undefined;
        clearTimeout(resize);
    }
    document.addEventListener("playing", ({target}) => {
        if (!(target instanceof HTMLVideoElement) || !target.videoWidth || target === current) return;
        detach();
        current = target;
        target.addEventListener("resize", resizeBudget);
        if (target.requestVideoFrameCallback) stop = refine(target);
        resizeBudget();
    }, true);
    addEventListener("pagehide", detach);
})();
