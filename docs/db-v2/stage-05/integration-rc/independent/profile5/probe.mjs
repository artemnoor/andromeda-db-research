import {createRequire} from "node:module";
import {readFileSync} from "node:fs";
import {isDeepStrictEqual as same} from "node:util";
const require = createRequire(process.cwd()+"/package.json");
const base = "http://127.0.0.1:"+Number(process.argv[2]);
const raw = global.fetch;
global.Request = class extends Request {
  constructor(input, options) {
    super(typeof input==="string" ? new URL(input, base) : input, options);
    if (new URL(this.url).origin!==base) throw Error("nonlocal");
  }
};
global.fetch = (input, options) => raw(new Request(input,{...options,redirect:"error"}));
const bundle = require("esbuild").buildSync({
  stdin:{contents:[
    'export * from "./src/features/prof-test/api"',
    'export * from "./src/features/prof-test/model"',
    'export * from "./src/features/prof-test/result-share"',
    'export * from "./src/features/prof-test/prof-test-report"'
  ].join("\n"),resolveDir:process.cwd()},
  alias:{"@":process.cwd()+"/src"},define:{"import.meta.env":'{"VITE_ANDROMEDA_DB2":"1"}'},
  bundle:true,format:"cjs",write:false,platform:"node",outfile:"probe.cjs",jsx:"automatic"
});
const mod = {exports:{}};
new Function("module","require",bundle.outputFiles[0].text)(mod,require);
const f = mod.exports;
if (process.argv[3]==="compile") process.exit(0);
if (process.argv[3]==="removed") {
  const statuses = {};
  for (const [test,token] of Object.entries(JSON.parse(readFileSync(0,"utf8")))) {
    statuses[test] = (await fetch("/api/v1/prof-test/results/resolve",{method:"POST",
      headers:{"Content-Type":"application/json"},body:JSON.stringify({token})})).status;
  }
  console.log(JSON.stringify(statuses));
  process.exit(0);
}
const data = await f.loadProfTestData();
const categories = new Map(data.categories.map(c=>[c.code,c]));
const build = answers => f.buildResultSnapshot({data,answers,categories,ranked:f.rankPrograms(data.profiles,answers)});
const out = {};
if (process.argv[3]==="save") {
  const neutral = {interests:[f.UNKNOWN_INTEREST],activity:f.NO_ACTIVITY,avoid:[f.NO_AVOID],comparisons:[]};
  out.neutralSaved = build(neutral).recommendations.length;
  try {
    const report = await f.profTestReport(data,neutral,f.rankPrograms(data.profiles,neutral),"");
    out.neutralPdf = report.result.recommendations.length;
  } catch (e) {
    if (e.message!=="No ranking signal") throw e;
    out.neutralPdf = "blocked";
  }
  const complete = answers => {
    for (let i=0;i<f.MAX_COMPARISONS;i++) {
      const pair = f.selectAdaptivePair(data.profiles,data.categories,answers);
      if (!pair) break;
      const value = answers.interests[0]===f.UNKNOWN_INTEREST ? 0 : [1,-1,2,-2][i];
      const finish = f.shouldFinishAfterComparison(data.profiles,answers,pair,value);
      answers.comparisons.push({left:pair.left,right:pair.right,value});
      if (finish) break;
    }
    return build(answers);
  };
  const snapshot = build({interests:["01"],activity:"lecture_hours",avoid:["02"],comparisons:[]});
  out.ranked = snapshot.rankedProgramCount;
  out.firstScore = snapshot.recommendations[0].score;
  out.state = {};
  for (const [test,mutate] of Object.entries({
      normal:()=>{},
      score:x=>x.recommendations[0].score=(out.firstScore+1)%101,
      reason:x=>x.recommendations[0].reasons[0].share=0,
      rank:x=>x.recommendations[1].rank=1,
      label:x=>x.recommendations[0].name="Синтетическая программа",
      missing:x=>x.recommendations=[],
      answers:x=>x.answers.interests=["03"],
      neutral:x=>Object.assign(x,build(neutral)),
      adaptive:x=>Object.assign(x,complete(structuredClone(snapshot.answers))),
      adaptiveNeutral:x=>Object.assign(x,complete(structuredClone(neutral))),
  })) {
    const sample = structuredClone(snapshot);
    mutate(sample);
    const token = f.createResultToken();
    const res = await fetch("/api/v1/prof-test/results",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({token,snapshot:sample})});
    out[test] = res.status;
    if (!res.ok) out[test+"Error"] = (await res.json()).error?.code;
    if (res.ok) out.state[test] = token;
  }
} else {
  for (const [test,token] of Object.entries(JSON.parse(readFileSync(0,"utf8")))) {
    const saved = await f.resolveProfTestResult(token);
    const recomputed = build(saved.answers);
    out[test] = {exact:same(saved,recomputed),score:saved.recommendations[0]?.score,
      expected:recomputed.recommendations[0]?.score};
  }
}
process.stdout.write(JSON.stringify(out));
