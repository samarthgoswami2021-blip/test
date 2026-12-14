// Network-only service worker: never cache private pages, API responses or data.
self.addEventListener('install',()=>self.skipWaiting());
self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));
self.addEventListener('fetch',e=>{if(e.request.method==='GET'&&e.request.mode==='navigate')e.respondWith(fetch(e.request).catch(()=>new Response('CreatorVault is offline. Reconnect to access your private workspace.',{headers:{'Content-Type':'text/plain; charset=utf-8'}})))});
