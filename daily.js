import {comparableRows,shareChange} from './share-comparison.js?v=hierarchy-1';

(() => {
 'use strict';
 const $=s=>document.querySelector(s),esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const finite=x=>typeof x==='number'&&Number.isFinite(x),num=(x,d=2)=>finite(x)?new Intl.NumberFormat('zh-CN',{minimumFractionDigits:d,maximumFractionDigits:d}).format(x):'—';
 const amount=x=>num(finite(x)?x/1e8:null),signed=x=>finite(x)?(x>0?'+':'')+num(x):'—',signedAmount=x=>signed(finite(x)?x/1e8:null),tone=x=>finite(x)?x>0?'up':x<0?'down':'neutral':'neutral';
 const state={data:null,date:null,followLatest:true,scope:'core',basket:'all',query:'',selected:'510300',index:'000001',metric:'shares',range:'all',sort:'estimated_net_yuan',direction:-1,priceAvailable:true,amountAvailable:true,navAvailable:false,amountKind:'close'};
 let toastTimer;
 function toast(s){$('#toast').textContent=s;$('#toast').classList.add('show');clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('#toast').classList.remove('show'),4500);}
 const empty=s=>`<div class="empty">${esc(s)}</div>`;
 const beijingMinute=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
 function observedMillis(value){
  if(typeof value!=='string'||!/(?:Z|[+-]\d{2}:\d{2})$/i.test(value))return NaN;
  return Date.parse(value);
 }
 const time=value=>Number.isFinite(observedMillis(value))?beijingMinute.format(observedMillis(value)):'未记录';
 function snapshotUpdated(data){
  const times=[data.source_snapshot_at,data.nav_observed_at,data.price_observed_at]
   .map(observedMillis).filter(Number.isFinite);
  return times.length?beijingMinute.format(Math.max(...times)):'未记录';
 }

 function queryState(){const p=new URLSearchParams(location.search);if(p.get('scope')==='all')state.scope='all';if(state.data.calendar.dates.includes(p.get('date'))){state.date=p.get('date');state.followLatest=false;}if(state.data.catalog.some(f=>f.code===(p.get('code')||p.get('fund'))))state.selected=(p.get('code')||p.get('fund'));if(state.data.baskets.some(b=>b.name===p.get('basket')))state.basket=p.get('basket');}
 function remember(){const u=new URL(location.href);if(state.followLatest)u.searchParams.delete('date');else u.searchParams.set('date',state.date);u.searchParams.set('code',state.selected);u.searchParams.delete('fund');u.searchParams.set('scope',state.scope);if(state.basket!=='all')u.searchParams.set('basket',state.basket);else u.searchParams.delete('basket');history.replaceState(null,'',u.pathname+u.search+u.hash);}
 function chart(rows,key,{unit='亿元',scale=1e8,bars=false,breaks=true,overlay=null}={}){
  const values=rows.map(r=>finite(r[key])?r[key]/scale:null),good=values.filter(finite);
  if(!good.length)return empty('所选日期范围没有可核验的'+unit+'数据；缺值保留为空。');
  const W=innerWidth<760?360:640,H=230,p={l:47,r:14,t:24,b:32},iw=W-p.l-p.r,ih=H-p.t-p.b;
  let lo=Math.min(...good,...(bars?[0]:[])),hi=Math.max(...good,...(bars?[0]:[]));if(overlay){const other=rows.map(r=>finite(r[overlay])?r[overlay]/scale:null).filter(finite);if(other.length){lo=Math.min(lo,...other);hi=Math.max(hi,...other);}}const span=hi-lo||Math.max(Math.abs(hi)*.04,1);lo-=span*.1;hi+=span*.1;
  const rawStep=(hi-lo)/4, magnitude=10**Math.floor(Math.log10(rawStep));
  const step=([1,2,5,10].find(n=>n*magnitude>=rawStep)||10)*magnitude;
  lo=Math.floor(lo/step)*step;hi=Math.ceil(hi/step)*step;
  const x=i=>p.l+(bars?(i+.5)*iw/rows.length:rows.length===1?iw/2:i/(rows.length-1)*iw),y=v=>p.t+(hi-v)/(hi-lo)*ih;
  let body='';for(let i=0;i<=Math.round((hi-lo)/step);i++){const v=lo+i*step,Y=y(v);body+=`<line class="chart-grid" x1="${p.l}" x2="${W-p.r}" y1="${Y}" y2="${Y}"/><text x="${p.l-6}" y="${Y+4}" text-anchor="end">${num(v,Math.max(0,Math.min(5,-Math.floor(Math.log10(step)))))}</text>`;}
  if(lo<=0&&hi>=0)body+=`<line class="chart-zero" x1="${p.l}" x2="${W-p.r}" y1="${y(0)}" y2="${y(0)}"/>`;
  if(bars){const bw=Math.max(3,Math.min(24,iw/Math.max(1,rows.length)*.65));values.forEach((v,i)=>{if(v===null)return;const h=Math.max(1,Math.abs(y(v)-y(0)));body+=`<rect x="${x(i)-bw/2}" y="${Math.min(y(v),y(0))}" width="${bw}" height="${h}" rx="1.5" fill="${v<0?'#328778':'#c86750'}"><title>${rows[i].date}：${signed(v)} ${unit}</title></rect>`;});}
  else{let d='',last=false;values.forEach((v,i)=>{if(v===null){last=false;return;}d+=(last&&(!breaks||!rows[i].line_break_before)?'L':'M')+x(i).toFixed(2)+' '+y(v).toFixed(2)+' ';last=true;});body+=`<path class="chart-line" d="${d}"/>`;values.forEach((v,i)=>{if(v!==null)body+=`<circle cx="${x(i)}" cy="${y(v)}" r="2.5" fill="#1d7664"><title>${rows[i].date}：${num(v)} ${unit}</title></circle>`;});}
  if(overlay){let d='',last=false;rows.forEach((r,i)=>{const v=finite(r[overlay])?r[overlay]/scale:null;if(v===null){last=false;return;}d+=(last&&!r.line_break_before?'L':'M')+x(i).toFixed(2)+' '+y(v).toFixed(2)+' ';last=true;});body+=`<path d="${d}" fill="none" stroke="#a0aa4e" stroke-width="2" stroke-dasharray="5 3"/>`;}
  const ticks=[...new Set([0,Math.floor((rows.length-1)/2),rows.length-1])];for(const i of ticks)body+=`<text x="${x(i)}" y="${H-8}" text-anchor="${i===0?'start':i===rows.length-1?'end':'middle'}">${rows[i].date.slice(5)}</text>`;
  body+=`<text x="${p.l}" y="13">${esc(unit)} · ${good.length}/${rows.length} 个有效日</text>`;
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(rows[0].date+' 至 '+rows.at(-1).date+'，'+unit+'，有效'+good.length+'日；详细值见逐日表')}">${body}</svg>`;
 }
 const cash=r=>state.amountKind==='nav'?(r?.nav_estimated_share_change_yuan??r?.nav_estimated_net_yuan):r?.estimated_net_yuan;
 const rowCash=r=>state.amountKind==='nav'&&r?.nav_date!==r?.date?null:cash(r);
 const cashCoverage=r=>state.amountKind==='nav'?r?.nav_estimate_coverage:r?.estimate_coverage;
 function rowFor(day,code){return day?.rows.find(r=>r.code===code);}
 function selectedDay(){return state.data.daily.find(d=>d.date===state.date);}
 function aggregateValue(group,key){
  const coverage=key==='shares'?group?.shares_coverage:group?.delta_coverage;
  return group?.expected>0&&coverage===group.expected?group[key]:null;
 }
 const percent=value=>finite(value)?signed(value)+'%':'—';
 const shareUnits=value=>finite(value)?signedAmount(value)+' 亿份':'—';
 const changeCell=c=>`<strong class="change-pct ${tone(c.pct)}">${percent(c.pct)}</strong><small class="change-units ${tone(c.delta)}">${shareUnits(c.delta)}</small>`;
 function summary(day){return state.scope==='core'?day?.core_summary:day?.all_summary;}
 function renderOverview(day){
  const s=summary(day),scope=state.scope==='core'?'核心 34 只':'全部 37 只',dayAmount=finite(cash(s));
  const card=(label,value,unit,meta,kind='',toneClass='')=>`<article class="kpi ${kind}"><div class="label">${label}</div><div><strong class="${toneClass}">${value}</strong><span class="unit">${unit}</span></div><div class="meta">${meta}</div></article>`;
  const codes=state.data.catalog.filter(f=>state.scope==='all'||f.core).map(f=>f.code),expected=s?.expected??codes.length;
  const change=shareChange(comparableRows(state.data,day),codes,expected);
  const changeCard=card('较上一交易日变化',percent(change.pct),'',`<span class="${tone(change.delta)}">${shareUnits(change.delta)}</span>`,'kpi-change',tone(change.pct));
  const totalCard=card('ETF份额合计',amount(aggregateValue(s,'shares')),'亿份',`${scope} · 本日份额 ${s?.shares_coverage??0}/${expected} 只`,'kpi-total');
  $('#comparison-coverage').textContent=scope+' · 可比前值 '+change.covered+'/'+expected+' 只'+(day?.previous_date?' · 比较前日 '+day.previous_date:'')+'。';
  const estimateCard=card(state.amountKind==='nav'?'份额变动金额估算（净值）':'净申赎金额估算',signedAmount(cash(s)),'亿元',`${scope} · 同日份额差及计价 ${cashCoverage(s)??0}/${expected} 只<br>${state.amountKind==='nav'?'份额差 × 同日单位净值':'份额差 × 当日收盘价'}；估算不等于现金流。`,'highlight');
  $('#kpis').innerHTML=dayAmount?estimateCard+changeCard+totalCard:changeCard+totalCard;
  $('#kpis').classList.toggle('kpis-pair',!dayAmount);
  const members=state.data.catalog.filter(f=>state.scope==='all'||f.core).map(f=>({fund:f,value:rowCash(rowFor(day,f.code))})).filter(f=>finite(f.value)).sort((a,b)=>Math.abs(b.value)-Math.abs(a.value)).slice(0,3);
  $('#focus').hidden=!dayAmount||cashCoverage(s)!==s?.expected||!members.length;
  $('#focus-list').innerHTML=members.map(({fund,value})=>`<button class="focus-fund" data-fund="${esc(fund.code)}"><span>${esc(fund.name)}<small>${esc(fund.code)}</small></span><strong class="${tone(value)}">${signedAmount(value)} 亿元</strong></button>`).join('');
  const rows=state.data.daily.filter(d=>d.date<=state.date).slice(-20).map(d=>({date:d.date,estimated_net_yuan:cash(summary(d)),delta_shares:aggregateValue(summary(d),'delta_shares')}));
  $('#trend-title').textContent='每日 ETF 份额变化';$('#trend-note').textContent=scope+' · 相邻交易日份额差，单位为亿份。';$('#trend-chart').innerHTML=chart(rows,'delta_shares',{bars:true,unit:'亿份'});$('#trend-range').textContent=rows.length?rows[0].date.slice(5)+' — '+rows.at(-1).date.slice(5):'无日期';
  $('#breadth').innerHTML=s?`<div class="breadth-row"><span>增加</span><strong class="up">${s.rising}</strong></div><div class="breadth-row"><span>减少</span><strong class="down">${s.falling}</strong></div><div class="breadth-row"><span>不变</span><strong class="neutral">${s.unchanged}</strong></div><div class="breadth-bar">${[[s.rising,'#c86750'],[s.falling,'#328778'],[s.unchanged,'#acb99c'],[s.expected-s.delta_coverage,'#dbe2d6']].map(([n,c])=>`<span style="width:${n/s.expected*100}%;background:${c}"></span>`).join('')}</div><p class="caption">${scope}${s.expected>s.delta_coverage?' · 部分基金缺少前值':''}</p>`:empty('该日没有样本，份额分布不填零。');
 }
 function renderBaskets(day){
  const pairs=comparableRows(state.data,day),catalog=new Map(state.data.catalog.map(f=>[f.code,f]));
  $('#basket-grid').innerHTML=state.data.baskets.map(b=>{
   const members=[...new Set(b.codes)],codes=members.filter(code=>state.scope==='all'||catalog.get(code)?.core!==false);
   const known=members.every(code=>catalog.has(code));
   const r=day?.baskets.find(x=>x.name===b.name),fullBasket=codes.length===members.length;
   const change=shareChange(pairs,codes,known?(fullBasket?(r?.expected??codes.length):codes.length):undefined);
   const values=codes.map(code=>rowCash(rowFor(day,code)));
   const total=known&&values.length&&values.every(finite)?(fullBasket?cash(r):values.reduce((sum,value)=>sum+value,0)):null;
   return `<button class="basket-card" data-basket="${esc(b.name)}" aria-pressed="${state.basket===b.name}"><span class="basket-top"><strong>${esc(b.name)}</strong><span>${codes.length} 只</span></span><span class="change-label">较上一交易日变化</span>${changeCell(change)}<span class="basket-amount">金额估算 ${finite(total)?signedAmount(total)+' 亿元':'—'}</span></button>`;
  }).join('');
 }
 function renderFunds(day){
  const b=state.data.baskets.find(b=>b.name===state.basket),q=state.query.trim().toLowerCase();
  const funds=state.data.catalog.filter(f=>(state.scope==='all'||f.core)&&(!b||b.codes.includes(f.code))&&(!q||[f.code,f.name,f.basket].some(x=>x.toLowerCase().includes(q))));
  const pairs=comparableRows(state.data,day),changes=new Map(funds.map(f=>[f.code,shareChange(pairs,[f.code],1)]));
  const sortValue=f=>state.sort==='change_pct'?changes.get(f.code).pct:rowFor(day,f.code)?.[state.sort];
  funds.sort((a,b)=>{const x=sortValue(a),y=sortValue(b);return finite(x)&&finite(y)?(x-y)*state.direction:finite(x)?-1:finite(y)?1:a.code.localeCompare(b.code);});
  $('#fund-count').textContent=funds.length+' / '+(state.scope==='core'?34:37)+' 只';
  $('#fund-rows').innerHTML=funds.length?funds.map(f=>{const r=rowFor(day,f.code);return `<tr class="${f.code===state.selected?'selected':''}"><td><button class="fund-link" data-fund="${f.code}">${esc(f.name)}</button><small>${f.code} · ${f.core?'核心':'扩展'} · ${f.exchange==='SSE'?'沪市':'深市'}</small></td><td>${amount(r?.shares)}</td><td>${changeCell(changes.get(f.code))}</td><td>${state.navAvailable?num(r?.nav_date===r?.date?r?.unit_nav:null,4):num(r?.close,3)}${state.navAvailable?'<small>'+esc(r?.nav_date||'未取得净值日')+'</small>':''}</td><td class="${tone(rowCash(r))}">${signedAmount(rowCash(r))}</td><td><span class="quality ${r?.quality==='complete'?'':'partial'}" title="${esc(r?.issues?.join('；')||'实际数据日期、前值与覆盖见本行')}">${r?.quality==='complete'?'完整':'缺值'}</span></td></tr>`;}).join(''):'<tr><td colspan="6">没有匹配的 ETF。请清空搜索或调整篮子。</td></tr>';
 }
 function renderHistory(){
  const f=state.data.catalog.find(f=>f.code===state.selected),def={shares:{unit:'亿份',scale:1e8},delta_shares:{unit:'亿份',scale:1e8,bars:true},estimated_net_yuan:{unit:'亿元',scale:1e8,bars:true},close:{unit:'元',scale:1,overlay:'ma60'},bias_pct:{unit:'%',scale:1,bars:true}}[state.metric];
  let rows=state.data.daily.filter(d=>d.date<=state.date).map(d=>{const r=rowFor(d,state.selected);return {...r,date:d.date,change:shareChange(comparableRows(state.data,d),[state.selected],1),estimated_net_yuan:rowCash(r)}});if(state.range!=='all')rows=rows.slice(-Number(state.range));
  const today=rows.find(r=>r.date===state.date);
  $('#fund-change').innerHTML='较上一交易日变化 '+changeCell(today?.change??{pct:null,delta:null});
  $('#history-title').textContent=f.name+' · '+f.code;$('#fund-chart').innerHTML=chart(rows,state.metric,def);
  $('#history-note').textContent=rows.length?`${rows[0].date} 至 ${rows.at(-1).date} · ${rows.length} 个真实交易日样本；缺值断开，不跨缺失日连线。${state.metric==='close'?'实线为未复权收盘，虚线为连续60交易日均价；不等同含分红总回报。':state.metric==='bias_pct'?'MA60必须60个连续有效交易日；乖离=(收盘/MA60-1)×100%，不足留空。':state.metric==='estimated_net_yuan'?(state.amountKind==='nav'?'按日份额差 × 同日单位净值，估算不是现金流。':'按日份额差 × 同日收盘价，估算不是现金流。'):'交易所日披露口径；不能与季报全部份额拼接。'}`:'所选日期之前没有真实样本。';
  $('#history-rows').innerHTML=rows.slice().reverse().map(r=>`<tr><td>${r.date}</td><td>${r.previous_date||'—'}</td><td>${amount(r.shares)}</td><td>${changeCell(r.change)}</td><td>${num(r.close,3)}</td><td class="${tone(r.estimated_net_yuan)}">${signedAmount(r.estimated_net_yuan)}</td><td title="${esc((r.issues||[]).join('；'))}">${r.quality==='complete'?'完整':esc((r.issues||[]).join('；'))}</td></tr>`).join('');
 }

 function turnoverEntry(d){
  if(!d||!Array.isArray(d.markets))return null;
  const iso=x=>/^\d{4}-\d{2}-\d{2}$/.test(x||''),markets=['SSE','SZSE'].map(market=>{const matches=d.markets.filter(m=>m.market===market);return matches.length===1?matches[0]:{market,date:null,turnover_yuan:null};});
  const complete=d.complete===true&&iso(d.date)&&markets.every(m=>m.date===d.date&&finite(m.turnover_yuan)&&m.turnover_yuan>=0)&&finite(d.total_turnover_yuan)&&d.total_turnover_yuan>=0;
  return {date:iso(d.date)?d.date:null,complete,total:complete?d.total_turnover_yuan:null,markets};
 }
 function turnoverView(data,selectedDate){
  const source=data?.market_turnover;if(!source)return null;const matches=(source.history||[]).filter(p=>p.date===selectedDate);const e=turnoverEntry(matches.length===1?matches[0]:source);if(!e)return null;
  return {...e,selectedDate,differentDate:e.date!==selectedDate,scope:typeof source.market_scope==='string'?source.market_scope:'',change:turnoverChange(data,e)};
 }
 // Change against the previous official trading day only (same calendar as ETF share changes); never the previous calendar day.
 function turnoverChange(data,e){
  if(!e.complete)return {note:'当日两所成交额未齐，不计算变化'};
  const dates=data.calendar?.dates||[],i=dates.indexOf(e.date),prevDate=i>0?dates[i-1]:i===0?data.calendar?.previous_for_first:null;
  if(!prevDate)return {note:'交易日历未覆盖该日，不计算变化'};
  const hits=(data.market_turnover.history||[]).filter(h=>h.date===prevDate),p=hits.length===1?turnoverEntry(hits[0]):null;
  if(!p||!p.complete||!(p.total>0))return {prevDate,note:'上一交易日 '+prevDate+' 成交额未保留或不完整，变化暂缺'};
  const delta=e.total-p.total;return {prevDate,delta,pct:delta/p.total*100,note:'对比上一交易日 '+prevDate};
 }
 function renderTurnover(){
  const v=turnoverView(state.data,state.followLatest?state.data.market_turnover?.date:state.date);$('#market-turnover').hidden=!v;if(!v)return;
  $('#turnover-date-note').textContent='资料日 '+(v.date||'未记录')+(v.date!==state.date?'（ETF 份额日为 '+state.date+'，分日列示）':'');
  const cell=(label,value,note)=>`<div><span>${label}</span><strong>${amount(value)}</strong><small>${esc(note)}</small></div>`,c=v.change;
  const changeCell=`<div class="turnover-change"><span>较上一交易日变化</span><strong class="${tone(c.pct)}">${finite(c.pct)?signed(c.pct)+'%':'—'}</strong><small><b class="${tone(c.delta)}">${finite(c.delta)?signedAmount(c.delta)+' 亿元':''}</b>${finite(c.delta)?' · ':''}${esc(c.note)}</small></div>`;
  $('#turnover-kpis').innerHTML=changeCell+cell('沪深 A 股合计 / 亿元',v.total,v.complete?'同日两所齐全 · '+v.date:'两所同日资料未齐，合计留空')+v.markets.map(m=>cell(m.market==='SSE'?'上交所 A 股 / 亿元':'深交所 A 股 / 亿元',finite(m.turnover_yuan)&&m.turnover_yuan>=0?m.turnover_yuan:null,(m.date||'日期未记录')+' · '+(m.market==='SSE'?'主板 A 股 + 科创板':'主板 A 股 + 创业板'))).join('');
  $('#turnover-scope').textContent=(v.scope?v.scope+'。':'')+'不含北交所、B股、回购，以及单列基金、债券、期权。显示保留2位小数；合计按原表最粗精度100万元（0.01亿元）取整。较上一交易日变化 = 当日合计 − 上一交易日合计；变化比例 = 变化 ÷ 上一交易日合计 × 100%，上一交易日按官方交易日历确定，统计范围相同。成交额变化只反映交易活跃度，不是资金净流入，也不是ETF份额变化或净申赎。来源：上交所、深交所官方市场概况。';
  $('#turnover-source').innerHTML=(state.data.market_turnover.sources||[]).filter(s=>['sse_turnover','szse_turnover'].includes(s.id)).map(s=>`<a href="${s.id==='sse_turnover'?'https://www.sse.com.cn/':'https://www.szse.cn/'}" target="_blank" rel="noopener noreferrer">${esc(s.name)}</a>：${esc(s.navigation||'官网市场概况')}`).join('；');
 }
 function renderIndexBrief(){
  const raw=state.data.market_brief?.indices,allowed=new Set(['000001','000300','000905','000852','000510','399001','399006']);
  if(!Array.isArray(raw)||!raw.length||raw.length>7||new Set(raw.map(r=>r.code)).size!==raw.length||raw.some(r=>!allowed.has(r.code)||!/^\d{4}-\d{2}-\d{2}$/.test(r.date||'')||!finite(r.point)||r.point<=0||!finite(r.change_pct)))return false;
  const rows=raw.map(r=>({code:r.code,name:r.name,date:r.date,point:r.point,change_pct:r.change_pct})),selected=rows.find(r=>r.code===state.index)||rows[0];state.index=selected.code;
  $('#index-choice').innerHTML=rows.map(r=>`<option value="${r.code}" ${r.code===state.index?'selected':''}>${esc(r.name)} · ${r.code}</option>`).join('');$('#index-choice').disabled=false;$('#index-kpis').hidden=false;$('#index-kpis').classList.add('brief');
  $('#index-kpis').innerHTML=[['最新日终点位',num(selected.point,3)+' 点'],['当日涨跌',signed(selected.change_pct)+'%'],['实际资料日',selected.date]].map(([label,value])=>`<div><span>${esc(label)}</span><strong>${esc(value)}</strong></div>`).join('');
  $('#index-chart').innerHTML=`<div class="table-scroll"><table id="index-brief-table"><thead><tr><th>指数</th><th>实际日期</th><th>日终点位 / 点</th><th>当日涨跌</th></tr></thead><tbody>${rows.map(r=>`<tr class="${r.code===state.index?'selected':''}"><td>${esc(r.name)}<small>${r.code}</small></td><td>${r.date}</td><td>${num(r.point,3)}</td><td class="${tone(r.change_pct)}">${signed(r.change_pct)}%</td></tr>`).join('')}</tbody></table></div>`;
  $('#index-note').innerHTML=`最新日终记录 ${[...new Set(rows.map(r=>r.date))].join('、')}；所选 ETF 份额日 ${esc(state.date)}${selected.date!==state.date?'，两者日期不同，独立列示':'，当前日期相同'}。仅供当日市场强弱观察，不随 ETF 历史日期切换成历史指数。最新日终有限事实引用，明确再分发许可尚未确认。来源：<a href="https://www.sse.com.cn/" target="_blank" rel="noopener noreferrer">上海证券交易所</a>、<a href="https://www.szse.cn/" target="_blank" rel="noopener noreferrer">深圳证券交易所</a>。<a href="market-indices.html">官方入口与原厂图</a>`;
  return true;
 }
 function renderMarket(){
  renderTurnover();
  const market=state.data.market||{catalog:[],history:[]},meta=market.catalog.find(r=>r.code===state.index),all=market.history.filter(r=>r.code===state.index&&r.date<=state.date),rows=all.slice(-65),current=all.find(r=>r.date===state.date);
  const available=market.history.some(r=>finite(r.close));if(!available&&renderIndexBrief())return;$('#index-kpis').classList.remove('brief');$('#index-kpis').hidden=!available;$('#index-choice').disabled=!available;if(!available){$('#index-chart').innerHTML='<p class="caption">当前本站不展示可还原的指数行情序列。<a href="market-indices.html">打开官方指数入口与原厂图</a></p>';$('#index-note').textContent='官方市场成交额为独立统计；没有指数价格时不构造点位或均线。';return;}
  $('#index-kpis').innerHTML=[['收盘 · '+state.date,num(current?.close)+' 点'],['同日涨跌',signed(current?.pct_change)+'%'],['MA60',num(current?.ma60)+' 点'],['MA60乖离',signed(current?.bias_pct)+'%']].map(([label,value])=>`<div><span>${esc(label)}</span><strong>${value}</strong></div>`).join('');
  $('#index-chart').innerHTML=chart(rows,'close',{unit:'点',scale:1,overlay:'ma60'});
  $('#index-note').textContent=meta?`${meta.name} · ${meta.code}。${state.data.sources.find(s=>s.id===current?.source_id)?.name||'当前无同日可用来源'}；${rows.length?rows[0].date+' 至 '+rows.at(-1).date:'无历史'}。实线为实际收盘，虚线为连续60个真实交易日均值；缺值断开，MA60不足或跨缺口留空。这里是指数点位，不是ETF份额。`:'指数样本尚未取得，不从基金价格构造指数。';
 }
 function freshnessMessages(data,now=Date.now()){
  const stale=t=>Number.isFinite(t)&&now-t>96*60*60*1000,notes=[];
  const latest=/^\d{4}-\d{2}-\d{2}$/.test(data.latest_data_date||'')?Date.parse(data.latest_data_date+'T15:00:00+08:00'):NaN;
  if(stale(latest))notes.push('最新份额日期距今已超过4天，以下保留 '+data.latest_data_date+' 及此前的真实资料。');
  const archived=Date.parse(data.source_snapshot_at||data.generated_at||'');
  if(stale(archived))notes.push('距最近归档已超过4天，以下显示 '+data.latest_data_date+' 及此前日期资料。');
  return notes;
 }
 function renderFreshness(){
  const data=state.data,day=selectedDay(),notes=freshnessMessages(data);
  const status=$('#nav-disclosure-note');
  let message='',marketNote='';
  const pool=day?.all_summary,scope=summary(day);
  if(data.nav_state==='storage_unavailable')notes.push('净值数据暂时无法读取，资金金额可能延迟。');
   else if(day?.rows.some(row=>row.nav_quality==='conflicting_nav'))notes.push('净值来源记录存在冲突，相关金额暂缺。');
   else if(day && (pool?.expected!==37 || pool.shares_coverage!==37))notes.push('当日份额尚未完整，汇总数据暂缺。');
   else if(day && state.date===data.latest_data_date && Number.isInteger(scope?.nav_coverage) && scope.nav_coverage<scope.expected){
    // Only a collector-confirmed upstream wait is called a disclosure wait; anything else is reported as not obtained.
    const pending=data.nav_state==='pending_disclosure';
    message=scope.nav_coverage===0?(pending?'当日份额已更新，资金金额待净值披露后补齐。':'当日份额已更新，当日净值尚未取得，资金金额暂缺。')
     :(pending?'当日份额已更新，部分净值已披露，其余待披露后补齐。':'当日份额已更新，部分净值尚未取得，资金金额尚未补齐。');
   }
  if(day && state.date===data.latest_data_date){
   const dates=[data.market_turnover?.date,...(data.market_brief?.indices||[]).map(row=>row.date)].filter(Boolean).sort();
   if(dates.at(-1)>day.date)marketNote='市场日终数据已更新至 '+dates.at(-1)+'，ETF 份额数据日为 '+day.date+'。';
  }
  status.textContent=message;status.hidden=!message;
  const notice=$('#freshness-note');
  notice.className=notes.length?'notice freshness':'caption';
  notice.textContent=[...notes,marketNote].filter(Boolean).join(' ');notice.hidden=!notice.textContent;
 }
 function costPoint(model,code,date){
  if(code==='core')return model.points?.find(p=>p.date===date)||null;
  const i=model.dates?.indexOf(date),values=model.funds?.find(f=>f.code===code)?.points?.[i];
  if(!Array.isArray(values))return null;
  return Object.fromEntries(model.fund_columns.map((key,n)=>[key,values[n]??null]));
 }
 function renderModels(){
  const index=state.data.share_index,model=state.data.cost_simulation;$('#cost-panel').hidden=!model;$('#window-models-title').textContent=model?'样本窗口 · 份额与成本模拟':'样本窗口 · 份额指数';
  $('#window-models').hidden=!index&&!model;if(!index&&!model)return;
  const points=(index?.points||[]).filter(p=>p.date<=state.date),point=points.find(p=>p.date===state.date);
  $('#share-index-value').textContent=num(point?.index,4)+' 点';
  $('#share-index-note').textContent='核心34只按代码去重 · 基期 '+(index?.base_date||'未提供')+' = 100；当前数据日 '+state.date+' · 覆盖 '+(point?.coverage??0)+'/'+(index?.expected_funds??34)+'。份额合计指数化，不是价格指数、投资收益或机构加仓证据。份额折算也会影响指数。';
  $('#share-index-chart').innerHTML=chart(points,'index',{unit:'基期100',scale:1});
  $('#share-index-rows').innerHTML=points.slice().reverse().map(p=>`<tr><td>${esc(p.date)}</td><td>${amount(p.total_shares)}</td><td>${num(p.index,4)}</td><td>${p.coverage}/${index.expected_funds}</td></tr>`).join('');
  const previous=$('#cost-fund').value||'core',options=(model?.funds||[]).map(f=>state.data.catalog.find(c=>c.code===f.code)).filter(Boolean);
  $('#cost-fund').innerHTML='<option value="core">核心34只去重合计</option>'+options.map(f=>`<option value="${f.code}">${f.code} · ${esc(f.name)}</option>`).join('');$('#cost-fund').value=options.some(f=>f.code===previous)?previous:'core';
  const code=$('#cost-fund').value,p=model?costPoint(model,code,state.date):null;
  const metric=(label,value)=>`<div><span>${label}</span><strong>${value}</strong></div>`;
  $('#cost-kpis').innerHTML=metric('模拟剩余成本 / 亿元',amount(p?.remaining_cost_yuan))+metric('模拟持仓市值 / 亿元',amount(p?.market_value_yuan))+metric('未实现盈亏 / 亿元',signedAmount(p?.unrealized_pnl_yuan))+metric('未实现盈亏率',finite(p?.unrealized_return_pct)?signed(p.unrealized_return_pct)+'%':'—')+metric('已实现盈亏 / 亿元',signedAmount(p?.realized_pnl_yuan))+metric('超出新增持仓的赎回 / 亿份',amount(p?.unpriced_base_redemptions));
  if(code!=='core')$('#cost-kpis').innerHTML+=metric('模拟剩余份额 / 亿份',amount(p?.remaining_shares))+metric('模拟平均成本 / 元',num(p?.average_cost,6));
  $('#cost-note').textContent='固定基期 '+(model?.base_date||'未提供')+'，截至 '+state.date+'。'+(code==='core'?'核心34只完整覆盖 '+(p?.coverage??0)+'/'+(model?.expected_funds??34)+'。':'单只基金模型；仅本窗口新增份额。')+' '+(model?.model_scope||'模型尚未提供。')+' 这不是任何机构的真实持仓或成本，也不是总回报；缺样本留空，零持仓收益率与均价留空。';
  const dates=(model?.dates||[]).filter(date=>date<=state.date),rows=dates.map(date=>({date,...(costPoint(model,code,date)||{})}));
  $('#cost-chart').innerHTML=chart(rows,'unrealized_pnl_yuan',{unit:'亿元',bars:true});
 }
 function render(){
  const d=state.data,day=selectedDay(),dates=d.calendar.dates,i=dates.indexOf(state.date);$('#date').value=state.date;$('#date').min=dates[0];$('#date').max=dates.at(-1);$('#prev').disabled=i<=0;$('#next').disabled=i<0||i===dates.length-1;
  $('#day-note').textContent=day?`观测日 ${day.date} · 比较前日 ${day.previous_date||'暂无前日数据'} · 样本窗口 ${d.coverage.from} 至 ${d.coverage.to}（${d.coverage.days}个交易日）`:`${state.date} 没有已采集样本；不自动取邻近日期、不回填。`;
  document.querySelectorAll('input[name="scope"]').forEach(r=>r.checked=r.value===state.scope);$('#basket').value=state.basket;$('#selected-fund').value=state.selected;
  renderOverview(day);renderMarket();renderBaskets(day);renderFunds(day);renderHistory();renderModels();renderFreshness();remember();$('#hero-date').textContent=day?day.date:('无数据（所选 '+state.date+'）');$('#hero-meta').textContent=snapshotUpdated(d);window.dispatchEvent(new CustomEvent('jdb:daily-view',{detail:{data:d,date:state.date,selected:state.selected,basket:state.basket,scope:state.scope}}));
 }
 async function load(){
  let previousState;
  $('#refresh').disabled=true;try{
   const response=await fetch('daily-data.v1.json',{cache:'no-store'});if(!response.ok)throw new Error('HTTP '+response.status);const data=await response.json();
   if(data.schema_version!=='jiudianban.daily.v1'||!Array.isArray(data.daily)||data.catalog?.length!==37)throw new Error('数据契约不匹配');
   if(data.mode==='research'&&!/^(localhost|127\.0\.0\.1|\[::1\])$/.test(location.hostname))throw new Error('研究数据仅限本机，拒绝在公开域名渲染');
   previousState={...state};
   const initial=!state.data;state.data=data;state.priceAvailable=data.daily.some(d=>d.rows.some(r=>finite(r.close)));state.navAvailable=data.daily.some(d=>d.rows.some(r=>finite(r.unit_nav)&&r.nav_date===r.date));state.amountKind=state.navAvailable?'nav':state.priceAvailable?'close':'none';state.amountAvailable=data.daily.some(d=>finite(cash(d.core_summary)));document.body.classList.toggle('shares-only',!state.priceAvailable&&!state.navAvailable&&!state.amountAvailable);document.body.classList.toggle('no-trade-prices',!state.priceAvailable);$('#unit-value-heading').textContent=state.navAvailable?'单位净值 / 元':'收盘价 / 元';$('#amount-value-heading').textContent=state.amountKind==='nav'?'按净值估算 / 亿元':'金额估算 / 亿元';$('#amount-value-heading').dataset.sort=state.amountKind==='nav'?'nav_estimated_share_change_yuan':'estimated_net_yuan';$('#unit-value-heading').dataset.sort=state.navAvailable?'unit_nav':'close';$('#history-amount-heading').textContent=state.amountKind==='nav'?'按净值估算 / 亿元':'金额估算 / 亿元';$('input[name="metric"][value="estimated_net_yuan"]').nextElementSibling.textContent=state.amountKind==='nav'?'净值金额估算':'申赎估算';document.querySelectorAll('input[name="metric"]').forEach(input=>{input.disabled=(!state.priceAvailable&&['close','bias_pct'].includes(input.value))||(!state.amountAvailable&&!state.navAvailable&&input.value==='estimated_net_yuan');});if(state.navAvailable&&state.sort==='estimated_net_yuan')state.sort='nav_estimated_share_change_yuan';else if(!state.amountAvailable&&state.sort==='estimated_net_yuan')state.sort='delta_shares';if(!state.priceAvailable&&['close','bias_pct'].includes(state.metric)||!state.amountAvailable&&!state.navAvailable&&state.metric==='estimated_net_yuan')state.metric='shares';if(initial)queryState();if(state.followLatest)state.date=data.latest_data_date;
   $('#environment').innerHTML=data.mode==='research'?'<strong>私人研究候选 · 真实历史样本</strong>　仅在本机运行，数据未获公开发布结论；这里不是已上线产品。':'<strong>每日日终观测</strong>　交易所日披露份额与相邻交易日变化；'+(state.navAvailable?'金额采用同日法定单位净值另行估算，':'')+'实际日期与覆盖见下方。';
   $('#environment').hidden=data.mode==='public';$('#update-note').textContent=`最新数据日 ${data.latest_data_date}；份额源快照记录 ${time(data.source_snapshot_at)}${state.navAvailable?'；净值采集 '+time(data.nav_observed_at):state.priceAvailable?'；价格采集 '+time(data.price_observed_at):''}（北京时间）；快照生成 ${time(data.generated_at)}。当前是静态快照，刷新只重读文件，不代表已自动采集新行情。`;
   $('#legacy-link').hidden=data.mode!=='research';$('#basket').innerHTML='<option value="all">全部篮子</option>'+data.baskets.map(b=>`<option value="${esc(b.name)}">${esc(b.name)} · ${b.codes.length}只</option>`).join('');$('#selected-fund').innerHTML=data.catalog.map(f=>`<option value="${f.code}">${f.code} · ${esc(f.name)}</option>`).join('');
   $('#sources-list').innerHTML=data.sources.map(s=>`<article><h3>${esc(s.name)}</h3><p>${esc(s.scope)}。状态：${esc(s.permission==='private_research_only'?'仅限私人研究':s.permission||(String(s.id).includes('nav')?'按页面口径引用法定披露事实，未宣称开放再分发许可':'见本条来源说明'))}。</p><a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.id==='sse'||String(s.id).startsWith('official_sse_')?'上海证券交易所':s.id==='szse'||String(s.id).startsWith('official_szse_')?'深圳证券交易所':s.name)}</a><p>${s.id==='sse'?'官网导航：数据 → 基金数据 → ETF规模':s.id==='szse'?'官网导航：市场数据 → 基金数据 → 基金规模 → ETF规模':String(s.id).includes('nav')?'法定披露单位净值；保留净值日期，同日才用于金额估算；不是交易价格或实际现金流。':'同一代码同一交易日的实际未复权收盘价；不以净值或当前价格替代历史。'}</p></article>`).join('');
   $('#index-choice').innerHTML=(data.market?.catalog||[]).map(f=>`<option value="${f.code}">${esc(f.name)} · ${f.code}</option>`).join('');if(!data.market?.catalog?.some(f=>f.code===state.index))state.index=data.market?.catalog?.[0]?.code||'';$('#index-choice').value=state.index;
   if(state.amountKind==='nav'){$('#amount-method').textContent='按同日单位净值估算的份额变动金额 = 相邻实际交易日份额差 × 同日法定披露单位净值。它不是按收盘价估算，不是实际申赎现金或确认机构交易。缺同日净值或成员未齐时，合计留空。';}else if(!state.amountAvailable){$('#amount-method').textContent='份额变化使用相邻真实交易日差分，单位为份；它不是人民币金额或实际现金流。当前公开版未展示未经核准的价格推导金额，不将其他口径自动替换为收盘估算。';}$('#error').hidden=true;render();
  }catch(e){if(previousState){Object.assign(state,previousState);if(state.data)render();}$('#error').hidden=false;$('#error').textContent='读取失败：'+e.message+(state.data?'。数据可能延迟，保留上次成功读取的快照。':'。未显示任何模拟数据，请重试。');}finally{$('#refresh').disabled=false;}
 }

 let svgURL=null,pngURL=null;
 function shareURL(){const u=new URL(location.origin === 'https://weather.notbotlabs.com' ? 'https://weather.notbotlabs.com/' : 'https://ninghan-notbot.github.io/jiudianban-weather/');u.searchParams.set('code',state.selected);u.searchParams.set('date',state.date);u.searchParams.set('scope',state.scope);if(state.basket!=='all')u.searchParams.set('basket',state.basket);u.searchParams.set('v',document.querySelector('meta[name="jdb-release"]').content);return u.href;}
 function modalShare(title,content){$('#share-title').textContent=title;$('#share-content').innerHTML=content;$('#share-dialog').showModal();}
 async function copyLink(){if(!state.data||state.data.mode!=='public'){toast('私人研究候选不生成正式推广链接');return;}try{await navigator.clipboard.writeText(shareURL());document.dispatchEvent(new CustomEvent('jdb:share'));toast('已复制所选 ETF 与真实数据日期的公开链接');}catch{modalShare('复制观察链接',`<p>长按或选中下方链接复制。</p><input class="copy-input" readonly aria-label="当前每日观察链接" value="${esc(shareURL())}">`);}}
 async function sharePage(){if(!state.data||state.data.mode!=='public'){toast('私人研究候选不生成正式推广链接');return;}if(/MicroMessenger/i.test(navigator.userAgent)){modalShare('在微信中分享','<p>点击微信右上角“···”，选择“发送给朋友”或“分享到朋友圈”。无需离开微信内置浏览器。也可使用首页“复制链接”。</p>');return;}if(navigator.share){try{await navigator.share({title:document.title,text:document.querySelector('meta[name="description"]').content,url:shareURL()});document.dispatchEvent(new CustomEvent('jdb:share'));return;}catch(e){if(e.name==='AbortError')return;}}await copyLink();}
 const cardWidth=1080,cardHeight=1200,cardInk='#123c36',cardMuted='#667b73';
 const cardFont='PingFang SC,Microsoft YaHei,Arial,sans-serif';
 function shareCardData(){
  if(state.data?.mode!=='public')throw new Error('所选日期无可公开的日份额，不能生成图卡');
  const day=selectedDay(),r=rowFor(day,state.selected),f=state.data.catalog.find(f=>f.code===state.selected);
  if(!r||!f||!finite(r.shares))throw new Error('所选日期无可公开的日份额，不能生成图卡');
  const change=shareChange(comparableRows(state.data,day),[f.code],1);
  return {r,f,url:shareURL(),change,cashValue:rowCash(r),nav:state.amountKind==='nav',
   scope:state.scope==='core'?'核心 34 只':'全部 37 只',basket:state.basket==='all'?'全部篮子':state.basket};
 }
 function cardQR(url){
  const qr=qrcodegen.QrCode.encodeText(url,qrcodegen.QrCode.Ecc.MEDIUM);
  const border=4,size=qr.size+border*2,scale=Math.floor(218/size),width=scale*size;
  const offset=Math.floor((218-width)/2),x=790+offset,y=934+offset;
  function modules(draw){
   for(let row=0;row<qr.size;row++){
    for(let col=0;col<qr.size;col++){
     if(qr.getModule(col,row))draw(col+border,row+border);
    }
   }
  }
  return {x,y,width,scale,modules};
 }
 function drawShareCard({r,f,url,change,cashValue,nav,scope,basket},text,rect,qr){
  const hasCash=finite(cashValue),changeColor=value=>value>0?'#b84b35':value<0?'#187564':cardMuted;
  rect(0,0,cardWidth,cardHeight,'#f5f8f0');
  text(64,91,38,'韭点半气象站',cardInk,700);
  text(64,137,23,'涨跌有冷暖，资金有风向',cardMuted);
  rect(54,182,972,617,'white',28);
  text(88,239,22,'每日 ETF 观测 · '+r.date+' · Asia/Shanghai',cardMuted);
  text(88,301,35,f.name,cardInk,700);
  text(88,343,24,f.code+' · '+(f.exchange==='SSE'?'沪市':'深市')+' · 交易所日披露口径',cardMuted);
  text(88,421,24,nav?'份额变动金额估算（净值）':'净申赎金额估算',cardMuted);
  text(88,482,49,hasCash?signedAmount(cashValue)+' 亿元':'—',changeColor(cashValue),700);
  if(!hasCash&&nav&&f.core)text(160,482,24,r.date===state.data.latest_data_date&&state.data.nav_state==='pending_disclosure'?'净值待披露':'净值未取得',cardMuted);
  text(88,552,24,'较上一交易日变化',cardMuted);
  text(88,609,46,percent(change.pct),changeColor(change.pct),650);
  text(88,650,21,shareUnits(change.delta),changeColor(change.delta));
  text(88,721,22,'ETF份额合计  '+amount(r.shares)+' 亿份',cardMuted);
  text(88,773,18,'比较前日 '+(r.previous_date||'缺失')+'；缺值显示 —，不填零。',cardMuted);
  text(64,852,23,hasCash?(nav?'估算 = 相邻日份额差 × 同日单位净值':'估算 = 相邻日份额差 × 当日实际收盘价'):'本图展示日终披露份额及相邻日份额变化',cardInk,600);
  text(64,891,20,'不是现金流、成交额或特定机构交易。',cardMuted);
  text(64,929,20,hasCash?(nav?'数据来源：交易所份额及基金法定单位净值披露。':'数据来源：沪深交易所官方日披露与日终行情。'):'数据来源：沪深交易所官方每日ETF规模披露。',cardMuted);
  text(64,1007,25,'扫码查看该 ETF 与数据日',cardInk,650);
  text(64,1049,17,location.origin === 'https://weather.notbotlabs.com' ? 'weather.notbotlabs.com' : 'ninghan-notbot.github.io/jiudianban-weather/',cardMuted);
  text(64,1090,19,scope+' · '+basket,cardMuted);
  text(64,1166,17,'仅供市场观察，不构成投资建议',cardMuted);
  qr(cardQR(url));
 }
 function shareSVG(card){
  const body=[];
  drawShareCard(card,
   (x,y,size,value,fill,weight=400)=>body.push(`<text x="${x}" y="${y}" fill="${fill}" font-size="${size}" font-weight="${weight}">${esc(value)}</text>`),
   (x,y,w,h,fill,radius=0)=>body.push(`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${radius}" fill="${fill}"/>`),
   ({x,y,width,scale,modules})=>{
    const path=[];
    modules((col,row)=>path.push(`M${col},${row}h1v1h-1z`));
    body.push(`<g transform="translate(${x},${y})"><rect width="${width}" height="${width}" fill="white"/><path d="${path.join('')}" fill="${cardInk}" transform="scale(${scale})" shape-rendering="crispEdges"/></g>`);
   });
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${cardWidth}" height="${cardHeight}" viewBox="0 0 ${cardWidth} ${cardHeight}"><g font-family="${cardFont}">${body.join('')}</g></svg>`;
 }
 function shareCanvas(card){
  const canvas=document.createElement('canvas');
  canvas.width=cardWidth;
  canvas.height=cardHeight;
  const context=canvas.getContext('2d');
  drawShareCard(card,
   (x,y,size,value,fill,weight=400)=>{
    context.fillStyle=fill;
    context.font=`${weight>=650?700:weight} ${size}px "Noto Sans CJK SC","Noto Sans SC",${cardFont}`;
    context.fillText(value,x,y,cardWidth-x-64);
   },
   (x,y,w,h,fill,radius=0)=>{
    context.fillStyle=fill;
    if(!radius){context.fillRect(x,y,w,h);return;}
    context.beginPath();
    context.moveTo(x+radius,y);
    context.arcTo(x+w,y,x+w,y+h,radius);
    context.arcTo(x+w,y+h,x,y+h,radius);
    context.arcTo(x,y+h,x,y,radius);
    context.arcTo(x,y,x+w,y,radius);
    context.closePath();
    context.fill();
   },
   ({x,y,width,scale,modules})=>{
    context.fillStyle='white';
    context.fillRect(x,y,width,width);
    context.fillStyle=cardInk;
    modules((col,row)=>context.fillRect(x+col*scale,y+row*scale,scale,scale));
   });
  return canvas;
 }
 function showWechatCard(card){
  const target=new URL(card.url);
  const endpoint=new URL('/public/share-card-hd.png',location.origin === 'https://weather.notbotlabs.com' ? location.origin : 'https://jiudianban-weather-test.jiudianban-market-weather.workers.dev');
  endpoint.search=target.search;
  endpoint.searchParams.set('layout','hierarchy-1');
  const alt=esc(card.r.date+' · '+card.f.code+' ETF 观测图卡');
  modalShare('每日观测图卡',`<p id="daily-card-status" role="status">正在读取图卡…</p><button type="button" class="btn" id="save-wechat-card" disabled>保存图片</button><img id="daily-card-image" alt="${alt}" hidden><p><a href="${esc(target.href)}">打开对应日期的基金页面</a></p>`);
  const image=$('#daily-card-image'),status=$('#daily-card-status'),dialog=$('#share-dialog');
  const active=()=>dialog.open&&image.isConnected;
  const save=$('#save-wechat-card'),filename='韭点半-'+card.f.code+'-'+card.r.date+'.png';
  const canOfferFile=typeof navigator.share==='function'&&typeof navigator.canShare==='function'&&typeof File==='function';
  const longPress='请长按图卡，在微信菜单中选择保存图片。';
  let file=null,fileSource='',attempt=0;
  function previewMenu(source,current){
   if(!current())return;
   const unavailable=()=>{
    if(current())status.textContent='当前无法打开图片保存菜单，可尝试长按图卡保存。';
   };
   if(source!==endpoint.href){
    save.hidden=true;
    status.textContent=longPress;
    return;
   }
   const tip='请在微信图片预览的菜单中选择保存图片。';
   function bridgePreview(){
    if(!current())return;
    if(typeof window.WeixinJSBridge?.invoke==='function'){
     try{
      status.textContent=tip;
      window.WeixinJSBridge.invoke('imagePreview',{current:source,urls:[source]},res=>{
       if(/fail|denied|not exist|not support/i.test(res?.err_msg||res?.errMsg||''))unavailable();
      });
      return;
     }catch{}
    }
    unavailable();
   }
   if(typeof window.wx?.previewImage==='function'){
    try{
     status.textContent=tip;
     window.wx.previewImage({current:source,urls:[source],fail:bridgePreview});
     return;
    }catch{}
   }
   bridgePreview();
  }
  save.addEventListener('click',()=>{
   if(!active()||save.disabled)return;
   const source=image.src,click=++attempt;
   const current=()=>active()&&attempt===click&&image.src===source;
   if(!file||fileSource!==source){previewMenu(source,current);return;}
   const shareFailed=err=>{
    if(!current())return;
    if(err?.name==='AbortError')status.textContent='已关闭系统分享菜单，可再次点击「保存图片」。';
    else previewMenu(source,current);
   };
   try{
    const sheet=navigator.share({files:[file]});
    status.textContent='可在系统分享菜单中选择可用的保存或转发选项。';
    Promise.resolve(sheet).catch(shareFailed);
   }catch(err){shareFailed(err);}
  });
  async function ready(message){
   if(!active())return;
   const source=image.src,load=++attempt;
   const current=()=>active()&&attempt===load&&image.src===source;
   image.hidden=false;
   status.textContent=message;
   save.disabled=true;
   file=null;
   fileSource='';
   if(canOfferFile){
    const controller=typeof AbortController==='function'?new AbortController():null;
    let expired=false;
    const timeout=setTimeout(()=>{
     expired=true;
     if(current())save.disabled=false;
     controller?.abort();
    },4000);
    try{
     const response=await fetch(source,{credentials:'omit',referrerPolicy:'no-referrer',signal:controller?.signal});
     const type=(response.headers.get('Content-Type')||'').split(';')[0].trim().toLowerCase();
     if(!expired&&current()&&response.ok&&type==='image/png'){
      const candidate=new File([await response.blob()],filename,{type:'image/png'});
      if(!expired&&current()&&candidate.size&&navigator.canShare({files:[candidate]})){
       file=candidate;
       fileSource=source;
      }
     }
    }catch{}finally{clearTimeout(timeout);}
   }
   if(current())save.disabled=false;
  }
  function usePreview(){
   if(!active())return;
   status.textContent='正在生成所选基金的图卡…';
   save.hidden=true;
   image.onload=null;
   image.onerror=failed;
   function failed(){
    if(!active())return;
    image.hidden=true;
    status.textContent='图卡暂时无法显示，可打开对应日期的基金页面。';
   }
   try{
    const canvas=shareCanvas(card);
    const source=canvas.toDataURL('image/png');
    if(!source.startsWith('data:image/png;base64,')){failed();return;}
    image.onload=()=>{
     if(!active())return;
     image.hidden=false;
     status.textContent=longPress;
     if(!canOfferFile||typeof canvas.toBlob!=='function')return;
     canvas.toBlob(blob=>{
      if(!active()||image.src!==source||!blob?.size)return;
      try{
       const candidate=new File([blob],filename,{type:'image/png'});
       if(!navigator.canShare({files:[candidate]}))return;
       file=candidate;
       fileSource=source;
       save.hidden=false;
       save.disabled=false;
       status.textContent='可点击「保存图片」，也可长按图卡保存。';
      }catch{}
     },'image/png');
    };
    image.src=source;
   }catch{failed();}
  }
  if(/Android/i.test(navigator.userAgent)){usePreview();return;}
  const timer=setTimeout(usePreview,12000);
  dialog.addEventListener('close',()=>clearTimeout(timer),{once:true});
  image.onload=()=>{clearTimeout(timer);ready('可点击「保存图片」打开保存选项。');};
  image.onerror=()=>{clearTimeout(timer);usePreview();};
  image.referrerPolicy='no-referrer';
  image.src=endpoint.href;
 }
 function showShareCard(){try{const card=shareCardData();if(/MicroMessenger/i.test(navigator.userAgent)){showWechatCard(card);return;}const svg=shareSVG(card);if(svgURL)URL.revokeObjectURL(svgURL);svgURL=URL.createObjectURL(new Blob([svg],{type:'image/svg+xml;charset=utf-8'}));modalShare('每日观测图卡',`<p>数据日 ${esc(state.date)} · ${esc(state.selected)}。二维码在浏览器本地生成，指向当前 ETF 与日期，不向外部二维码服务发送链接。</p><img id="daily-card-image" src="${svgURL}" alt="${esc(state.date)} 每日ETF份额与估算图卡"><div class="share-tools"><a class="btn" id="download-daily-svg" href="${svgURL}" download="韭点半-${state.selected}-${state.date}.svg">下载 SVG</a><button class="btn" id="save-daily-png">生成 PNG</button></div>`);$('#download-daily-svg').addEventListener('click',()=>document.dispatchEvent(new CustomEvent('jdb:share')));$('#save-daily-png').addEventListener('click',()=>{const img=new Image();img.onload=()=>{const canvas=document.createElement('canvas');canvas.width=1080;canvas.height=1200;canvas.getContext('2d').drawImage(img,0,0);canvas.toBlob(blob=>{if(!blob){toast('PNG生成失败，请使用SVG');return;}if(pngURL)URL.revokeObjectURL(pngURL);pngURL=URL.createObjectURL(blob);$('#daily-card-image').src=pngURL;const a=document.createElement('a');a.href=pngURL;a.download=`韭点半-${state.selected}-${state.date}.png`;a.click();document.dispatchEvent(new CustomEvent('jdb:share'));toast('PNG 已生成');},'image/png');};img.onerror=()=>toast('图卡生成失败，请重试');img.src=svgURL;});}catch(e){toast(e.message);}}
 $('#copy-link').addEventListener('click',copyLink);$('#share-page').addEventListener('click',sharePage);$('#share-card').addEventListener('click',showShareCard);$('#close-share').addEventListener('click',()=>$('#share-dialog').close());

 $('#cost-fund').addEventListener('change',renderModels);
 $('#index-choice').addEventListener('change',e=>{state.index=e.target.value;renderMarket();});
 $('#refresh').addEventListener('click',load);$('#date').addEventListener('change',e=>{if(!/^\d{4}-\d{2}-\d{2}$/.test(e.target.value))return;state.followLatest=false;state.date=e.target.value;render();});
 $('#prev').addEventListener('click',()=>{const i=state.data.calendar.dates.indexOf(state.date);if(i>0){state.followLatest=false;state.date=state.data.calendar.dates[i-1];render();}});$('#next').addEventListener('click',()=>{const dates=state.data.calendar.dates,i=dates.indexOf(state.date);if(i>=0&&i<dates.length-1){state.followLatest=false;state.date=dates[i+1];render();}});
 document.querySelectorAll('input[name="scope"]').forEach(r=>r.addEventListener('change',()=>{state.scope=r.value;render();}));document.querySelectorAll('input[name="metric"]').forEach(r=>r.addEventListener('change',()=>{state.metric=r.value;renderHistory();}));
 $('#range').addEventListener('change',e=>{state.range=e.target.value;renderHistory();});$('#search').addEventListener('input',e=>{state.query=e.target.value;renderFunds(selectedDay());});$('#basket').addEventListener('change',e=>{state.basket=e.target.value;render();});$('#selected-fund').addEventListener('change',e=>{state.selected=e.target.value;render();});
 document.addEventListener('click',e=>{const b=e.target.closest('[data-basket]'),f=e.target.closest('[data-fund]'),sort=e.target.closest('[data-sort]'),clear=e.target.closest('[data-action="clear-basket"]');if(b){state.basket=b.dataset.basket;state.query='';$('#search').value='';render();$('#funds').scrollIntoView({behavior:'smooth'});}else if(f){state.selected=f.dataset.fund;render();$('#history').scrollIntoView({behavior:'smooth'});}else if(sort){state.direction=state.sort===sort.dataset.sort?-state.direction:-1;state.sort=sort.dataset.sort;renderFunds(selectedDay());toast('已按'+sort.textContent.trim()+(state.direction===-1?'降序':'升序')+'排列，缺值置后');}else if(clear){state.basket='all';state.query='';$('#search').value='';render();}});
 let resize;window.addEventListener('resize',()=>{clearTimeout(resize);resize=setTimeout(()=>{if(state.data){renderOverview(selectedDay());renderMarket();renderHistory();renderModels();}},120);});
 load();
})();
