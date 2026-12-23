// Run with node tools/check_broadcast.mjs.
// Project names reach the event feed as text, never as markup.
import assert from "node:assert/strict";
import { registerHooks } from "node:module";
const root = new URL("../shipops/web", import.meta.url).href;
registerHooks({ resolve(spec, parent, next) {
  return next(spec.startsWith("/static/") ? root + spec : spec, parent);
} });

const made = [];
function el() {
  const node = {style:{setProperty(){}}, dataset:{}, children:[], className:"", innerHTML:"", textContent:"",
    classList:{add(){},remove(){},toggle(){}}, addEventListener(){}, setAttribute(){}, remove(){},
    append(){}, appendChild(){}, getContext:()=>new Proxy({}, {get:()=>()=>({addColorStop(){}}), set:()=>true}),
    prepend(child) { this.children.unshift(child); },
    querySelector:()=>el(), querySelectorAll:()=>[], get firstChild() { return el(); },
    get lastChild() { return {remove:()=>this.children.pop()}; }};
  made.push(node);
  return node;
}
Object.assign(globalThis, {window:globalThis, document:{createElement:el, addEventListener(){}},
  location:{hash:"#/war?quiet=1", search:""}, setTimeout:()=>0, setInterval:()=>0, innerWidth:1920, innerHeight:1080});

const {createBroadcast} = await import("/static/js/broadcast.js");
const cast = createBroadcast(el(), {});
const feed = made.find(x => x.className === "bc-feed");
cast.event({type:"merge", quiet:true, project:"R&D <img src=x>", p:{}, text:"R&D <img src=x> · merged"});
assert.equal(feed.children.length, 1);
assert.match(feed.children[0].innerHTML, /<span>R&amp;D &lt;img src=x&gt; · merged<\/span>/);
assert.doesNotMatch(feed.children[0].innerHTML, /<img/);
for (let i = 0; i < 9; i++) cast.event({type:"merge", quiet:true, p:{}, text:"again"});
assert.equal(feed.children.length, 6, "the event feed is bounded");
console.log("broadcast feed ok");
