// Local import bridge. Accepts ciphertext only, never wallet private keys or seeds.
import {createServer} from 'node:http';
import {randomBytes} from 'node:crypto';
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {homedir} from 'node:os';
import {pathToFileURL} from 'node:url';
import {build} from 'esbuild';
import {loadClient,verifyService} from './client.mjs';
export const EXPECTED='6RP9c2A4Q9fW4qW37sdf4v84Qiu5V1wttWm2qHj7noHL';
const ORIGIN='http://127.0.0.1:8788';
export function allowedRequest(req,csrf){return req.headers.host==='127.0.0.1:8788'&&req.headers.origin===ORIGIN&&req.headers['x-setup-csrf']===csrf&&req.headers['content-type']==='application/json';}
export function encryptedBody(body){return body&&Object.keys(body).length===1&&typeof body.encryptedBundle==='string'&&body.encryptedBundle.length>=200&&body.encryptedBundle.length<=262144;}
const page=`<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Sinclair · Turnkey wallet import</title><style>body{font:17px/1.5 system-ui;background:#101314;color:#edf4ef;max-width:760px;margin:50px auto;padding:24px}button{font:inherit;padding:12px;margin:10px 10px 10px 0}iframe{width:100%;height:200px;border:2px solid #91c59e;background:white}#status{padding:16px;border:1px solid #587658}code{overflow-wrap:anywhere}</style><h1>Import the linked Pump wallet</h1><p>Expected address: <code>${EXPECTED}</code></p><p>Calls stay on Pump.fun. No trades are enabled by this import.</p><p id="status">First prepare the encrypted channel. The key field will be loaded directly from import.turnkey.com. Do not put wallet keys in chat or config files.</p><button id="prepare">Prepare encrypted channel</button><div id="frame"></div><button id="finish" disabled>Import wallet</button><script type="module" src="/app.js"></script>`;
export async function startServer(){
 const bundle=await build({entryPoints:[join(import.meta.dirname,'import-page.mjs')],bundle:true,write:false,format:'esm',platform:'browser'});
 const js=bundle.outputFiles[0].contents,csrf=randomBytes(32).toString('hex');
 let phase='idle',readyAt=0;let ctx=null;
 const dir=join(homedir(),'.config/sinclair-call-desk');mkdirSync(dir,{recursive:true,mode:0o700});
 const record=(obj)=>writeFileSync(join(dir,'turnkey-wallet-import-status.json'),JSON.stringify({at:new Date().toISOString(),signing_enabled:false,...obj},null,2)+'\n',{mode:0o600});
 const server=createServer(async(req,res)=>{
  const send=(code,data,type='application/json')=>{res.writeHead(code,{'Content-Type':type,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; frame-src https://import.turnkey.com; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"});res.end(typeof data==='string'||data instanceof Uint8Array?data:JSON.stringify(data));};
  if(req.headers.host!=='127.0.0.1:8788')return send(403,{error:'Invalid host'});
  if(req.method==='GET'){
   if(req.url==='/')return send(200,page,'text/html; charset=utf-8');
   if(req.url==='/app.js')return send(200,js,'text/javascript');
   if(req.url==='/setup')return send(200,{csrf,phase,expected_address:EXPECTED});
   return send(404,{});
  }
  if(req.method!=='POST'||!allowedRequest(req,csrf))return send(403,{error:'Invalid setup request'});
  try{
   let raw='';for await(const chunk of req){raw+=chunk;if(raw.length>300000)return send(413,{error:'Request too large'});}
   let body;try{body=JSON.parse(raw);}catch{return send(400,{error:'Invalid request JSON'});}
   if(req.url==='/prepare'){
    if(phase!=='idle')return send(409,{error:'Setup already started; inspect before retrying'});
    phase='preparing';ctx=loadClient();await verifyService(ctx);
    const response=await ctx.client.initImportPrivateKey({type:'ACTIVITY_TYPE_INIT_IMPORT_PRIVATE_KEY',timestampMs:String(Date.now()),organizationId:ctx.organizationId,parameters:{userId:ctx.userId}});
    const activity=response.activity,importBundle=activity.result?.initImportPrivateKeyResult?.importBundle;
    if(activity.status!=='ACTIVITY_STATUS_COMPLETED'||!importBundle){phase='blocked';record({phase,activity_id:activity.id});return send(409,{error:'Import permission is not ready; complete the approved Turnkey policies first'});}
    phase='ready';readyAt=Date.now();record({phase,activity_id:activity.id});
    return send(200,{importBundle,organizationId:ctx.organizationId,userId:ctx.userId});
   }
   if(req.url==='/finish'){
    if(!encryptedBody(body))return send(400,{error:'Expected encrypted frame output only'});
    if(phase!=='ready'||Date.now()-readyAt>600000)return send(409,{error:'Import channel is unavailable or expired'});
    phase='submitting';record({phase});
    const response=await ctx.client.importPrivateKey({type:'ACTIVITY_TYPE_IMPORT_PRIVATE_KEY',timestampMs:String(Date.now()),organizationId:ctx.organizationId,parameters:{userId:ctx.userId,privateKeyName:'Sinclair Pump linked wallet',encryptedBundle:body.encryptedBundle,curve:'CURVE_ED25519',addressFormats:['ADDRESS_FORMAT_SOLANA']}});
    const a=response.activity,result=a.result?.importPrivateKeyResult;
    if(a.status!=='ACTIVITY_STATUS_COMPLETED'||!result){phase='uncertain';record({phase,activity_id:a.id});return send(409,{error:'Import not confirmed; do not retry'});}
    const matched=result.addresses?.some(x=>x.address===EXPECTED)===true;phase=matched?'completed':'address_mismatch';
    record({phase,activity_id:a.id,private_key_record_id:result.privateKeyId,address_matches:matched,expected_address:EXPECTED});
    return send(200,{address_matches:matched,signing_enabled:false});
   }
   return send(404,{});
  }catch(error){if(phase==='submitting')phase='uncertain';else phase='blocked';record({phase,api_error_code:Number.isInteger(error.code)?error.code:undefined});return send(409,{error:'Turnkey setup request did not complete. Inspect account status; no automatic retry.'});}
 });
 await new Promise((ok,fail)=>{server.once('error',fail);server.listen(8788,'127.0.0.1',ok);});
 console.log('Encrypted import setup: '+ORIGIN+' (trading disabled)');return server;
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href)startServer().catch(()=>{console.error('Could not start local import setup');process.exitCode=1;});
