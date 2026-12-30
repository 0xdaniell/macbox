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
