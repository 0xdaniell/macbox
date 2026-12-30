const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {test} = require("node:test");
const {chromium} = require("playwright-core");

test("fullscreen follows the first gesture, respects exit and survives transport fallback", async () => {
    const browser = await chromium.launch({headless: true, executablePath: process.env.CHROME});
    try {
        const page = await browser.newPage();
        const script = readFileSync(require.resolve("../src/desktop/viewer.js"));
        const origin = "https://desktop.test";
        await page.route(origin + "/**", route => route.request().url() === origin + "/video/viewer.js"
            ? route.fulfill({contentType: "text/javascript", body: script})
            : route.fulfill({contentType: "text/html", body: '<body><script src="/video/viewer.js"></script>'}));
        await page.goto(origin + "/video/");
        await page.mouse.click(10, 10);
        await page.waitForFunction(() => !!document.fullscreenElement);
        await page.evaluate(() => document.exitFullscreen());
        await page.keyboard.press("a");
        assert.equal(await page.evaluate(() => !!document.fullscreenElement), false);
        await page.addInitScript(() => {
            RTCRtpReceiver.getCapabilities = () => ({
                codecs: [{mimeType: location.search ? "video/H264" : "video/AV1"}],
            });
        });
        await page.clock.install();
        await page.goto(origin + "/video/av1/");
        assert.equal(page.url(), origin + "/video/av1/");
        await page.clock.runFor(12050);
        await page.waitForURL(origin + "/video/");
        await page.goto(origin + "/video/av1/?fullscreen=0", {waitUntil: "commit"});
        await page.waitForURL(origin + "/video/?fullscreen=0");
        await page.addInitScript(() => { window.RTCPeerConnection = undefined; });
        for (const query of ["?fullscreen=0", ""]) {
            await page.goto(origin + "/video/" + query, {waitUntil: "commit"});
            await page.waitForURL(origin + "/video/ws/" + query);
            await page.keyboard.press("a");
            if (query) assert.equal(await page.evaluate(() => !!document.fullscreenElement), false);
            else await page.waitForFunction(() => !!document.fullscreenElement);
        }
    } finally {
        await browser.close();
    }
});

test("motion refines once, a quiet screen sleeps, and the bitrate follows stable resizes", async () => {
    const browser = await chromium.launch({headless: true, executablePath: process.env.CHROME});
    try {
        const page = await browser.newPage({viewport: {width: 1920, height: 1044}});
        const script = readFileSync(require.resolve("../src/desktop/adaptive.js"));
        await page.route("https://desktop.test/**", route => route.fulfill({
            contentType: "text/html", body: "<video></video>",
        }));
        await page.clock.install();
        await page.goto("https://desktop.test/video/");
        await page.evaluate(() => {
            window.updates = [];
            window.postMessage = ({settings}) => updates.push(settings);
            window.video = document.querySelector("video");
            Object.defineProperty(video, "videoWidth", {value: 1920});
            video.requestVideoFrameCallback = f => { window.frame = f; return 1; };
            video.cancelVideoFrameCallback = () => { window.frame = null; };
        });
        await page.addScriptTag({content: script.toString()});
        const budget = () => page.evaluate(() => {
            const prefix = (location.origin + location.pathname).replace(/[^a-zA-Z0-9._-]/g, "_");
            return localStorage.getItem(prefix + "_video_bitrate");
        });
        assert.equal(await budget(), "4500");
        await page.evaluate(() => video.dispatchEvent(new Event("playing")));
        await page.clock.runFor(2000);
        const changes = () => page.evaluate(() => updates);
        assert.deepEqual(await changes(), [{video_streaming_mode: false}]);
        for (let i = 0; i < 8; i++) {
            await page.evaluate(() => frame(performance.now()));
            await page.clock.runFor(55);
        }
        assert.equal((await changes()).length, 1);
        await page.clock.runFor(190);
        assert.deepEqual((await changes()).at(-1), {video_streaming_mode: true});
        await page.clock.runFor(2000);
        await page.evaluate(() => frame(performance.now()));
        await page.evaluate(() => video.dispatchEvent(new Event("playing")));
        await page.clock.runFor(5000);
        assert.deepEqual((await changes()).slice(2), [{video_streaming_mode: false}]);
        for (const width of [1100, 2560]) {
            await page.setViewportSize({width, height: 1044});
            await page.evaluate(() => video.dispatchEvent(new Event("resize")));
            await page.clock.runFor(200);
        }
        await page.clock.runFor(800);
        assert.deepEqual((await changes()).slice(3), [{video_bitrate: 5000}]);
        for (let i = 0; i < 4; i++) {
            await page.evaluate(() => frame(performance.now(), {captureTime: performance.now() - 150}));
            await page.clock.runFor(45);
        }
        await page.clock.runFor(200);
        assert.equal((await changes()).length, 4);
        await page.clock.runFor(4000);
        assert.deepEqual((await changes()).slice(4), [{video_streaming_mode: true}]);
        await page.clock.runFor(2000);
        assert.deepEqual((await changes()).slice(5), [{video_streaming_mode: false}]);
        await page.goto("https://desktop.test/video/av1/");
        await page.addScriptTag({content: script.toString()});
        assert.equal(await budget(), "3500");
        await page.goto("https://desktop.test/video/");
        await page.evaluate(() => Object.defineProperty(navigator, "connection", {value: {saveData: true}}));
        await page.addScriptTag({content: script.toString()});
        assert.equal(await budget(), "2500");
    } finally {
        await browser.close();
    }
});
