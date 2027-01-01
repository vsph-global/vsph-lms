// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0
// Production deployment boundary: only the existing Worker, never routes, DNS,
// Pages, runtime secrets or new public endpoints. No credentials in this file.
import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {createHash} from "node:crypto";
import {mkdtempSync,readFileSync,rmSync} from "node:fs";
import {tmpdir} from "node:os";
import {dirname,join,resolve} from "node:path";
import {fileURLToPath,pathToFileURL} from "node:url";
import {setTimeout as sleep} from "node:timers/promises";

const here=dirname(fileURLToPath(import.meta.url)), root=resolve(here,"../..");
const repo="vsph-global/vsph-lms", worker="vsph-lms-edge-pilot", date="2025-10-01", prefix="/lms";
const login=prefix+"/login", protectedApi=prefix+"/api/users/me/";
const expectedBindings=["ASSETS:assets", "LMS_EDGE_TOKEN:secret_text"];
const uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i;

export function verifyContext(env) {
  assert.equal(env.GITHUB_REPOSITORY,repo,"Only the official organization repository may deploy");
  assert.equal(env.GITHUB_EVENT_NAME,"push","Only successful main push CI may deploy");
  assert.equal(env.GITHUB_REF,"refs/heads/main","Only main may deploy");
  assert.match(env.GITHUB_SHA??"",/^[a-f0-9]{40}$/,"Invalid tested commit");
  assert.match(env.CLOUDFLARE_ACCOUNT_ID??"",/^[a-f0-9]{32}$/,"Missing account ID");
  assert.match(env.CLOUDFLARE_WORKER_ID??"",/^[a-f0-9]{32}$/,"Missing existing Worker ID");
  assert.ok(env.CLOUDFLARE_API_TOKEN && !/\s/.test(env.CLOUDFLARE_API_TOKEN),"Missing Worker-scoped token");
}
export function verifyWorker(w,workerId) {
  assert.equal(w.id,workerId,"Wrong existing Worker ID");
  assert.equal(w.name,worker,"Wrong Worker name");
  assert.equal(w.subdomain?.enabled,false,"workers.dev must remain disabled");
  assert.equal(w.subdomain?.previews_enabled,false,"Preview URLs must remain disabled");
}
export function activeVersion(result) {
  const latest=result.deployments?.[0];
  assert.ok(latest?.versions?.length===1 && latest.versions[0].percentage===100,
    "Refuse an unknown or gradual deployment");
  assert.match(latest.versions[0].version_id,uuid);
  return latest.versions[0].version_id;
}
export function verifyVersion(result) {
  const r=result.resources?.script_runtime;
  assert.ok(r,"Missing Worker runtime metadata");
  assert.equal(r.compatibility_date,date);
  assert.deepEqual(r.compatibility_flags??[],[]);
  assert.equal(r.usage_model,"standard");
  assert.equal(r.assets?.html_handling,"none");
  assert.equal(r.assets?.not_found_handling,"none");
  assert.equal(r.assets?.raw_run_worker_first,true);
  assert.equal(r.assets?.serve_directly,false);
  assert.equal(r.assets?.base_path??"/","/");
  assert.deepEqual(result.resources?.bindings?.map(x=>x.name+":"+x.type).sort(),expectedBindings);
}
export function uploadedVersion(ndjson) {
  const uploads=ndjson.trim().split("\n").map(line=>JSON.parse(line)).filter(x=>x.type==="version-upload");
  assert.equal(uploads.length,1,"Expected one successful version upload");
  assert.equal(uploads[0].worker_name,worker);
  assert.match(uploads[0].version_id,uuid);
  return uploads[0].version_id;
}
export function entryAsset(html) {
  const js=[...html.matchAll(/<script[^>]+src="([^"]+)"/g)].map(x=>x[1]);
  const entries=js.filter(x=>x.startsWith(prefix+"/assets/") && /^[A-Za-z0-9._-]+\.js$/.test(x.slice((prefix+"/assets/").length)));
  assert.equal(entries.length,1,"Expected one canonical Vite entry asset");
  assert.equal(js.length,1,"Unexpected frontend script origin");
  return entries[0];
}
const digest=bytes=>createHash("sha256").update(bytes).digest("hex");
async function retry(operation) {
  for(let i=0;i<6;i++){
    try{return await operation();}catch(error){if(i===5)throw error;await sleep(5000);}
  }
}
function latestMain(sha) {
  const actual=execFileSync("git",["ls-remote","https://github.com/"+repo+".git","refs/heads/main"],
    {cwd:root,encoding:"utf8",timeout:30000}).trim().split(/\s+/)[0];
  assert.equal(actual,sha,"Main advanced; do not deploy an older CI run");
  assert.equal(execFileSync("git",["rev-parse","HEAD"],{cwd:root,encoding:"utf8"}).trim(),sha,"Wrong checkout");
}
async function fetchSite(path) {
  return fetch("https://app.vsph.in"+path,{redirect:"manual",cache:"no-store",
    signal:AbortSignal.timeout(20000),headers:{Accept:"*/*","Cache-Control":"no-cache"}});
}
async function checkDenied() {
  const r=await fetchSite(protectedApi);
  assert.equal(r.status,401,"Protected endpoint must deny unauthenticated requests");
  assert.match(r.headers.get("content-type")??"",/application\/json/i);
}
async function smoke(asset,expected) {
  const h=await fetchSite(login);
  assert.equal(h.status,200,"Canonical login must respond");
  assert.match(h.headers.get("content-type")??"",/text\/html/i);
  assert.equal(entryAsset(await h.text()),asset,"Login must reference the deployed artifact");
  const js=await fetchSite(asset);
  assert.equal(js.status,200,"Entrypoint must be reachable");
  assert.equal(digest(Buffer.from(await js.arrayBuffer())),expected,"Served asset differs from tested artifact");
  await checkDenied();
}
async function main() {
  const env=process.env;
  verifyContext(env);
  latestMain(env.GITHUB_SHA);
  const dist=join(root,"frontend/dist");
  const asset=entryAsset(readFileSync(join(dist,"index.html"),"utf8"));
  const expected=digest(readFileSync(join(dist,asset.slice(prefix.length+1))));
  const apiBase="https://api.cloudflare.com/client/v4/accounts/"+env.CLOUDFLARE_ACCOUNT_ID;
  const scriptPath="/workers/scripts/"+worker;
  async function api(method,path,body) {
    const r=await fetch(apiBase+path,{method,redirect:"error",signal:AbortSignal.timeout(30000),
      headers:{Authorization:"Bearer "+env.CLOUDFLARE_API_TOKEN,"Content-Type":"application/json"},
      ...(body===undefined?{}:{body:JSON.stringify(body)})});
    if(!r.ok)throw Error("Cloudflare "+method+" "+path+" failed (HTTP "+r.status+"); do not broaden token permissions automatically.");
    const response=await r.json();
    if(!response.success)throw Error("Cloudflare refused "+method+" "+path);
    return response.result;
  }
  const inspect=async()=>verifyWorker(await api("GET","/workers/workers/"+worker),env.CLOUDFLARE_WORKER_ID);
  const current=async()=>activeVersion(await api("GET",scriptPath+"/deployments"));
  const verify=async id=>verifyVersion(await api("GET",scriptPath+"/versions/"+id));
  const promote=async id=>api("POST",scriptPath+"/deployments",{strategy:"percentage",versions:[{version_id:id,percentage:100}]});
  await inspect();
  const previous=await current();await verify(previous);
  // A pre-existing outage should block change, not trigger a false rollback.
  await retry(checkDenied);
  console.log("Verified existing "+worker+"; rollback version "+previous);
  const dir=mkdtempSync(join(tmpdir(),"vsph-version-")),output=join(dir,"output.ndjson");
  let next;
  try{
    // The locked local Wrangler handles signed asset manifests and upload.
    // versions upload is staged only; deliberately never call deploy or triggers deploy.
    execFileSync(process.execPath,[join(here,"node_modules/wrangler/bin/wrangler.js"),
      "versions","upload","--config",join(here,"wrangler.json"),"--strict","--no-bundle",
      "--keep-vars","--tag",env.GITHUB_SHA,"--message","Verified organization main CI"],
      {cwd:here,stdio:"inherit",env:{...env,WRANGLER_OUTPUT_FILE_PATH:output,WRANGLER_SEND_METRICS:"false"}});
    next=uploadedVersion(readFileSync(output,"utf8"));
  }finally{rmSync(dir,{recursive:true,force:true});}
  await verify(next);
  await inspect();
  latestMain(env.GITHUB_SHA);
  assert.equal(await current(),previous,"Another deployment changed the Worker; do not overwrite it");
  console.log("Promoting verified staged version "+next);
  try{
    await promote(next);
    await retry(async()=>{assert.equal(await current(),next);await inspect();await smoke(asset,expected);});
    console.log("Production asset and protected API verified. Active version "+next);
  }catch(error){
    // Never overwrite an unrelated deployment. If ours is still active, restore
    // only the verified prior 100% version, not any settings or routes.
    if(await current()===next){await promote(previous);assert.equal(await current(),previous);console.error("Smoke failed: restored prior version "+previous);}
    else console.error("Smoke failed; another deployment is active. Inspect manually.");
    throw error;
  }
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href) {
  main().catch(error=>{console.error(error.message);process.exitCode=1;});
}
