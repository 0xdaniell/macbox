const {chromium} = require('playwright-core');
const fs = require('fs');
const assert = require('node:assert/strict');

// Sample the glyph area, excluding the blinking cursor at the bottom of a VGA cell.
// Start on the browser event to exclude Playwright's command dispatch.
async function measureEcho(page) {
    const samples = [];
    for (let column = 50; column < 74; column++) {
        await page.evaluate(col => {
            const canvas = document.querySelector('canvas');
            const context = canvas.getContext('2d');
            const width = canvas.width / 80;
            const lit = () => context.getImageData(col * width, 1, width, 11).data
                .some((byte, i) => i % 4 === 0 && byte > 100);
            if (lit()) throw new Error('Expected a blank VGA cell before typing');
            window.echoMs = null;
            document.addEventListener('keydown', () => {
                const start = performance.now();
                function frame() {
                    if (lit()) window.echoMs = performance.now() - start;
                    else requestAnimationFrame(frame);
                }
                requestAnimationFrame(frame);
            }, {once: true, capture: true});
        }, column);
        await page.keyboard.press('w');
        const ms = await page.waitForFunction(() => window.echoMs, null, {timeout: 2000}).catch(async e => {
            console.error('Missing echo in column', column, 'guest received', fs.readFileSync('keys', 'utf8'),
                          'focus', await page.evaluate(() => document.activeElement.tagName));
            throw e;
        });
        samples.push(Math.round(await ms.jsonValue()));
    }
    assert.equal(fs.readFileSync('keys', 'utf8'), '>agentbrowserok' + 'w'.repeat(samples.length));
    console.log('VGA keydown to browser canvas (ms)', JSON.stringify(samples));
}

(async () => {
    const url = fs.readFileSync(0, "utf8");
    const browser = await chromium.launch({executablePath: process.env.CHROME, headless: true});
    try {
        const page = await browser.newPage();
        page.setDefaultTimeout(8000);
        await page.addInitScript(() => {
            window.WebSocket = new Proxy(WebSocket, {
                construct(target, args) {
                    window.displaySocket = new target(...args);
                    return window.displaySocket;
                }
            });
        });
        page.on('pageerror', e => console.error(e.message));
        page.on('console', msg => { if (msg.type() === 'error') console.error(msg.text()); });
        await page.goto(url);
        await page.waitForSelector('#state[data-live]');
        assert.equal(page.url(), new URL(url).origin + '/');
        const canvas = page.locator('canvas');
        await page.waitForFunction(() => document.querySelector('canvas')?.width >= 640);
        await canvas.click({position: {x: 150, y: 100}});
        await page.keyboard.type("browser");
        await page.waitForTimeout(350);
        assert.equal(fs.readFileSync('keys', 'utf8'), '>agentbrowser');
        await page.locator('#watch').click();
        await canvas.click();
        await page.keyboard.type('blocked');
        await page.waitForTimeout(200);
        assert.equal(fs.readFileSync('keys', 'utf8'), '>agentbrowser');
        await page.evaluate(() => window.displaySocket.close());
        await page.waitForSelector('#state:not([data-live])');
        await page.waitForSelector('#state[data-live]');
        assert.equal(await page.locator('#watch').getAttribute('aria-pressed'), 'true');
        // Headless Chromium has no second visible tab. Exercise the visibility handler
        // and check that it actually closes the live transport.
        await page.evaluate(() => {
            Object.defineProperty(document, 'hidden', {value: true, configurable: true});
            document.dispatchEvent(new Event('visibilitychange'));
        });
        await page.waitForFunction(() => window.displaySocket.readyState === WebSocket.CLOSED);
        await page.evaluate(() => {
            delete document.hidden;
            document.dispatchEvent(new Event('visibilitychange'));
        });
        await page.waitForSelector('#state[data-live]');
        await page.locator('#watch').click();
        await page.keyboard.type('ok');
        await page.waitForTimeout(250);
        assert.equal(fs.readFileSync('keys', 'utf8'), '>agentbrowserok');
        await page.locator('#full').click();
        await page.waitForFunction(() => document.fullscreenElement);
        await page.evaluate(() => document.exitFullscreen());
        const proc = file => fs.readFileSync('/proc/' + process.env.WEB_PID + '/' + file, 'utf8');
        const cpu = () => Number(proc('schedstat').split(' ')[0]) / 1e6;
        const initial = cpu();
        await page.waitForTimeout(5000);
        console.log('Browser bridge over 5 idle seconds:', (cpu() - initial).toFixed(2), 'CPU ms,',
                    proc('smaps_rollup').match(/^Pss:\s+(\d+)/m)[1], 'KiB PSS');
        if (process.env.SMOKE_PNG) await page.screenshot({path: process.env.SMOKE_PNG});
        if (process.env.SMOKE_TIMINGS) await measureEcho(page);
    } finally {
        await browser.close();
    }
})().catch(e => {console.error(e); process.exitCode = 1;});
