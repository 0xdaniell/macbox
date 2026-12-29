// The private URL arrives only over stdin. Never print a token or a CDP endpoint.
const { chromium } = require("playwright-core");
const { createInterface } = require("node:readline");

async function run() {
    const input = createInterface({ input: process.stdin });
    const args = process.argv.includes("--gpu")
        ? ["--enable-gpu", "--enable-features=Vulkan", "--use-angle=vulkan", "--disable-vulkan-surface"]
        : [];
    const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROME, args });
    try {
        const page = await browser.newPage({ viewport: { width: 1280, height: 880 } });
        const cdp = await browser.newBrowserCDPSession();
        const { processInfo } = await cdp.send("SystemInfo.getProcessInfo");
        const { gpu } = await cdp.send("SystemInfo.getInfo");
        const compositor = gpu.featureStatus.gpu_compositing;
        if (args.length && compositor !== "enabled") throw Error("GPU compositing not enabled");
        const pid = processInfo.find((p) => p.type === "browser").id;
        console.log(JSON.stringify({ pid, compositor, renderer: gpu.auxAttributes.glRenderer }));
        let socket;
        page.on("websocket", (ws) => { socket = ws; });
        for await (const request of input) {
            if (request === "quit") break;
            if (request === "disconnect") {
                // A blank tab retains the browser process and removes the viewer.
                await page.goto("about:blank");
                if (!socket?.isClosed()) throw Error("VNC connection survived navigation");
            } else if (request.startsWith("http://127.0.0.1:")) {
                await page.goto(request);
                await page.waitForFunction(() => {
                    const canvas = document.querySelector('canvas[width="1280"][height="800"]');
                    if (!canvas || !document.querySelector("#state[data-live]")) return false;
                    const [r, g, b] = canvas.getContext("2d").getImageData(60, 350, 1, 1).data;
                    return r === 0xdb && g === 0x48 && b === 0x45;
                }, null, { timeout: 8000 });
            } else if (request === "verify") {
                if (!socket || socket.isClosed() || !await page.locator("#state[data-live]").count())
                    throw Error("Viewer lost connection");
            } else throw Error("Unknown viewer action");
            console.log("ok");
        }
    } finally {
        input.close();
        await browser.close();
    }
}

run().catch(() => {
    console.error("Idle test failed to open, verify or detach the private viewer");
    process.exitCode = 1;
});
