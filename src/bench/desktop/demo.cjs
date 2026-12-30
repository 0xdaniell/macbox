// One fresh headless page. Only this page is recorded, never the host's screen.
const {chromium} = require('playwright-core');
const fs = require('node:fs');
const readline = require('node:readline');

let input;
const send = data => process.stdout.write(JSON.stringify(data) + '\n');
const read = async () => JSON.parse((await input.next()).value);
async function request(action) {
    send(action);
    return read();
}

// Runs inside Chromium. Use native guest pixels, independent of CSS zoom and video size.
async function frame({png, approved, desktop, label}) {
    async function decode(base64) {
        const data = Uint8Array.fromBase64(base64);
        const bitmap = await createImageBitmap(new Blob([data], {type: 'image/png'}));
        const {width, height} = bitmap;
        const ctx = new OffscreenCanvas(width, height).getContext('2d');
        ctx.drawImage(bitmap, 0, 0);
        bitmap.close();
        return ctx.getImageData(0, 0, width, height);
    }
    const guest = await decode(png);
    const {width, height} = guest;
    const other = approved ? await decode(approved) : document.querySelector('#screen canvas');
    if (other?.width !== width || other?.height !== height) return null;
    const a = guest.data;
    const b = approved ? other.data : other.getContext('2d').getImageData(0, 0, width, height).data;
    const prev = window.previousGuest;
    const base = window.initialGuest;
    const far = (x, y, i, n) => Math.abs(x[i] - y[i]) > n ||
        Math.abs(x[i+1] - y[i+1]) > n || Math.abs(x[i+2] - y[i+2]) > n;

    let disagree = 0, changed = 0, unrestored = 0, outside = 0, fromSpotlight = 0;
    if (prev && prev.length !== a.length) throw new Error('resize');
    for (let y = 0; y < height; ++y) {
        for (let x = 0; x < width; ++x) {
            // Permit the menu-bar clock to tick. Don't count it as evidence of any action.
            if (desktop && x >= width * .75 && y < height * .05) continue;
            const i = 4 * (y * width + x);
            const mismatch = far(a, b, i, approved ? 4 : 55);
            if (mismatch) disagree++;
            if (desktop && (y < height * .05 || x < width * .1 || x > width * .9)) continue;
            if (prev && !mismatch && far(a, prev, i, 45) && far(b, window.previousCanvas, i, 45)) changed++;
            if (base && far(a, base, i, 40)) {
                unrestored++;
                if (y > height * .85 || x < width * .15 || x > width * .85) outside++;
            }
            if (label === 'dismiss' && far(a, window.spotlight, i, 40)) fromSpotlight++;
        }
    }
    const pixels = width * height;
    if (approved) return disagree === 0 && width >= 640 && height >= 400 ? {width, height} : null;
    // Lossy VNC compression can cause small color deviations. Demand corresponding
    // changed pixels in *both* views, so a stale canvas or blinking caret cannot pass.
    if (disagree > pixels * .005 || (prev && changed < (label === 'spotlight' ? pixels * .002 : 90))) return null;
    // Refuse a full-screen transition before sending any text. Spotlight is a local overlay.
    if (desktop && (unrestored > pixels * .35 || outside > pixels * .03)) return null;
    if (label === 'spotlight') window.spotlight = a;
    if (label === 'dismiss' && unrestored > pixels * .002) {
        // Escape can clear the query first. Only retry if we're back at the known empty overlay.
        if (fromSpotlight > pixels * .001 || window.cleared) return null;
        window.cleared = true;
        label = 'cleared';
    }
    window.initialGuest ??= a;
    window.previousGuest = a;
    window.previousCanvas = b;
    return {label, width, height, changed, disagree};
}

async function main() {
    input = readline.createInterface({input: process.stdin})[Symbol.asyncIterator]();
    const {url, approved} = await read();
    const desktop = Boolean(approved);
    const browser = await chromium.launch({executablePath: process.env.CHROME, headless: true});
    try {
        let viewport = {width: 1280, height: 720};
        const baseline = desktop ? fs.readFileSync(approved, 'base64') : null;
        if (desktop) {
            // Refuse a changed/locked desktop before creating any recording or sending any input.
            const check = await browser.newPage();
            const size = await check.evaluate(frame, {
                png: await request('shot'), approved: baseline, desktop,
            });
            await check.close();
            if (!size) throw new Error('baseline');
            const scale = Math.min(1, 1920 / size.width, 1150 / size.height);
            viewport = {width: Math.max(900, 2 * Math.ceil(size.width * scale / 2)),
                        height: 50 + 2 * Math.ceil(size.height * scale / 2)};
        }
        const page = await browser.newPage({viewport, recordVideo: {dir: '.', size: viewport}});
        page.setDefaultTimeout(8000);
        const checks = [];
        const started = Date.now();
        async function verify(label) {
            const deadline = Date.now() + 6500;
            do {
                await page.waitForTimeout(250);
                const png = await request('shot');
                if (desktop && label === 'ready' &&
                    !await page.evaluate(frame, {png, approved: baseline, desktop})) throw new Error('baseline');
                const sample = await page.evaluate(frame, {png, label, desktop});
                if (sample) {
                    // Private reference for checking the encoded video after playback.
                    await page.screenshot({path: 'stage-' + checks.length + '.png'});
                    checks.push({...sample, elapsed_ms: Date.now() - started});
                    return sample.label;
                }
            } while (Date.now() < deadline);
            throw new Error(label);
        }
        await page.goto(url);
        await page.waitForSelector('#state[data-live]');
        if (page.url() !== new URL(url).origin + '/') throw new Error('private-link');
        await verify('ready');
        await page.waitForTimeout(850);
        if (desktop) {
            await page.locator('#spotlight').click();
            await page.waitForTimeout(600);
            await verify('spotlight');
        } else {
            await page.keyboard.type('browser plus ', {delay: 95});
            await verify('browser');
        }
        if (!desktop) await page.waitForTimeout(750);
        await request('type');
        await verify('mcp');
        await page.waitForTimeout(1300);
        if (desktop) {
            await page.keyboard.press('Escape');
            if (await verify('dismiss') === 'cleared') {
                await page.keyboard.press('Escape');
                await verify('dismiss');
            }
            await page.waitForTimeout(800);
        }
        await page.close();
        send({verified: true, checks});
    } finally {
        await browser.close();
    }
}

// Avoid Playwright's navigation diagnostics. They may contain the private URL.
module.exports = {frame};
if (require.main === module) main().catch(error => {
    const stage = ['baseline', 'ready', 'browser', 'spotlight', 'mcp', 'dismiss', 'private-link'];
    console.error(stage.includes(error.message) ? 'Check failed at ' + error.message : 'Browser unavailable or disconnected');
    process.exitCode = 1;
}).finally(() => process.stdin.destroy());
