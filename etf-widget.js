/* Original integration of the official TradingView embed snippet. No quote extraction or proxy. */
(async()=>{
  'use strict';
  const params=new URLSearchParams(location.search),code=params.get('code')||'510300',kind=params.get('kind')==='financials'?'financials':'price';
  try {
    const response=await fetch('etf-catalog.json');if(!response.ok)throw new Error('目录暂时不可用');
    const catalog=await response.json(),fund=catalog.funds.find(r=>r.code===code);if(!fund)throw new Error('该代码不在观察目录中');
    const symbol=fund.exchange+':'+fund.code,credit=document.querySelector('#widget-credit');credit.href=fund.tradingview_url;credit.textContent=fund.code+(kind==='financials'?' fundamentals':' chart');
    document.title=fund.name+' · TradingView 原厂图';
    const options=kind==='financials'?{colorTheme:'light',isTransparent:false,displayMode:'adaptive',width:'100%',height:'100%',symbol,locale:'zh_CN'}:{autosize:true,symbol,interval:'D',timezone:'Asia/Shanghai',theme:'light',style:'1',locale:'zh_CN',allow_symbol_change:false,hide_side_toolbar:true,hide_top_toolbar:false,hide_volume:false,save_image:false,calendar:false,withdateranges:true,range:'12M',support_host:'https://www.tradingview.com'};
    const script=document.createElement('script');script.type='text/javascript';script.async=true;script.src='https://s3.tradingview.com/external-embedding/'+(kind==='financials'?'embed-widget-financials.js':'embed-widget-advanced-chart.js');script.textContent=JSON.stringify(options);
    script.onerror=()=>{document.querySelector('#widget-error').textContent='原厂脚本未能载入。请使用页面下方 TradingView 原站入口。';};
    document.querySelector('#widget-host').appendChild(script);
  } catch(error){document.querySelector('#widget-error').textContent=error.message||'组件暂不可用';}
})();
