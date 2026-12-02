(() => {
  'use strict';
  const base = '/jiudianban-weather/';
  const endpoint = location.origin === 'https://ninghan-notbot.github.io'
    ? 'https://jiudianban-weather-test.jiudianban-market-weather.workers.dev/api/v1/events'
    : '/api/v1/events';
  const route = location.pathname.split('/').pop();
  const initialView = {'market-indices.html':'indices','disclosures.html':'disclosures','index.html':'daily','':'daily','etf-observatory.html':'daily'}[route];
  if (!initialView) return;
  const allowedViews = new Set(['daily','observations','today','flows','volume','history','disclosures','indices','margin','futures','cost','shares']);
  const consent = () => {try {return localStorage.getItem('jdb-analytics-consent') === 'yes';} catch {return false;}};
  const source = new URLSearchParams(location.search).get('utm_source');
  let qa = source === 'acceptance';
  try {if(qa)sessionStorage.setItem('jdb-qa','1'); qa = qa || sessionStorage.getItem('jdb-qa') === '1';} catch {}
  const channel = qa ? 'qa' : source === 'wechat' || /MicroMessenger/i.test(navigator.userAgent) ? 'wechat' : source === 'x' ? 'x' : document.referrer ? 'other' : 'direct';
  let currentView = initialView, lastRecordedView = null, recordedEntry = false;
  function record(kind,view) {
    if (!consent()) return;
    fetch(endpoint,{method:'POST',credentials:'omit',referrerPolicy:'no-referrer',headers:{'Content-Type':'application/json'},keepalive:true,
      body:JSON.stringify({kind,channel,view})}).then(r=>{if(!r.ok)throw Error('HTTP '+r.status); return r.json();}).then(data=>{
      if(data.ok!==true)throw Error('not recorded');
      document.dispatchEvent(new CustomEvent('jdb:statistics-delivery',{detail:{ok:true}}));
    }).catch(()=>document.dispatchEvent(new CustomEvent('jdb:statistics-delivery',{detail:{ok:false}})));
  }
  function track(view) {
    if (!allowedViews.has(view)) return;
    currentView=view;
    if (!consent() || lastRecordedView===view) return;
    lastRecordedView=view;record('pageview',view);
    if(recordedEntry)return;
    recordedEntry=true;
    let fromOutside=true;
    try {const previous=new URL(document.referrer);fromOutside=previous.origin!==location.origin || !previous.pathname.startsWith(base);} catch {}
    const navigation=performance.getEntriesByType('navigation')[0];
    if(!fromOutside || (navigation && navigation.type!=='navigate'))return;
    record('visit',view);
    try {
      const previous=Number(localStorage.getItem('jdb-last-visit'));
      if(previous>0 && Date.now()-previous>30*60*1000)record('return',view);
      localStorage.setItem('jdb-last-visit',String(Date.now()));
    } catch {}
  }
  document.addEventListener('jdb:consent-change',()=>{
    if(!consent()){lastRecordedView=null;return;}
    track(currentView);
  });
  document.addEventListener('jdb:view',event=>track(event.detail?.view));
  document.addEventListener('jdb:share',()=>record('share',currentView));
  track(initialView);
})();
