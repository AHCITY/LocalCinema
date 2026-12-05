package tv.localcinema;

import android.app.Activity;
import android.app.Dialog;
import android.content.Context;
import android.graphics.drawable.Drawable;
import android.os.Build;
import android.os.SystemClock;
import android.view.KeyEvent;
import android.view.InputDevice;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.widget.Toast;
import java.util.ArrayDeque;

final class RemoteDebug {
  private static final int[] SEQUENCE={KeyEvent.KEYCODE_MENU,KeyEvent.KEYCODE_1,KeyEvent.KEYCODE_1,KeyEvent.KEYCODE_2,KeyEvent.KEYCODE_2};
  private static int cursor;
  private static long last;
  private static boolean enabled;
  private static ViewGroup pointerRoot;
  private static Drawable pointer;
  private static boolean pointerEnabled;
  private static int pointerSize, edgeRepeats;
  private static float x,y;
  private static final ArrayDeque<String> keys=new ArrayDeque<>();

  static boolean handle(Activity activity, KeyEvent event) {
    int key=event.getKeyCode();
    if(key==KeyEvent.KEYCODE_NUMPAD_1)key=KeyEvent.KEYCODE_1;
    if(key==KeyEvent.KEYCODE_NUMPAD_2)key=KeyEvent.KEYCODE_2;
    if(handleWindow(activity.getWindow(),event))return true;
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
    if(!enabled){keys.clear();pointerEnabled=false;hidePointer();}
    Toast.makeText(activity,enabled?"LocalCinema Debug Mode enabled":"LocalCinema Debug Mode disabled",Toast.LENGTH_SHORT).show();
    return true;
  }
  static boolean enabled(){return enabled;}
  static void togglePointer(Activity activity){
    if(!enabled || Build.VERSION.SDK_INT<18)return;
    pointerEnabled=!pointerEnabled;
    if(pointerEnabled) showPointer(activity.getWindow());
    else hidePointer();
  }
  static void focus(Window window,boolean focused){
    if(focused && pointerEnabled)showPointer(window);
    else if(pointerRoot==window.getDecorView())hidePointer();
  }
  private static void showPointer(Window window){
    if(Build.VERSION.SDK_INT<21 || pointerRoot==window.getDecorView())return;
    View root=window.getDecorView();
    if(!(root instanceof ViewGroup) || root.getWidth()<1)return;
    hidePointer();
    pointerRoot=(ViewGroup)root;
    pointer=root.getContext().getDrawable(R.drawable.debug_pointer);
    pointerSize=Ui.dp(root.getContext(),28);
    x=root.getWidth()/2f;y=root.getHeight()/2f;
    pointerRoot.getOverlay().add(pointer);
    move(0,0);
  }
  static void hidePointer(){
    if(pointer!=null)pointerRoot.getOverlay().remove(pointer);
    pointer=null;
    pointerRoot=null;
  }
  static boolean handleWindow(Window window,KeyEvent event){
    if(!enabled || !pointerEnabled)return false;
    showPointer(window);
    if(pointer==null)return false;
    int key=event.getKeyCode();
    boolean down=event.getAction()==KeyEvent.ACTION_DOWN;
    if(key==KeyEvent.KEYCODE_BACK){
      if(event.getAction()==KeyEvent.ACTION_UP){pointerEnabled=false;hidePointer();}
      return true;
    }
    if(key==KeyEvent.KEYCODE_DPAD_CENTER || key==KeyEvent.KEYCODE_ENTER){
      if(down && event.getRepeatCount()==0){
        long now=SystemClock.uptimeMillis();
        ViewGroup target=pointerRoot;
        float clickX=x,clickY=y;
        for(int action:new int[]{MotionEvent.ACTION_DOWN,MotionEvent.ACTION_UP}){
          MotionEvent click=MotionEvent.obtain(now,now,action,clickX,clickY,0);
          target.dispatchTouchEvent(click);
          click.recycle();
        }
      }
      return true;
    }
    int step=Ui.dp(pointerRoot.getContext(),event.getRepeatCount()<4?12:23);
    int dx=key==KeyEvent.KEYCODE_DPAD_LEFT?-step:key==KeyEvent.KEYCODE_DPAD_RIGHT?step:0;
    int dy=key==KeyEvent.KEYCODE_DPAD_UP?-step:key==KeyEvent.KEYCODE_DPAD_DOWN?step:0;
    if(key==KeyEvent.KEYCODE_PAGE_UP || key==KeyEvent.KEYCODE_PAGE_DOWN){
      if(down)scroll(key==KeyEvent.KEYCODE_PAGE_UP?3:-3);
      return true;
    }
    if(dx==0 && dy==0)return false;
    if(down){
      if(event.getRepeatCount()==0)edgeRepeats=0;
      float oldY=y;
      move(dx,dy);
      if(dy!=0 && oldY==y && edgeRepeats++%2==0)scroll(dy<0?2:-2);
    }
    return true;
  }
  private static void move(int dx,int dy){
    int offset=pointerSize/8;
    x=Math.max(offset,Math.min(pointerRoot.getWidth()-pointerSize+offset,x+dx));
    y=Math.max(offset,Math.min(pointerRoot.getHeight()-pointerSize+offset,y+dy));
    int left=(int)x-offset,top=(int)y-offset;
    pointer.setBounds(left,top,left+pointerSize,top+pointerSize);
  }
  private static void scroll(float amount){
    MotionEvent.PointerProperties properties=new MotionEvent.PointerProperties();
    properties.toolType=MotionEvent.TOOL_TYPE_MOUSE;
    MotionEvent.PointerCoords coords=new MotionEvent.PointerCoords();
    coords.x=x;coords.y=y;coords.setAxisValue(MotionEvent.AXIS_VSCROLL,amount);
    long now=SystemClock.uptimeMillis();
    MotionEvent event=MotionEvent.obtain(now,now,MotionEvent.ACTION_SCROLL,1,
        new MotionEvent.PointerProperties[]{properties},new MotionEvent.PointerCoords[]{coords},
        0,0,1,1,0,0,InputDevice.SOURCE_MOUSE,0);
    pointerRoot.dispatchGenericMotionEvent(event);
    event.recycle();
  }
  static class PointerDialog extends Dialog {
    PointerDialog(Context context){super(context);}
    PointerDialog(Context context,int theme){super(context,theme);}
    @Override public boolean dispatchKeyEvent(KeyEvent event){
      return handleWindow(getWindow(),event)||super.dispatchKeyEvent(event);
    }
    @Override public void onWindowFocusChanged(boolean focused){
      super.onWindowFocusChanged(focused);
      focus(getWindow(),focused);
    }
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
