// Chromium negative controls for the same pixel verifier used by the live demo.
// These in-memory color patches exercise thresholds only. No video is recorded.
const assert = require('node:assert/strict');
const {test} = require('node:test');
const {chromium} = require('playwright-core');
const {frame} = require('../src/bench/desktop/demo.cjs');

test('preflight, corresponding pixels and dismissal', async () => {
    const browser = await chromium.launch({headless: true, executablePath: process.env.CHROME});
    try {
        const page = await browser.newPage();
        await page.setContent('<div id="screen"><canvas width="640" height="400"></canvas></div>');
        const patch = rects => page.evaluate(boxes => {
            const canvas = document.querySelector('canvas');
            const ctx = canvas.getContext('2d');
            ctx.fillStyle = 'black';
            ctx.fillRect(0, 0, 640, 400);
            ctx.fillStyle = 'white';
            for (const box of boxes) ctx.fillRect(...box);
            return canvas.toDataURL().split(',')[1];
        }, rects);
        const approved = await patch([]);
        const check = (png, label) => page.evaluate(frame, {desktop: true, png, label});
        const preflight = png => page.evaluate(frame, {desktop: true, png, approved});
        assert.ok(await preflight(await patch([[600, 5, 10, 10]]))); // Menu-bar clock.
        assert.equal(await preflight(await patch([[300, 200, 10, 10]])), null);
        assert.ok(await check(await patch([]), 'ready'));
        assert.equal(await check(await patch([[0, 0, 640, 400]]), 'spotlight'), null);
        const box = [180, 100, 260, 40];
        const panel = await patch([box]);
        assert.ok(await check(panel, 'spotlight'));
        const typed = await patch([box, [200, 160, 50, 20]]);
        await patch([box]);
        assert.equal(await check(typed, 'mcp'), null); // Small change but stale browser.
        assert.equal(await check(panel, 'mcp'), null); // Both stale.
        await patch([box, [200, 160, 50, 20]]);
        assert.ok(await check(typed, 'mcp'));
        assert.equal((await check(await patch([box]), 'dismiss')).label, 'cleared');
        assert.equal((await check(await patch([]), 'dismiss')).label, 'dismiss');
    } finally {
        await browser.close();
    }
});
