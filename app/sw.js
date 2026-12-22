const C="nocturne-v7";self.addEventListener("install",e=>e.waitUntil(caches.open(C).then(c=>c.addAll(["./","index.html","demo/heather.m4a","demo/heather.jpg","demo/heather.lrc"])).then(()=>self.skipWaiting())));
self.addEventListener("activate",e=>e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k!==C).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));
self.addEventListener("fetch",e=>{if(e.request.method!=="GET"||e.request.headers.has("range"))return;
 const nav=e.request.mode==="navigate";
 e.respondWith(nav?fetch(e.request).catch(()=>caches.match("index.html"))
  :caches.match(e.request).then(r=>r||fetch(e.request).then(n=>{const cp=n.clone();
   caches.open(C).then(c=>c.put(e.request,cp));return n}).catch(()=>r)))});
