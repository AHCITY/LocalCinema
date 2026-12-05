package tv.localcinema;

import android.app.Activity;
import android.app.PendingIntent;
import android.content.*;
import android.content.pm.*;
import android.net.Uri;
import android.os.*;
import android.util.Base64;
import java.io.*;
import java.net.*;
import java.security.*;
import java.security.spec.X509EncodedKeySpec;
import java.util.Arrays;
import java.util.concurrent.Executors;
import java.util.concurrent.ExecutorService;
import org.json.JSONObject;

/** The distribution channel is optional. All network and signature work is off the UI thread. */
final class AppUpdates {
  private static final long MAX_APK = 64L * 1024 * 1024, INTERVAL = 6 * 3600_000L, INSTALL_GRACE = 3600_000L;
  private final Activity activity;
  private final Handler ui = new Handler();
  private final ExecutorService worker = Executors.newSingleThreadExecutor();
  private final SharedPreferences state;
  private final String endpoint, publicKey;
  private final Runnable changed;
  private final int installed;
  private final Runnable poll = this::check;
  private boolean resumed, running, reminded;
  private volatile boolean downloading, closed;
  private boolean cleaned;
  private long nextCheck, backoff = 120_000L;
  private Offer offer;
  private android.app.Dialog dialog;
  private android.widget.TextView text;
  private android.widget.ProgressBar progress;
  private android.widget.Button submit;
  private final BroadcastReceiver installStatus = new BroadcastReceiver() {
    @Override public void onReceive(Context context,Intent result) {
      final int status=result.getIntExtra(PackageInstaller.EXTRA_STATUS,PackageInstaller.STATUS_FAILURE);
      if(status==PackageInstaller.STATUS_PENDING_USER_ACTION){
        Intent confirmation=result.getParcelableExtra(Intent.EXTRA_INTENT);
        if(confirmation!=null && resumed && !closed){
          try{activity.startActivityForResult(confirmation,808);return;}
          catch(ActivityNotFoundException | SecurityException ignored){}
        }
        cancelSession();
      }
      state.edit().remove("session").apply();
      installerReturned();
      if(status!=PackageInstaller.STATUS_SUCCESS)
        message("Android did not install the update. The verified file is still available.");
    }
  };
  private boolean listening;

  static final class Offer {
    final int code, minSdk;
    final long size;
    final String name, digest, notes;
    final URL download;
    Offer(JSONObject row, String packageName, int version, int sdk, URL channel) throws Exception {
      code=row.getInt("versionCode"); minSdk=row.getInt("minSdk");
      size=row.getLong("bytes"); name=row.getString("versionName"); digest=row.getString("sha256");
      notes=row.optString("notes","");
      download=https(row.getString("url"));
      if (!packageName.equals(row.getString("package")) || code<=version || minSdk<1 || minSdk>sdk ||
          size<=0 || size>MAX_APK || !name.matches("[0-9]{1,8}\\.[0-9]{1,8}\\.[0-9]{1,8}") ||
          !digest.matches("[0-9a-f]{64}") || !download.getHost().equalsIgnoreCase(channel.getHost()))
        throw new IOException("No compatible newer release.");
    }
    String file() { return "update-"+code+".apk"; }
  }

  AppUpdates(Activity activity, Runnable changed) {
    this.activity=activity; this.changed=changed; state=activity.getSharedPreferences("updates",0);
    endpoint=activity.getString(R.string.update_manifest_url).trim();
    publicKey=activity.getString(R.string.update_public_key).trim();
    int installedCode=0;
    try{installedCode=activity.getPackageManager().getPackageInfo(activity.getPackageName(),0).versionCode;}
    catch(PackageManager.NameNotFoundException ignored){}
    installed=installedCode;
  }
  boolean available(){return offer!=null;}
  boolean reminder(){return available() && !reminded && resumed;}

  void checkManually(){
    if(endpoint.isEmpty()||publicKey.isEmpty()){
      new CinemaDialog.Builder(activity).setTitle("LocalCinema updates")
          .setMessage("This build has no trusted update feed. Use the APK from the official LocalCinema release.")
          .setPositiveButton("OK",null).show();
    }else if(available())show();
    else {
      check();
      android.widget.Toast.makeText(activity,"Checking for updates…",android.widget.Toast.LENGTH_SHORT).show();
    }
  }

  void resumed() {
    resumed=true;
    if(!cleaned && endpoint.isEmpty()){
      cleaned=true;
      worker.execute(() -> cleanup(null));
    }
    if(!closed && !endpoint.isEmpty() && !publicKey.isEmpty()){
      ui.removeCallbacks(poll);
      ui.postDelayed(poll,Math.max(500,nextCheck-SystemClock.elapsedRealtime()));
    }
  }
  void paused() { resumed=false; ui.removeCallbacks(poll); }
  void close() {
    closed=true; paused();
    if(dialog!=null)dialog.dismiss();
    if(listening)activity.unregisterReceiver(installStatus);
    worker.shutdownNow();
  }

  private void check() {
    if(closed || !resumed || running) return;
    if(downloading){ ui.postDelayed(poll,60000); return; }
    running=true;
    worker.execute(() -> {
      Offer fresh=null;
      boolean success=false;
      try{
        URL channel=https(endpoint);
        String cached=state.getString("manifest","");
        HttpURLConnection connection=open(channel);
        String etag=state.getString("etag","");
        if(!etag.isEmpty())connection.setRequestProperty("If-None-Match",etag);
        try{
          int status=connection.getResponseCode();
          if(status==200){
            try(InputStream in=connection.getInputStream()){cached=new String(read(in,65536),"UTF-8");}
            verifyEnvelope(cached);
            state.edit().putString("manifest",cached).putString("etag",connection.getHeaderField("ETag")).apply();
          } else if(status!=304) throw new IOException("Update service unavailable");
        } finally { connection.disconnect(); }
        success=true;
        fresh=fromEnvelope(cached,channel);
      } catch(Exception ignored) {
        try { fresh=fromEnvelope(state.getString("manifest",""),https(endpoint)); } catch(Exception absent){}
      }
      cleanup(fresh);
      Offer result=fresh;
      long delay=success?INTERVAL:backoff;
      backoff=success?120_000L:Math.min(INTERVAL,backoff*2);
      ui.post(() -> {
        running=false; if(closed)return;
        nextCheck=SystemClock.elapsedRealtime()+delay;
        if(offer==null || (result!=null && result.code>offer.code))reminded=false;
        offer=result;
        if(resumed){changed.run(); ui.removeCallbacks(poll);ui.postDelayed(poll,delay);}
      });
    });
  }

  private JSONObject verifyEnvelope(String raw) throws Exception {
    JSONObject envelope=new JSONObject(raw);
    byte[] payload=Base64.decode(envelope.getString("payload"),Base64.DEFAULT);
    PublicKey key=KeyFactory.getInstance("RSA").generatePublic(
        new X509EncodedKeySpec(Base64.decode(publicKey,Base64.DEFAULT)));
    java.security.Signature signature=java.security.Signature.getInstance("SHA256withRSA");
    signature.initVerify(key); signature.update(payload);
    if(!signature.verify(Base64.decode(envelope.getString("signature"),Base64.DEFAULT)))
      throw new GeneralSecurityException("Invalid update signature");
    return new JSONObject(new String(payload,"UTF-8"));
  }
  private Offer fromEnvelope(String envelope,URL channel) throws Exception {
    return new Offer(verifyEnvelope(envelope),activity.getPackageName(),installed,Build.VERSION.SDK_INT,channel);
  }

  void show() {
    if(offer==null || !resumed || (dialog!=null && dialog.isShowing())) return;
    reminded=true;
    Offer selected=offer;
    android.widget.LinearLayout content=Ui.column(activity);
    content.setPadding(Ui.dp(activity,16),0,Ui.dp(activity,16),0);
    text=Ui.text(activity,selected.notes.isEmpty()?"LocalCinema "+selected.name:selected.notes,15,Ui.MUTED);
    android.widget.ScrollView scroll=new android.widget.ScrollView(activity);
    scroll.addView(text);
    content.addView(scroll,new android.widget.LinearLayout.LayoutParams(-1,Ui.dp(activity,112)));
    progress=new android.widget.ProgressBar(activity,null,android.R.attr.progressBarStyleHorizontal);
    progress.setMax(100); progress.setVisibility(downloading?android.view.View.VISIBLE:android.view.View.GONE);
    content.addView(progress);
    android.widget.LinearLayout actions=Ui.row(activity);
    actions.setGravity(android.view.Gravity.RIGHT);
    actions.addView(Ui.button(activity,"Later",() -> dialog.dismiss()));
    submit=Ui.primary(Ui.button(activity,"Update",() -> prepare(selected)));
    actions.addView(submit);
    content.addView(actions);
    dialog=new CinemaDialog.Builder(activity).setTitle("LocalCinema "+selected.name+" is available").setView(content).show();
    submit.setEnabled(!downloading);
    submit.requestFocus();
  }

  private void prepare(Offer selected) {
    if(downloading || closed || selected!=offer)return;
    downloading=true;
    text.setText("Checking for a saved installer…");
    submit.setEnabled(false);
    worker.execute(() -> {
      File folder=UpdateFiles.directory(activity);
      File candidate=UpdateFiles.apk(activity,selected.file());
      File part=new File(folder,"download-part.apk");
      String problem=null;
      try {
        if(!folder.isDirectory() && !folder.mkdirs()) throw new IOException("LocalCinema could not open its update storage.");
        if(!verified(selected,candidate)){
          if(candidate.isFile())candidate.delete();
          if(folder.getUsableSpace()<selected.size+8L*1024*1024)throw new IOException("Free more storage and try again.");
          HttpURLConnection connection=open(selected.download);
          try{
            if(connection.getResponseCode()!=200)throw new IOException("The download is unavailable. Try again later.");
            long done=0;
            int previous=-1;
            try(InputStream in=connection.getInputStream(); FileOutputStream out=new FileOutputStream(part)){
              byte[] buffer=new byte[32768];
              for(int n;(n=in.read(buffer))!=-1;){
                if(closed || (done+=n)>selected.size)throw new IOException("The download was interrupted.");
                out.write(buffer,0,n);
                int percent=(int)(done*100/selected.size);
                if(percent!=previous){previous=percent;publishProgress(percent);}
              }
            }
          } finally { connection.disconnect(); }
          if(!verified(selected,part))throw new IOException("The downloaded APK did not pass verification.");
          if(!part.renameTo(candidate))throw new IOException("LocalCinema could not save the verified APK.");
        }
      } catch(Exception error) {
        problem=error.getClass()==IOException.class?error.getMessage():"The download could not finish. Check the connection and try again.";
      } finally { if(part.isFile())part.delete(); }
      final String message=problem;
      ui.post(() -> {
        downloading=false;
        if(closed || dialog==null || !dialog.isShowing())return;
        progress.setVisibility(android.view.View.GONE); submit.setEnabled(true);
        if(message!=null){text.setText(message);submit.setText("Retry");return;}
        text.setText("The APK is verified. Android will ask you to confirm installation.");
        submit.setText("Update now");
        submit.setOnClickListener(v -> install(selected));
      });
    });
  }

  private void publishProgress(int percent) {
    ui.post(() -> {
      if(closed || dialog==null || !dialog.isShowing())return;
      text.setText("Downloading update… "+percent+"%");
      progress.setVisibility(android.view.View.VISIBLE); progress.setProgress(percent);
    });
  }
  private void install(Offer selected) {
    if(!resumed || closed || offer!=selected)return;
    if(Build.VERSION.SDK_INT>=26 && !activity.getPackageManager().canRequestPackageInstalls()){
      try {
        Intent permission=new Intent("android.settings.MANAGE_UNKNOWN_APP_SOURCES",
            Uri.parse("package:"+activity.getPackageName()));
        activity.startActivity(permission);
        text.setText("Allow LocalCinema to request an install if Android offers that option, then choose Update now again.");
      } catch(ActivityNotFoundException | SecurityException error){text.setText("This TV does not offer app installation permission.");}
      return;
    }
    downloading=true; submit.setEnabled(false);
    worker.execute(() -> {
      boolean valid;
      try { valid=verified(selected,UpdateFiles.apk(activity,selected.file())); }
      catch(Exception error){valid=false;}
      final boolean ok=valid;
      ui.post(() -> {
        downloading=false;
        if(closed || !resumed || offer!=selected || !dialog.isShowing())return;
        submit.setEnabled(true);
        if(!ok){
          text.setText("The saved APK could not be verified. Download it again.");
          submit.setText("Retry"); submit.setOnClickListener(v -> prepare(selected));return;
        }
        if(Build.VERSION.SDK_INT>=21 && Build.VERSION.SDK_INT<24){installLegacy(selected);return;}
        if(Build.VERSION.SDK_INT<21){text.setText("In-app installation requires Android 5.0 or newer.");return;}
        Uri uri=UpdateFiles.uri(activity,selected.file());
        Intent installer=new Intent(Intent.ACTION_INSTALL_PACKAGE).setDataAndType(uri,"application/vnd.android.package-archive")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION).putExtra(Intent.EXTRA_RETURN_RESULT,true);
        try {
          state.edit().putString("in_use",selected.file()).putLong("in_use_since",System.currentTimeMillis()).apply();
          activity.startActivityForResult(installer,808);
          dialog.dismiss();
        } catch(ActivityNotFoundException | SecurityException error){
          installerReturned();
          text.setText("Android would not open the installer. Use your device’s supported app installation option.");
        }
      });
    });
  }
  private String installAction(){return activity.getPackageName()+".INSTALL_STATUS";}
  private void installLegacy(Offer selected) {
    if(!listening){
      activity.registerReceiver(installStatus,new IntentFilter(installAction()),
          activity.getPackageName()+".permission.UPDATE_STATUS",ui);
      listening=true;
    }
    downloading=true; submit.setEnabled(false);
    text.setText("Preparing Android’s installer…");
    worker.execute(() -> {
      PackageInstaller installer=activity.getPackageManager().getPackageInstaller();
      int id=-1;
      try {
        cancelSession();
        PackageInstaller.SessionParams params=new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
        params.setAppPackageName(activity.getPackageName()); params.setSize(selected.size);
        id=installer.createSession(params);
        try(PackageInstaller.Session session=installer.openSession(id)){
          try(InputStream in=new FileInputStream(UpdateFiles.apk(activity,selected.file()));
              OutputStream out=session.openWrite("base.apk",0,selected.size)){
            byte[] buffer=new byte[32768];
            for(int n;(n=in.read(buffer))!=-1;){
              if(closed || Thread.currentThread().isInterrupted())throw new IOException();
              out.write(buffer,0,n);
            }
            session.fsync(out);
          }
          if(closed)throw new IOException();
          state.edit().putInt("session",id).apply();
          Intent callback=new Intent(installAction()).setPackage(activity.getPackageName());
          PendingIntent pending=PendingIntent.getBroadcast(activity,id,callback,PendingIntent.FLAG_CANCEL_CURRENT);
          session.commit(pending.getIntentSender());
        }
      } catch(Exception error) {
        if(id>=0)try{installer.abandonSession(id);}catch(RuntimeException ignored){}
        state.edit().remove("session").apply();
        ui.post(() -> message("Android could not prepare the install. Check available storage and try again."));
      } finally {
        ui.post(() -> {downloading=false;if(!closed && submit!=null)submit.setEnabled(true);});
      }
    });
  }
  private void message(String value){
    if(!closed && dialog!=null && dialog.isShowing())text.setText(value);
  }
  private void cancelSession(){
    if(Build.VERSION.SDK_INT<21 || Build.VERSION.SDK_INT>=24)return;
    int id=state.getInt("session",-1);
    if(id>=0){
      try{activity.getPackageManager().getPackageInstaller().abandonSession(id);}catch(RuntimeException ignored){}
      state.edit().remove("session").apply();
    }
  }
  void installerReturned(){
    state.edit().remove("in_use").remove("in_use_since").apply();
  }

  private boolean verified(Offer selected,File file) throws Exception {
    if(!file.isFile() || file.length()!=selected.size)return false;
    MessageDigest digest=MessageDigest.getInstance("SHA-256");
    try(InputStream in=new FileInputStream(file)){
      byte[] buffer=new byte[32768];
      for(int n;(n=in.read(buffer))!=-1;)digest.update(buffer,0,n);
    }
    StringBuilder hex=new StringBuilder();
    for(byte b:digest.digest())hex.append(Integer.toHexString((b&255)|256).substring(1));
    if(!selected.digest.contentEquals(hex))return false;
    PackageManager pm=activity.getPackageManager();
    int flags=Build.VERSION.SDK_INT>=28 ? PackageManager.GET_SIGNING_CERTIFICATES : PackageManager.GET_SIGNATURES;
    PackageInfo archive=pm.getPackageArchiveInfo(file.getAbsolutePath(),flags);
    PackageInfo own=pm.getPackageInfo(activity.getPackageName(),flags);
    if(archive==null || !own.packageName.equals(archive.packageName) || archive.versionCode!=selected.code ||
        !selected.name.equals(archive.versionName) || archive.versionCode<=own.versionCode)return false;
    android.content.pm.Signature[] expected=Build.VERSION.SDK_INT>=28 && own.signingInfo!=null ? own.signingInfo.getApkContentsSigners():own.signatures;
    android.content.pm.Signature[] actual=Build.VERSION.SDK_INT>=28 && archive.signingInfo!=null ? archive.signingInfo.getApkContentsSigners():archive.signatures;
    return expected!=null && expected.length>0 && Arrays.equals(expected,actual);
  }
  private void cleanup(Offer current) {
    File[] files=UpdateFiles.directory(activity).listFiles();
    if(files==null)return;
    String held=state.getString("in_use","");
    long age=System.currentTimeMillis()-state.getLong("in_use_since",0);
    for(File file:files){
      String name=file.getName();
      if(name.equals(held) && age>=0 && age<INSTALL_GRACE && name.matches("update-[0-9]{1,10}\\.apk")
          && Long.parseLong(name.substring(7,name.length()-4))>installed)continue;
      if(name.equals("download.part") || name.equals("download-part.apk") || (name.matches("update-[0-9]{1,10}\\.apk") &&
          (current==null || !name.equals(current.file()))))file.delete();
    }
  }
  private static URL https(String value) throws Exception {
    URL url=new URL(value);
    if(!"https".equals(url.getProtocol()) || url.getHost().isEmpty() || url.getUserInfo()!=null || url.getRef()!=null ||
        (url.getPort()!=-1 && url.getPort()!=443))throw new MalformedURLException("Expected HTTPS");
    return url;
  }
  private static HttpURLConnection open(URL url) throws IOException {
    HttpURLConnection connection=(HttpURLConnection)url.openConnection();
    connection.setInstanceFollowRedirects(false);
    connection.setConnectTimeout(6000);connection.setReadTimeout(15000);
    return connection;
  }
  private static byte[] read(InputStream input,int limit) throws IOException {
    ByteArrayOutputStream result=new ByteArrayOutputStream();
    byte[] buffer=new byte[4096];
    for(int n;(n=input.read(buffer))!=-1;){
      if(result.size()+n>limit)throw new IOException("Update metadata is too large");
      result.write(buffer,0,n);
    }
    return result.toByteArray();
  }
}
