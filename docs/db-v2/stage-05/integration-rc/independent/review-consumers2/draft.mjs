import {preview} from "../p/frontend/node_modules/vite/dist/node/index.js"
import {chromium} from "../p/frontend/node_modules/@playwright/test/index.mjs"
import {createServer} from "node:http";
import {readFileSync} from "node:fs"
let state="A",calls=0,site=0;
const api = createServer((req,res)=>{
 if(req.url.startsWith("/data/")){site++;res.end("{}");return}
 calls++;const card={id:"test",name:"Тестовый набор "+state,coverage:"parsed",plan:{choice_groups:[],career:[],elements:["optional","mandatory","unknown"].map((scope,i)=>({scope,title:"Предмет "+i,locator:String(i),terms:[]}))},organization:"org",university:"ВУЗ",code:"30",source:{id:"doc",url:"",locator:"строка",observed_at:"2026-12-26",sha256:"1".repeat(64)},admission:[],release_id:state};
 res.writeHead(state==="C"?404:200,{"content-type":"application/json","x-release-id":state,"x-db-mode":"db2","x-source-id":card.source.sha256});res.end(JSON.stringify(card))
});
await new Promise(r=>api.listen(8297,"127.0.0.1",r));
let vite,b;
try{
process.chdir("../p/frontend");process.env.API_PROXY_TARGET="http://127.0.0.1:8297";process.env.VITE_ANDROMEDA_DB2="1"
vite=await preview({plugins:[{name:"trace",configResolved(c){console.log(c.build.outDir,c.root)}}],configLoader:"runner",envFile:false,preview:{port:4297,host:"127.0.0.1",strictPort:true}})
const origin="http://127.0.0.1:4297";
console.log("site-static",(await (await fetch(origin+"/data/site-content.json")).text())===readFileSync("public/data/site-content.json","utf8"),site)
b=await chromium.launch();
const p=await b.newPage();p.setDefaultTimeout(4500);p.on("pageerror",e=>console.log(e.message.slice(0,100)));
await p.route("**/*",r=>r.request().url().startsWith(origin+"/")?r.continue():r.abort());
await p.goto(origin+"/editor?id=test");await p.getByText("Загрузить карточку").click();await p.getByText("Тестовый набор A").waitFor();
await p.getByLabel("Публичное пояснение").fill("Тестовое уточнение")
state="B";await p.evaluate(()=>window.dispatchEvent(new Event("focus")));await p.getByText("Тестовый набор B").waitFor();
console.log("stale", await p.getByText(/Черновик устарел/).isVisible(),await p.getByLabel("Публичное пояснение").inputValue()==="Тестовое уточнение")
await p.getByText("Правки сверены с новым выпуском").click();state="C";await p.evaluate(()=>{let bc=new BroadcastChannel("andromeda-catalog");bc.postMessage("C");bc.close();window.dispatchEvent(new Event("focus"))})
await p.waitForTimeout(500);
console.log("editor-old-visible",await p.getByText("Тестовый набор B").isVisible(),calls);
state="A";await p.goto(origin+"/programs/cohort/test");await p.getByText("Тестовый набор A").waitFor();console.log("scope",await p.locator("summary").allTextContents());state="C";await p.evaluate(()=>window.dispatchEvent(new Event("focus")));await p.getByRole("alert").waitFor();console.log("public-old-visible",await p.getByText("Тестовый набор A").isVisible(),calls);
}catch(e){console.log(e.message.slice(0,200))}finally{await b?.close();await vite?.close();api.close();setTimeout(()=>process.exit(0),1000)}
