package tv.localcinema.tests;
import android.app.*;import android.content.*;import android.os.*;import android.view.*;import android.widget.*;import android.media.MediaPlayer;import java.lang.reflect.*;import java.util.*;import tv.localcinema.*;
/** Separate process run: verifies stored session/preferences and three source aspect ratios. */
public final class ReloadTests extends Instrumentation {
 private int checks;private StringBuilder log=new StringBuilder();
 private Object field(Object o,String name)throws Exception{Field f=o.getClass().getDeclaredField(name);f.setAccessible(true);return f.get(o);}
 private void check(boolean value,String label){if(!value)throw new AssertionError(label);checks++;log.append("PASS ").append(label).append('\n');}
 @Override public void onCreate(Bundle args){start();}
 @Override public void onStart(){Bundle result=new Bundle();try{
  final CinemaApp app=(CinemaApp)getTargetContext().getApplicationContext();
  if(!app.store.getString("lastUrl","").startsWith("http://10.0.2.2:")||!app.store.getString("lastServer","").equals("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"))throw new IllegalStateException("QA emulator state required");
  check(app.session==null,"fresh app process has no in-memory session");
  final Activity main=startActivitySync(new Intent(getTargetContext(),MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        LoginHelper.unlock(this);
  long deadline=System.currentTimeMillis()+20000;while((app.session==null||app.movies.isEmpty())&&System.currentTimeMillis()<deadline)Thread.sleep(100);
  check(app.session!=null&&app.session.profileId.equals("00000000000000000000000000000001"),"correct profile explicitly unlocked after process restart");
  check(app.volume()==.25f&&app.fit().equals("fit"),"volume and picture preferences survive restart");
  for(final Movie movie:new ArrayList<Movie>(app.movies)){
   ActivityMonitor monitor=addMonitor(PlayerActivity.class.getName(),null,false);
   runOnMainSync(new Runnable(){public void run(){main.startActivity(new Intent(main,PlayerActivity.class).putExtra("id",movie.id));}});
   final PlayerActivity p=(PlayerActivity)waitForMonitorWithTimeout(monitor,15000);check(p!=null,"open "+movie.path);
   deadline=System.currentTimeMillis()+25000;while(!(Boolean)field(p,"ready")&&System.currentTimeMillis()<deadline)Thread.sleep(100);
   check((Boolean)field(p,"ready"),"native prepare "+movie.path);
   Thread.sleep(1200);check((Float)field(p,"volume")==.25f&&field(p,"mode").equals("fit"),"preferences applied to "+movie.path);
   final SurfaceView surface=(SurfaceView)field(p,"surface");final FrameLayout stage=(FrameLayout)field(p,"stage");
   int vw=(Integer)field(p,"videoWidth"),vh=(Integer)field(p,"videoHeight");check(vw>0&&vh>0,"video dimensions "+movie.path);
   check(Math.abs(surface.getWidth()/(double)surface.getHeight()-vw/(double)vh)<.01,"Fit preserves "+movie.path+" aspect ratio");
   if(movie.path.equals("Wide.mp4")){
    final java.util.concurrent.CountDownLatch latch=new java.util.concurrent.CountDownLatch(1);final boolean[] audio={false};
    ((Handler)field(p,"engine")).post(new Runnable(){public void run(){try{MediaPlayer m=(MediaPlayer)field(p,"media");for(MediaPlayer.TrackInfo t:m.getTrackInfo())if(t.getTrackType()==2)audio[0]=true;}catch(Exception ignored){}finally{latch.countDown();}}});
    latch.await(5,java.util.concurrent.TimeUnit.SECONDS);check(audio[0],"AAC audio track available through native player");
   }
   runOnMainSync(new Runnable(){public void run(){p.finish();}});deadline=System.currentTimeMillis()+8000;while(field(p,"media")!=null&&System.currentTimeMillis()<deadline)Thread.sleep(100);check(field(p,"media")==null,"released "+movie.path);
  }
  runOnMainSync(new Runnable(){public void run(){main.finish();}});
  result.putString("stream",log.toString()+"\n"+checks+" reload/media checks passed\n");finish(Activity.RESULT_OK,result);
 }catch(Throwable e){result.putString("stream",log.toString()+"\nFAIL "+android.util.Log.getStackTraceString(e));finish(Activity.RESULT_CANCELED,result);}}
}
