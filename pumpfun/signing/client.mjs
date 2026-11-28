import {readFileSync,statSync} from 'node:fs';
import {homedir} from 'node:os';
import {join} from 'node:path';
import {TurnkeyClient} from '@turnkey/http';
import {ApiKeyStamper} from '@turnkey/api-key-stamper';
export function loadClient(){
 const file=join(homedir(),'.config/sinclair-call-desk/turnkey.env');
 if(statSync(file).mode&0o077)throw new Error('INSECURE_CREDENTIAL_PERMISSIONS');
 const values={};
 for(const raw of readFileSync(file,'utf8').split(/\r?\n/)){
  const m=raw.match(/^\s*([A-Z_]+)\s*=\s*(.*?)\s*$/);if(m)values[m[1]]=m[2].replace(/^(['"])(.*)\1$/,'$2');
 }
 for(const key of ['TURNKEY_API_PUBLIC_KEY','TURNKEY_API_PRIVATE_KEY','TURNKEY_ORGANIZATION_ID','TURNKEY_SERVICE_USER_ID'])if(!values[key]||values[key].startsWith('PASTE_'))throw new Error('INCOMPLETE_CREDENTIALS');
 return {client:new TurnkeyClient({baseUrl:'https://api.turnkey.com'},new ApiKeyStamper({apiPublicKey:values.TURNKEY_API_PUBLIC_KEY,apiPrivateKey:values.TURNKEY_API_PRIVATE_KEY})),organizationId:values.TURNKEY_ORGANIZATION_ID,userId:values.TURNKEY_SERVICE_USER_ID};
}
export async function verifyService({client,organizationId,userId}){
 const who=await client.getWhoami({organizationId});if(who.userId!==userId)throw new Error('SERVICE_USER_MISMATCH');
 const {organizationData:org}=await client.getOrganization({organizationId});
 if(!org.rootQuorum?.userIds)throw new Error('ROOT_MEMBERSHIP_UNVERIFIED');
 if(org.rootQuorum.userIds.includes(userId))throw new Error('ROOT_CREDENTIAL_REJECTED');
 return org;
}
