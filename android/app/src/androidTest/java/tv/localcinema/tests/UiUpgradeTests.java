package tv.localcinema.tests;
import android.app.*;import android.content.*;import android.os.*;import android.view.*;import android.view.accessibility.AccessibilityNodeInfo;import android.widget.*;import java.lang.reflect.*;import java.io.*;import java.util.*;import tv.localcinema.*;

/** Focused checks for the screenshot-driven TV UI changes, on the isolated emulator only. */
public final class UiUpgradeTests extends Instrumentation {
  private StringBuilder log=new StringBuilder();private int checks;
  private Bundle arguments;
  private void check(boolean okay,String text){if(!okay)throw new AssertionError(text);checks++;log.append("PASS ").append(text).append('\n');}
  private Object field(Object target,String name)throws Exception{Field f=target.getClass().getDeclaredField(name);f.setAccessible(true);return f.get(target);}
  private AccessibilityNodeInfo node(String text){AccessibilityNodeInfo root=getUiAutomation().getRootInActiveWindow();if(root==null)return null;for(AccessibilityNodeInfo n:root.findAccessibilityNodeInfosByText(text))if(n.getText()!=null&&text.equals(n.getText().toString()))return n;return null;}
  private void await(String text)throws Exception{long end=System.currentTimeMillis()+20000;while(System.currentTimeMillis()<end){if(node(text)!=null)return;Thread.sleep(150);}throw new AssertionError("Missing UI text: "+text);}
  private void click(String text)throws Exception{await(text);AccessibilityNodeInfo n=node(text);while(n!=null&&!n.isClickable())n=n.getParent();if(n==null||!n.performAction(AccessibilityNodeInfo.ACTION_CLICK))throw new AssertionError("Cannot click "+text);waitForIdleSync();}
  private void capture(String name)throws Exception{android.graphics.Bitmap bitmap=getUiAutomation().takeScreenshot();if(bitmap==null)throw new AssertionError("Screenshot unavailable");FileOutputStream out=new FileOutputStream(new File(getTargetContext().getFilesDir(),name+".png"));try{bitmap.compress(android.graphics.Bitmap.CompressFormat.PNG,100,out);}finally{out.close();bitmap.recycle();}}
  private ArtView hero(View view){if(view instanceof ArtView&&view.getWidth()>400&&view.getHeight()>260)return (ArtView)view;if(view instanceof ViewGroup){ViewGroup g=(ViewGroup)view;for(int i=0;i<g.getChildCount();i++){ArtView a=hero(g.getChildAt(i));if(a!=null)return a;}}return null;}
  @Override public void onCreate(Bundle args){arguments=args;start();}
  @Override public void onStart(){Bundle output=new Bundle();try{
    final CinemaApp app=(CinemaApp)getTargetContext().getApplicationContext();
    String server=arguments.getString("server");
    if(server!=null){
      if(!server.startsWith("http://10.0.2.2:"))throw new IllegalArgumentException("Expected the emulator's local QA endpoint");
      final Discovery.Server verified=Discovery.verify(server);
      if(!verified.id.equals("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"))throw new IllegalArgumentException("Expected the isolated QA identity");
      runOnMainSync(new Runnable(){public void run(){app.forget();app.connect(verified);}});
    }
    if(!app.store.getString("lastUrl","").startsWith("http://10.0.2.2:")||!app.store.getString("lastServer","").equals("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"))throw new IllegalStateException("Isolated QA state required");

    final Activity main=startActivitySync(new Intent(getTargetContext(),MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
    await("Who's watching?");check(app.session==null,"cold launch requires profile selection despite saved login");
    click("QA Amber");await("Enter your PIN");check(node("Profile avatar")==null,"sign-in has no avatar editing controls");check(node("Unlock")!=null,"direct numeric unlock action");capture("ui-signin");
    for(int i=0;i<4;i++)sendKeyDownUpSync(KeyEvent.KEYCODE_0);await("Incorrect PIN. Delete digits to retry, or finish entering a longer PIN.");check(app.session==null,"incorrect four-digit PIN shows an error automatically");
    for(int i=0;i<4;i++)sendKeyDownUpSync(KeyEvent.KEYCODE_DEL);
    for(int key:new int[]{KeyEvent.KEYCODE_1,KeyEvent.KEYCODE_2,KeyEvent.KEYCODE_3,KeyEvent.KEYCODE_4})sendKeyDownUpSync(key);
    long end=System.currentTimeMillis()+20000;while((app.session==null||app.movies.isEmpty())&&System.currentTimeMillis()<end)Thread.sleep(100);
    check(app.session!=null&&app.session.profileId.equals("00000000000000000000000000000001"),"remote numeric keys unlock correct profile");
    waitForIdleSync();Thread.sleep(2500);
    ArtView initial=hero(main.getWindow().getDecorView());long artEnd=System.currentTimeMillis()+20000;while((initial==null||initial.getDrawable()==null)&&System.currentTimeMillis()<artEnd){Thread.sleep(200);initial=hero(main.getWindow().getDecorView());}check(initial!=null&&initial.getDrawable()!=null,"featured thumbnail appears on initial launch before playback");
    check(node("Settings")!=null,"navigation exposes Settings rather than profile name Home");
    runOnMainSync(new Runnable(){public void run(){main.startActivity(new Intent(main,MainActivity.class).setAction(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER));}});
    await("Who's watching?");check(app.session==null,"launcher reopening clears the unlocked profile");
    LoginHelper.unlock(this);Thread.sleep(1500);

    ArtView art=hero(main.getWindow().getDecorView());
    check(art!=null&&art.getScaleType()==ImageView.ScaleType.CENTER_CROP&&art.getHeight()<main.getWindow().getDecorView().getHeight()*.66,"featured art leaves space for the library shelf");capture("ui-home");
    click("Settings");await("Refresh library");await("Advanced Effects · Off");capture("ui-settings");sendKeyDownUpSync(KeyEvent.KEYCODE_BACK);
    sendKeyDownUpSync(KeyEvent.KEYCODE_BACK);await("Exit LocalCinema?");
    check(node("Cancel").isFocused(),"compact exit dialog focuses Cancel");
    sendKeyDownUpSync(KeyEvent.KEYCODE_DPAD_CENTER);await("Settings");
    click("More info");await("Movie details");capture("ui-details");check(node("Options")!=null,"movie management remains connected");
    String classicId=null;
    for(Movie movie:app.movies)if("Classic".equals(movie.raw.optString("name")))classicId=movie.id;
    check(classicId!=null,"long playback fixture is available");
    final String playbackId=classicId;
    ActivityMonitor monitor=addMonitor(PlayerActivity.class.getName(),null,false);
    runOnMainSync(new Runnable(){public void run(){main.startActivity(new Intent(main,PlayerActivity.class).putExtra("id",playbackId).putExtra("restart",true));}});
    final PlayerActivity player=(PlayerActivity)waitForMonitorWithTimeout(monitor,15000);check(player!=null,"restyled player opens");
    end=System.currentTimeMillis()+25000;while(!(Boolean)field(player,"ready")&&System.currentTimeMillis()<end)Thread.sleep(100);check((Boolean)field(player,"ready"),"native engine prepares with new controls");Thread.sleep(1200);
    check(field(player,"play") instanceof PlayerButton&&field(player,"gear") instanceof PlayerButton,"lightweight vector playback controls installed");check(field(player,"seek") instanceof CinemaSeekBar,"timeline uses circular drawing with one shared centerline");
    View timeline=(View)field(player,"seek");
    View controls=(View)field(player,"controls");
    if(controls.getVisibility()!=View.VISIBLE)sendKeyDownUpSync(KeyEvent.KEYCODE_DPAD_UP);
    sendKeyDownUpSync(KeyEvent.KEYCODE_DPAD_UP);waitForIdleSync();
    check(timeline.hasFocus(),"D-pad Up moves from Play to the timeline");
    sendKeyDownUpSync(KeyEvent.KEYCODE_DPAD_DOWN);waitForIdleSync();
    check(((View)field(player,"play")).hasFocus(),"D-pad Down returns to Play");
    long pictureEnd=System.currentTimeMillis()+15000;
    while((Integer)field(player,"position")<1000&&System.currentTimeMillis()<pictureEnd)Thread.sleep(100);
    long hideEnd=System.currentTimeMillis()+10000;
    while(controls.getVisibility()==View.VISIBLE&&System.currentTimeMillis()<hideEnd)Thread.sleep(100);
    check(controls.getVisibility()!=View.VISIBLE,"playing controls autohide (position="+field(player,"position")+", duration="+field(player,"duration")+", playing="+field(player,"playing")+")");
    sendKeyDownUpSync(KeyEvent.KEYCODE_DPAD_UP);waitForIdleSync();
    check(controls.getVisibility()==View.VISIBLE&&(Boolean)field(player,"playing"),"Up reveals controls without pausing");
    hideEnd=System.currentTimeMillis()+10000;
    while(controls.getVisibility()==View.VISIBLE&&System.currentTimeMillis()<hideEnd)Thread.sleep(100);
    sendKeyDownUpSync(KeyEvent.KEYCODE_DPAD_CENTER);Thread.sleep(600);
    check(!(Boolean)field(player,"playing"),"Center on hidden controls pauses exactly once");
    check("Play".contentEquals(((PlayerButton)field(player,"play")).getText()),"pause updates the focused action label promptly");
    check(controls.getVisibility()==View.VISIBLE,"paused controls stay visible");capture("ui-player");
    sendKeyDownUpSync(KeyEvent.KEYCODE_MEDIA_PAUSE);Thread.sleep(500);check(!(Boolean)field(player,"playing"),"restyled controls preserve remote pause");
    runOnMainSync(new Runnable(){public void run(){player.finish();}});end=System.currentTimeMillis()+8000;while(field(player,"media")!=null&&System.currentTimeMillis()<end)Thread.sleep(100);check(field(player,"media")==null,"restyled player releases decoder");
    runOnMainSync(new Runnable(){public void run(){main.finish();}});
    output.putString("stream",log.toString()+"\n"+checks+" UI checks passed\n");finish(Activity.RESULT_OK,output);
  }catch(Throwable e){output.putString("stream",log.toString()+"\nFAIL "+android.util.Log.getStackTraceString(e));finish(Activity.RESULT_CANCELED,output);}}
}
