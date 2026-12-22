// Check repository docs even when CI runs from the installed ZIP.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { browser } from "./browser.mjs";

const root = new URL("../", import.meta.url);

for (const [file, count] of [["README.md", 8], ["docs/guide.en.md", 6], ["docs/guide.ru.md", 6]]) {
  test("Chromium renders all screenshots in " + file, async (t) => {
    const doc = new URL(file, root);
    const markdown = await readFile(doc, "utf8");
    const links = [...markdown.matchAll(/!\[[^\]]+\]\(((?:docs\/)?images\/[\w-]+\.(?:svg|png))\)/g)];
    assert.equal(new Set(links.map(([, path]) => path)).size, count);
    const page = await browser.newPage();
    t.after(() => page.close());
    for (const [, path] of links) {
      if (file.startsWith("docs/")) assert.equal(path.includes("-ru."), file.includes(".ru."), path);
      const data = await readFile(new URL(path, doc));
      const mime = path.endsWith(".png") ? "image/png" : "image/svg+xml";
      const visible = await page.evaluate(async (url) => {
        const img = new Image();
        img.src = url;
        await img.decode();
        // A broken embedded PNG can leave an otherwise valid SVG blank.
        const canvas = document.createElement("canvas");
        const ctx = canvas.getContext("2d");
        ctx.drawImage(img, 0, 0, 32, 32);
        const pixels = ctx.getImageData(0, 0, 32, 32).data;
        return new Set(new Uint32Array(pixels.buffer)).size > 16;
      }, "data:" + mime + ";base64," + data.toString("base64"));
      assert.ok(visible, path);
    }
  });
}
