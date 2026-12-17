// Each Node test worker has its own Chromium process and temporary files.
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before } from "node:test";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";

export let browser;
let sandbox;
before(async () => {
  let executablePath = process.env.BROWSER_EXECUTABLE;
  if (!executablePath) {
    // The non-root Node slim runner has neither Chromium nor NSS nor fonts.
    // Use the pinned npm package's libraries inside a private temporary directory.
    sandbox = await mkdtemp(join(tmpdir(), "e1-browser-"));
    process.env.TMPDIR = sandbox;
    const { default: chrome, inflate, setupLambdaEnvironment } = await import("@sparticuz/chromium");
    const libs = new URL("../bin/al2023.tar.br", import.meta.resolve("@sparticuz/chromium"));
    await inflate(fileURLToPath(libs));
    setupLambdaEnvironment(join(sandbox, "al2023", "lib"));
    executablePath = await chrome.executablePath();
    const config = join(sandbox, "fonts", "fonts.conf");
    await writeFile(config, (await readFile(config, "utf8")).replaceAll("/tmp/", sandbox + "/"));
  }
  browser = await chromium.launch({ executablePath, args: ["--disable-gpu"] });
});
after(async () => {
  await browser?.close();
  if (sandbox) await rm(sandbox, { recursive: true, force: true });
});
