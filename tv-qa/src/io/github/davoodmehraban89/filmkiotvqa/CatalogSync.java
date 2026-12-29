package io.github.davoodmehraban89.filmkiotvqa;

import android.util.AtomicFile;
import org.json.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

final class CatalogSync {
    static final int MAX_BYTES=4*1024*1024, MAX_ITEMS=30000;
    static final String DEMO="https://raw.githubusercontent.com/davoodmehraban89/filmkio.github.io/tv-poc-r3/qa-fixtures/catalog.json";
    static final class State {
        final LinkedHashMap<String,JSONObject> rows=new LinkedHashMap<>();
        long revision=0, synced=0; String etag="", etagUrl=""; boolean fixture=false, delta=false;
        State copy(){ State n=new State(); n.rows.putAll(rows); n.revision=revision; n.synced=synced; n.etag=etag;n.etagUrl=etagUrl;n.fixture=fixture;n.delta=delta;return n; }
    }
    static final class Failure extends IOException {
        final int code; final long waitMs;
        Failure(int code,long waitMs){super("HTTP "+code);this.code=code;this.waitMs=waitMs;}
    }
    static String id(JSONObject o) throws JSONException {
        String i=o.optString("id",o.optString("external_id","")).trim();
        if(i.isEmpty()||i.length()>128||o.optString("title_fa",o.optString("title",o.optString("name",""))).trim().isEmpty())throw new JSONException("Invalid id/title");
        return i;
    }
    static URL url(String s) throws Exception {
        URI u=new URI(s);
        if(!"https".equalsIgnoreCase(u.getScheme())||u.getHost()==null||u.getUserInfo()!=null||u.getFragment()!=null||u.getRawQuery()!=null)throw new IOException("HTTPS endpoint without query required");
        return u.toURL();
    }
    static State load(AtomicFile file,String endpoint) {
        try {
            JSONObject o=new JSONObject(new String(file.readFully(),StandardCharsets.UTF_8));
            if(!endpoint.equals(o.getString("endpoint")))return new State();
            State s=new State();s.revision=o.getLong("revision");s.synced=o.getLong("synced");
            s.etag=o.optString("etag");s.etagUrl=o.optString("etag_url");s.fixture=o.optBoolean("fixture");s.delta=o.optBoolean("delta");
            JSONArray a=o.getJSONArray("items");if(a.length()>MAX_ITEMS)throw new JSONException("limit");
            for(int i=0;i<a.length();i++){JSONObject row=a.getJSONObject(i);if(s.rows.put(id(row),row)!=null)throw new JSONException("duplicate");}
            return s;
        }catch(Exception e){return new State();}
    }
    static void save(AtomicFile file,String endpoint,State s) throws Exception {
        JSONObject o=new JSONObject();o.put("endpoint",endpoint);o.put("revision",s.revision);o.put("synced",s.synced);
        o.put("etag",s.etag);o.put("etag_url",s.etagUrl);o.put("fixture",s.fixture);o.put("delta",s.delta);
        JSONArray rows=new JSONArray();for(JSONObject row:s.rows.values())rows.put(row);o.put("items",rows);
        byte[] bytes=o.toString().getBytes(StandardCharsets.UTF_8);
        if(bytes.length>32*1024*1024)throw new IOException("cache too large");
        FileOutputStream out=null;try{out=file.startWrite();out.write(bytes);file.finishWrite(out);}catch(Exception e){if(out!=null)file.failWrite(out);throw e;}
    }
    static State sync(String endpoint,State old) throws Exception {
        url(endpoint); State n=old.copy();
        boolean delta=endpoint.endsWith("/changes");
        if(delta!=old.delta && old.synced!=0)n=new State();
        n.delta=delta;
        for(int p=0;p<300;p++){
            String address=endpoint+(delta?"?cursor="+n.revision+"&limit=100":"");
            HttpURLConnection c=(HttpURLConnection)new URL(address).openConnection();
            c.setInstanceFollowRedirects(false);c.setConnectTimeout(12000);c.setReadTimeout(12000);c.setUseCaches(false);
            c.setRequestProperty("Accept","application/json");c.setRequestProperty("Cache-Control","no-cache");
            if(address.equals(n.etagUrl)&&!n.etag.isEmpty())c.setRequestProperty("If-None-Match",n.etag);
            try{
                int code=c.getResponseCode();
                if(code==304){if(n.synced==0||!address.equals(n.etagUrl))throw new IOException("unexpected 304");n.synced=System.currentTimeMillis();return n;}
                if(code!=200){long wait=0;try{wait=Math.min(86400L,Math.max(0,Long.parseLong(c.getHeaderField("Retry-After"))))*1000;}catch(Exception ignored){}throw new Failure(code,wait);}
                ByteArrayOutputStream out=new ByteArrayOutputStream();
                try(InputStream in=c.getInputStream()){byte[] b=new byte[8192];int count;while((count=in.read(b))!=-1){if(out.size()+count>MAX_BYTES)throw new IOException("response too large");out.write(b,0,count);}}
                Object root=new JSONTokener(out.toString("UTF-8")).nextValue();
                boolean more=false;
                if(delta){
                    if(!(root instanceof JSONObject))throw new JSONException("Expected object");
                    JSONObject o=(JSONObject)root;
                    if(o.getInt("schema_version")!=1)throw new JSONException("Unsupported schema");
                    if(!o.optBoolean("fixture"))throw new JSONException("QA delta requires fixture marker");
                    n.fixture=true;JSONArray changes=o.getJSONArray("changes");
                    if(changes.length()>100)throw new JSONException("page limit");
                    long rev=n.revision;
                    for(int i=0;i<changes.length();i++){
                        JSONObject event=changes.getJSONObject(i);long r=event.getLong("revision");
                        String ident=event.getString("id"),op=event.getString("operation");
                        if(r!=rev+1||ident.isEmpty())throw new JSONException("revision gap");
                        if("delete".equals(op))n.rows.remove(ident);
                        else if("upsert".equals(op)){JSONObject row=event.getJSONObject("item");if(!ident.equals(id(row)))throw new JSONException("id mismatch");n.rows.put(ident,row);}
                        else throw new JSONException("Unknown operation");
                        rev=r;
                    }
                    if(o.getLong("revision")!=rev||!Long.toString(rev).equals(o.getString("next_cursor")))throw new JSONException("cursor mismatch");
                    more=o.getBoolean("has_more");if(more&&changes.length()==0)throw new JSONException("empty page");n.revision=rev;
                }else{
                    JSONArray a;
                    if(root instanceof JSONArray){a=(JSONArray)root;n.fixture=false;}
                    else if(root instanceof JSONObject){JSONObject o=(JSONObject)root;a=o.optJSONArray("items");if(a==null)a=o.getJSONArray("data");n.fixture=o.optBoolean("fixture");}
                    else throw new JSONException("Expected array");
                    n.rows.clear();n.revision=0;
                    if(a.length()>MAX_ITEMS)throw new JSONException("limit");
                    for(int i=0;i<a.length();i++){JSONObject row=a.getJSONObject(i);if(n.rows.put(id(row),row)!=null)throw new JSONException("duplicate");}
                }
                if(n.rows.size()>MAX_ITEMS)throw new IOException("catalog limit");
                String tag=c.getHeaderField("ETag");n.etag=tag==null?"":tag;n.etagUrl=address;
                if(!more){n.synced=System.currentTimeMillis();return n;}
            }finally{c.disconnect();}
        }
        throw new IOException("page limit exceeded");
    }
}
