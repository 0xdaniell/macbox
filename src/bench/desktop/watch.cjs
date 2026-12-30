const fs = require("node:fs"),
    { execFile } = require("node:child_process");
const { chromium } = require("playwright-core");
const [url, pids, password, viewPassword, attempt] = JSON.parse(fs.readFileSync(0, "utf8"));
const mode = process.argv[2];
const feed = require("node:util").promisify(execFile);
const tick = Number(require("node:child_process").execFileSync("getconf", ["CLK_TCK"]));

function networkBytes() {
    const info = require("node:child_process").execFileSync(
        "ss",
        ["-tinH", "sport", "=", ":" + new URL(url).port],
        { encoding: "utf8" },
    );
    return [...info.matchAll(/bytes_sent:(\d+)/g)].reduce((n, m) => n + Number(m[1]), 0);
}

function trackVideo() {
    const peers = new Set();
    window.RTCPeerConnection = class extends RTCPeerConnection {
        constructor(...args) {
            super(...args);
            peers.add(this);
        }
    };
    window.videoTotals = async () => {
        for (const peer of peers) {
            if (peer.connectionState !== "connected") continue;
            const stats = await peer.getStats();
            for (const stream of stats.values()) {
                if (stream.type !== "inbound-rtp" || stream.kind !== "video" || !stream.bytesReceived) continue;
                return {
                    codec: stats.get(stream.codecId).mimeType.split("/")[1],
                    bytes: stream.bytesReceived + stream.headerBytesReceived,
                    ssrc: stream.ssrc,
                };
            }
        }
        throw Error("No inbound video");
    };
}

function stats() {
    const engines = {};
    let cpu = 0,
        pss = 0;
    for (const pid of pids) {
        const path = "/proc/" + pid;
        const fields = fs
            .readFileSync(path + "/stat", "utf8")
            .split(") ")[1]
            .split(" ");
        cpu += (+fields[11] + +fields[12]) / tick;
        pss += +fs.readFileSync(path + "/smaps_rollup", "utf8").match(/^Pss:\s+(\d+)/m)[1] / 1024;
        const clients = new Set();
        for (const fd of fs.readdirSync(path + "/fdinfo")) {
            let data;
            try {
                data = fs.readFileSync(path + "/fdinfo/" + fd, "utf8");
            } catch {
                continue;
            }
            const id = data.match(/drm-client-id:\s+(\d+)/)?.[1];
            if (!id || clients.has(id)) continue;
            clients.add(id);
            for (const [, engine, ns] of data.matchAll(/drm-engine-(\w+):\s+(\d+) ns/g))
                engines[engine] = (engines[engine] || 0) + +ns;
        }
    }
    return { cpu, pss, engines, ts: performance.now() };
}

function resources(before) {
    const after = stats(),
        seconds = (after.ts - before.ts) / 1000,
        gpu = {};
    for (const [key, value] of Object.entries(after.engines)) {
        if (value) gpu[key] = +((value - (before.engines[key] || 0)) / seconds / 1e7).toFixed(2);
    }
    return {
        seconds: +seconds.toFixed(3),
        cpu: +((after.cpu - before.cpu) / seconds).toFixed(3),
        pss: +after.pss.toFixed(1),
        gpu,
    };
}

function quantiles(nums) {
    if (!nums.length) throw Error("no samples");
    const a = nums.toSorted((a, b) => a - b);
    return [a[Math.floor(a.length / 2)], a[Math.floor(a.length * 0.95)]];
}

async function measure() {
    const browser = await chromium.launch({
        executablePath: process.env.CHROME,
        headless: true,
        args: ["--autoplay-policy=no-user-gesture-required"],
    });
    try {
        for (const secret of mode === "video" ? [viewPassword, password] : [password]) {
            const httpCredentials = secret ? { username: "macbox", password: secret } : undefined;
            const p = await browser.newPage({ httpCredentials, viewport: { width: 1280, height: 880 } });
            if (mode === "webrtc") await p.addInitScript(trackVideo);
            if (process.env.MACBOX_ADAPTIVE_JS) await p.addInitScript({path: process.env.MACBOX_ADAPTIVE_JS});
            await p.goto(url);
            if (mode === "webrtc") {
                await p.waitForFunction(() =>
                    [...document.querySelectorAll("video")].some(v => v.videoWidth === 1280 && v.videoHeight === 800),
                );
            } else await p.waitForFunction(() => document.querySelector('canvas[width="1280"][height="800"]'));
            await p.waitForTimeout(1800);
            await p.mouse.click(740, 550);
            await p.evaluate(() => {
                const screen = [...document.querySelectorAll("canvas,video")].find(
                    (x) =>
                        (x.videoWidth || x.width) === 1280 &&
                        (x.videoHeight || x.height) === 800 &&
                        x.getBoundingClientRect().width > 0,
                );
                if (!screen) throw Error("no visible surface");
                const c = document.createElement("canvas");
                c.width = 480;
                c.height = 104;
                const ctx = c.getContext("2d", { willReadFrequently: true });
                function sample() {
                    ctx.drawImage(screen, 0, 0, 480, 104, 0, 0, 480, 104);
                    const pixels = ctx.getImageData(0, 0, 480, 104).data;
                    let id = 0,
                        ms = 0;
                    for (let i = 39; i >= 0; i--) {
                        const x = (i % 20) * 24 + 12,
                            y = i >= 20 ? 36 : 12;
                        const bit = Number(pixels[(x + y * 480) * 4] > 128);
                        if (i >= 24) id = 2 * id + bit;
                        else ms = 2 * ms + bit;
                    }
                    return {
                        id,
                        lag: (Date.now() - ms) & 0xffffff,
                        white: pixels[(400 + 480 * 80) * 4] > 128,
                    };
                }
                window.sample = sample;
                window.finalFrame = () => {
                    const full = document.createElement("canvas");
                    full.width = 1280;
                    full.height = 800;
                    full.getContext("2d").drawImage(screen, 0, 0);
                    return full.toDataURL().split(",")[1];
                };
                window.observe = () => {
                    window.samples = [];
                    let last = sample().id;
                    function capture() {
                        const s = sample();
                        if (s.id !== last) {
                            samples.push([s.id, s.lag]);
                            last = s.id;
                        }
                        window.raf = requestAnimationFrame(capture);
                    }
                    capture();
                };
            });
            const initial = await p.evaluate(() => sample());
            if (initial.id !== 4 || initial.white !== Boolean(attempt))
                throw Error("bad marker " + JSON.stringify(initial));
            if (mode === "video") {
                await p.keyboard.press("w");
                if (secret === viewPassword) {
                    await p.waitForTimeout(600);
                    if ((await p.evaluate(() => sample())).white !== initial.white)
                        throw Error("viewer sent input");
                } else {
                    await p.waitForFunction((white) => sample().white !== white, initial.white, {
                        timeout: 3000,
                    });
                }
                await p.close();
                continue;
            }
            await benchmark(p);
        }
    } finally {
        await browser.close();
    }
}

async function benchmark(p) {
    const rtc = mode === "webrtc";
    const network = () => rtc ? p.evaluate(() => videoTotals()) : {bytes: networkBytes()};
    async function received(start) {
        const end = await network();
        if (end.ssrc !== start.ssrc || end.bytes < start.bytes) throw Error("Transport changed during measurement");
        return {codec: end.codec, receivedBytes: end.bytes - start.bytes};
    }
    const start = rtc ? await network() : null;
    const idle = stats();
    await p.waitForTimeout(1800);
    console.log(JSON.stringify({ mode, load: "idle", ...resources(idle), ...(rtc && await received(start)) }));
    let first = 4;
    const count = 300;
    for (const load of ["window", "scroll"]) {
        await p.evaluate(() => observe());
        const net0 = await network(),
            before = stats();
        await feed("./feed", ["mem", String(count), String(+(load === "scroll"))]);
        const used = resources(before);
        await p.waitForTimeout(rtc ? 1350 : 650);
        const [data, png] = await p.evaluate(() => {
            cancelAnimationFrame(raf);
            return [samples, finalFrame()];
        });
        const traffic = await received(net0);
        const unique = new Map();
        for (const [id, lag] of data)
            if (id > first && id <= first + count && lag < 1500 && !unique.has(id)) unique.set(id, lag);
        const rejected = data.length - unique.size;
        const actual = Buffer.alloc(4096 + 1280 * 800 * 4);
        const fd = fs.openSync("mem", "r");
        fs.readSync(fd, actual, 0, actual.length, 8 << 20);
        fs.closeSync(fd);
        const end = first + count;
        if (actual.readUInt32LE(4) !== end || data.at(-1)?.[0] !== end)
            throw Error("missing final frame " + JSON.stringify(data.slice(-4)));
        fs.writeFileSync("end.png", Buffer.from(png, "base64"));
        const { stdout } = await feed("convert", ["end.png", "-depth", "8", "bgra:-"], {
            encoding: "buffer",
            maxBuffer: 5 << 20,
        });
        if (stdout.length !== 1280 * 800 * 4) throw Error("bad geometry");
        let error = 0;
        for (let i = 0; i < stdout.length; i++) {
            if (i % 4 !== 3) error += (actual[4096 + i] - stdout[i]) ** 2;
        }
        const stillPSNR = error
            ? +(10 * Math.log10((255 ** 2 * 1280 * 800 * 3) / error)).toFixed(1)
            : "exact";
        console.log(
            JSON.stringify({
                mode,
                load,
                ...used,
                frames: unique.size,
                rejected,
                fps: +(unique.size / used.seconds).toFixed(2),
                lag: quantiles([...unique.values()]),
                ...(rtc ? traffic : {Mbps: +((traffic.receivedBytes * 8) / used.seconds / 1e6).toFixed(2)}),
                stillPSNR,
            }),
        );
        first = end;
    }
    if (rtc) {
        const held = await network(), before = stats();
        await p.waitForTimeout(6000);
        console.log(JSON.stringify({mode, load: "held", ...resources(before), ...await received(held)}));
    }
    const keys = [];
    for (let i = 0; i < 20; i++) {
        await p.waitForTimeout(60 + ((i * 17) % 51));
        const start = Date.now();
        await p.keyboard.press("w");
        const seen = await p.evaluate(
            async (white) => {
                const until = Date.now() + 1200;
                while (Date.now() < until) {
                    if (sample().white === white) return Date.now();
                    await new Promise(requestAnimationFrame);
                }
                throw Error("key timed out");
            },
            i % 2 === 0,
        );
        keys.push(seen - start);
    }
    console.log(JSON.stringify({ mode, load: "keys", lag: quantiles(keys), samples: keys }));
}
measure().catch((e) => {
    console.error(e.message.replaceAll(url, "<private>"));
    process.exitCode = 1;
});
