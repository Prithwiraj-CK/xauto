// Read-only credential and account check. Never signs blockchain transactions.
import {readFileSync, statSync, mkdirSync, writeFileSync} from 'node:fs';
import {homedir} from 'node:os';
import {join} from 'node:path';
import {TurnkeyClient} from '@turnkey/http';
import {ApiKeyStamper} from '@turnkey/api-key-stamper';
const credentialPath=join(homedir(),'.config/sinclair-call-desk/turnkey.env');
const report={checked_at:new Date().toISOString(),authenticated:false,service_user_matches:false,root_member:null,signing_enabled:false};
try {
 if ((statSync(credentialPath).mode & 0o077)!==0) throw new Error('INSECURE_CREDENTIAL_PERMISSIONS');
 const values={};
 for(const raw of readFileSync(credentialPath,'utf8').split(/\r?\n/)) {
  const m=raw.match(/^\s*([A-Z_]+)\s*=\s*(.*?)\s*$/); if(!m)continue;
  values[m[1]]=m[2].replace(/^(['"])(.*)\1$/,'$2');
 }
 for(const key of ['TURNKEY_API_PUBLIC_KEY','TURNKEY_API_PRIVATE_KEY','TURNKEY_ORGANIZATION_ID','TURNKEY_SERVICE_USER_ID'])
  if(!values[key] || values[key].startsWith('PASTE_'))throw new Error('INCOMPLETE_CREDENTIALS');
 const client=new TurnkeyClient({baseUrl:'https://api.turnkey.com'},new ApiKeyStamper({apiPublicKey:values.TURNKEY_API_PUBLIC_KEY,apiPrivateKey:values.TURNKEY_API_PRIVATE_KEY}));
 const organizationId=values.TURNKEY_ORGANIZATION_ID;
 const who=await client.getWhoami({organizationId});
 report.authenticated=true;
 report.service_user_matches=who.userId===values.TURNKEY_SERVICE_USER_ID;
 if(!report.service_user_matches)throw new Error('SERVICE_USER_MISMATCH');
 const {organizationData:org}=await client.getOrganization({organizationId});
 if(!org.rootQuorum?.userIds)throw new Error('ROOT_MEMBERSHIP_UNVERIFIED');
 report.root_member=org.rootQuorum.userIds.includes(who.userId);
 report.wallet_count=org.wallets?.length??0;
 report.private_key_records=org.privateKeys?.length??0;
 report.policy_count=org.policies?.length??0;
 if(report.root_member)throw new Error('ROOT_CREDENTIAL_REJECTED');
 report.status='authenticated_non_root_service';
} catch(error) {
 const safeCodes=['INSECURE_CREDENTIAL_PERMISSIONS','INCOMPLETE_CREDENTIALS','SERVICE_USER_MISMATCH','ROOT_MEMBERSHIP_UNVERIFIED','ROOT_CREDENTIAL_REJECTED'];
 report.status='blocked';
 report.error=safeCodes.includes(error.message)?error.message:'AUTH_OR_ACCOUNT_QUERY_FAILED';
 // Never print SDK errors, request objects, credential values or stamps.
 if(Number.isInteger(error.code))report.api_error_code=error.code;
}
const data=join(import.meta.dirname,'..','data');mkdirSync(data,{recursive:true,mode:0o700});
writeFileSync(join(data,'turnkey-status.json'),JSON.stringify(report,null,2)+'\n',{mode:0o600});
console.log(JSON.stringify(report));
if(report.status==='blocked')process.exitCode=1;
