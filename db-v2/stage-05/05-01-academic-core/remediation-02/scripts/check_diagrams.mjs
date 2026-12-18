import { JSDOM } from "jsdom";
import fs from "node:fs";
const dom = new JSDOM("");
globalThis.window = dom.window;
globalThis.document = dom.window.document;
const {default:mermaid} = await import("mermaid");
const doc = fs.readFileSync(process.argv[2],"utf-8");
let n=0;
for(const [,txt] of doc.matchAll(/```mermaid\s*([\s\S]*?)```/g)) {
  await mermaid.parse(txt);
  n++;
}
if(n!==5) throw Error("missing Mermaid blocks");
console.log(n, "diagrams parsed");
