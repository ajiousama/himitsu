import test from "node:test";
import assert from "node:assert/strict";
import {liveMediaIdentity} from "./tver.mjs";
test("current live reference takes precedence over legacy media and DVR",()=>{assert.deepEqual(liveMediaIdentity({liveVideo:{projectID:"tver-splive",videoRefID:"new-ref",mediaID:"old",apiKey:"fixture"},dvrVideo:{mediaID:"dvr"}}),{project:"tver-splive",ref:"new-ref",direct:"fixture"});});
test("missing live identity does not use DVR",()=>{assert.deepEqual(liveMediaIdentity({dvrVideo:{projectID:"p",mediaID:"dvr"}}),{project:"",ref:"",direct:""});});
test("streaks metadata is supported",()=>{assert.equal(liveMediaIdentity({streaks:{projectID:"p",videoRefID:"new"}}).ref,"new");});
