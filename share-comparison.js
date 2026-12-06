// Calendar dates and disclosed prior shares are authoritative, including the first visible day.
export function comparableRows(data,day){
 const result=new Map(),dates=data.calendar?.dates;
 if(!day||!Array.isArray(dates))return result;
 const index=dates.indexOf(day.date),prevDate=index>0?dates[index-1]:data.calendar.previous_for_first;
 if(index<0||!prevDate||prevDate>=day.date||day.previous_date!==prevDate)return result;
 function uniqueRows(rows){
  const found=new Map();
  for(const row of rows)found.set(row.code,found.has(row.code)?null:row);
  return found;
 }
 const prior=data.daily.find(d=>d.date===prevDate);
 if(index>0&&!prior)return result;
 const priorRows=prior?uniqueRows(prior.rows):null;
 for(const [code,r] of uniqueRows(day.rows)){
  if(!r||r.date!==day.date||r.previous_date!==prevDate||r.continuous!==true||
     !Number.isFinite(r.shares)||r.shares<0||!Number.isFinite(r.previous_shares)||r.previous_shares<0||
     r.delta_shares!==r.shares-r.previous_shares)continue;
  if(priorRows){
   const prev=priorRows.get(code);
   if(prev?.date!==prevDate||prev.shares!==r.previous_shares)continue;
  }
  result.set(code,r);
 }
 return result;
}
export function shareChange(pairs,codes,expected){
 const members=new Set(codes);
 let previous=0,delta=0,covered=0;
 for(const code of members){
  const row=pairs.get(code);
  if(row){previous+=row.previous_shares;delta+=row.delta_shares;covered++;}
 }
 const complete=members.size>0&&members.size===expected&&covered===expected;
 return {covered,delta:complete?delta:null,pct:complete&&previous>0?100*delta/previous:null};
}
