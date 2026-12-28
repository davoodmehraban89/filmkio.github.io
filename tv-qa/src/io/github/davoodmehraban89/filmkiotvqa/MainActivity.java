package io.github.davoodmehraban89.filmkiotvqa;

import android.app.Activity;
import android.app.AlertDialog;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.StateListDrawable;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.*;
import org.json.*;
import java.net.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.*;
import java.util.concurrent.*;

public final class MainActivity extends Activity {
    private static final long REFRESH_MS = 60000L;
    private static final int MAX_BYTES = 4 * 1024 * 1024;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final ArrayList<Item> items = new ArrayList<>();
    private ListView list;
    private TextView status, source;
    private CatalogAdapter adapter;
    private String endpoint = "", lastFingerprint = null;
    private boolean running, busy, destroyed;
    private int generation;
    private final Runnable tick = new Runnable() {
        public void run() { if (running) { refresh(); ui.postDelayed(this, REFRESH_MS); } }
    };
    @Override public void onCreate(Bundle b) {
        super.onCreate(b);
        endpoint = getPreferences(MODE_PRIVATE).getString("endpoint", "");
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(32), dp(20), dp(32), dp(20));
        root.setBackgroundColor(Color.rgb(13,20,33));
        root.setLayoutDirection(View.LAYOUT_DIRECTION_RTL);
        TextView heading = label("فیلمکیو | آزمایش اتصال تلویزیون", 27, Color.WHITE);
        root.addView(heading);
        source = label("", 14, Color.LTGRAY); root.addView(source);
        LinearLayout controls = new LinearLayout(this);
        controls.setGravity(Gravity.RIGHT); controls.setOrientation(LinearLayout.HORIZONTAL);
        Button config = button("تنظیم آدرس API");
        Button refresh = button("به‌روزرسانی");
        controls.addView(config); controls.addView(refresh); root.addView(controls);
        status = label("در انتظار تنظیم منبع", 16, Color.WHITE); root.addView(status);
        list = new ListView(this); list.setDividerHeight(dp(5));
        list.setSelector(Color.rgb(35,86,155)); list.setDrawSelectorOnTop(false);
        adapter = new CatalogAdapter(); list.setAdapter(adapter);
        list.setOnItemClickListener((p,v,pos,id) -> showItem(items.get(pos)));
        root.addView(list,new LinearLayout.LayoutParams(-1,0,1));
        root.addView(label("نسخه QA مستقل | بدون فعال‌سازی داخلی | فقط اطلاعات کاتالوگ | هر ۶۰ ثانیه هنگام باز بودن",13,Color.LTGRAY));
        setContentView(root);
        config.setOnClickListener(v -> configure());
        refresh.setOnClickListener(v -> refresh());
        updateSource();
        config.requestFocus();
    }
    private int dp(int n) { return Math.round(n * getResources().getDisplayMetrics().density); }
    private TextView label(String t,int size,int color) {
        TextView v=new TextView(this); v.setText(t); v.setTextSize(size); v.setTextColor(color);
        v.setPadding(dp(8),dp(5),dp(8),dp(5)); v.setGravity(Gravity.RIGHT|Gravity.CENTER_VERTICAL); return v;
    }
    private Button button(String text) {
        Button b=new Button(this); b.setText(text); b.setTextColor(Color.WHITE);
        b.setAllCaps(false); b.setFocusable(true);
        StateListDrawable bg=new StateListDrawable();
        bg.addState(new int[]{android.R.attr.state_focused},shape(0xff2563eb));
        bg.addState(new int[]{},shape(0xff263449)); b.setBackground(bg);
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-2,dp(48)); lp.setMargins(dp(6),dp(6),dp(6),dp(6)); b.setLayoutParams(lp);
        return b;
    }
    private GradientDrawable shape(int color) {
        GradientDrawable d=new GradientDrawable(); d.setColor(color); d.setCornerRadius(dp(8)); return d;
    }
    private void updateSource() {
        if(endpoint.isEmpty()) { source.setText("منبع: تنظیم نشده"); return; }
        try { source.setText("منبع: "+validate(endpoint).getHost()+" | صفحه اول پاسخ API"); }
        catch(Exception e) { source.setText("منبع: آدرس نامعتبر"); }
    }
    private void configure() {
        EditText field=new EditText(this);
        field.setSingleLine(true); field.setTextDirection(View.TEXT_DIRECTION_LTR);
        field.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_URI);
        field.setHint("https://your-api.example/catalog"); field.setText(endpoint);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("آدرس HTTPS کاتالوگ مجاز")
            .setMessage("آدرس کامل endpoint خواندنی JSON را وارد کنید. رمز یا توکن در URL قرار ندهید.")
            .setView(field).setNegativeButton("لغو",null).setPositiveButton("ذخیره",null).create();
        dialog.setOnShowListener(x -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            String candidate=field.getText().toString().trim();
            try { validate(candidate); } catch(Exception e) { field.setError("آدرس HTTPS معتبر لازم است"); return; }
            endpoint=candidate; generation++; busy=false; lastFingerprint=null;
            items.clear(); adapter.notifyDataSetChanged();
            getPreferences(MODE_PRIVATE).edit().putString("endpoint",endpoint).apply();
            updateSource(); dialog.dismiss(); refresh();
        }));
        dialog.show();
    }
    private static URL validate(String value) throws Exception {
        URI u=new URI(value);
        if(!"https".equalsIgnoreCase(u.getScheme()) || u.getHost()==null || u.getUserInfo()!=null || u.getFragment()!=null)
            throw new IllegalArgumentException("HTTPS required");
        return u.toURL();
    }
    @Override protected void onStart() { super.onStart(); running=true; ui.removeCallbacks(tick); ui.post(tick); }
    @Override protected void onStop() { running=false; ui.removeCallbacks(tick); super.onStop(); }
    @Override protected void onDestroy() { destroyed=true; generation++; ui.removeCallbacksAndMessages(null); worker.shutdownNow(); super.onDestroy(); }
    private void refresh() {
        if(destroyed || busy) return;
        if(endpoint.isEmpty()) { status.setText("برای آزمون واقعی، ابتدا آدرس API را تنظیم کنید."); return; }
        busy=true; final int requestGeneration=generation; final String url=endpoint;
        status.setText("در حال دریافت اطلاعات...");
        worker.execute(() -> {
            try {
                String raw=download(url);
                ArrayList<Item> next=parse(raw);
                StringBuilder key=new StringBuilder();
                for(Item i:next) key.append(i.fingerprint()).append('\n');
                String fingerprint=key.toString();
                ui.post(() -> {
                    if(destroyed || requestGeneration!=generation) return;
                    busy=false; boolean changed=!fingerprint.equals(lastFingerprint);
                    if(changed) {
                        int selected=list.getSelectedItemPosition();
                        String selectedId=selected>=0&&selected<items.size()?items.get(selected).id:null;
                        items.clear(); items.addAll(next); adapter.notifyDataSetChanged();
                        if(selectedId!=null) for(int n=0;n<items.size();n++) if(selectedId.equals(items.get(n).id)){list.setSelection(n);break;}
                        lastFingerprint=fingerprint;
                    }
                    status.setText("اتصال موفق | "+items.size()+" عنوان | "+(changed?"داده جدید/تغییریافته":"بدون تغییر")+" | "+now());
                });
            } catch(Exception e) {
                final String message=e instanceof HttpError?e.getMessage():e instanceof JSONException?"ساختار JSON ناسازگار": "خطای اتصال یا پاسخ نامعتبر";
                ui.post(() -> { if(destroyed || requestGeneration!=generation) return; busy=false;
                    status.setText(message+" | "+(lastFingerprint==null?"بدون داده تأییدشده":"نمایش آخرین داده موفق؛ ممکن است قدیمی باشد")+" | "+now());
                });
            }
        });
    }
    private static String now() { return new SimpleDateFormat("HH:mm:ss",Locale.US).format(new Date()); }
    private static final class HttpError extends IOException { HttpError(int code){super("HTTP "+code);} }
    private static String download(String value) throws Exception {
        HttpURLConnection c=(HttpURLConnection)validate(value).openConnection();
        c.setInstanceFollowRedirects(false); c.setConnectTimeout(12000); c.setReadTimeout(12000);
        c.setUseCaches(false); c.setRequestProperty("Accept","application/json"); c.setRequestProperty("Cache-Control","no-cache");
        try {
            int code=c.getResponseCode(); if(code!=200) throw new HttpError(code);
            try(InputStream in=c.getInputStream(); ByteArrayOutputStream out=new ByteArrayOutputStream()) {
                byte[] buf=new byte[8192]; int n; while((n=in.read(buf))!=-1) {
                    if(out.size()+n>MAX_BYTES) throw new IOException("response too large");
                    out.write(buf,0,n);
                }
                return new String(out.toByteArray(),StandardCharsets.UTF_8);
            }
        } finally { c.disconnect(); }
    }
    static ArrayList<Item> parse(String raw) throws JSONException {
        Object root=new JSONTokener(raw).nextValue(); JSONArray arr;
        if(root instanceof JSONArray) arr=(JSONArray)root;
        else if(root instanceof JSONObject) {
            JSONObject obj=(JSONObject)root;
            arr=obj.optJSONArray("items"); if(arr==null) arr=obj.optJSONArray("data");
            if(arr==null) throw new JSONException("Expected items or data array");
        } else throw new JSONException("Expected array");
        ArrayList<Item> result=new ArrayList<>(); HashSet<String> ids=new HashSet<>();
        for(int i=0;i<arr.length();i++) {
            JSONObject o=arr.getJSONObject(i);
            String id=first(o,"id","external_id"), title=first(o,"title_fa","title","name");
            if(id.isEmpty()||title.isEmpty()) throw new JSONException("Missing id or title");
            if(!ids.add(id)) throw new JSONException("Duplicate id");
            result.add(new Item(id,title,first(o,"year","release_year"),first(o,"type","kind"),
                first(o,"updated_at","updatedAt"),first(o,"overview","description","synopsis")));
        }
        return result;
    }
    private static String first(JSONObject o,String... keys) {
        for(String k:keys) { Object v=o.opt(k); if(v instanceof String || v instanceof Number) {String s=v.toString().trim();if(!s.isEmpty())return s;} } return "";
    }
    static final class Item {
        final String id,title,year,type,updated,description;
        Item(String a,String b,String c,String d,String e,String f){id=a;title=b;year=c;type=d;updated=e;description=f;}
        String fingerprint(){return new JSONArray(Arrays.asList(id,title,year,type,updated,description)).toString();}
        String summary(){return title+(year.isEmpty()?"":"  ("+year+")")+(type.isEmpty()?"":"  |  "+type);}
    }
    private void showItem(Item i) {
        new AlertDialog.Builder(this).setTitle(i.title).setMessage("ID: "+i.id+"\n"+i.summary()+"\nآخرین تغییر: "+(i.updated.isEmpty()?"اعلام نشده":i.updated)+"\n\n"+i.description)
            .setPositiveButton("بستن",null).show();
    }
    private final class CatalogAdapter extends BaseAdapter {
        public int getCount(){return items.size();}
        public Object getItem(int i){return items.get(i);}
        public long getItemId(int i){return i;}
        public View getView(int pos,View old,ViewGroup parent) {
            TextView v=old instanceof TextView?(TextView)old:label("",20,Color.WHITE);
            v.setText(items.get(pos).summary()); v.setMinHeight(dp(54));
            v.setPadding(dp(16),dp(10),dp(16),dp(10)); return v;
        }
    }
}
