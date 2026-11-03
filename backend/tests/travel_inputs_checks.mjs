import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
const root='src/components/';
const modal=readFileSync(root+'RowModal.jsx','utf8');
const reason=vm.runInNewContext('('+modal.slice(modal.indexOf('function reasonSteps'),modal.indexOf('\nexport default'))+')');
for(const category of ['cat4','cat6']){
 const steps=reason({classification:{category}},'distance_based');
 assert.equal(steps.at(-1).id,'distance_based');assert.equal(steps.at(-1).ok,true);
}
assert.equal(reason({travel:{input:{kind:'hotel'}}},'average_data').at(-1).title,'숙박 평균 계수');
const source=readFileSync(root+'TravelInputs.jsx','utf8');
const body=source.slice(source.indexOf('  useEffect(() => {')+20,source.indexOf('  }, [activity, kind])'));
const requests=[],values=[],errors=[];
const make=kind=>vm.runInNewContext('(function(){'+body+'})',{
 activity:true,kind,api:{get:()=>new Promise((resolve,reject)=>requests.push({resolve,reject}))},
 setFactors:v=>values.push(v),setError:v=>errors.push(v)
})();
const old=make('transport');old();make('hotel');
requests[1].resolve({data:['hotel']});await new Promise(r=>setImmediate(r));
requests[0].resolve({data:['old travel']});await new Promise(r=>setImmediate(r));
assert.deepEqual(values,[['hotel']]);
const cleanup=make('transport');cleanup();requests[2].reject(Error('old error'));await new Promise(r=>setImmediate(r));
assert.deepEqual(errors,['']);
console.log('reason steps and stale success/error response checks PASS');
