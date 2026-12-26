import {createRequire} from "node:module";
import {existsSync, readFileSync, writeFileSync} from "node:fs";
import {setTimeout as delay} from "node:timers/promises";
import {execFileSync} from "node:child_process";
const require = createRequire(process.cwd()+"/package.json");
const { chromium } = require("playwright");
const base = "http://127.0.0.1:"+Number(process.argv[2]);
const old = process.argv[3]==="baseline";
const entry = await require("esbuild").build({
  plugins:old?[{name:"old-page",setup(build){
    build.onLoad({filter:/prof-test-page\.tsx$/},()=>({
      contents:execFileSync("git",["show","531ae0dcba6403e913237ca96caea681d3bd93e8:frontend/src/features/prof-test/prof-test-page.tsx"]),
      loader:"tsx"
    }));
  }}]:[],
  stdin:{contents:[
    'import {createRoot} from "react-dom/client"',
    'import {BrowserRouter} from "react-router"',
    'import {ProfTestPage} from "./src/features/prof-test/prof-test-page"',
    'createRoot(document.body).render(<BrowserRouter><ProfTestPage/></BrowserRouter>)'
  ].join("\n"),resolveDir:process.cwd(),loader:"tsx"},
  alias:{"@":process.cwd()+"/src"},define:{"import.meta.env":'{"VITE_ANDROMEDA_DB2":"1"}',"process.env.NODE_ENV":'"production"'},
  bundle:true,format:"iife",write:false,platform:"browser",outfile:"browser.js",jsx:"automatic",
  loader:{".svg":"dataurl",".png":"dataurl",".woff2":"dataurl"}
});
if(process.argv[3]==="compile") process.exit(0);
const {token,sync} = JSON.parse(readFileSync(0,"utf8"));
const browser = await chromium.launch({channel:"chromium",headless:true,ignoreDefaultArgs:["--disable-back-forward-cache"]});
const result = {external:0,pageErrors:0,old};
try {
  const ctx=await browser.newContext({serviceWorkers:"block",locale:"ru-RU",reducedMotion:"reduce"});
  await ctx.route("**/*",route=>{
    const url=new URL(route.request().url());
    if(url.origin!==base){ result.external++;return route.abort(); }
    if(url.pathname==="/discover")return route.fulfill({contentType:"text/html",body:'<!doctype html><meta charset="utf-8"><body><script src="/ui.js"></script>'});
    if(url.pathname==="/away")return route.fulfill({contentType:"text/html",body:"<!doctype html><body>away"});
    if(url.pathname==="/ui.js")return route.fulfill({contentType:"text/javascript",body:entry.outputFiles[0].text});
    if(url.pathname.startsWith("/api/"))return route.continue();
    return route.abort();
  });
  const link=base+"/discover#result="+token;
  async function open(key){
    const page=await ctx.newPage();
    page.on("pageerror",()=>result.pageErrors++);
    result[key]=[];
    page.on("response",r=>{if(r.url().endsWith("/results/resolve"))result[key].push(r.status())});
    await page.goto(link);
    await page.locator("#saved-results-title").waitFor({timeout:10000});
    return page;
  }
  const back=await open("history");
  await back.evaluate(()=>window.addEventListener("pageshow",e=>{window.fromCache=e.persisted}));
  await back.goto(base+"/away");
  const tab=await open("tab");
  const other=await ctx.newPage();
  await other.bringToFront();
  result.nativeHidden=await tab.evaluate(()=>document.hidden);
  if(!result.nativeHidden) await tab.evaluate(()=>{
    Object.defineProperty(document,"visibilityState",{configurable:true,value:"hidden"});
    document.dispatchEvent(new Event("visibilitychange"));
  });
  result.hiddenCleared=await tab.locator("#saved-results-title").waitFor({state:"detached",timeout:2500}).then(()=>true,()=>false);
  writeFileSync(sync+".ready","1");
  for(let i=0;i<200 && !existsSync(sync+".done");i++)await delay(50);
  if(!existsSync(sync+".done"))throw Error("revoke timed out");
  await tab.bringToFront();
  if(!result.nativeHidden)await tab.evaluate(()=>{
    delete document.visibilityState;
    document.dispatchEvent(new Event("visibilitychange"));
  });
  async function denied(page){
    const error=await page.getByText("Ссылка на результат недействительна",{exact:true})
      .waitFor({timeout:4500}).then(()=>true,()=>false);
    return error && (await page.locator("#saved-results-title").count())===0;
  }
  result.tabDenied=await denied(tab);
  result.tabVisible=await tab.locator("#saved-results-title").isVisible();
  await back.bringToFront();
  await back.goBack({waitUntil:"commit"});
  result.backDenied=await denied(back);
  result.backVisible=await back.locator("#saved-results-title").isVisible();
  result.fromCache=await back.evaluate(()=>window.fromCache===true);
  process.stdout.write(JSON.stringify(result));
} finally { await browser.close(); }
