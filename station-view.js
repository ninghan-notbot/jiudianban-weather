(() => {
  'use strict';
  try {
    if (localStorage.getItem('jdb-analytics-consent') !== 'yes') return;
  } catch { return; }
  const route = location.pathname.split('/').pop();
  const view = {'market-indices.html': 'indices', 'disclosures.html': 'disclosures'}[route];
  if (!view) return;
  const endpoint = location.origin === 'https://ninghan-notbot.github.io'
    ? 'https://jiudianban-weather-test.jiudianban-market-weather.workers.dev/api/v1/events'
    : 'api/v1/events';
  const source = new URLSearchParams(location.search).get('utm_source');
  let acceptance = false;
  try {
    if (source === 'acceptance') sessionStorage.setItem('jdb-qa', '1');
    acceptance = sessionStorage.getItem('jdb-qa') === '1';
  } catch {}
  const channel = acceptance ? 'qa' : source === 'wechat' || /MicroMessenger/i.test(navigator.userAgent)
    ? 'wechat' : source === 'x' ? 'x' : document.referrer ? 'other' : 'direct';
  const record = kind => {
    fetch(endpoint, {method: 'POST', credentials: 'omit', referrerPolicy: 'no-referrer',
      headers: {'Content-Type': 'application/json'}, keepalive: true,
      body: JSON.stringify({kind, channel, view})}).catch(() => {});
  };
  record('pageview');
  try {
    const fromOutside = !document.referrer || new URL(document.referrer).origin !== location.origin;
    const navigation = performance.getEntriesByType('navigation')[0];
    if (fromOutside && (!navigation || navigation.type === 'navigate')) {
      record('visit');
      const previous = Number(localStorage.getItem('jdb-last-visit'));
      if (previous && Date.now() - previous > 30 * 60 * 1000) record('return');
      localStorage.setItem('jdb-last-visit', String(Date.now()));
    }
  } catch {}
})();
