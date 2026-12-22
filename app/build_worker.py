import base64, json, pathlib
root=pathlib.Path(__file__).parent
assets={
 "/":("text/html;charset=utf-8","index.html"),
 "/index.html":("text/html;charset=utf-8","index.html"),
 "/manifest.webmanifest":("application/manifest+json","manifest.webmanifest"),
 "/sw.js":("text/javascript;charset=utf-8","sw.js"),
 "/demo/heather.m4a":("audio/mp4","demo/heather.m4a"),
 "/demo/heather.jpg":("image/jpeg","demo/heather.jpg"),
 "/demo/heather.lrc":("text/plain;charset=utf-8","demo/heather.lrc"),
 "/demo/cover.png":("image/png","demo/cover.png"),
}
data={k:[ct,base64.b64encode((root/f).read_bytes()).decode()] for k,(ct,f) in assets.items()}
worker='''const ASSETS='''+json.dumps(data)+''';
function b64(s){const bin=atob(s);const b=new Uint8Array(bin.length);
 for(let i=0;i<bin.length;i++)b[i]=bin.charCodeAt(i);return b}

async function spotify(id){
 if(!/^[A-Za-z0-9]{10,40}$/.test(id))return Response.json({error:"bad id"},{status:400,headers:{"access-control-allow-origin":"*"}});
 const r=await fetch("https://open.spotify.com/embed/playlist/"+id,{headers:{"user-agent":"Mozilla/5.0"}});
 if(!r.ok)return Response.json({error:"spotify "+r.status},{status:502,headers:{"access-control-allow-origin":"*"}});
 const html=await r.text();
 const m=html.match(/<script id="__NEXT_DATA__" type="application\/json">([\s\S]*?)<\/script>/);
 if(!m)return Response.json({error:"no data"},{status:502,headers:{"access-control-allow-origin":"*"}});
 const ent=JSON.parse(m[1])?.props?.pageProps?.state?.data?.entity;
 if(!ent)return Response.json({error:"no playlist"},{status:404,headers:{"access-control-allow-origin":"*"}});
 return Response.json({name:ent.name||ent.title,owner:ent.subtitle||"Spotify",
  cover:ent.coverArt?.sources?.[0]?.url||null,
  items:(ent.trackList||[]).map(t=>({title:t.title,artist:t.subtitle,
   dur:Math.round((t.duration||0)/1000),explicit:!!t.isExplicit}))},
  {headers:{"cache-control":"public, max-age=3600","access-control-allow-origin":"*"}})}
export default {async fetch(req){
 const url=new URL(req.url);
 if(url.pathname==='/api/spotify')return spotify(url.searchParams.get('id')||'');const a=ASSETS[url.pathname]||ASSETS['/'];
 const bytes=b64(a[1]);const isHtml=a[0].startsWith('text/html');
 const headers={'content-type':a[0],'accept-ranges':'bytes',
  'cache-control':isHtml||url.pathname==='/sw.js'?'no-cache':'public, max-age=86400',
  'x-content-type-options':'nosniff'};
 const range=req.headers.get('range');
 if(range){const m=/bytes=(\\d*)-(\\d*)/.exec(range);
  if(m){let start=m[1]?+m[1]:0;let end=m[2]?+m[2]:bytes.length-1;
   end=Math.min(end,bytes.length-1);
   if(start>end)return new Response(null,{status:416,headers});
   headers['content-range']=`bytes ${start}-${end}/${bytes.length}`;
   headers['content-length']=String(end-start+1);
   return new Response(bytes.slice(start,end+1),{status:206,headers})}}
 headers['content-length']=String(bytes.length);
 return new Response(bytes,{headers})}}
'''
(root/'worker.js').write_text(worker)
print('worker.js',len(worker))
