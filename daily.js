(() => {
 'use strict';
 const $=s=>document.querySelector(s),esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const finite=x=>typeof x==='number'&&Number.isFinite(x),num=(x,d=2)=>finite(x)?new Intl.NumberFormat('zh-CN',{minimumFractionDigits:d,maximumFractionDigits:d}).format(x):'—';
 const amount=x=>num(finite(x)?x/1e8:null),signed=x=>finite(x)?(x>0?'+':'')+num(x):'—',signedAmount=x=>signed(finite(x)?x/1e8:null),tone=x=>finite(x)?x>0?'up':x<0?'down':'neutral':'neutral';
 const state={data:null,date:null,scope:'core',basket:'all',query:'',selected:'510300',index:'000001',metric:'shares',range:'all',sort:'estimated_net_yuan',direction:-1};
 let toastTimer;
 function toast(s){$('#toast').textContent=s;$('#toast').classList.add('show');clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('#toast').classList.remove('show'),4500);}
 const empty=s=>`<div class="empty">${esc(s)}</div>`;
 const time=s=>s?new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}).format(new Date(s)):'未记录';
 function queryState(){const p=new URLSearchParams(location.search);if(p.get('scope')==='all')state.scope='all';if(p.get('date'))state.date=p.get('date');if(state.data.catalog.some(f=>f.code===(p.get('code')||p.get('fund'))))state.selected=(p.get('code')||p.get('fund'));if(state.data.baskets.some(b=>b.name===p.get('basket')))state.basket=p.get('basket');}
 function remember(){const u=new URL(location.href);u.searchParams.set('date',state.date);u.searchParams.set('code',state.selected);u.searchParams.delete('fund');u.searchParams.set('scope',state.scope);if(state.basket!=='all')u.searchParams.set('basket',state.basket);else u.searchParams.delete('basket');history.replaceState(null,'',u.pathname+u.search+u.hash);}
 function chart(rows,key,{unit='亿元',scale=1e8,bars=false,breaks=true,overlay=null}={}){
  const values=rows.map(r=>finite(r[key])?r[key]/scale:null),good=values.filter(finite);
  if(!good.length)return empty('所选日期范围没有可核验的'+unit+'数据；缺值保留为空。');
  const W=innerWidth<760?360:640,H=230,p={l:47,r:14,t:24,b:32},iw=W-p.l-p.r,ih=H-p.t-p.b;
  let lo=Math.min(...good,...(bars?[0]:[])),hi=Math.max(...good,...(bars?[0]:[]));if(overlay){const other=rows.map(r=>finite(r[overlay])?r[overlay]/scale:null).filter(finite);if(other.length){lo=Math.min(lo,...other);hi=Math.max(hi,...other);}}const span=hi-lo||Math.max(Math.abs(hi)*.04,1);lo-=span*.1;hi+=span*.1;
  const x=i=>p.l+(rows.length===1?iw/2:i/(rows.length-1)*iw),y=v=>p.t+(hi-v)/(hi-lo)*ih;
  let body='';for(let i=0;i<=3;i++){const v=lo+(hi-lo)*i/3,Y=y(v);body+=`<line class="chart-grid" x1="${p.l}" x2="${W-p.r}" y1="${Y}" y2="${Y}"/><text x="${p.l-6}" y="${Y+4}" text-anchor="end">${num(v,Math.abs(v)>=100?0:1)}</text>`;}
  if(lo<=0&&hi>=0)body+=`<line class="chart-zero" x1="${p.l}" x2="${W-p.r}" y1="${y(0)}" y2="${y(0)}"/>`;
  if(bars){const bw=Math.max(3,Math.min(24,iw/Math.max(1,rows.length)*.65));values.forEach((v,i)=>{if(v===null)return;const h=Math.max(1,Math.abs(y(v)-y(0)));body+=`<rect x="${x(i)-bw/2}" y="${Math.min(y(v),y(0))}" width="${bw}" height="${h}" rx="1.5" fill="${v<0?'#328778':'#c86750'}"><title>${rows[i].date}：${signed(v)} ${unit}</title></rect>`;});}
  else{let d='',last=false;values.forEach((v,i)=>{if(v===null){last=false;return;}d+=(last&&(!breaks||!rows[i].line_break_before)?'L':'M')+x(i).toFixed(2)+' '+y(v).toFixed(2)+' ';last=true;});body+=`<path class="chart-line" d="${d}"/>`;values.forEach((v,i)=>{if(v!==null)body+=`<circle cx="${x(i)}" cy="${y(v)}" r="2.5" fill="#1d7664"><title>${rows[i].date}：${num(v)} ${unit}</title></circle>`;});}
  if(overlay){let d='',last=false;rows.forEach((r,i)=>{const v=finite(r[overlay])?r[overlay]/scale:null;if(v===null){last=false;return;}d+=(last&&!r.line_break_before?'L':'M')+x(i).toFixed(2)+' '+y(v).toFixed(2)+' ';last=true;});body+=`<path d="${d}" fill="none" stroke="#a0aa4e" stroke-width="2" stroke-dasharray="5 3"/>`;}
  const ticks=[...new Set([0,Math.floor((rows.length-1)/2),rows.length-1])];for(const i of ticks)body+=`<text x="${x(i)}" y="${H-8}" text-anchor="${i===0?'start':i===rows.length-1?'end':'middle'}">${rows[i].date.slice(5)}</text>`;
  body+=`<text x="${p.l}" y="13">${esc(unit)} · ${good.length}/${rows.length} 个有效日</text>`;
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(rows[0].date+' 至 '+rows.at(-1).date+'，'+unit+'，有效'+good.length+'日；详细值见逐日表')}">${body}</svg>`;
 }
 function rowFor(day,code){return day?.rows.find(r=>r.code===code);}
 function selectedDay(){return state.data.daily.find(d=>d.date===state.date);}
 function summary(day){return state.scope==='core'?day?.core_summary:day?.all_summary;}
 function renderOverview(day){
  const s=summary(day),scope=state.scope==='core'?'核心 34 只':'全部 37 只';
  const card=(label,value,unit,meta,highlight=false,cls='')=>`<article class="kpi${highlight?' highlight':''}"><div class="label">${label}</div><div><strong class="${cls}">${value}</strong><span class="unit">${unit}</span></div><div class="meta">${meta}</div></article>`;
  $('#kpis').innerHTML=card('净申赎金额估算',signedAmount(s?.estimated_net_yuan),'亿元',`${scope} · 同日份额差及价格 ${s?.estimate_coverage??0}/${s?.expected??(state.scope==='core'?34:37)} 只<br>份额差 × 当日收盘价；估算不等于现金流。`,true)+card('日披露份额合计',amount(s?.shares),'亿份',`${scope} · 本日份额 ${s?.shares_coverage??0}/${s?.expected??(state.scope==='core'?34:37)} 只`)+card('相邻交易日份额变化',signedAmount(s?.delta_shares),'亿份',`可比前值 ${s?.delta_coverage??0}/${s?.expected??(state.scope==='core'?34:37)} 只 · 不跨缺失交易日`,false,tone(s?.delta_shares));
  const rows=state.data.daily.filter(d=>d.date<=state.date).slice(-20).map(d=>({date:d.date,estimated_net_yuan:summary(d).estimated_net_yuan}));
  $('#trend-chart').innerHTML=chart(rows,'estimated_net_yuan',{bars:true});$('#trend-range').textContent=rows.length?rows[0].date.slice(5)+' — '+rows.at(-1).date.slice(5):'无日期';
  $('#breadth').innerHTML=s?`<div class="breadth-row"><span>增加</span><strong class="up">${s.rising}</strong></div><div class="breadth-row"><span>减少</span><strong class="down">${s.falling}</strong></div><div class="breadth-row"><span>不变</span><strong class="neutral">${s.unchanged}</strong></div><div class="breadth-bar">${[[s.rising,'#c86750'],[s.falling,'#328778'],[s.unchanged,'#acb99c'],[s.expected-s.delta_coverage,'#dbe2d6']].map(([n,c])=>`<span style="width:${n/s.expected*100}%;background:${c}"></span>`).join('')}</div><p class="caption">${scope} · 份额可比 ${s.delta_coverage}/${s.expected} 只${s.expected>s.delta_coverage?' · 缺可比 '+(s.expected-s.delta_coverage)+' 只':''}</p>`:empty('该日没有样本，份额分布不填零。');
 }
 function renderBaskets(day){$('#basket-grid').innerHTML=state.data.baskets.map(b=>{const r=day?.baskets.find(x=>x.name===b.name);return `<button class="basket-card" data-basket="${esc(b.name)}" aria-pressed="${state.basket===b.name}"><span class="basket-top"><strong>${esc(b.name)}</strong><span>${b.codes.length} 只</span></span><span class="basket-value ${tone(r?.estimated_net_yuan)}">${signedAmount(r?.estimated_net_yuan)}<small>亿元</small></span><p>份额变化 ${signedAmount(r?.delta_shares)} 亿份<br>金额覆盖 ${r?.estimate_coverage??0}/${b.codes.length} · 份额 ${r?.shares_coverage??0}/${b.codes.length}</p></button>`;}).join('');}
 function renderFunds(day){
  const b=state.data.baskets.find(b=>b.name===state.basket),q=state.query.trim().toLowerCase();
  const funds=state.data.catalog.filter(f=>(state.scope==='all'||f.core)&&(!b||b.codes.includes(f.code))&&(!q||[f.code,f.name,f.basket].some(x=>x.toLowerCase().includes(q))));
  funds.sort((a,b)=>{const x=rowFor(day,a.code)?.[state.sort],y=rowFor(day,b.code)?.[state.sort];return finite(x)&&finite(y)?(x-y)*state.direction:finite(x)?-1:finite(y)?1:a.code.localeCompare(b.code);});
  $('#fund-count').textContent=funds.length+' / '+(state.scope==='core'?34:37)+' 只';
  $('#fund-rows').innerHTML=funds.length?funds.map(f=>{const r=rowFor(day,f.code);return `<tr class="${f.code===state.selected?'selected':''}"><td><button class="fund-link" data-fund="${f.code}">${esc(f.name)}</button><small>${f.code} · ${f.core?'核心':'扩展'} · ${f.exchange==='SSE'?'沪市':'深市'}</small></td><td>${amount(r?.shares)}</td><td class="${tone(r?.delta_shares)}">${signedAmount(r?.delta_shares)}</td><td>${num(r?.close,3)}</td><td class="${tone(r?.estimated_net_yuan)}">${signedAmount(r?.estimated_net_yuan)}</td><td><span class="quality ${r?.quality==='complete'?'':'partial'}" title="${esc(r?.issues.join('；')||'同日、前值和价格已齐')}">${r?.quality==='complete'?'完整':'缺值'}</span></td></tr>`;}).join(''):'<tr><td colspan="6">没有匹配的 ETF。请清空搜索或调整篮子。</td></tr>';
 }
 function renderHistory(){
  const f=state.data.catalog.find(f=>f.code===state.selected),def={shares:{unit:'亿份',scale:1e8},delta_shares:{unit:'亿份',scale:1e8,bars:true},estimated_net_yuan:{unit:'亿元',scale:1e8,bars:true},close:{unit:'元',scale:1,overlay:'ma60'},bias_pct:{unit:'%',scale:1,bars:true}}[state.metric];
  let rows=state.data.daily.filter(d=>d.date<=state.date).map(d=>rowFor(d,state.selected));if(state.range!=='all')rows=rows.slice(-Number(state.range));
  $('#history-title').textContent=f.name+' · '+f.code;$('#fund-chart').innerHTML=chart(rows,state.metric,def);
  $('#history-note').textContent=rows.length?`${rows[0].date} 至 ${rows.at(-1).date} · ${rows.length} 个真实交易日样本；缺值断开，不跨缺失日连线。${state.metric==='close'?'实线为未复权收盘，虚线为连续60交易日均价；不等同含分红总回报。':state.metric==='bias_pct'?'MA60必须60个连续有效交易日；乖离=(收盘/MA60-1)×100%，不足留空。':state.metric==='estimated_net_yuan'?'按日份额差 × 同日收盘价，估算不是现金流。':'交易所日披露口径；不能与季报全部份额拼接。'}`:'所选日期之前没有真实样本。';
  $('#history-rows').innerHTML=rows.slice().reverse().map(r=>`<tr><td>${r.date}</td><td>${r.previous_date||'—'}</td><td>${amount(r.shares)}</td><td class="${tone(r.delta_shares)}">${signedAmount(r.delta_shares)}</td><td>${num(r.close,3)}</td><td class="${tone(r.estimated_net_yuan)}">${signedAmount(r.estimated_net_yuan)}</td><td title="${esc(r.issues.join('；'))}">${r.quality==='complete'?'完整':esc(r.issues.join('；'))}</td></tr>`).join('');
 }

 function turnoverView(data,selectedDate){
  const source=data?.market_turnover;if(!source)return null;const matches=(source.history||[]).filter(p=>p.date===selectedDate);const d=matches.length===1?matches[0]:source;if(!Array.isArray(d.markets))return null;
  const iso=x=>/^\d{4}-\d{2}-\d{2}$/.test(x||''),markets=['SSE','SZSE'].map(market=>{const matches=d.markets.filter(m=>m.market===market);return matches.length===1?matches[0]:{market,date:null,turnover_yuan:null};});
  const complete=d.complete===true&&iso(d.date)&&markets.every(m=>m.date===d.date&&finite(m.turnover_yuan)&&m.turnover_yuan>=0)&&finite(d.total_turnover_yuan)&&d.total_turnover_yuan>=0;
  return {date:iso(d.date)?d.date:null,complete,total:complete?d.total_turnover_yuan:null,markets,selectedDate,differentDate:d.date!==selectedDate,scope:typeof source.market_scope==='string'?source.market_scope:''};
 }
 function renderTurnover(){
  const v=turnoverView(state.data,state.date);$('#market-turnover').hidden=!v;if(!v)return;
  $('#turnover-date-note').textContent='成交额资料日 '+(v.date||'未记录')+' · Asia/Shanghai。'+(v.differentDate?'与所选 ETF 数据日 '+state.date+' 不同；所选日暂无成交额记录，独立展示最近归档日。':'与所选 ETF 数据日相同。')+'这是已披露日终成交额，不是盘中值或全天预测。';
  const cell=(label,value,note)=>`<div><span>${label}</span><strong>${amount(value)}</strong><small>${esc(note)}</small></div>`;
  $('#turnover-kpis').innerHTML=cell('沪深 A 股合计 / 亿元',v.total,v.complete?'同日两所齐全 · '+v.date:'两所同日资料未齐，合计留空')+v.markets.map(m=>cell(m.market==='SSE'?'上交所 A 股 / 亿元':'深交所 A 股 / 亿元',finite(m.turnover_yuan)&&m.turnover_yuan>=0?m.turnover_yuan:null,(m.date||'日期未记录')+' · '+(m.market==='SSE'?'主板 A 股 + 科创板':'主板 A 股 + 创业板'))).join('');
  $('#turnover-scope').textContent=(v.scope?v.scope+'。':'')+'不含北交所、B股、回购，以及单列基金、债券、期权。显示保留2位小数；合计按原表最粗精度100万元（0.01亿元）取整。来源：上交所、深交所官方市场概况；成交额不是ETF份额变化或净申赎。';
  $('#turnover-source').innerHTML=(state.data.market_turnover.sources||[]).filter(s=>['sse_turnover','szse_turnover'].includes(s.id)).map(s=>`<a href="${s.id==='sse_turnover'?'https://www.sse.com.cn/':'https://www.szse.cn/'}" target="_blank" rel="noopener noreferrer">${esc(s.name)}</a>：${esc(s.navigation||'官网市场概况')}`).join('；');
 }
 function renderMarket(){
  renderTurnover();
  const market=state.data.market||{catalog:[],history:[]},meta=market.catalog.find(r=>r.code===state.index),all=market.history.filter(r=>r.code===state.index&&r.date<=state.date),rows=all.slice(-65),current=all.find(r=>r.date===state.date);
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
 function renderFreshness(){const notes=freshnessMessages(state.data);$('#freshness-note').hidden=!notes.length;$('#freshness-note').textContent=notes.join(' ');}
 function costPoint(model,code,date){
  if(code==='core')return model.points?.find(p=>p.date===date)||null;
  const i=model.dates?.indexOf(date),values=model.funds?.find(f=>f.code===code)?.points?.[i];
  if(!Array.isArray(values))return null;
  return Object.fromEntries(model.fund_columns.map((key,n)=>[key,values[n]??null]));
 }
 function renderModels(){
  const index=state.data.share_index,model=state.data.cost_simulation;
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
  $('#hero-date').textContent=state.date;$('#hero-meta').textContent='日终份额 · 北京时间';$('#day-note').textContent=day?`观测日 ${day.date} · 比较前日 ${day.previous_date||'无已核前值'} · 样本窗口 ${d.coverage.from} 至 ${d.coverage.to}（${d.coverage.days}个交易日）`:`${state.date} 没有已采集样本；不自动取邻近日期、不回填。`;
  document.querySelectorAll('input[name="scope"]').forEach(r=>r.checked=r.value===state.scope);$('#basket').value=state.basket;$('#selected-fund').value=state.selected;
  renderOverview(day);renderMarket();renderBaskets(day);renderFunds(day);renderHistory();renderModels();renderFreshness();remember();
 }
 async function load(){
  $('#refresh').disabled=true;try{
   const response=await fetch('daily-data.v1.json',{cache:'no-store'});if(!response.ok)throw new Error('HTTP '+response.status);const data=await response.json();
   if(data.schema_version!=='jiudianban.daily.v1'||!Array.isArray(data.daily)||data.catalog?.length!==37)throw new Error('数据契约不匹配');
   if(data.mode==='research'&&!/^(localhost|127\.0\.0\.1|\[::1\])$/.test(location.hostname))throw new Error('研究数据仅限本机，拒绝在公开域名渲染');
   const initial=!state.data;state.data=data;if(initial)queryState();state.date=state.date||data.latest_data_date;
   $('#environment').innerHTML=data.mode==='research'?'<strong>私人研究候选 · 真实历史样本</strong>　仅在本机运行，数据未获公开发布结论；这里不是已上线产品。':'<strong>每日日终观测</strong>　交易所日披露份额 × 同日收盘价；净申赎为估算，实际日期与覆盖见下方。';
   $('#update-note').textContent=`最新数据日 ${data.latest_data_date}；份额源快照记录 ${time(data.source_snapshot_at)}；价格采集 ${time(data.price_observed_at)}（北京时间）；候选生成 ${time(data.generated_at)}。当前是静态快照，刷新只重读文件，不代表已自动采集新行情。`;
   $('#legacy-link').hidden=data.mode!=='research';$('#basket').innerHTML='<option value="all">全部篮子</option>'+data.baskets.map(b=>`<option value="${esc(b.name)}">${esc(b.name)} · ${b.codes.length}只</option>`).join('');$('#selected-fund').innerHTML=data.catalog.map(f=>`<option value="${f.code}">${f.code} · ${esc(f.name)}</option>`).join('');
   $('#sources-list').innerHTML=data.sources.map(s=>`<article><h3>${esc(s.name)}</h3><p>${esc(s.scope)}。状态：${esc(s.permission==='private_research_only'?'仅限私人研究':s.permission)}。</p><a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.id==='sse'||s.id==='official_sse_price'?'上海证券交易所':s.id==='szse'||s.id==='official_szse_price'?'深圳证券交易所':s.name)}</a><p>${s.id==='sse'?'官网导航：数据 → 基金数据 → ETF规模':s.id==='szse'?'官网导航：市场数据 → 基金数据 → 基金规模 → ETF规模':'同一代码同一交易日的实际未复权收盘价；不以净值或当前价格替代历史。'}</p></article>`).join('');
   $('#index-choice').innerHTML=(data.market?.catalog||[]).map(f=>`<option value="${f.code}">${esc(f.name)} · ${f.code}</option>`).join('');if(!data.market?.catalog?.some(f=>f.code===state.index))state.index=data.market?.catalog?.[0]?.code||'';$('#index-choice').value=state.index;
   $('#error').hidden=true;render();
  }catch(e){$('#error').hidden=false;$('#error').textContent='读取失败：'+e.message+(state.data?'。继续保留上一份已知快照，日期未改变。':'。未显示任何模拟数据，请重试。');}finally{$('#refresh').disabled=false;}
 }

 let svgURL=null,pngURL=null;
 function shareURL(){const u=new URL('https://ninghan-notbot.github.io/jiudianban-weather/');u.searchParams.set('code',state.selected);u.searchParams.set('date',state.date);return u.href;}
 function modalShare(title,content){$('#share-title').textContent=title;$('#share-content').innerHTML=content;$('#share-dialog').showModal();}
 async function copyLink(){if(!state.data||state.data.mode!=='public'){toast('私人研究候选不生成正式推广链接');return;}try{await navigator.clipboard.writeText(shareURL());toast('已复制所选 ETF 与真实数据日期的公开链接');}catch{modalShare('复制观察链接',`<p>长按或选中下方链接复制。</p><input class="copy-input" readonly aria-label="当前每日观察链接" value="${esc(shareURL())}">`);}}
 async function sharePage(){if(!state.data||state.data.mode!=='public'){toast('私人研究候选不生成正式推广链接');return;}if(/MicroMessenger/i.test(navigator.userAgent)){modalShare('在微信中分享','<p>点击微信右上角“···”，选择“发送给朋友”或“分享到朋友圈”。无需离开微信内置浏览器。也可使用首页“复制链接”。</p>');return;}if(navigator.share){try{await navigator.share({title:'韭点半气象站｜每日 ETF 风向',text:state.date+' · 涨跌有冷暖，资金有风向。',url:shareURL()});return;}catch(e){if(e.name==='AbortError')return;}}await copyLink();}
 function qrMarkup(url,x,y,box=218){const qr=qrcodegen.QrCode.encodeText(url,qrcodegen.QrCode.Ecc.MEDIUM),border=4,size=qr.size+border*2,scale=Math.floor(box/size),actual=scale*size,offset=Math.floor((box-actual)/2),p=[];for(let row=0;row<qr.size;row++)for(let col=0;col<qr.size;col++)if(qr.getModule(col,row))p.push(`M${col+border},${row+border}h1v1h-1z`);return `<g transform="translate(${x+offset},${y+offset})"><rect width="${actual}" height="${actual}" fill="white"/><path d="${p.join('')}" fill="#123c36" transform="scale(${scale})" shape-rendering="crispEdges"/></g>`;}
 function shareSVG(){
  const day=selectedDay(),r=rowFor(day,state.selected),f=state.data.catalog.find(f=>f.code===state.selected);
  if(state.data.mode!=='public'||!r||!finite(r.shares))throw new Error('所选日期无可公开的日份额，不能生成图卡');
  const t=(x,y,size,text,fill='#123c36',weight=400)=>`<text x="${x}" y="${y}" fill="${fill}" font-size="${size}" font-weight="${weight}">${esc(text)}</text>`;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="1200" viewBox="0 0 1080 1200"><rect width="1080" height="1200" fill="#f5f8f0"/><g font-family="PingFang SC,Microsoft YaHei,Arial,sans-serif">${t(64,91,38,'韭点半气象站','#123c36',700)}${t(64,137,23,'涨跌有冷暖，资金有风向','#667b73')}<g transform="translate(918 58) scale(1.55)" fill="none" stroke="#123c36" stroke-width="3"><path d="M6 31V11l13 20V11M28 11v20m14-20v20M28 21h14"/><path d="M4 38h40" stroke="#a4b86c"/></g><rect x="54" y="182" width="972" height="617" rx="28" fill="white"/>${t(88,239,22,'每日 ETF 观测 · '+r.date+' · Asia/Shanghai','#667b73')}${t(88,301,35,f.name,'#123c36',700)}${t(88,343,24,f.code+' · '+(f.exchange==='SSE'?'沪市':'深市')+' · 交易所日披露口径','#667b73')}${t(88,412,24,'日披露份额','#667b73')}${t(88,477,57,amount(r.shares)+' 亿份','#123c36',700)}${t(88,544,24,'相邻交易日份额变化','#667b73')}${t(88,600,46,signedAmount(r.delta_shares)+' 亿份',r.delta_shares<0?'#187564':'#b84b35',650)}${t(88,667,24,'按收盘价估算净申赎','#667b73')}${t(88,728,49,signedAmount(r.estimated_net_yuan)+' 亿元',r.estimated_net_yuan<0?'#187564':'#b84b35',700)}${t(88,773,18,'比较前日 '+(r.previous_date||'缺失')+'；缺值显示 —，不填零。','#667b73')}${t(64,852,23,'估算 = 相邻日份额差 × 当日实际收盘价','#123c36',600)}${t(64,891,20,'不是现金流、成交额或特定机构交易。','#667b73')}${t(64,929,20,'数据来源：沪深交易所官方日披露与日终行情。','#667b73')}${t(64,1007,25,'扫码查看该 ETF 与数据日','#123c36',650)}${t(64,1049,17,'ninghan-notbot.github.io/jiudianban-weather/','#667b73')}${t(64,1129,22,'Designed & Built by NH','#123c36',650)}${t(64,1166,17,'A Strategy Lab Project · 仅供市场观察，不构成投资建议','#667b73')}${qrMarkup(shareURL(),790,934)}</g></svg>`;
 }
 function showShareCard(){try{const svg=shareSVG();if(svgURL)URL.revokeObjectURL(svgURL);svgURL=URL.createObjectURL(new Blob([svg],{type:'image/svg+xml;charset=utf-8'}));modalShare('每日观测图卡',`<p>数据日 ${esc(state.date)} · ${esc(state.selected)}。二维码在浏览器本地生成，指向当前 ETF 与日期，不向外部二维码服务发送链接。</p><img id="daily-card-image" src="${svgURL}" alt="${esc(state.date)} 每日ETF份额与估算图卡"><div class="share-tools"><a class="btn" href="${svgURL}" download="韭点半-${state.selected}-${state.date}.svg">下载 SVG</a><button class="btn" id="save-daily-png">生成 PNG</button></div><p>微信内可在生成 PNG 后长按保存图片；分享网页请点微信右上角“···”。</p>`);$('#save-daily-png').addEventListener('click',()=>{const img=new Image();img.onload=()=>{const canvas=document.createElement('canvas');canvas.width=1080;canvas.height=1200;canvas.getContext('2d').drawImage(img,0,0);canvas.toBlob(blob=>{if(!blob){toast('PNG生成失败，请使用SVG');return;}if(pngURL)URL.revokeObjectURL(pngURL);pngURL=URL.createObjectURL(blob);$('#daily-card-image').src=pngURL;const a=document.createElement('a');a.href=pngURL;a.download=`韭点半-${state.selected}-${state.date}.png`;a.click();toast('PNG已生成，微信内也可长按图片保存');},'image/png');};img.onerror=()=>toast('图卡生成失败，请重试');img.src=svgURL;});}catch(e){toast(e.message);}}
 $('#copy-link').addEventListener('click',copyLink);$('#share-page').addEventListener('click',sharePage);$('#share-card').addEventListener('click',showShareCard);$('#close-share').addEventListener('click',()=>$('#share-dialog').close());

 $('#cost-fund').addEventListener('change',renderModels);
 $('#index-choice').addEventListener('change',e=>{state.index=e.target.value;renderMarket();});
 $('#refresh').addEventListener('click',load);$('#date').addEventListener('change',e=>{if(!/^\d{4}-\d{2}-\d{2}$/.test(e.target.value))return;state.date=e.target.value;render();});
 $('#prev').addEventListener('click',()=>{const i=state.data.calendar.dates.indexOf(state.date);if(i>0){state.date=state.data.calendar.dates[i-1];render();}});$('#next').addEventListener('click',()=>{const dates=state.data.calendar.dates,i=dates.indexOf(state.date);if(i>=0&&i<dates.length-1){state.date=dates[i+1];render();}});
 document.querySelectorAll('input[name="scope"]').forEach(r=>r.addEventListener('change',()=>{state.scope=r.value;render();}));document.querySelectorAll('input[name="metric"]').forEach(r=>r.addEventListener('change',()=>{state.metric=r.value;renderHistory();}));
 $('#range').addEventListener('change',e=>{state.range=e.target.value;renderHistory();});$('#search').addEventListener('input',e=>{state.query=e.target.value;renderFunds(selectedDay());});$('#basket').addEventListener('change',e=>{state.basket=e.target.value;render();});$('#selected-fund').addEventListener('change',e=>{state.selected=e.target.value;render();});
 document.addEventListener('click',e=>{const b=e.target.closest('[data-basket]'),f=e.target.closest('[data-fund]'),sort=e.target.closest('[data-sort]'),clear=e.target.closest('[data-action="clear-basket"]');if(b){state.basket=b.dataset.basket;state.query='';$('#search').value='';render();$('#funds').scrollIntoView({behavior:'smooth'});}else if(f){state.selected=f.dataset.fund;render();$('#history').scrollIntoView({behavior:'smooth'});}else if(sort){state.direction=state.sort===sort.dataset.sort?-state.direction:-1;state.sort=sort.dataset.sort;renderFunds(selectedDay());toast('已按'+sort.textContent.trim()+(state.direction===-1?'降序':'升序')+'排列，缺值置后');}else if(clear){state.basket='all';state.query='';$('#search').value='';render();}});
 let resize;window.addEventListener('resize',()=>{clearTimeout(resize);resize=setTimeout(()=>{if(state.data){renderOverview(selectedDay());renderMarket();renderHistory();renderModels();}},120);});
 load();
})();
