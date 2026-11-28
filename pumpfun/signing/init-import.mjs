// Creates only an encrypted import challenge. Does not import, export or sign a wallet.
import {mkdirSync,writeFileSync} from 'node:fs';
import {homedir} from 'node:os';import {join} from 'node:path';
import {loadClient,verifyService} from './client.mjs';
try{
 const ctx=loadClient();await verifyService(ctx);
 const response=await ctx.client.initImportPrivateKey({type:'ACTIVITY_TYPE_INIT_IMPORT_PRIVATE_KEY',timestampMs:String(Date.now()),organizationId:ctx.organizationId,parameters:{userId:ctx.userId}});
 const a=response.activity;const bundle=a.result?.initImportPrivateKeyResult?.importBundle;
 const dir=join(homedir(),'.config/sinclair-call-desk');mkdirSync(dir,{recursive:true,mode:0o700});
 writeFileSync(join(dir,'turnkey-import-setup.json'),JSON.stringify({organizationId:ctx.organizationId,userId:ctx.userId,activityId:a.id,status:a.status,importBundle:bundle??null},null,2)+'\n',{mode:0o600});
 console.log(JSON.stringify({activityId:a.id,status:a.status,bundle_ready:typeof bundle==='string'&&bundle.length>0}));
}catch(e){console.log(JSON.stringify({status:'blocked',reason:'Import challenge request failed; no wallet material submitted',api_error_code:Number.isInteger(e.code)?e.code:undefined}));process.exitCode=1;}
