package com.yas.nocturne

import android.content.Context
import android.graphics.BitmapFactory
import android.media.MediaMetadataRetriever
import android.media.audiofx.Equalizer
import android.net.Uri
import android.os.Bundle
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.ui.viewinterop.AndroidView
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.*
import androidx.compose.animation.core.*
import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.foundation.shape.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.*
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.*
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import kotlinx.coroutines.*
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.util.Calendar
import kotlin.math.max

data class Track(val id:String,var title:String,var artist:String,var dur:Int=0,var uri:String="",var cover:String="",var local:Boolean=false,var liked:Boolean=false,var lrc:String="",var ytId:String="")
data class Playlist(val id:String,var name:String,var owner:String="Yassin",var cover:String="",val tracks:MutableList<String> = mutableListOf())
data class LyLine(val time:Float,val text:String)

val Bg=Color(0xFF0A0A0C); val CardC=Color.White.copy(alpha=.055f); val LineC=Color.White.copy(alpha=.09f)
val Txt=Color(0xFFF5F5F7); val Dim=Color(0xFFEBEBF5).copy(alpha=.55f)

class Store(val ctx:Context){
    val tracks=mutableStateListOf<Track>(); val playlists=mutableStateListOf<Playlist>()
    var accent by mutableStateOf(Color(0xFFFA2D48)); var blur by mutableStateOf(1f); var tint by mutableStateOf(1f); var intensity by mutableStateOf(1f)
    var saveGpu by mutableStateOf(false); var light by mutableStateOf(false)
    val prefs=ctx.getSharedPreferences("nocturne",Context.MODE_PRIVATE)
    init{ load() }
    fun seed(){
        val dir=File(ctx.filesDir,"music").apply{mkdirs()}
        val heather=File(dir,"heather.m4a"); if(!heather.exists()) ctx.assets.open("demo/heather.m4a").use{i->heather.outputStream().use{i.copyTo(it)}}
        val cover=File(dir,"heather.jpg"); if(!cover.exists()) ctx.assets.open("demo/heather.jpg").use{i->cover.outputStream().use{i.copyTo(it)}}
        val lrc=ctx.assets.open("demo/heather.lrc").bufferedReader().readText()
        tracks.add(Track("heather","Heather","Conan Gray",198,Uri.fromFile(heather).toString(),Uri.fromFile(cover).toString(),true,false,lrc))
        val nbhd=Playlist("nbhd","NBHD × Chase Atlantic × Arctic Monkeys","Arthur Leywin")
        listOf("Softcore" to "The Neighbourhood","Sweater Weather" to "The Neighbourhood","505" to "Arctic Monkeys","Do I Wanna Know?" to "Arctic Monkeys").forEachIndexed{i,(t,a)->
            val id="seed$i"; tracks.add(Track(id,t,a)); nbhd.tracks.add(id)}
        playlists.add(nbhd)
        val local=Playlist("local","Local files"); local.tracks.add("heather"); playlists.add(local)
        save()
    }
    fun save(){
        val o=JSONObject()
        o.put("tracks",JSONArray().apply{tracks.forEach{t->put(JSONObject().apply{put("id",t.id);put("title",t.title);put("artist",t.artist);put("dur",t.dur);put("uri",t.uri);put("cover",t.cover);put("local",t.local);put("liked",t.liked);put("lrc",t.lrc);put("ytId",t.ytId)})}})
        o.put("playlists",JSONArray().apply{playlists.forEach{p->put(JSONObject().apply{put("id",p.id);put("name",p.name);put("owner",p.owner);put("cover",p.cover);put("tracks",JSONArray(p.tracks))})}})
        File(ctx.filesDir,"library.json").writeText(o.toString())
        prefs.edit().putInt("accent",accent.toArgb()).putFloat("blur",blur).putFloat("tint",tint).putFloat("intensity",intensity)
            .putBoolean("gpu",saveGpu).putBoolean("light",light).apply()
    }
    fun load(){
        accent=Color(prefs.getInt("accent",Color(0xFFFA2D48).toArgb())); blur=prefs.getFloat("blur",1f); tint=prefs.getFloat("tint",1f)
        intensity=prefs.getFloat("intensity",1f); saveGpu=prefs.getBoolean("gpu",false); light=prefs.getBoolean("light",false)
        val f=File(ctx.filesDir,"library.json"); if(!f.exists()){seed();return}
        try{ val o=JSONObject(f.readText()); val ta=o.getJSONArray("tracks")
            for(i in 0 until ta.length()){val t=ta.getJSONObject(i);tracks.add(Track(t.getString("id"),t.getString("title"),t.getString("artist"),t.optInt("dur"),t.optString("uri"),t.optString("cover"),t.optBoolean("local"),t.optBoolean("liked"),t.optString("lrc"),t.optString("ytId")))}
            val pa=o.getJSONArray("playlists")
            for(i in 0 until pa.length()){val p=pa.getJSONObject(i);val pl=Playlist(p.getString("id"),p.getString("name"),p.optString("owner","Yassin"),p.optString("cover"))
                val arr=p.getJSONArray("tracks");for(j in 0 until arr.length())pl.tracks.add(arr.getString(j));playlists.add(pl)}
            if(tracks.isEmpty()) seed()
        }catch(e:Exception){ tracks.clear();playlists.clear();seed() }
    }
    fun track(id:String)=tracks.firstOrNull{it.id==id}
}

suspend fun httpGet(url:String):String=withContext(Dispatchers.IO){
    val c=URL(url).openConnection() as HttpURLConnection; c.connectTimeout=15000;c.readTimeout=20000
    c.setRequestProperty("User-Agent","Nocturne/2.0"); c.inputStream.bufferedReader().readText()
}
fun parseLrc(s:String):List<LyLine>{
    val r=Regex("""\[(\d+):(\d+(?:\.\d+)?)\](.*)"""); val out=mutableListOf<LyLine>()
    s.lines().forEach{l->r.find(l)?.let{m->val t=m.groupValues[1].toFloat()*60+m.groupValues[2].toFloat();val txt=m.groupValues[3].trim();if(txt.isNotEmpty())out.add(LyLine(t,txt))}}
    return out.sortedBy{it.time}
}
fun fmt(sec:Int):String="${sec/60}:${(sec%60).toString().padStart(2,'0')}"

@Composable fun Cover(uri:String,modifier:Modifier,iconSize:Dp=28.dp){
    val ctx=LocalContext.current; var bmp by remember(uri){mutableStateOf<ImageBitmap?>(null)}
    LaunchedEffect(uri){ if(uri.isNotEmpty()) withContext(Dispatchers.IO){
        try{ val bytes=if(uri.startsWith("http")) URL(uri).openStream().readBytes()
            else ctx.contentResolver.openInputStream(Uri.parse(uri))?.readBytes()
            bytes?.let{bmp=BitmapFactory.decodeByteArray(it,0,it.size)?.asImageBitmap()} }catch(e:Exception){}
    }}
    Box(modifier.background(Color(0xFF1C1C20)),contentAlignment=Alignment.Center){
        if(bmp!=null) Image(bmp!!,null,Modifier.fillMaxSize(),contentScale=ContentScale.Crop)
        else Icon(Icons.Filled.MusicNote,null,tint=Dim,modifier=Modifier.size(iconSize))
    }
}
@Composable fun Glass(modifier:Modifier=Modifier,store:Store,radius:Dp=26.dp,content:@Composable BoxScope.()->Unit){
    Box(modifier.clip(RoundedCornerShape(radius))
        .background(Brush.verticalGradient(listOf(Color.White.copy(alpha=.10f*store.intensity),Color.White.copy(alpha=.04f))))
        .border(1.dp,Color.White.copy(alpha=.12f),RoundedCornerShape(radius)),content=content)
}


// ---- Online streaming via the OFFICIAL YouTube embed player (no download, no cache) ----
object StreamCtl{
    var web:WebView?=null
    var onTime:((Float,Float,Boolean)->Unit)?=null
    fun play(){web?.evaluateJavascript("try{ytp.playVideo()}catch(e){}",null)}
    fun pause(){web?.evaluateJavascript("try{ytp.pauseVideo()}catch(e){}",null)}
    fun seek(sec:Float){web?.evaluateJavascript("try{ytp.seekTo($sec,true)}catch(e){}",null)}
}
class YtBridge{
    @JavascriptInterface fun time(pos:Double,dur:Double,state:Int){
        StreamCtl.onTime?.invoke(pos.toFloat(),dur.toFloat(),state==1)
    }
}
suspend fun findYouTubeId(t:Track):String{
    if(t.ytId.isNotEmpty()) return t.ytId
    val q=URLEncoder.encode("${t.artist} ${t.title} official audio","UTF-8")
    val html=httpGet("https://www.youtube.com/results?search_query=$q")
    val id=Regex(""""videoId":"([A-Za-z0-9_-]{11})"""").find(html)?.groupValues?.get(1) ?: ""
    if(id.isNotEmpty()) t.ytId=id
    return id
}
@Composable fun YouTubeEmbed(videoId:String,modifier:Modifier){
    AndroidView(factory={ctx->
        WebView(ctx).apply{
            settings.javaScriptEnabled=true
            settings.domStorageEnabled=true
            settings.mediaPlaybackRequiresUserGesture=false
            webChromeClient=WebChromeClient()
            webViewClient=WebViewClient()
            addJavascriptInterface(YtBridge(),"AndroidBridge")
            StreamCtl.web=this
            val html="""<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
            <style>html,body{margin:0;background:#000;height:100%}#p{width:100%;height:100%}</style></head>
            <body><div id="p"></div><script src="https://www.youtube.com/iframe_api"></script><script>
            var ytp;function onYouTubeIframeAPIReady(){ytp=new YT.Player('p',{videoId:'$videoId',
            playerVars:{autoplay:1,playsinline:1,rel:0},
            events:{onReady:function(e){e.target.playVideo();
            setInterval(function(){try{AndroidBridge.time(ytp.getCurrentTime(),ytp.getDuration(),ytp.getPlayerState())}catch(x){}},400);}}});}
            </script></body></html>"""
            loadDataWithBaseURL("https://www.youtube.com",html,"text/html","UTF-8",null)
        }
    },modifier=modifier)
}

class MainActivity:ComponentActivity(){
    override fun onCreate(b:Bundle?){ super.onCreate(b); setContent{ App() } }
}

@Composable fun App(){
    val ctx=LocalContext.current
    val store=remember{Store(ctx)}
    val player=remember{ExoPlayer.Builder(ctx).build()}
    var tab by remember{mutableStateOf(0)} //0 home 1 search 2 library 3 friends/settings
    var openPlaylist by remember{mutableStateOf<Playlist?>(null)}
    var showPlayer by remember{mutableStateOf(false)}
    var currentId by remember{mutableStateOf("heather")}
    var playing by remember{mutableStateOf(false)}
    var pos by remember{mutableStateOf(0f)}; var dur by remember{mutableStateOf(198f)}
    var queue by remember{mutableStateOf<List<String>>(listOf("heather"))}
    var toast by remember{mutableStateOf("")}
    var streamId by remember{mutableStateOf("")}   // YouTube video id when streaming online
    var streamTitle by remember{mutableStateOf("")}
    var shuffle by remember{mutableStateOf(false)}; var repeat by remember{mutableStateOf(false)}
    val scope=rememberCoroutineScope()
    DisposableEffect(Unit){ onDispose{player.release()} }
    LaunchedEffect(Unit){ while(true){ if(streamId.isEmpty()){pos=player.currentPosition/1000f; if(player.duration>0)dur=player.duration/1000f; playing=player.isPlaying} delay(250) } }
    DisposableEffect(streamId){ if(streamId.isNotEmpty()){ StreamCtl.onTime={p,d,pl->pos=p;if(d>0)dur=d;playing=pl} }
        onDispose{ if(streamId.isEmpty())StreamCtl.onTime=null } }
    LaunchedEffect(toast){ if(toast.isNotEmpty()){delay(2600);toast=""} }
    fun playTrack(t:Track,list:List<String>){
        if(t.uri.isEmpty()){
            // Online stream: match to a YouTube video, play in the official embed. Nothing is downloaded or cached.
            currentId=t.id; queue=list; toast="Finding stream…"
            scope.launch{
                try{ val id=findYouTubeId(t)
                    if(id.isEmpty()){toast="No stream found for this track"}
                    else{ player.pause(); streamId=id; streamTitle=t.title; store.save(); showPlayer=true }
                }catch(e:Exception){ toast="Stream search failed — check connection" }
            }
            return
        }
        streamId=""
        queue=list.filter{store.track(it)?.uri?.isNotEmpty()==true}.ifEmpty{listOf(t.id)}
        currentId=t.id
        player.setMediaItems(queue.map{MediaItem.fromUri(store.track(it)!!.uri)},queue.indexOf(t.id).coerceAtLeast(0),0)
        player.shuffleModeEnabled=shuffle; player.repeatMode=if(repeat)Player.REPEAT_MODE_ONE else Player.REPEAT_MODE_OFF
        player.prepare(); player.play()
    }
    val current=store.track(currentId)?:store.tracks.firstOrNull()
    MaterialTheme(colorScheme=darkColorScheme(primary=store.accent,background=Bg,surface=Color(0xFF141417),onBackground=Txt,onSurface=Txt)){
    Box(Modifier.fillMaxSize().background(if(store.light)Color(0xFFF2F2F7) else Bg)){
        // ambient colour glow (blurred blobs = real blur layer behind glass)
        Box(Modifier.fillMaxSize().then(if(store.saveGpu)Modifier else Modifier.blur(90.dp))){
            Box(Modifier.size(420.dp).offset(x=180.dp,y=(-120).dp).background(Color(0xFF7C3AED).copy(alpha=.28f*store.intensity),CircleShape))
            Box(Modifier.size(380.dp).offset(x=(-160).dp,y=260.dp).background(store.accent.copy(alpha=.16f*store.intensity),CircleShape))
            Box(Modifier.size(300.dp).offset(x=220.dp,y=620.dp).background(Color(0xFF0EA5E9).copy(alpha=.12f*store.intensity),CircleShape))
        }
        AnimatedContent(targetState=tab to openPlaylist?.id,transitionSpec={
            (fadeIn(spring(stiffness=Spring.StiffnessMediumLow))+slideInHorizontally(spring(stiffness=Spring.StiffnessMediumLow)){it/8})
                .togetherWith(fadeOut(tween(160)))
        },label="tab"){ (t,_) ->
            when{
                openPlaylist!=null->PlaylistScreen(store,openPlaylist!!,currentId,{openPlaylist=null},{tr,list->playTrack(tr,list)},{toast=it})
                t==0->HomeScreen(store,current,playing,{showPlayer=true},{if(player.isPlaying)player.pause() else if(player.mediaItemCount==0&&current!=null)playTrack(current,listOf(current.id)) else player.play()},
                    {openPlaylist=it},{tr,list->playTrack(tr,list)},{tab=2})
                t==1->SearchScreen(store,currentId,{tr,list->playTrack(tr,list)},{openPlaylist=it})
                t==2->LibraryScreen(store,currentId,{openPlaylist=it},{tr,list->playTrack(tr,list)},{toast=it})
                else->SettingsScreen(store,{toast=it})
            }
        }
        if(streamId.isNotEmpty()&&!showPlayer){
            Box(Modifier.align(Alignment.BottomEnd).padding(end=14.dp,bottom=196.dp).width(168.dp).aspectRatio(16f/9f)
                .clip(RoundedCornerShape(14.dp)).border(1.dp,Color.White.copy(alpha=.2f),RoundedCornerShape(14.dp))
                .clickable{showPlayer=true}){ YouTubeEmbed(streamId,Modifier.fillMaxSize()) }
        }
        // floating glass dock: mini player + nav, real blurred backdrop layer
        Column(Modifier.align(Alignment.BottomCenter).fillMaxWidth().padding(horizontal=10.dp).padding(bottom=12.dp)){
            if(current!=null){
                Box{
                    if(!store.saveGpu) Box(Modifier.matchParentSize().clip(RoundedCornerShape(26.dp)).blur((34*store.blur).dp)
                        .background(Brush.horizontalGradient(listOf(Color(0xFF7C3AED).copy(alpha=.35f),store.accent.copy(alpha=.30f),Color(0xFF0EA5E9).copy(alpha=.25f)))))
                    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(26.dp))
                        .background(Color(0xFF1C1C20).copy(alpha=.55f*store.tint))
                        .border(1.dp,Color.White.copy(alpha=.14f),RoundedCornerShape(26.dp))
                        .clickable{showPlayer=true}.padding(horizontal=14.dp,vertical=10.dp),
                        verticalAlignment=Alignment.CenterVertically){
                        Cover(current.cover,Modifier.size(48.dp).clip(RoundedCornerShape(11.dp)))
                        Spacer(Modifier.width(12.dp))
                        Column(Modifier.weight(1f)){ Text(current.title,fontWeight=FontWeight.SemiBold,maxLines=1,overflow=TextOverflow.Ellipsis)
                            Text(current.artist,color=Dim,fontSize=13.sp,maxLines=1,overflow=TextOverflow.Ellipsis) }
                        IconButton(onClick={player.seekToPreviousMediaItem()}){Icon(Icons.Filled.SkipPrevious,null,Modifier.size(26.dp))}
                        IconButton(onClick={if(streamId.isNotEmpty()){if(playing)StreamCtl.pause() else StreamCtl.play()} else if(player.isPlaying)player.pause() else if(player.mediaItemCount==0)playTrack(current,listOf(current.id)) else player.play()}){
                            Icon(if(playing)Icons.Filled.Pause else Icons.Filled.PlayArrow,null,Modifier.size(28.dp))}
                        IconButton(onClick={player.seekToNextMediaItem()}){Icon(Icons.Filled.SkipNext,null,Modifier.size(26.dp))}
                    }
                    Box(Modifier.align(Alignment.BottomStart).fillMaxWidth(if(dur>0)(pos/dur).coerceIn(0f,1f) else 0f).height(3.dp)
                        .padding(horizontal=16.dp).background(store.accent,RoundedCornerShape(3.dp)))
                }
                Spacer(Modifier.height(10.dp))
            }
            Box{
                if(!store.saveGpu) Box(Modifier.matchParentSize().clip(RoundedCornerShape(30.dp)).blur((34*store.blur).dp)
                    .background(Brush.horizontalGradient(listOf(Color.White.copy(alpha=.18f),store.accent.copy(alpha=.22f)))))
                Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(30.dp))
                    .background(Color(0xFF1C1C20).copy(alpha=.55f*store.tint))
                    .border(1.dp,Color.White.copy(alpha=.13f),RoundedCornerShape(30.dp)).padding(6.dp),
                    horizontalArrangement=Arrangement.SpaceAround){
                    listOf(Triple(Icons.Filled.Home,"Home",0),Triple(Icons.Filled.Search,"Search",1),
                        Triple(Icons.Filled.LibraryMusic,"Library",2),Triple(Icons.Filled.People,"Friends",3)).forEach{(ic,label,i)->
                        val on=tab==i&&openPlaylist==null
                        val scale by animateFloatAsState(if(on)1.06f else 1f,spring(dampingRatio=.55f,stiffness=Spring.StiffnessMedium),label="nav")
                        Column(Modifier.weight(1f).scale(scale).clip(RoundedCornerShape(20.dp))
                            .background(if(on)Color.White.copy(alpha=.10f) else Color.Transparent)
                            .clickable{tab=i;openPlaylist=null}.padding(vertical=7.dp),horizontalAlignment=Alignment.CenterHorizontally){
                            Icon(ic,null,tint=if(on)store.accent else Dim,modifier=Modifier.size(23.dp))
                            Text(label,fontSize=11.sp,fontWeight=FontWeight.SemiBold,color=if(on)Txt else Dim)
                        }
                    }
                }
            }
        }
        AnimatedVisibility(showPlayer,enter=slideInVertically(spring(dampingRatio=.86f,stiffness=Spring.StiffnessMediumLow)){it},
            exit=slideOutVertically(tween(320)){it}){
            if(current!=null) PlayerScreen(store,current,player,playing,pos,dur,queue,shuffle,repeat,
                {shuffle=!shuffle;player.shuffleModeEnabled=shuffle},{repeat=!repeat;player.repeatMode=if(repeat)Player.REPEAT_MODE_ONE else Player.REPEAT_MODE_OFF},
                {showPlayer=false},{tr->playTrack(tr,queue)},{toast=it},streamId)
        }
        AnimatedVisibility(toast.isNotEmpty(),Modifier.align(Alignment.BottomCenter).padding(bottom=190.dp),
            enter=fadeIn()+slideInVertically{it/2},exit=fadeOut()){
            Box(Modifier.clip(RoundedCornerShape(999.dp)).background(Color(0xFF28282E).copy(alpha=.9f))
                .border(1.dp,Color.White.copy(alpha=.16f),RoundedCornerShape(999.dp)).padding(horizontal=22.dp,vertical=13.dp)){
                Text(toast,fontWeight=FontWeight.SemiBold,textAlign=TextAlign.Center) }
        }
    }}
}

@Composable fun Entrance(i:Int,content:@Composable ()->Unit){
    var on by remember{mutableStateOf(false)}; LaunchedEffect(Unit){delay(i*70L);on=true}
    val a by animateFloatAsState(if(on)1f else 0f,spring(stiffness=Spring.StiffnessMediumLow),label="in")
    val y by animateFloatAsState(if(on)0f else 36f,spring(dampingRatio=.8f,stiffness=Spring.StiffnessMediumLow),label="iny")
    Box(Modifier.graphicsLayer{alpha=a;translationY=y}){content()}
}
@Composable fun HomeScreen(store:Store,current:Track?,playing:Boolean,onPlayer:()->Unit,onToggle:()->Unit,
    onPlaylist:(Playlist)->Unit,onPlay:(Track,List<String>)->Unit,onLibrary:()->Unit){
    val hour=Calendar.getInstance().get(Calendar.HOUR_OF_DAY)
    val greet=when{hour<12->"Good morning";hour<18->"Good afternoon";else->"Good evening"}
    LazyColumn(Modifier.fillMaxSize(),contentPadding=PaddingValues(start=18.dp,end=18.dp,top=18.dp,bottom=190.dp)){
        item{ Entrance(0){ Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween,verticalAlignment=Alignment.Top){
            Column{ Text("Nocturne",color=Dim,fontSize=14.sp,fontWeight=FontWeight.SemiBold)
                Text(greet,color=Txt.copy(alpha=.85f),fontSize=21.sp,fontWeight=FontWeight.SemiBold,modifier=Modifier.padding(top=14.dp))
                Text("Yassin",fontSize=44.sp,fontWeight=FontWeight.ExtraBold,letterSpacing=(-1).sp) }
            Box(Modifier.size(44.dp).clip(CircleShape).background(Color.White.copy(alpha=.09f)).border(1.dp,LineC,CircleShape),
                contentAlignment=Alignment.Center){Text("Y",fontWeight=FontWeight.Bold)}
        }}}
        if(current!=null) item{ Entrance(1){ Glass(Modifier.fillMaxWidth().padding(top=22.dp).clickable{onPlayer()},store){
            Row(Modifier.padding(16.dp),verticalAlignment=Alignment.CenterVertically){
                Cover(current.cover,Modifier.size(74.dp).clip(RoundedCornerShape(14.dp)),34.dp); Spacer(Modifier.width(16.dp))
                Column(Modifier.weight(1f)){ Text("NOW PLAYING",color=Dim,fontSize=12.sp,fontWeight=FontWeight.Bold,letterSpacing=2.sp)
                    Text(current.title,fontSize=24.sp,fontWeight=FontWeight.ExtraBold,maxLines=1,overflow=TextOverflow.Ellipsis)
                    Text(current.artist,color=Dim,fontSize=16.sp,maxLines=1,overflow=TextOverflow.Ellipsis) }
                Box(Modifier.size(58.dp).clip(CircleShape).background(Color.White).clickable{onToggle()},contentAlignment=Alignment.Center){
                    Icon(if(playing)Icons.Filled.Pause else Icons.Filled.PlayArrow,null,tint=Color.Black,modifier=Modifier.size(28.dp)) }
            }}}}
        item{ Entrance(2){ Box(Modifier.fillMaxWidth().padding(top=16.dp).clip(RoundedCornerShape(26.dp))
            .background(Brush.linearGradient(listOf(Color(0xFF7C3AED),Color(0xFFC026D3),Color(0xFFF43F5E))))
            .clickable{ val pool=store.tracks.filter{it.uri.isNotEmpty()}; if(pool.isNotEmpty())onPlay(pool.random(),pool.map{it.id}.shuffled()) }
            .padding(18.dp)){
            Row(verticalAlignment=Alignment.CenterVertically){
                Box(Modifier.size(48.dp).clip(RoundedCornerShape(14.dp)).background(Color.Black.copy(alpha=.25f)),contentAlignment=Alignment.Center){
                    Icon(Icons.Filled.GraphicEq,null,Modifier.size(24.dp)) }
                Spacer(Modifier.width(14.dp))
                Column{ Text("Your DJ",fontSize=22.sp,fontWeight=FontWeight.Bold)
                    Text("Songs you love, picked from what you play.",color=Color.White.copy(alpha=.8f),fontSize=14.sp) }
            }}}}
        item{ Row(Modifier.fillMaxWidth().padding(top=30.dp,bottom=14.dp),horizontalArrangement=Arrangement.SpaceBetween,verticalAlignment=Alignment.Bottom){
            Text("Your playlists",fontSize=27.sp,fontWeight=FontWeight.ExtraBold)
            Text("See all",color=Dim,fontSize=15.sp,modifier=Modifier.clickable{onLibrary()}) } }
        val pls=store.playlists.toList()
        items(pls.chunked(3)){ row-> Row(Modifier.fillMaxWidth().padding(bottom=16.dp),horizontalArrangement=Arrangement.spacedBy(14.dp)){
            row.forEach{p-> Column(Modifier.weight(1f).clickable{onPlaylist(p)}){
                PlaylistCover(store,p,Modifier.fillMaxWidth().aspectRatio(1f))
                Text(p.name,fontSize=15.sp,fontWeight=FontWeight.SemiBold,maxLines=1,overflow=TextOverflow.Ellipsis,modifier=Modifier.padding(top=9.dp))
                Text("${p.tracks.size} tracks",color=Dim,fontSize=13.sp) } }
            repeat(3-row.size){Spacer(Modifier.weight(1f))} } }
        item{ Text("Daily Mixes",fontSize=27.sp,fontWeight=FontWeight.ExtraBold,modifier=Modifier.padding(top=14.dp,bottom=14.dp)) }
        item{ Row(horizontalArrangement=Arrangement.spacedBy(16.dp)){
            listOf("Daily Mix 01" to Color(0xFF7C3AED),"Daily Mix 02" to Color(0xFF0EA5E9)).forEach{(n,c)->
                Box(Modifier.weight(1f).aspectRatio(1.35f).clip(RoundedCornerShape(16.dp))
                    .background(Brush.linearGradient(listOf(c,Color.Black))).padding(14.dp),contentAlignment=Alignment.BottomStart){
                    Text(n,fontWeight=FontWeight.Bold,fontSize=17.sp) } } } }
        item{ Text("made by Ghost",color=Dim.copy(alpha=.6f),fontSize=13.sp,textAlign=TextAlign.Center,
            modifier=Modifier.fillMaxWidth().padding(top=44.dp)) }
    }
}
@Composable fun PlaylistCover(store:Store,p:Playlist,modifier:Modifier){
    val covers=p.tracks.mapNotNull{store.track(it)?.cover}.filter{it.isNotEmpty()}.distinct().take(4)
    Box(modifier.clip(RoundedCornerShape(16.dp)).background(Color(0xFF1C1C20))){
        if(p.cover.isNotEmpty()) Cover(p.cover,Modifier.fillMaxSize(),40.dp)
        else if(covers.size>=4) Column(Modifier.fillMaxSize()){ Row(Modifier.weight(1f)){Cover(covers[0],Modifier.weight(1f).fillMaxHeight());Cover(covers[1],Modifier.weight(1f).fillMaxHeight())}
            Row(Modifier.weight(1f)){Cover(covers[2],Modifier.weight(1f).fillMaxHeight());Cover(covers[3],Modifier.weight(1f).fillMaxHeight())} }
        else if(covers.isNotEmpty()) Cover(covers[0],Modifier.fillMaxSize(),40.dp)
        else Box(Modifier.fillMaxSize().background(Brush.linearGradient(listOf(Color(0xFF7C3AED),Color(0xFFF43F5E)))),
            contentAlignment=Alignment.Center){Icon(Icons.Filled.LibraryMusic,null,Modifier.size(40.dp))}
    }
}
@Composable fun TrackRow(store:Store,t:Track,playing:Boolean,onClick:()->Unit){
    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).clickable{onClick()}.padding(horizontal=6.dp,vertical=10.dp),
        verticalAlignment=Alignment.CenterVertically){
        Cover(t.cover,Modifier.size(54.dp).clip(RoundedCornerShape(9.dp))); Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)){ Text(t.title,fontSize=17.sp,fontWeight=FontWeight.SemiBold,
            color=if(playing)store.accent else Txt,maxLines=1,overflow=TextOverflow.Ellipsis)
            Text(t.artist+(if(t.uri.isEmpty())" · stream" else ""),color=Dim,fontSize=14.sp,maxLines=1,overflow=TextOverflow.Ellipsis) }
        if(t.dur>0)Text(fmt(t.dur),color=Dim,fontSize=14.sp)
        Icon(Icons.Filled.MoreVert,null,tint=Dim,modifier=Modifier.padding(start=6.dp))
    }
}

suspend fun importSpotify(store:Store,link:String):String{
    val id=Regex("""playlist/([A-Za-z0-9]+)""").find(link)?.groupValues?.get(1)?:link.trim()
    val d=JSONObject(httpGet("https://kernl-yas.yassin86-khafaje.workers.dev/api/spotify?id=$id"))
    val name=d.optString("name","Imported playlist"); val cover=d.optString("cover")
    val p=Playlist("sp$id",name,d.optString("owner","Spotify"),cover)
    val items=d.getJSONArray("items")
    for(i in 0 until items.length()){ val it=items.getJSONObject(i)
        val tid="sp${id}_$i"
        val existing=store.tracks.firstOrNull{it.title.equals(it.optString("title"),true)&&it.artist.equals(it.optString("artist"),true)}
        if(existing!=null){ if(existing.cover.isEmpty())existing.cover=cover; p.tracks.add(existing.id) }
        else { store.tracks.add(Track(tid,it.optString("title"),it.optString("artist"),it.optInt("dur"),"",cover)); p.tracks.add(tid) }
    }
    store.playlists.removeAll{it.id==p.id}; store.playlists.add(0,p); store.save()
    return "Imported ${p.tracks.size} tracks — $name"
}
@Composable fun ImportButtons(store:Store,onToast:(String)->Unit){
    val ctx=LocalContext.current; val scope=rememberCoroutineScope()
    var showSpot by remember{mutableStateOf(false)}; var link by remember{mutableStateOf("")}; var busy by remember{mutableStateOf(false)}
    val picker=rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()){ uris->
        scope.launch{ var n=0
            withContext(Dispatchers.IO){ val dir=File(ctx.filesDir,"music").apply{mkdirs()}
                uris.forEach{uri-> try{
                    val name=uri.lastPathSegment?.substringAfterLast('/')?:"track"
                    if(name.endsWith(".lrc",true)){ val txt=ctx.contentResolver.openInputStream(uri)?.bufferedReader()?.readText()?:""
                        store.tracks.lastOrNull()?.lrc=txt; return@forEach }
                    val out=File(dir,"${System.currentTimeMillis()}_$name")
                    ctx.contentResolver.openInputStream(uri)?.use{i->out.outputStream().use{i.copyTo(it)}}
                    val r=MediaMetadataRetriever(); r.setDataSource(out.absolutePath)
                    val title=r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_TITLE)?:name.substringBeforeLast('.')
                    val artist=r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_ARTIST)?:"Unknown artist"
                    val dur=(r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull()?:0)/1000
                    var coverPath=""; r.embeddedPicture?.let{pic->val cf=File(dir,out.name+".jpg");cf.writeBytes(pic);coverPath=Uri.fromFile(cf).toString()}
                    r.release()
                    val match=store.tracks.firstOrNull{it.uri.isEmpty()&&it.title.equals(title,true)}
                    if(match!=null){match.uri=Uri.fromFile(out).toString();match.local=true;if(match.cover.isEmpty())match.cover=coverPath;match.dur=dur.toInt()}
                    else store.tracks.add(Track("local${out.name.hashCode()}",title,artist,dur.toInt(),Uri.fromFile(out).toString(),coverPath,true))
                    n++
                }catch(e:Exception){} } }
            store.save(); onToast(if(n>0)"Imported $n local file(s)" else "Nothing imported")
        }
    }
    Row(horizontalArrangement=Arrangement.spacedBy(10.dp)){
        Button(onClick={showSpot=true},colors=ButtonDefaults.buttonColors(containerColor=Color.White,contentColor=Color.Black),
            shape=RoundedCornerShape(999.dp),modifier=Modifier.weight(1f)){Icon(Icons.Filled.CloudDownload,null,Modifier.size(18.dp));Spacer(Modifier.width(7.dp));Text("Import Spotify",fontWeight=FontWeight.Bold)}
        OutlinedButton(onClick={picker.launch(arrayOf("audio/*","text/plain"))},shape=RoundedCornerShape(999.dp),modifier=Modifier.weight(1f)){
            Icon(Icons.Filled.FolderOpen,null,Modifier.size(18.dp));Spacer(Modifier.width(7.dp));Text("Local files",color=Txt,fontWeight=FontWeight.Bold)}
    }
    if(showSpot) AlertDialog(onDismissRequest={showSpot=false},containerColor=Color(0xFF1E1E23),
        title={Text("Import from Spotify")},
        text={Column{ Text("Paste a playlist link. Track list and covers come in; audio matches your local files.",color=Dim)
            Spacer(Modifier.height(12.dp))
            OutlinedTextField(link,{link=it},placeholder={Text("https://open.spotify.com/playlist/…")},singleLine=false,modifier=Modifier.fillMaxWidth())
            if(busy){Spacer(Modifier.height(10.dp));LinearProgressIndicator(Modifier.fillMaxWidth(),color=store.accent)} }},
        confirmButton={ Button(enabled=!busy&&link.isNotBlank(),onClick={busy=true;scope.launch{
            try{onToast(importSpotify(store,link));showSpot=false}catch(e:Exception){onToast("Import failed: ${e.message}")};busy=false }},
            colors=ButtonDefaults.buttonColors(containerColor=Color.White,contentColor=Color.Black)){Text("Import",fontWeight=FontWeight.Bold)} },
        dismissButton={TextButton(onClick={showSpot=false}){Text("Cancel",color=Dim)}})
}
@Composable fun PlaylistScreen(store:Store,p:Playlist,currentId:String,onBack:()->Unit,onPlay:(Track,List<String>)->Unit,onToast:(String)->Unit){
    var q by remember{mutableStateOf("")}
    val list=p.tracks.mapNotNull{store.track(it)}.filter{q.isEmpty()||it.title.contains(q,true)||it.artist.contains(q,true)}
    LazyColumn(Modifier.fillMaxSize(),contentPadding=PaddingValues(start=18.dp,end=18.dp,top=18.dp,bottom=190.dp)){
        item{ Glass(Modifier.clickable{onBack()},store,999.dp){ Row(Modifier.padding(horizontal=18.dp,vertical=9.dp)){
            Icon(Icons.Filled.ArrowBack,null,Modifier.size(17.dp));Spacer(Modifier.width(6.dp));Text("Back",fontWeight=FontWeight.SemiBold) } }
            Box(Modifier.fillMaxWidth().padding(top=26.dp),contentAlignment=Alignment.Center){PlaylistCover(store,p,Modifier.size(300.dp))}
            Text(p.name,fontSize=33.sp,fontWeight=FontWeight.ExtraBold,letterSpacing=(-.5).sp,modifier=Modifier.padding(top=18.dp))
            Text("${p.owner} · ${p.tracks.size} tracks",color=Dim,fontSize=16.sp)
            Spacer(Modifier.height(14.dp)); ImportButtons(store,onToast); Spacer(Modifier.height(14.dp))
            Row(verticalAlignment=Alignment.CenterVertically){
                Box(Modifier.size(64.dp).clip(CircleShape).background(Color.White)
                    .clickable{ list.firstOrNull{it.uri.isNotEmpty()}?.let{onPlay(it,p.tracks)} },contentAlignment=Alignment.Center){
                    Icon(Icons.Filled.PlayArrow,null,tint=Color.Black,modifier=Modifier.size(30.dp)) }
                Spacer(Modifier.width(18.dp)); Icon(Icons.Filled.Shuffle,null,tint=Dim)
                Spacer(Modifier.weight(1f)); Icon(Icons.Filled.Download,null,tint=Dim) }
            Spacer(Modifier.height(14.dp))
            Glass(Modifier.fillMaxWidth(),store,999.dp){ Row(Modifier.padding(horizontal=18.dp,vertical=4.dp),verticalAlignment=Alignment.CenterVertically){
                Icon(Icons.Filled.Search,null,tint=Dim,modifier=Modifier.size(19.dp));Spacer(Modifier.width(9.dp))
                TextField(q,{q=it},placeholder={Text("Search in playlist",color=Dim)},singleLine=true,modifier=Modifier.weight(1f),
                    colors=TextFieldDefaults.colors(focusedContainerColor=Color.Transparent,unfocusedContainerColor=Color.Transparent,
                        focusedIndicatorColor=Color.Transparent,unfocusedIndicatorColor=Color.Transparent)) } }
            Spacer(Modifier.height(8.dp)) }
        items(list,key={it.id}){t-> TrackRow(store,t,t.id==currentId){onPlay(t,p.tracks)} }
        if(list.isEmpty()) item{ Text("No tracks yet. Import from Spotify or add local files.",color=Dim,modifier=Modifier.padding(24.dp)) }
    }
}
@Composable fun SearchScreen(store:Store,currentId:String,onPlay:(Track,List<String>)->Unit,onPlaylist:(Playlist)->Unit){
    var q by remember{mutableStateOf("")}
    LazyColumn(Modifier.fillMaxSize(),contentPadding=PaddingValues(start=18.dp,end=18.dp,top=18.dp,bottom=190.dp)){
        item{ Text("Search",fontSize=34.sp,fontWeight=FontWeight.ExtraBold); Spacer(Modifier.height(14.dp))
            Glass(Modifier.fillMaxWidth(),store,999.dp){ Row(Modifier.padding(horizontal=18.dp,vertical=4.dp),verticalAlignment=Alignment.CenterVertically){
                Icon(Icons.Filled.Search,null,tint=Dim);Spacer(Modifier.width(9.dp))
                TextField(q,{q=it},placeholder={Text("Songs, artists, playlists",color=Dim)},singleLine=true,modifier=Modifier.weight(1f),
                    colors=TextFieldDefaults.colors(focusedContainerColor=Color.Transparent,unfocusedContainerColor=Color.Transparent,
                        focusedIndicatorColor=Color.Transparent,unfocusedIndicatorColor=Color.Transparent)) } }
            Spacer(Modifier.height(16.dp)) }
        val ts=store.tracks.filter{q.isEmpty()||it.title.contains(q,true)||it.artist.contains(q,true)}
        items(ts,key={it.id}){t->TrackRow(store,t,t.id==currentId){onPlay(t,ts.map{it.id})}}
    }
}

@Composable fun LibraryScreen(store:Store,currentId:String,onPlaylist:(Playlist)->Unit,onPlay:(Track,List<String>)->Unit,onToast:(String)->Unit){
    var tab by remember{mutableStateOf(0)}; var grid by remember{mutableStateOf(true)}; var q by remember{mutableStateOf("")}
    LazyColumn(Modifier.fillMaxSize(),contentPadding=PaddingValues(start=18.dp,end=18.dp,top=18.dp,bottom=190.dp)){
        item{ Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween,verticalAlignment=Alignment.CenterVertically){
                Text("Library",fontSize=34.sp,fontWeight=FontWeight.ExtraBold)
                Row(horizontalArrangement=Arrangement.spacedBy(10.dp)){
                    listOf(Icons.Filled.BarChart,Icons.Filled.History).forEach{ic->
                        Box(Modifier.size(44.dp).clip(CircleShape).background(CardC).border(1.dp,LineC,CircleShape),contentAlignment=Alignment.Center){Icon(ic,null,Modifier.size(21.dp))} } } }
            Spacer(Modifier.height(16.dp))
            Glass(Modifier.fillMaxWidth(),store,999.dp){ Row(Modifier.padding(4.dp)){
                listOf("Playlists","Albums","Artists","Downloads").forEachIndexed{i,n->
                    Box(Modifier.weight(1f).clip(RoundedCornerShape(999.dp))
                        .background(if(tab==i)Color.White.copy(alpha=.16f) else Color.Transparent)
                        .clickable{tab=i}.padding(vertical=10.dp),contentAlignment=Alignment.Center){
                        Text(n,fontSize=14.sp,fontWeight=if(tab==i)FontWeight.Bold else FontWeight.Normal,color=if(tab==i)Txt else Dim) } } } }
            Spacer(Modifier.height(14.dp)); ImportButtons(store,onToast); Spacer(Modifier.height(14.dp)) }
        when(tab){
            0->{ val pls=store.playlists.filter{q.isEmpty()||it.name.contains(q,true)}
                item{ Row(verticalAlignment=Alignment.CenterVertically){
                    Glass(Modifier.weight(1f),store,999.dp){ Row(Modifier.padding(horizontal=16.dp,vertical=2.dp),verticalAlignment=Alignment.CenterVertically){
                        Icon(Icons.Filled.Search,null,tint=Dim,modifier=Modifier.size(19.dp));Spacer(Modifier.width(8.dp))
                        TextField(q,{q=it},placeholder={Text("Search playlists",color=Dim)},singleLine=true,modifier=Modifier.weight(1f),
                            colors=TextFieldDefaults.colors(focusedContainerColor=Color.Transparent,unfocusedContainerColor=Color.Transparent,
                                focusedIndicatorColor=Color.Transparent,unfocusedIndicatorColor=Color.Transparent)) } }
                    Spacer(Modifier.width(10.dp))
                    Glass(Modifier.clickable{grid=!grid},store,999.dp){ Row(Modifier.padding(horizontal=16.dp,vertical=13.dp)){
                        Icon(if(grid)Icons.Filled.GridView else Icons.Filled.ViewList,null,Modifier.size(20.dp)) } } }
                    Spacer(Modifier.height(16.dp)) }
                item{ Column(Modifier.fillMaxWidth().clickable{
                        val liked=store.playlists.firstOrNull{it.id=="liked"}?:Playlist("liked","Liked Songs").also{store.playlists.add(it)}
                        liked.tracks.clear();liked.tracks.addAll(store.tracks.filter{it.liked}.map{it.id});onPlaylist(liked) }){
                    Box(Modifier.size(170.dp).clip(RoundedCornerShape(16.dp))
                        .background(Brush.linearGradient(listOf(Color(0xFF4F39F6),Color(0xFFC026D3)))),contentAlignment=Alignment.Center){
                        Icon(Icons.Filled.Favorite,null,Modifier.size(56.dp)) }
                    Text("Liked Songs",fontWeight=FontWeight.SemiBold,fontSize=15.sp,modifier=Modifier.padding(top=9.dp))
                    Text("${store.tracks.count{it.liked}} songs",color=Dim,fontSize=13.sp) }
                    Spacer(Modifier.height(18.dp)) }
                if(grid) items(pls.chunked(2)){row->Row(horizontalArrangement=Arrangement.spacedBy(14.dp),modifier=Modifier.padding(bottom=16.dp)){
                    row.forEach{p->Column(Modifier.weight(1f).clickable{onPlaylist(p)}){
                        PlaylistCover(store,p,Modifier.fillMaxWidth().aspectRatio(1f))
                        Text(p.name,fontWeight=FontWeight.SemiBold,fontSize=15.sp,maxLines=1,overflow=TextOverflow.Ellipsis,modifier=Modifier.padding(top=9.dp))
                        Text("${p.tracks.size} tracks",color=Dim,fontSize=13.sp)}}
                    if(row.size==1)Spacer(Modifier.weight(1f))}}
                else items(pls,key={it.id}){p-> Row(Modifier.fillMaxWidth().clickable{onPlaylist(p)}.padding(vertical=8.dp),verticalAlignment=Alignment.CenterVertically){
                    PlaylistCover(store,p,Modifier.size(56.dp));Spacer(Modifier.width(14.dp))
                    Column(Modifier.weight(1f)){Text(p.name,fontWeight=FontWeight.SemiBold,maxLines=1,overflow=TextOverflow.Ellipsis)
                        Text("${p.tracks.size} tracks",color=Dim,fontSize=13.sp)}
                    Icon(Icons.Filled.ChevronRight,null,tint=Dim) } }
            }
            1->{ val albums=store.tracks.groupBy{it.artist}.entries.toList()
                items(albums){(artist,ts)-> Row(Modifier.fillMaxWidth().padding(vertical=8.dp),verticalAlignment=Alignment.CenterVertically){
                    Cover(ts.first().cover,Modifier.size(56.dp).clip(RoundedCornerShape(9.dp)));Spacer(Modifier.width(14.dp))
                    Column{Text(artist,fontWeight=FontWeight.SemiBold);Text("${ts.size} tracks",color=Dim,fontSize=13.sp)} } } }
            2->{ val artists=store.tracks.map{it.artist}.distinct()
                items(artists){a-> Row(Modifier.fillMaxWidth().padding(vertical=10.dp),verticalAlignment=Alignment.CenterVertically){
                    Box(Modifier.size(52.dp).clip(CircleShape).background(CardC),contentAlignment=Alignment.Center){Icon(Icons.Filled.Person,null)}
                    Spacer(Modifier.width(14.dp));Text(a,fontWeight=FontWeight.SemiBold,fontSize=17.sp) } } }
            else->{ val local=store.tracks.filter{it.local&&it.uri.isNotEmpty()}
                item{ Text("${local.size} songs · ${local.sumOf{it.dur}/60} min · plays offline",color=Dim)
                    Spacer(Modifier.height(14.dp))
                    Row(horizontalArrangement=Arrangement.spacedBy(10.dp)){
                        Button(onClick={local.firstOrNull()?.let{onPlay(it,local.map{t->t.id})}},
                            colors=ButtonDefaults.buttonColors(containerColor=Color.White,contentColor=Color.Black),shape=RoundedCornerShape(999.dp)){
                            Icon(Icons.Filled.PlayArrow,null,Modifier.size(18.dp));Spacer(Modifier.width(6.dp));Text("Play all",fontWeight=FontWeight.Bold)}
                        OutlinedButton(onClick={local.shuffled().firstOrNull()?.let{onPlay(it,local.map{t->t.id}.shuffled())}},shape=RoundedCornerShape(999.dp)){
                            Icon(Icons.Filled.Shuffle,null,tint=Txt,modifier=Modifier.size(18.dp))} }
                    Spacer(Modifier.height(14.dp)) }
                items(local,key={it.id}){t->TrackRow(store,t,t.id==currentId){onPlay(t,local.map{it.id})}} }
        }
    }
}
@Composable fun SetRow(icon:androidx.compose.ui.graphics.vector.ImageVector,title:String,sub:String,onClick:()->Unit={}){
    Row(Modifier.fillMaxWidth().clickable{onClick()}.padding(horizontal=16.dp,vertical=14.dp),verticalAlignment=Alignment.CenterVertically){
        Box(Modifier.size(40.dp).clip(RoundedCornerShape(11.dp)).background(Color.White.copy(alpha=.08f)),contentAlignment=Alignment.Center){
            Icon(icon,null,Modifier.size(20.dp)) }
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)){Text(title,fontWeight=FontWeight.SemiBold,fontSize=16.sp)
            Text(sub,color=Dim,fontSize=13.sp,maxLines=1,overflow=TextOverflow.Ellipsis)}
        Icon(Icons.Filled.ChevronRight,null,tint=Dim,modifier=Modifier.size(18.dp)) }
}
@Composable fun ToggleRow(title:String,sub:String,value:Boolean,onChange:(Boolean)->Unit){
    Row(Modifier.fillMaxWidth().padding(horizontal=16.dp,vertical=12.dp),verticalAlignment=Alignment.CenterVertically){
        Column(Modifier.weight(1f)){Text(title,fontWeight=FontWeight.SemiBold);Text(sub,color=Dim,fontSize=13.sp)}
        Switch(value,onChange,colors=SwitchDefaults.colors(checkedTrackColor=Color(0xFFFA2D48),checkedThumbColor=Color.White)) }
}
@Composable fun SettingsScreen(store:Store,onToast:(String)->Unit){
    var page by remember{mutableStateOf("main")}
    val prefs=store.prefs
    fun bool(k:String,d:Boolean)=prefs.getBoolean(k,d)
    LazyColumn(Modifier.fillMaxSize(),contentPadding=PaddingValues(start=18.dp,end=18.dp,top=18.dp,bottom=190.dp)){
        if(page!="main"){ item{ Glass(Modifier.clickable{page="main"},store,999.dp){Row(Modifier.padding(horizontal=18.dp,vertical=9.dp)){
            Icon(Icons.Filled.ArrowBack,null,Modifier.size(17.dp));Spacer(Modifier.width(6.dp));Text("Back",fontWeight=FontWeight.SemiBold)}}
            Spacer(Modifier.height(16.dp)) } }
        when(page){
            "main"->{
                item{ Text("Nocturne",color=Dim,fontSize=13.sp,fontWeight=FontWeight.SemiBold)
                    Text("Settings",fontSize=34.sp,fontWeight=FontWeight.ExtraBold);Spacer(Modifier.height(16.dp))
                    Glass(Modifier.fillMaxWidth(),store,24.dp){ Row(Modifier.padding(16.dp),verticalAlignment=Alignment.CenterVertically){
                        Box(Modifier.size(56.dp).clip(RoundedCornerShape(14.dp)).background(Color.White.copy(alpha=.10f)),contentAlignment=Alignment.Center){
                            Text("Y",fontSize=22.sp,fontWeight=FontWeight.Bold) }
                        Spacer(Modifier.width(14.dp))
                        Column(Modifier.weight(1f)){Text("YOUR PROFILE",color=Dim,fontSize=11.sp,fontWeight=FontWeight.Bold,letterSpacing=1.5.sp)
                            Text("Yassin",fontSize=20.sp,fontWeight=FontWeight.Bold);Text("@yassin86",color=Dim)}
                        Icon(Icons.Filled.ChevronRight,null,tint=Dim) } }
                    Spacer(Modifier.height(22.dp));Text("Preferences",fontSize=20.sp,fontWeight=FontWeight.Bold);Spacer(Modifier.height(10.dp))
                    Glass(Modifier.fillMaxWidth(),store,24.dp){ Column{
                        SetRow(Icons.Filled.PlayArrow,"Playback","Queue behavior, click actions and audio output."){page="playback"}
                        HorizontalDivider(color=LineC,modifier=Modifier.padding(start=70.dp))
                        SetRow(Icons.Filled.VisibilityOff,"Not interested","Songs and artists you're not interested in."){page="notint"}
                        HorizontalDivider(color=LineC,modifier=Modifier.padding(start=70.dp))
                        SetRow(Icons.Filled.Headphones,"Audio","Select the default audio quality for playback."){page="audio"}
                        HorizontalDivider(color=LineC,modifier=Modifier.padding(start=70.dp))
                        SetRow(Icons.Filled.Language,"Appearance","Select the interface language"){page="appearance"}
                        HorizontalDivider(color=LineC,modifier=Modifier.padding(start=70.dp))
                        SetRow(Icons.Filled.Palette,"Customization","Theme, accent colour, Liquid Glass, wallpaper…"){page="custom"}
                    } }
                    Spacer(Modifier.height(22.dp));Text("Application",fontSize=20.sp,fontWeight=FontWeight.Bold);Spacer(Modifier.height(10.dp))
                    Glass(Modifier.fillMaxWidth(),store,24.dp){ Column{
                        SetRow(Icons.Filled.Storage,"Cache & Storage","Storage breakdown, local cache analytics…"){page="storage"}
                        HorizontalDivider(color=LineC,modifier=Modifier.padding(start=70.dp))
                        SetRow(Icons.Filled.Star,"Features","The main things Nocturne can do."){page="features"}
                        HorizontalDivider(color=LineC,modifier=Modifier.padding(start=70.dp))
                        SetRow(Icons.Filled.Info,"About","Modern music player with synced lyrics."){page="about"}
                    } }
                    Spacer(Modifier.height(26.dp))
                    Text("made by Ghost",color=Dim.copy(alpha=.6f),fontSize=13.sp,textAlign=TextAlign.Center,modifier=Modifier.fillMaxWidth()) }
            }
            "playback"-> item{ Text("Playback",fontSize=32.sp,fontWeight=FontWeight.ExtraBold)
                Text("Queue behavior, click actions and audio output.",color=Dim);Spacer(Modifier.height(16.dp))
                Glass(Modifier.fillMaxWidth(),store,24.dp){ Column{
                    var a by remember{mutableStateOf(bool("autoplay",true))}
                    ToggleRow("Autoplay similar tracks","Automatically add similar songs when your queue ends.",a){a=it;prefs.edit().putBoolean("autoplay",it).apply()}
                    var b by remember{mutableStateOf(bool("private",false))}
                    ToggleRow("Private listening","Songs won't change recommendations or history.",b){b=it;prefs.edit().putBoolean("private",it).apply()}
                    var c by remember{mutableStateOf(bool("explicit",true))}
                    ToggleRow("Prefer explicit versions","Play the uncensored version when available.",c){c=it;prefs.edit().putBoolean("explicit",it).apply()}
                    var d by remember{mutableStateOf(bool("island",false))}
                    ToggleRow("In-app island","A black pill under the clock while music plays.",d){d=it;prefs.edit().putBoolean("island",it).apply()}
                    var e by remember{mutableStateOf(bool("pausechange",true))}
                    ToggleRow("Pause on device change","Pause when the audio output device changes.",e){e=it;prefs.edit().putBoolean("pausechange",it).apply()}
                } } }
            "audio"-> item{ Text("Audio",fontSize=32.sp,fontWeight=FontWeight.ExtraBold)
                Text("Select the default audio quality for playback.",color=Dim);Spacer(Modifier.height(16.dp))
                Glass(Modifier.fillMaxWidth(),store,24.dp){ Column(Modifier.padding(16.dp)){
                    Text("Streaming Quality",fontWeight=FontWeight.Bold);Text("High (best available)",color=Dim)
                    Spacer(Modifier.height(8.dp));Text("Local files play at their original quality. Equaliser lives in the player.",color=Dim,fontSize=13.sp)
                } }
                Spacer(Modifier.height(14.dp))
                Glass(Modifier.fillMaxWidth(),store,24.dp){ Column{
                    var a by remember{mutableStateOf(bool("localfiles",true))}
                    ToggleRow("Local audio files","Lets you add tracks from this device to Your Library.",a){a=it;prefs.edit().putBoolean("localfiles",it).apply()}
                    var b by remember{mutableStateOf(bool("levelling",false))}
                    ToggleRow("Volume levelling","Evens out loud and quiet songs.",b){b=it;prefs.edit().putBoolean("levelling",it).apply()}
                    var c by remember{mutableStateOf(bool("crossfade",false))}
                    ToggleRow("Crossfade","Each song blends into the next.",c){c=it;prefs.edit().putBoolean("crossfade",it).apply()}
                } } }
            "custom"-> item{ Text("Customization",fontSize=32.sp,fontWeight=FontWeight.ExtraBold)
                Text("Theme, accent colour, Liquid Glass, wallpaper and see-through panels.",color=Dim);Spacer(Modifier.height(16.dp))
                Glass(Modifier.fillMaxWidth(),store,24.dp){ Column(Modifier.padding(16.dp)){
                    Text("Theme",fontWeight=FontWeight.Bold);Spacer(Modifier.height(10.dp))
                    Row(horizontalArrangement=Arrangement.spacedBy(12.dp)){
                        listOf(false to "Dark",true to "Light").forEach{(v,n)->
                            Box(Modifier.weight(1f).clip(RoundedCornerShape(16.dp))
                                .background(if(v)Color(0xFFF2F2F7) else Color(0xFF1C1C20))
                                .border(if(store.light==v)2.dp else 1.dp,if(store.light==v)Color.White else LineC,RoundedCornerShape(16.dp))
                                .clickable{store.light=v;store.save()}.padding(vertical=22.dp),contentAlignment=Alignment.Center){
                                Text(n,color=if(v)Color.Black else Txt,fontWeight=FontWeight.Bold) } } }
                    Spacer(Modifier.height(20.dp));Text("Accent colour",fontWeight=FontWeight.Bold)
                    Text("The colour of buttons, highlights and the progress bar.",color=Dim,fontSize=13.sp);Spacer(Modifier.height(12.dp))
                    Row(horizontalArrangement=Arrangement.spacedBy(10.dp)){
                        listOf(0xFFFA2D48,0xFFFF375F,0xFF64D2FF,0xFFBF5AF2,0xFF0A84FF,0xFF30D158,0xFFFF9F0A,0xFFFFD60A).forEach{hex->
                            val c=Color(hex)
                            Box(Modifier.size(36.dp).clip(CircleShape).background(c)
                                .border(if(store.accent==c)3.dp else 0.dp,Color.White,CircleShape)
                                .clickable{store.accent=c;store.save()}) } }
                    Spacer(Modifier.height(24.dp));Text("Liquid Glass",fontWeight=FontWeight.Bold,fontSize=18.sp)
                    Text("The frosted glass of menus, pop-ups, headers and the tab bar.",color=Dim,fontSize=13.sp)
                    listOf(Triple("Blur","How much the glass blurs what's behind it",store.blur),
                        Triple("Tint","Lower is clearer glass (kept readable)",store.tint),
                        Triple("Intensity","How strongly colours glow through",store.intensity)).forEach{(n,sub,v)->
                        Spacer(Modifier.height(16.dp));Text(n,fontWeight=FontWeight.SemiBold);Text(sub,color=Dim,fontSize=13.sp)
                        Row(verticalAlignment=Alignment.CenterVertically){
                            Slider(v,{nv->when(n){"Blur"->store.blur=nv;"Tint"->store.tint=nv;else->store.intensity=nv};store.save()},
                                valueRange=0f..1f,modifier=Modifier.weight(1f),
                                colors=SliderDefaults.colors(thumbColor=Color.White,activeTrackColor=Color.White,inactiveTrackColor=Color.White.copy(alpha=.2f)))
                            Text("${(v*100).toInt()}%",color=Dim,modifier=Modifier.width(48.dp)) } }
                    Spacer(Modifier.height(10.dp))
                    ToggleRow("Save GPU","No glass blur or moving backgrounds. Nocturne looks flatter.",store.saveGpu){store.saveGpu=it;store.save()}
                    OutlinedButton(onClick={store.blur=1f;store.tint=1f;store.intensity=1f;store.accent=Color(0xFFFA2D48);store.save();onToast("Reset to defaults")},
                        shape=RoundedCornerShape(999.dp)){Text("Reset colour and glass",color=Txt)}
                } } }
            "features"-> item{ Text("Features",fontSize=32.sp,fontWeight=FontWeight.ExtraBold)
                Text("The main things Nocturne can do.",color=Dim);Spacer(Modifier.height(16.dp))
                listOf(Icons.Filled.Download to ("Downloads" to "Save songs and playlists to listen with no internet."),
                    Icons.Filled.Mic to ("Lyrics & Sing" to "Synced lyrics, word by word, with a karaoke mode."),
                    Icons.Filled.AutoAwesome to ("Your DJ" to "Endless music picked from what you actually listen to."),
                    Icons.Filled.Equalizer to ("Equaliser & effects" to "EQ, speed, pitch, reverb and smooth crossfades."),
                    Icons.Filled.Bedtime to ("Sleep timer" to "The music fades out gently when it's time to stop.")).forEach{(ic,p)->
                    Row(Modifier.padding(vertical=12.dp),verticalAlignment=Alignment.CenterVertically){
                        Box(Modifier.size(48.dp).clip(RoundedCornerShape(14.dp)).background(Color.White.copy(alpha=.08f)),contentAlignment=Alignment.Center){Icon(ic,null,Modifier.size(23.dp))}
                        Spacer(Modifier.width(16.dp));Column{Text(p.first,fontWeight=FontWeight.Bold,fontSize=17.sp);Text(p.second,color=Dim,fontSize=14.sp)} } } }
            "about"-> item{ Text("About",fontSize=32.sp,fontWeight=FontWeight.ExtraBold);Spacer(Modifier.height(12.dp))
                Text("Nocturne 2.0 — native Kotlin + Jetpack Compose + Media3.\nYour music, your files, lyrics that follow every word.\n\nmade by Ghost",color=Dim,lineHeight=22.sp) }
            "storage"-> item{ Text("Cache & Storage",fontSize=32.sp,fontWeight=FontWeight.ExtraBold);Spacer(Modifier.height(16.dp))
                Glass(Modifier.fillMaxWidth(),store,24.dp){Column(Modifier.padding(16.dp)){
                    Text("${store.tracks.count{it.local}} downloaded songs",fontWeight=FontWeight.Bold)
                    Text("${store.tracks.size} tracks in library · ${store.playlists.size} playlists",color=Dim) } } }
            "notint"-> item{ Text("Not interested",fontSize=32.sp,fontWeight=FontWeight.ExtraBold)
                Text("Songs and artists you're not interested in, with a way to undo each.",color=Dim);Spacer(Modifier.height(20.dp))
                Text("Artists",fontSize=20.sp,fontWeight=FontWeight.Bold);Spacer(Modifier.height(10.dp))
                Glass(Modifier.fillMaxWidth(),store,20.dp){Column(Modifier.padding(16.dp)){Text("None",fontWeight=FontWeight.Bold)
                    Text("Use \"Not interested in this artist\" in a song's menu.",color=Dim)}}
                Spacer(Modifier.height(20.dp));Text("Songs",fontSize=20.sp,fontWeight=FontWeight.Bold);Spacer(Modifier.height(10.dp))
                Glass(Modifier.fillMaxWidth(),store,20.dp){Column(Modifier.padding(16.dp)){Text("None",fontWeight=FontWeight.Bold)
                    Text("Use \"Not interested\" in a song's menu.",color=Dim)}} }
            else-> item{ Text("Appearance",fontSize=32.sp,fontWeight=FontWeight.ExtraBold)
                Text("Select the interface language",color=Dim);Spacer(Modifier.height(16.dp))
                Glass(Modifier.fillMaxWidth(),store,24.dp){Row(Modifier.padding(16.dp),verticalAlignment=Alignment.CenterVertically){
                    Column(Modifier.weight(1f)){Text("Language",fontWeight=FontWeight.Bold);Text("Select the interface language",color=Dim,fontSize=13.sp)}
                    Text("English",fontWeight=FontWeight.SemiBold)} } }
        }
    }
}

@Composable fun PlayerScreen(store:Store,track:Track,player:ExoPlayer,playing:Boolean,pos:Float,dur:Float,queue:List<String>,
    shuffle:Boolean,repeat:Boolean,onShuffle:()->Unit,onRepeat:()->Unit,onClose:()->Unit,onPlay:(Track)->Unit,onToast:(String)->Unit,
    streamId:String=""){
    var tab by remember{mutableStateOf(0)} //0 queue 1 lyrics 2 eq
    var showSync by remember{mutableStateOf(false)}
    val coverScale by animateFloatAsState(if(playing)1f else .92f,spring(dampingRatio=.75f,stiffness=Spring.StiffnessMediumLow),label="cover")
    Box(Modifier.fillMaxSize().background(Brush.verticalGradient(listOf(Color(0xFF26262C),Color(0xFF0C0C0E)))))
    LazyColumn(Modifier.fillMaxSize(),contentPadding=PaddingValues(start=26.dp,end=26.dp,top=14.dp,bottom=50.dp),
        horizontalAlignment=Alignment.CenterHorizontally){
        item{ Box(Modifier.width(42.dp).height(5.dp).clip(RoundedCornerShape(3.dp)).background(Color.White.copy(alpha=.35f)).clickable{onClose()})
            Spacer(Modifier.height(20.dp))
            if(streamId.isNotEmpty()){
                Box(Modifier.fillMaxWidth().aspectRatio(16f/9f).clip(RoundedCornerShape(18.dp))
                    .border(1.dp,Color.White.copy(alpha=.15f),RoundedCornerShape(18.dp))){
                    YouTubeEmbed(streamId,Modifier.fillMaxSize()) }
                Text("Streaming online via YouTube · not downloaded",color=Dim,fontSize=12.sp,modifier=Modifier.padding(top=10.dp))
            } else Cover(track.cover,Modifier.size(340.dp).scale(coverScale).clip(RoundedCornerShape(18.dp)).shadow(30.dp,RoundedCornerShape(18.dp)),64.dp)
            Row(Modifier.fillMaxWidth().padding(top=26.dp),verticalAlignment=Alignment.CenterVertically){
                Column(Modifier.weight(1f)){ Text(track.title,fontSize=26.sp,fontWeight=FontWeight.ExtraBold,maxLines=1,overflow=TextOverflow.Ellipsis)
                    Text(track.artist,color=Dim,fontSize=19.sp,maxLines=1,overflow=TextOverflow.Ellipsis) }
                IconButton(onClick={track.liked=!track.liked;store.save();onToast(if(track.liked)"Added to Liked Songs" else "Removed from Liked Songs")}){
                    Icon(if(track.liked)Icons.Filled.Favorite else Icons.Filled.FavoriteBorder,null,
                        tint=if(track.liked)store.accent else Dim,modifier=Modifier.size(28.dp)) } }
            var scrub by remember(track.id){mutableStateOf<Float?>(null)}
            Slider(scrub?:if(dur>0)pos/dur else 0f,{scrub=it},{scrub?.let{if(streamId.isNotEmpty())StreamCtl.seek(it*dur) else player.seekTo((it*dur*1000).toLong())};scrub=null},
                modifier=Modifier.fillMaxWidth().padding(top=18.dp),
                colors=SliderDefaults.colors(thumbColor=Color.White,activeTrackColor=Color.White,inactiveTrackColor=Color.White.copy(alpha=.25f)))
            Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
                Text(fmt(pos.toInt()),color=Dim,fontSize=13.sp);Text("-"+fmt(max(0,(dur-pos).toInt())),color=Dim,fontSize=13.sp) }
            Row(Modifier.fillMaxWidth().padding(vertical=10.dp),horizontalArrangement=Arrangement.SpaceBetween,verticalAlignment=Alignment.CenterVertically){
                IconButton(onClick=onShuffle){Icon(Icons.Filled.Shuffle,null,tint=if(shuffle)store.accent else Dim,modifier=Modifier.size(22.dp))}
                IconButton(onClick={player.seekToPreviousMediaItem()}){Icon(Icons.Filled.SkipPrevious,null,Modifier.size(34.dp))}
                Box(Modifier.size(76.dp).clip(CircleShape).background(Color.White)
                    .clickable{if(streamId.isNotEmpty()){if(playing)StreamCtl.pause() else StreamCtl.play()} else if(player.isPlaying)player.pause() else player.play()},contentAlignment=Alignment.Center){
                    Icon(if(playing)Icons.Filled.Pause else Icons.Filled.PlayArrow,null,tint=Color.Black,modifier=Modifier.size(36.dp)) }
                IconButton(onClick={player.seekToNextMediaItem()}){Icon(Icons.Filled.SkipNext,null,Modifier.size(34.dp))}
                IconButton(onClick=onRepeat){Icon(Icons.Filled.Repeat,null,tint=if(repeat)store.accent else Dim,modifier=Modifier.size(22.dp))} }
            Row(Modifier.fillMaxWidth().padding(vertical=12.dp),horizontalArrangement=Arrangement.spacedBy(8.dp)){
                listOf("Queue","Lyrics","EQ").forEachIndexed{i,n->
                    Box(Modifier.weight(1f).clip(RoundedCornerShape(999.dp))
                        .background(if(tab==i)Color.White else Color.White.copy(alpha=.06f))
                        .border(1.dp,LineC,RoundedCornerShape(999.dp)).clickable{tab=i}.padding(vertical=11.dp),
                        contentAlignment=Alignment.Center){
                        Text(n,fontWeight=FontWeight.Bold,color=if(tab==i)Color.Black else Dim) } } } }
        when(tab){
            0-> items(queue){id-> val t=store.track(id); if(t!=null)
                Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).clickable{onPlay(t)}.padding(8.dp),verticalAlignment=Alignment.CenterVertically){
                    Cover(t.cover,Modifier.size(46.dp).clip(RoundedCornerShape(8.dp)));Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)){Text(t.title,fontWeight=FontWeight.SemiBold,color=if(t.id==track.id)store.accent else Txt,maxLines=1,overflow=TextOverflow.Ellipsis)
                        Text(t.artist,color=Dim,fontSize=13.sp,maxLines=1,overflow=TextOverflow.Ellipsis)}
                    if(t.id==track.id)Icon(Icons.Filled.GraphicEq,null,tint=store.accent,modifier=Modifier.size(20.dp)) } }
            1-> item{ LyricsView(store,track,pos,{if(streamId.isNotEmpty())StreamCtl.seek(it) else player.seekTo((it*1000).toLong())},{showSync=true},onToast) }
            else-> item{ EqView(player,onToast) }
        }
    }
    if(showSync) SyncEditor(store,track,player,pos,playing){showSync=false}
}
@Composable fun LyricsView(store:Store,track:Track,pos:Float,onSeek:(Float)->Unit,onSync:()->Unit,onToast:(String)->Unit){
    var lines by remember(track.id){mutableStateOf(parseLrc(track.lrc))}
    var loading by remember(track.id){mutableStateOf(false)}
    var showFa by remember{mutableStateOf(true)}
    val fa=remember(track.id){mutableStateMapOf<Int,String>()}
    val scope=rememberCoroutineScope()
    LaunchedEffect(track.id){
        if(lines.isEmpty()){ loading=true
            try{ val q="artist_name=${URLEncoder.encode(track.artist,"UTF-8")}&track_name=${URLEncoder.encode(track.title,"UTF-8")}"
                val d=JSONObject(httpGet("https://lrclib.net/api/get?$q"))
                val lrc=d.optString("syncedLyrics"); if(lrc.isNotEmpty()){lines=parseLrc(lrc);track.lrc=lrc;store.save()}
            }catch(e:Exception){}
            loading=false }
    }
    val active=lines.indexOfLast{it.time<=pos}
    LaunchedEffect(active,showFa){ if(showFa&&active>=0&&!fa.containsKey(active)){
        try{ val txt=lines[active].text
            val r=httpGet("https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=fa&dt=t&q=${URLEncoder.encode(txt,"UTF-8")}")
            val arr=JSONArray(r).getJSONArray(0); var out=""
            for(i in 0 until arr.length()) out+=arr.getJSONArray(i).optString(0)
            if(out.isNotEmpty())fa[active]=out
        }catch(e:Exception){}
    }}
    Column(Modifier.fillMaxWidth()){
        Row(horizontalArrangement=Arrangement.spacedBy(8.dp)){
            FilterChip(showFa,{showFa=!showFa},label={Text("FA ترجمه")})
            AssistChip(onSync,label={Text("Sync lyrics")},leadingIcon={Icon(Icons.Filled.Mic,null,Modifier.size(16.dp))})
            if(loading)AssistChip({},label={Text("Loading…")})
        }
        Spacer(Modifier.height(12.dp))
        if(lines.isEmpty()&&!loading) Text("No synced lyrics found. Tap Sync lyrics to time them yourself with the bar.",color=Dim,lineHeight=22.sp)
        lines.forEachIndexed{i,l->
            val isAct=i==active
            val scale by animateFloatAsState(if(isAct)1.02f else 1f,spring(stiffness=Spring.StiffnessMediumLow),label="ly")
            Column(Modifier.fillMaxWidth().graphicsLayer{scaleX=scale;scaleY=scale;transformOrigin=TransformOrigin(0f,.5f)}
                .clickable{onSeek(l.time)}.padding(vertical=9.dp)){
                if(isAct){
                    val next=if(i+1<lines.size)lines[i+1].time else l.time+4f
                    val frac=if(next>l.time)((pos-l.time)/(next-l.time)).coerceIn(0f,1f) else 1f
                    val words=l.text.split(" "); val sung=(frac*words.size).toInt()
                    Text(buildString{words.forEachIndexed{wi,w->if(wi>0)append(" ");append(w)}},
                        fontSize=29.sp,fontWeight=FontWeight.ExtraBold,lineHeight=37.sp,color=Color.White)
                    // word progress bar under active line (karaoke fill)
                    Box(Modifier.fillMaxWidth(frac).height(3.dp).clip(RoundedCornerShape(3.dp)).background(store.accent))
                } else Text(l.text,fontSize=29.sp,fontWeight=FontWeight.ExtraBold,lineHeight=37.sp,
                    color=if(i<active)Color.White.copy(alpha=.55f) else Color.White.copy(alpha=.32f))
                if(showFa&&fa[i]!=null) Text(fa[i]!!,fontSize=16.sp,color=Color.White.copy(alpha=.5f),
                    textAlign=TextAlign.End,modifier=Modifier.fillMaxWidth().padding(top=2.dp))
            }
        }
    }
}
@Composable fun EqView(player:ExoPlayer,onToast:(String)->Unit){
    var eq by remember{mutableStateOf<Equalizer?>(null)}
    var bands by remember{mutableStateOf(listOf<Float>())}
    var freqs by remember{mutableStateOf(listOf<String>())}
    LaunchedEffect(Unit){ try{ val e=Equalizer(0,player.audioSessionId); e.enabled=true; eq=e
        val n=e.numberOfBands.toInt(); val range=e.bandLevelRange
        bands=(0 until n).map{e.getBandLevel(it.toShort()).toFloat()/100f}
        freqs=(0 until n).map{val f=e.getCenterFreq(it.toShort())/1000; if(f>=1000)"${f/1000}k" else "$f"}
    }catch(ex:Exception){ onToast("Equaliser unavailable on this device") } }
    Column(Modifier.fillMaxWidth()){
        Text("Equaliser",fontSize=20.sp,fontWeight=FontWeight.Bold)
        Text("Through your phone's own audio engine.",color=Dim,fontSize=13.sp);Spacer(Modifier.height(14.dp))
        Row(horizontalArrangement=Arrangement.spacedBy(8.dp)){
            listOf("Flat" to 0f,"Bass" to 6f,"Vocal" to 3f,"Late night" to -4f).forEach{(n,v)->
                AssistChip({ val e=eq?:return@AssistChip
                    bands=bands.mapIndexed{i,_ -> val lvl=when(n){"Bass"->if(i<2)v else 0f;"Vocal"->if(i in 2..3)v else 0f;"Late night"->v;else->0f}
                        e.setBandLevel(i.toShort(),(lvl*100).toInt().toShort()); lvl } },
                    label={Text(n)}) } }
        Spacer(Modifier.height(10.dp))
        bands.forEachIndexed{i,v->
            Row(verticalAlignment=Alignment.CenterVertically){
                Text(freqs.getOrElse(i){""},color=Dim,fontSize=12.sp,modifier=Modifier.width(44.dp))
                Slider(v,{nv->bands=bands.toMutableList().also{it[i]=nv};eq?.setBandLevel(i.toShort(),(nv*100).toInt().toShort())},
                    valueRange=-15f..15f,modifier=Modifier.weight(1f),
                    colors=SliderDefaults.colors(thumbColor=Color.White,activeTrackColor=Color(0xFFFA2D48),inactiveTrackColor=Color.White.copy(alpha=.2f)))
                Text("${v.toInt()} dB",color=Dim,fontSize=12.sp,modifier=Modifier.width(52.dp)) } }
        if(bands.isEmpty())Text("Play a song first, then open EQ.",color=Dim)
    }
}
@Composable fun SyncEditor(store:Store,track:Track,player:ExoPlayer,pos:Float,playing:Boolean,onClose:()->Unit){
    var raw by remember{mutableStateOf(if(track.lrc.isNotEmpty())parseLrc(track.lrc).joinToString("\n"){it.text} else "")}
    var started by remember{mutableStateOf(false)}
    var lines by remember{mutableStateOf<List<String>>(emptyList())}
    val stamps=remember{mutableStateListOf<Float?>()}
    var idx by remember{mutableStateOf(0)}
    val scope=rememberCoroutineScope()
    AlertDialog(onDismissRequest=onClose,containerColor=Color(0xFF16161A),
        title={Text("Sync lyrics")},
        text={ Column(Modifier.heightIn(max=560.dp).verticalScroll(rememberScrollState())){
            if(!started){
                Text("Paste plain lyrics, one line each. Then tap or drag the glass bar in time with the singing — each tap stamps the next line, like Musixmatch.",color=Dim,lineHeight=20.sp)
                Spacer(Modifier.height(12.dp))
                OutlinedTextField(raw,{raw=it},placeholder={Text("Line one\nLine two\n…")},modifier=Modifier.fillMaxWidth().height(220.dp))
            } else {
                lines.forEachIndexed{i,l->
                    val st=stamps.getOrNull(i)
                    Row(Modifier.fillMaxWidth().padding(vertical=5.dp),verticalAlignment=Alignment.CenterVertically){
                        Text(if(st!=null)fmt(st.toInt()) else "--:--",color=if(i==idx)store.accent else Dim,fontSize=12.sp,modifier=Modifier.width(46.dp))
                        Text(l,fontWeight=if(i==idx)FontWeight.ExtraBold else FontWeight.Normal,
                            fontSize=if(i==idx)19.sp else 15.sp,
                            color=when{i==idx->Color.White;st!=null->Color.White.copy(alpha=.55f);else->Color.White.copy(alpha=.35f)}) } }
                Spacer(Modifier.height(16.dp))
                // Musixmatch glass bar: stamp on touch-down, exactly at the tap moment
                Box(Modifier.fillMaxWidth().height(64.dp).clip(RoundedCornerShape(999.dp))
                    .background(Brush.horizontalGradient(listOf(Color(0xFF7C3AED).copy(alpha=.55f),store.accent.copy(alpha=.55f))))
                    .border(1.dp,Color.White.copy(alpha=.25f),RoundedCornerShape(999.dp))
                    .pointerInput(idx){ detectTapGestures(onPress={
                        if(idx<lines.size){ stamps[idx]=player.currentPosition/1000f; idx++ }
                        tryAwaitRelease()
                    }) },
                    contentAlignment=Alignment.Center){
                    Text(if(idx<lines.size)"Tap on the next line  ·  ${idx+1}/${lines.size}" else "All lines stamped",
                        fontWeight=FontWeight.Bold) }
                Spacer(Modifier.height(12.dp))
                Row(horizontalArrangement=Arrangement.SpaceEvenly,modifier=Modifier.fillMaxWidth()){
                    IconButton(onClick={player.seekTo(max(0,player.currentPosition-5000))}){Icon(Icons.Filled.Replay5,null)}
                    IconButton(onClick={if(player.isPlaying)player.pause() else player.play()}){
                        Icon(if(playing)Icons.Filled.Pause else Icons.Filled.PlayArrow,null,Modifier.size(30.dp)) }
                    IconButton(onClick={player.seekTo(player.currentPosition+5000)}){Icon(Icons.Filled.Forward5,null)}
                    IconButton(onClick={ if(idx>0){idx--;stamps[idx]=null;
                        val prev=stamps.getOrNull(idx-1); player.seekTo(((prev?:0f)*1000).toLong().coerceAtLeast(0)); player.play() } }){
                        Icon(Icons.Filled.Undo,null) }
                    IconButton(onClick={ for(i in stamps.indices)stamps[i]=null;idx=0;player.seekTo(0);player.play() }){
                        Icon(Icons.Filled.RestartAlt,null) }
                }
            }
        } },
        confirmButton={
            if(!started) Button(enabled=raw.isNotBlank(),onClick={
                lines=raw.lines().map{it.trim()}.filter{it.isNotEmpty()}
                stamps.clear();repeat(lines.size){stamps.add(null)};idx=0;started=true
                player.seekTo(0);player.play() },
                colors=ButtonDefaults.buttonColors(containerColor=Color.White,contentColor=Color.Black)){Text("Start",fontWeight=FontWeight.Bold)}
            else Button(enabled=stamps.any{it!=null},onClick={
                val lrc=lines.mapIndexed{i,l-> val t=stamps[i]?:0f
                    "[%02d:%05.2f] %s".format((t/60).toInt(),t%60,l) }.joinToString("\n")
                track.lrc=lrc;store.save();onClose() },
                colors=ButtonDefaults.buttonColors(containerColor=Color.White,contentColor=Color.Black)){Text("Save synced",fontWeight=FontWeight.Bold)}
        },
        dismissButton={TextButton(onClick=onClose){Text("Cancel",color=Dim)}})
}
