// Check every dependency in a portable build with Node --experimental-vm-modules.
import assert from "node:assert/strict";
import vm from "node:vm";
import { readFileSync } from "node:fs";

const page = readFileSync(process.argv[2], "utf8");
const film = page.match(/<video [^>]*src="data:video\/mp4;base64,([^"]+)"/);
assert.ok(film && Buffer.from(film[1],"base64").toString("ascii",4,8) === "ftyp");
assert.ok(!page.includes("%%PATROL%%"));
const { imports } = JSON.parse(page.match(/<script type="importmap">(.*?)<\/script>/s)[1]);
const assets = JSON.parse(page.match(/window.warFiles=(.*?);window.__shipopsDemo/)[1]);
const modules = new Map();
for (const [key, url] of Object.entries(imports)) {
  const code = Buffer.from(url.split(",")[1], "base64").toString();
  const mod = new vm.SourceTextModule(code, { identifier: key });
  modules.set(key, mod);
  for (const match of code.matchAll(/import\(["'](.+?)["']\)/g)) assert.ok(imports[match[1]],match[1]);
  if (key === "war/js/models.js") {
    assert.ok(code.includes("loader.loadAsync(window.warFiles[f])"));
    const expected = [...new Set(Array.from(code.matchAll(/"([\w-]+\.glb)"/g), match => match[1]))];
    assert.ok(expected.length);
    assert.deepEqual(Object.keys(assets).filter(n=>n.endsWith(".glb")).sort(),expected.sort());
    for (const name of expected) {
      const glb = Buffer.from(assets[name].split(",")[1],"base64");
      const doc = JSON.parse(glb.subarray(20,20+glb.readUInt32LE(12)).toString());
      assert.match(doc.asset.generator,/Blender/,name);
    }
  }
}
const main = new vm.SourceTextModule(page.match(/<script type="module">(.*?)<\/script>/s)[1]);
for (const m of [...modules.values(), main]) {
  if (m.status === "unlinked") await m.link(name => {
    assert.ok(modules.has(name), name);
    return modules.get(name);
  });
}
const voices = JSON.parse(Buffer.from(assets["voices.json"].split(",")[1], "base64"));
for (const key of Object.keys(voices.lines)) assert.ok(assets["field-"+key+".ogg"],key);
for (const name of [...Object.values(voices.ops),...voices.units,...voices.special,...voices.chatter,...voices.machine,...voices.score]) assert.ok(assets[name],name);
console.log("Linked all modules and checked model and voice references.");
