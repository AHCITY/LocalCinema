package tv.localcinema.tests;

import android.app.*;
import android.content.Intent;
import android.os.*;
import android.view.*;
import android.widget.*;
import org.json.*;
import tv.localcinema.*;
import java.lang.reflect.Field;
import java.util.*;

/** Runs only against an explicitly supplied isolated QA server on an emulator. */
public final class SmokeTests extends Instrumentation {
    private Bundle arguments;private int checks;private StringBuilder log=new StringBuilder();
    @Override public void onCreate(Bundle args){arguments=args;start();}
    private void check(boolean condition,String message){if(!condition)throw new AssertionError(message);checks++;log.append("PASS ").append(message).append('\n');}
    private Object field(Object owner,String name)throws Exception{Field f=owner.getClass().getDeclaredField(name);f.setAccessible(true);return f.get(owner);}
    private static TextView find(View v,String text){if(v instanceof TextView&&text.equals(((TextView)v).getText().toString()))return (TextView)v;if(v instanceof ViewGroup){ViewGroup group=(ViewGroup)v;for(int i=0;i<group.getChildCount();i++){TextView result=find(group.getChildAt(i),text);if(result!=null)return result;}}return null;}
    private void click(final Activity a,final String label)throws Exception{runOnMainSync(new Runnable(){public void run(){TextView view=find(a.getWindow().getDecorView(),label);if(view==null)throw new AssertionError("Missing action "+label);view.performClick();}});waitForIdleSync();}
    private void waitReady(PlayerActivity player)throws Exception{long end=System.currentTimeMillis()+25000;while(System.currentTimeMillis()<end){if((Boolean)field(player,"ready")&&(Integer)field(player,"duration")>0)return;Thread.sleep(100);}throw new AssertionError("Native playback did not prepare");}
    private void capture(String name)throws Exception {
        android.graphics.Bitmap bitmap=getUiAutomation().takeScreenshot();
        if(bitmap==null)return;
        java.io.FileOutputStream out=new java.io.FileOutputStream(new java.io.File(getTargetContext().getFilesDir(),name+".png"));
        try{bitmap.compress(android.graphics.Bitmap.CompressFormat.PNG,100,out);}finally{out.close();bitmap.recycle();}
    }
    @Override public void onStart(){Bundle output=new Bundle();try{
        String server=arguments.getString("server");if(server==null||!server.startsWith("http://10.0.2.2:"))throw new IllegalArgumentException("Only the Android emulator's host QA endpoint is permitted.");
        final CinemaApp app=(CinemaApp)getTargetContext().getApplicationContext();
        final Discovery.Server found=Discovery.verify(server);
        check(found.id.equals("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"),"isolated QA server identity");
        final Api.Session guest=new Api.Session(found.url,found.id,"","","");
        JSONObject profiles=Api.request(guest,"/api/profiles",null).json;check(profiles.getJSONArray("profiles").length()==3,"three QA profiles");
        final Api.Session[] users=new Api.Session[3];String mediaId="";
        for(int i=0;i<3;i++){
            String id=String.format(Locale.US,"%032x",i+1);Api.Result login=Api.request(guest,"/api/profile/login",Api.object("id",id,"pin","1234"));users[i]=new Api.Session(found.url,found.id,login.cookie,id,login.json.getString("name"));
            JSONArray items=Api.request(users[i],"/api/library",null).json.getJSONArray("videos");check(items.length()>=3,"catalog for profile "+i);mediaId=items.getJSONObject(0).getString("id");
            Api.request(users[i],"/api/preferences",Api.object("progressItem",Api.object("id",mediaId,"seconds",12+i*20,"duration",120),"currentId",mediaId,"settings",Api.object("volume",.25+i*.25,"fitMode",new String[]{"fit","crop","stretch"}[i])));
        }
        for(int repeat=0;repeat<3;repeat++)for(int i=0;i<3;i++){
            JSONObject p=Api.request(users[i],"/api/preferences",null).json;check(p.getString("profileId").equals(users[i].profileId),"owner isolation "+repeat+":"+i);check(p.getJSONObject("progress").getDouble(mediaId)==12+i*20,"progress isolation "+repeat+":"+i);check(p.getJSONObject("settings").getDouble("volume")==.25+i*.25,"volume isolation "+repeat+":"+i);check(p.getJSONObject("settings").getString("fitMode").equals(new String[]{"fit","crop","stretch"}[i]),"picture isolation "+repeat+":"+i);
        }
        try{Api.request(new Api.Session(found.url,found.id,users[1].cookie,users[0].profileId,"stale"),"/api/preferences",Api.object("settings",Api.object("volume",0)));throw new AssertionError("Stale owner accepted");}catch(Api.Failure e){check(e.status==409,"stale profile write rejected");}
        runOnMainSync(new Runnable(){public void run(){app.forget();app.connect(found);
            for(int i=0;i<3;i++){app.signIn(users[i]);check(app.preferences.length()==0,"profile switch clears personal memory "+i);check(!app.owns(users[(i+1)%3],app.epoch),"different profile rejected "+i);}
            app.signIn(users[0]);}});
        final Activity main=startActivitySync(new Intent(getTargetContext(),MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        LoginHelper.unlock(this);
        long end=System.currentTimeMillis()+15000;while(app.movies.isEmpty()&&System.currentTimeMillis()<end)Thread.sleep(100);waitForIdleSync();check(!app.movies.isEmpty(),"main activity loads authenticated catalog");
        check(app.progress(mediaId)==12,"resume preferences loaded");check(app.fit().equals("fit"),"display preference loaded");Thread.sleep(1800);capture("home");
        for(int i=0;i<30;i++){sendKeyDownUpSync(i%3==0?KeyEvent.KEYCODE_DPAD_DOWN:KeyEvent.KEYCODE_DPAD_RIGHT);}waitForIdleSync();check(main.getCurrentFocus()!=null,"focus survives rapid D-pad navigation");
        final Movie movie=app.movie(mediaId);ActivityMonitor monitor=addMonitor(PlayerActivity.class.getName(),null,false);
        runOnMainSync(new Runnable(){public void run(){main.startActivity(new Intent(main,PlayerActivity.class).putExtra("id",movie.id));}});
        final PlayerActivity player=(PlayerActivity)waitForMonitorWithTimeout(monitor,15000);check(player!=null,"native player activity starts");waitReady(player);Thread.sleep(2000);check((Integer)field(player,"position")>=10000,"native resume restored (position="+field(player,"position")+")");check(Math.abs((Float)field(player,"volume")-.25f)<.001,"profile volume applied to player");
        final FrameLayout stage=(FrameLayout)field(player,"stage");final SurfaceView surface=(SurfaceView)field(player,"surface");
        check((player.getWindow().getAttributes().flags&WindowManager.LayoutParams.FLAG_FULLSCREEN)!=0,"native fullscreen window");
        check(surface.getWidth()<=stage.getWidth()&&surface.getHeight()<=stage.getHeight(),"Fit surface stays in viewport");
        for(final String mode:new String[]{"auto","fit","crop","stretch"}){
            runOnMainSync(new Runnable(){public void run(){try{Field m=PlayerActivity.class.getDeclaredField("mode");m.setAccessible(true);m.set(player,mode);java.lang.reflect.Method layout=PlayerActivity.class.getDeclaredMethod("layoutVideo");layout.setAccessible(true);layout.invoke(player);final android.os.Handler engine=(android.os.Handler)field(player,"engine");engine.post(new Runnable(){public void run(){try{Object media=field(player,"media");java.lang.reflect.Method scale=PlayerActivity.class.getDeclaredMethod("setScale",android.media.MediaPlayer.class);scale.setAccessible(true);scale.invoke(player,media);}catch(Exception e){throw new RuntimeException(e);}}});}catch(Exception e){throw new RuntimeException(e);}}});waitForIdleSync();
            check(mode.equals("crop")?(surface.getWidth()>=stage.getWidth()&&surface.getHeight()>=stage.getHeight()):(surface.getWidth()<=stage.getWidth()&&surface.getHeight()<=stage.getHeight()),mode+" surface bounds");Thread.sleep(700);capture("player-"+mode);
        }
        int before=(Integer)field(player,"position");sendKeyDownUpSync(KeyEvent.KEYCODE_MEDIA_FAST_FORWARD);Thread.sleep(1500);check((Integer)field(player,"position")>=before+5000,"remote seek advances playback");
        sendKeyDownUpSync(KeyEvent.KEYCODE_MEDIA_PAUSE);Thread.sleep(600);check(!(Boolean)field(player,"playing"),"remote pause");sendKeyDownUpSync(KeyEvent.KEYCODE_MEDIA_PLAY);Thread.sleep(600);check((Boolean)field(player,"playing"),"remote play");
        runOnMainSync(new Runnable(){public void run(){player.finish();}});Thread.sleep(1800);check(field(player,"media")==null,"decoder released on exit");
        JSONObject saved=Api.request(users[0],"/api/preferences",null).json;check(saved.getJSONObject("progress").optDouble(mediaId)>12,"exit progress persisted to shared backend");
        check(Api.request(users[1],"/api/preferences",null).json.getJSONObject("progress").getDouble(mediaId)==32,"other profile unchanged after playback");
        runOnMainSync(new Runnable(){public void run(){main.finish();}});
        output.putString("stream",log.toString()+"\n"+checks+" checks passed\n");finish(Activity.RESULT_OK,output);
    }catch(Throwable error){output.putString("stream",log.toString()+"\nFAIL "+error.toString()+"\n"+android.util.Log.getStackTraceString(error));finish(Activity.RESULT_CANCELED,output);}}
}
