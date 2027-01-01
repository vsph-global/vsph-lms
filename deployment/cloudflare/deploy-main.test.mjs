// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import {test} from "node:test";
import {readFileSync} from "node:fs";
import {verifyContext,verifyWorker,activeVersion,verifyVersion,uploadedVersion,entryAsset} from "./deploy-main.mjs";
const worker="vsph-lms-edge-pilot", repo="vsph-global/vsph-lms", date="2025-10-01", prefix="/lms";
const id="a".repeat(32),sha="b".repeat(40),v="11111111-2222-3333-4444-555555555555";
const env={GITHUB_REPOSITORY:repo,GITHUB_EVENT_NAME:"push",GITHUB_REF:"refs/heads/main",GITHUB_SHA:sha,
  CLOUDFLARE_ACCOUNT_ID:id,CLOUDFLARE_WORKER_ID:id,CLOUDFLARE_API_TOKEN:"synthetic"};
test("only successful organization-main job context with explicitly configured credentials is eligible",()=>{
  verifyContext(env);
  for(const [key,value] of [
    ["GITHUB_REPOSITORY","ThunderKhan/fork"],["GITHUB_EVENT_NAME","pull_request"],
    ["GITHUB_REF","refs/heads/feature"],["GITHUB_SHA","not-sha"],
    ["CLOUDFLARE_ACCOUNT_ID",""],["CLOUDFLARE_WORKER_ID",""],["CLOUDFLARE_API_TOKEN",""]
  ])assert.throws(()=>verifyContext({...env,[key]:value}));
});
test("only original Worker, no preview endpoint, single full deployment, exact runtime and binding names",()=>{
  const metadata={name:worker,id,subdomain:{enabled:false,previews_enabled:false}};
  verifyWorker(metadata,id);
  assert.throws(()=>verifyWorker({...metadata,name:"new-worker"},id));
  assert.throws(()=>verifyWorker({...metadata,subdomain:{enabled:true,previews_enabled:false}},id));
  const deployment={deployments:[{versions:[{version_id:v,percentage:100}]}]};
  assert.equal(activeVersion(deployment),v);
  assert.throws(()=>activeVersion({deployments:[{versions:[{version_id:v,percentage:50}]}]}));
  const resources={script_runtime:{compatibility_date:date,usage_model:"standard",assets:{html_handling:"none",
    not_found_handling:"none",raw_run_worker_first:true,serve_directly:false,base_path:"/"}},bindings:[{"name": "ASSETS", "type": "assets"}, {"name": "LMS_EDGE_TOKEN", "type": "secret_text"}]};
  verifyVersion({resources});
  for(const change of [
    {bindings:[]},{script_runtime:{...resources.script_runtime,usage_model:"bundled"}},
    {script_runtime:{...resources.script_runtime,assets:{...resources.script_runtime.assets,raw_run_worker_first:false}}}
  ])assert.throws(()=>verifyVersion({resources:{...resources,...change}}));
});
test("upload metadata must identify exactly our staged Worker version and canonical entry asset",()=>{
  const line=JSON.stringify({type:"version-upload",worker_name:worker,version_id:v});
  assert.equal(uploadedVersion(line+"\n"),v);
  assert.throws(()=>uploadedVersion(line+"\n"+line));
  assert.throws(()=>uploadedVersion(line.replace(worker,"other")));
  const h='<script type="module" src="'+prefix+'/assets/index-abc.js"></script>';
  assert.equal(entryAsset(h),prefix+"/assets/index-abc.js");
  assert.throws(()=>entryAsset(h.replace(prefix,"/wrong")));
});
test("Wrangler configuration intentionally has no route or secret changes",()=>{
  const cfg=JSON.parse(readFileSync(new URL("./wrangler.json",import.meta.url)));
  assert.deepEqual(cfg,{name:worker,main:"lms-gateway.mjs",compatibility_date:date,compatibility_flags:[],
    workers_dev:false,preview_urls:false,keep_vars:true,find_additional_modules:false,assets:{directory:"../../frontend/dist",binding:"ASSETS",
      run_worker_first:true,html_handling:"none",not_found_handling:"none"}});
});
