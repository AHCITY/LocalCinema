package tv.localcinema.tests;
import android.app.*;import android.content.*;import android.os.*;import java.lang.reflect.*;import org.json.*;import tv.localcinema.*;
/** Controlled synthetic downloads, never a real torrent or physical TV. */
public final class PartialTests extends Instrumentation {
 private StringBuilder log=new StringBuilder();private int checks;
 private Object field(Object o,String name)throws Exception{Field f=o.getClass().getDeclaredField(name);f.setAccessible(true);return f.get(o);}
 private void check(boolean ok,String text){if(!ok)throw new AssertionError(text);checks++;log.append("PASS ").append(text).append('\n');}
 @Override public void onCreate(Bundle args){start();}
 @Override public void onStart(){Bundle out=new Bundle();try{
 final CinemaApp app=(CinemaApp)getTargetContext().getApplicationContext();
 final Discovery.Server server=Discovery.verify("http://10.0.2.2:8767");
 if(!server.id.equals("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"))throw new AssertionError("QA server only");
 Api.Session guest=new Api.Session(server.url,server.id,"","","");String id="00000000000000000000000000000001";
 Api.Result login=Api.request(guest,"/api/profile/login",Api.object("id",id,"pin","1234"));
 final Api.Session owner=new Api.Session(server.url,server.id,login.cookie,id,"QA Amber");
 Api.request(owner,"/qa/partial?percent=0",new JSONObject());
 final JSONArray rows=Api.request(owner,"/api/library",null).json.getJSONArray("videos");
 runOnMainSync(new Runnable(){public void run(){app.connect(server);app.signIn(owner);app.movies.clear();for(int i=0;i<rows.length();i++)app.movies.add(new Movie(rows.optJSONObject(i)));}});
 Movie chosen=null;for(Movie movie:app.movies)if(movie.raw.optJSONObject("download")!=null)chosen=movie;
 if(chosen==null)throw new AssertionError("No partial fixture");final Movie movie=chosen;
 final PlayerActivity player=(PlayerActivity)startActivitySync(new Intent(getTargetContext(),PlayerActivity.class).putExtra("id",movie.id).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
 Thread.sleep(1500);check((Boolean)field(player,"waitingForData"),"unready media waits without opening invalid bytes");
 Api.request(owner,"/qa/partial?percent=50",new JSONObject());
 long end=System.currentTimeMillis()+23000;while(!(Boolean)field(player,"ready")&&System.currentTimeMillis()<end)Thread.sleep(200);
 check((Boolean)field(player,"ready"),"native decoder opens verified partial MP4 after data arrives");
 Thread.sleep(5000);int before=(Integer)field(player,"position");check(before>0,"partial stream displays advancing playback");
 Thread.sleep(27000);check((Boolean)field(player,"waitingForData")||!(Boolean)field(player,"playing"),"paused download enters bounded waiting state");
 Api.request(owner,"/qa/partial?percent=100",new JSONObject());
 end=System.currentTimeMillis()+24000;while(((Integer)field(player,"position")<before+1000||(Boolean)field(player,"waitingForData"))&&System.currentTimeMillis()<end)Thread.sleep(200);
 check(!(Boolean)field(player,"waitingForData"),"new data automatically resumes playback");check((Integer)field(player,"position")>=before,"recovery retains position");
 runOnMainSync(new Runnable(){public void run(){player.finish();}});Thread.sleep(1000);check(field(player,"media")==null,"partial player releases decoder on exit");
 out.putString("stream",log.toString()+checks+" progressive player checks passed");finish(Activity.RESULT_OK,out);
 }catch(Throwable e){out.putString("stream",log.toString()+"FAIL "+android.util.Log.getStackTraceString(e));finish(Activity.RESULT_CANCELED,out);}}
}
