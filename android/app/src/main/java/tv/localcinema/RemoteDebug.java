package tv.localcinema;

import android.app.Activity;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.drawable.Drawable;
import android.os.Build;
import android.os.SystemClock;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Toast;
import java.util.ArrayDeque;

final class RemoteDebug {
  private static final int[] SEQUENCE={KeyEvent.KEYCODE_MENU,KeyEvent.KEYCODE_1,KeyEvent.KEYCODE_1,KeyEvent.KEYCODE_2,KeyEvent.KEYCODE_2};
  private static int cursor;
  private static long last;
  private static boolean enabled;
  private static ViewGroup pointerRoot;
  private static Pointer pointer;
  private static final ArrayDeque<String> keys=new ArrayDeque<>();

  static boolean handle(Activity activity, KeyEvent event) {
    int key=event.getKeyCode();
    if(key==KeyEvent.KEYCODE_NUMPAD_1)key=KeyEvent.KEYCODE_1;
    if(key==KeyEvent.KEYCODE_NUMPAD_2)key=KeyEvent.KEYCODE_2;
    if(pointerRoot!=activity.getWindow().getDecorView()) hidePointer();
    if(enabled && pointer!=null && handlePointer(event))return true;
    if(event.getAction()!=KeyEvent.ACTION_DOWN || event.getRepeatCount()!=0)return false;
    if(enabled){
      if(keys.size()==10)keys.removeFirst();
      keys.addLast(KeyEvent.keyCodeToString(key));
    }
    long now=SystemClock.uptimeMillis();
    if(now-last>3500)cursor=0;
    last=now;
    if(key!=SEQUENCE[cursor]){cursor=key==SEQUENCE[0]?1:0;return false;}
    if(++cursor<SEQUENCE.length)return key!=KeyEvent.KEYCODE_MENU;
    cursor=0;
    enabled=!enabled;
    if(!enabled){keys.clear();hidePointer();}
    Toast.makeText(activity,enabled?"LocalCinema Debug Mode enabled":"LocalCinema Debug Mode disabled",Toast.LENGTH_SHORT).show();
    return true;
  }
  static boolean enabled(){return enabled;}
  static void togglePointer(Activity activity){
    if(!enabled || Build.VERSION.SDK_INT<18)return;
    if(pointer!=null){hidePointer();return;}
    View root=activity.getWindow().getDecorView();
    if(!(root instanceof ViewGroup) || root.getWidth()<1)return;
    pointerRoot=(ViewGroup)root;
    pointer=new Pointer(Ui.dp(activity,8),root.getWidth()/2f,root.getHeight()/2f);
    pointerRoot.getOverlay().add(pointer);
    pointer.move(0,0);
  }
  static void hidePointer(){
    if(pointer!=null)pointerRoot.getOverlay().remove(pointer);
    pointer=null;
    pointerRoot=null;
  }
  private static boolean handlePointer(KeyEvent event){
    int key=event.getKeyCode();
    boolean down=event.getAction()==KeyEvent.ACTION_DOWN;
    if(key==KeyEvent.KEYCODE_BACK){
      if(event.getAction()==KeyEvent.ACTION_UP)hidePointer();
      return true;
    }
    if(key==KeyEvent.KEYCODE_DPAD_CENTER || key==KeyEvent.KEYCODE_ENTER){
      if(down && event.getRepeatCount()==0){
        long now=SystemClock.uptimeMillis();
        for(int action:new int[]{MotionEvent.ACTION_DOWN,MotionEvent.ACTION_UP}){
          MotionEvent click=MotionEvent.obtain(now,now,action,pointer.x,pointer.y,0);
          pointerRoot.dispatchTouchEvent(click);
          click.recycle();
        }
      }
      return true;
    }
    int step=event.getRepeatCount()<4?12:23;
    int dx=key==KeyEvent.KEYCODE_DPAD_LEFT?-step:key==KeyEvent.KEYCODE_DPAD_RIGHT?step:0;
    int dy=key==KeyEvent.KEYCODE_DPAD_UP?-step:key==KeyEvent.KEYCODE_DPAD_DOWN?step:0;
    if(dx==0 && dy==0)return false;
    if(down)pointer.move(dx,dy);
    return true;
  }
  private static final class Pointer extends Drawable {
    private final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);
    private final int radius;
    private float x,y;
    Pointer(int radius,float x,float y){this.radius=radius;this.x=x;this.y=y;}
    void move(int dx,int dy){
      x=Math.max(radius,Math.min(pointerRoot.getWidth()-radius,x+dx));
      y=Math.max(radius,Math.min(pointerRoot.getHeight()-radius,y+dy));
      setBounds((int)x-radius,(int)y-radius,(int)x+radius,(int)y+radius);
      invalidateSelf();
    }
    @Override public void draw(Canvas canvas){
      paint.setColor(0xff181318);
      canvas.drawCircle(x,y,radius,paint);
      paint.setColor(0xfffceef3);
      canvas.drawCircle(x,y,radius*.7f,paint);
      paint.setColor(0xffc81239);
      canvas.drawCircle(x,y,radius*.4f,paint);
    }
    @Override public void setAlpha(int alpha){}
    @Override public void setColorFilter(android.graphics.ColorFilter filter){}
    @Override public int getOpacity(){return android.graphics.PixelFormat.TRANSLUCENT;}
  }
  static String summary(Activity activity,String detail){
    String version="";
    try{version=activity.getPackageManager().getPackageInfo(activity.getPackageName(),0).versionName;}
    catch(android.content.pm.PackageManager.NameNotFoundException ignored){}
    android.content.pm.PackageInfo web=Build.VERSION.SDK_INT>=26 ? android.webkit.WebView.getCurrentWebViewPackage():null;
    Runtime runtime=Runtime.getRuntime();
    return "LocalCinema "+version+"\nAndroid "+Build.VERSION.RELEASE+" (API "+Build.VERSION.SDK_INT+")\n"+
        "WebView "+(web==null?"version unavailable":web.versionName)+"\n"+
        "App heap "+((runtime.totalMemory()-runtime.freeMemory())/1048576)+" MiB\n"+detail+"\nRemote: "+keys;
  }
}
