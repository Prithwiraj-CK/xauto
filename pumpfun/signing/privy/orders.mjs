// Quote preparation only. No signatures or submissions.
import {WALLET,SOL} from './validate-transaction.mjs';
export const USDC='EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v';
export async function order(inputMint,outputMint,amount,{fetcher=fetch,taker=true}={}){
 const params=new URLSearchParams({inputMint,outputMint,amount:String(amount),excludeRouters:'jupiterz,dflow,okx'});if(taker)params.set('taker',WALLET);
 const response=await fetcher('https://api.jup.ag/swap/v2/order?'+params,{redirect:'error',signal:AbortSignal.timeout(20000)});
 if(!response.ok)throw Error('QUOTE_REQUEST_REJECTED');const value=await response.json();
 if(value.inputMint!==inputMint||value.outputMint!==outputMint||String(value.inAmount)!==String(amount)||value.errorCode||BigInt(value.outAmount??0)<=0n)throw Error('INVALID_QUOTE_RESPONSE');
 if(taker&&(!value.transaction||value.taker!==WALLET||!value.requestId))throw Error('TRANSACTION_UNAVAILABLE');
 return {order:value,quotedAt:Date.now()};
}
export async function prepareTwoDollarBuy(mint,options={}){
 const probe=await order(SOL,USDC,'1000000000',{...options,taker:false});const price=probe.order.inUsdValue;
 if(!Number.isFinite(price)||price<=0)throw Error('SOL_USD_PRICE_UNAVAILABLE');
 let amount=BigInt(Math.floor(2/price*1e9));
 for(let attempt=0;attempt<3;attempt++){
  const result=await order(SOL,mint,amount.toString(),options),usd=result.order.inUsdValue;
  if(!Number.isFinite(usd)||usd<=0)throw Error('QUOTE_USD_VALUE_UNAVAILABLE');
  if(usd<=2){if(usd<1.99)throw Error('BUY_SIZE_TOO_FAR_BELOW_TWO_USD');return {...result,contract:{wallet:WALLET,side:'buy',inputMint:SOL,outputMint:mint,amount:amount.toString()}};}
  amount=BigInt(Math.floor(Number(amount)*2/usd))-1n;
 }
 throw Error('CANNOT_SIZE_BUY_WITHIN_TWO_USD');
}
export async function preparePositionSell(mint,amount,options={}){
 const result=await order(mint,SOL,amount,options);return {...result,contract:{wallet:WALLET,side:'sell',inputMint:mint,outputMint:SOL,amount:String(amount)}};
}
