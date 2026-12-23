(() => {
  'use strict';
  const site = location.origin;
  const config = new Map([
    ['https://ninghan-notbot.github.io', {
      base: '/jiudianban-weather/',
      endpoint: 'https://jiudianban-weather-test.jiudianban-market-weather.workers.dev/api/v1/events'
    }],
    ['https://weather.notbotlabs.com', {base: '/', endpoint: '/api/v1/events'}]
  ]).get(site);
  if (!config) return;
  const {base, endpoint} = config;
  const views = new Map([
    [base, 'daily'], [base + 'index.html', 'daily'],
    [base + 'disclosures.html', 'disclosures'], [base + 'market-indices.html', 'indices']
  ]);
  const view = views.get(location.pathname);
  if (!view) return;
  let previouslyDeclined = false;
  try {
    previouslyDeclined = localStorage.getItem('jdb-analytics-consent') === 'no';
    localStorage.removeItem('jdb-last-visit');
  } catch {
    // If privacy preferences cannot be read, skip collection.
    return;
  }
  if (previouslyDeclined || navigator.globalPrivacyControl === true ||
      [navigator.doNotTrack, window.doNotTrack, navigator.msDoNotTrack].some(v => v === '1' || v === 'yes')) return;

  const params = new URLSearchParams(location.search);
  const source = params.get('utm_source');
  const qa = ['acceptance', 'qa', 'engineering'].includes(source) || params.get('qa') === '1';
  // Keep engineering navigation separate without storing a browser identifier.
  if (qa) {
    const markLink = link => {
      if (link.getAttribute('href')?.startsWith('#')) return;
      const target = new URL(link.href, location.href);
      if (target.origin !== site || !views.has(target.pathname) || target.searchParams.get('qa') === '1') return;
      target.searchParams.set('qa', '1');
      link.href = target.href;
    };
    const markLinks = node => {
      if (!(node instanceof Element)) return;
      if (node.matches('a[href]')) markLink(node);
      node.querySelectorAll('a[href]').forEach(markLink);
    };
    markLinks(document.documentElement);
    new MutationObserver(changes => {
      for (const change of changes) {
        if (change.type === 'attributes' && change.target.matches('a[href]')) markLink(change.target);
        else change.addedNodes.forEach(markLinks);
      }
    }).observe(document.documentElement, {subtree:true, childList:true, attributes:true, attributeFilter:['href']});
  }

  const channel = qa ? 'qa' : source === 'wechat' || /MicroMessenger/i.test(navigator.userAgent)
    ? 'wechat' : source === 'x' ? 'x' : document.referrer ? 'other' : 'direct';
  function send(kind) {
    fetch(endpoint, {method:'POST', credentials:'omit', referrerPolicy:'no-referrer',
      headers:{'Content-Type':'application/json'}, keepalive:true,
      body:JSON.stringify({kind, channel, view})}).catch(() => {});
  }
  function countWhenVisible() {
    if (document.visibilityState !== 'visible') return;
    document.removeEventListener('visibilitychange', countWhenVisible);
    send('pageview');
    const navigation = performance.getEntriesByType('navigation')[0];
    if (navigation && navigation.type !== 'navigate') return;
    if (document.referrer) {
      const previous = new URL(document.referrer);
      if (previous.origin === site && previous.pathname.startsWith(base)) return;
    }
    send('visit');
  }
  if (document.visibilityState === 'visible') countWhenVisible();
  else document.addEventListener('visibilitychange', countWhenVisible);
})();
