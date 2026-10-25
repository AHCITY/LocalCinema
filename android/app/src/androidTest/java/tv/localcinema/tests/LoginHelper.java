package tv.localcinema.tests;
import android.app.Instrumentation;
import android.view.KeyEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import tv.localcinema.CinemaApp;

final class LoginHelper {
  private static AccessibilityNodeInfo find(Instrumentation t,String text) {
    AccessibilityNodeInfo root=t.getUiAutomation().getRootInActiveWindow();
    if(root==null)return null;
    for(AccessibilityNodeInfo n:root.findAccessibilityNodeInfosByText(text))
      if(n.getText()!=null&&text.equals(n.getText().toString()))return n;
    return null;
  }
  private static void click(Instrumentation t,String text)throws Exception {
    long end=System.currentTimeMillis()+20000;AccessibilityNodeInfo n=null;
    while(System.currentTimeMillis()<end&&(n=find(t,text))==null)Thread.sleep(100);
    while(n!=null&&!n.isClickable())n=n.getParent();
    if(n==null||!n.performAction(AccessibilityNodeInfo.ACTION_CLICK))throw new AssertionError("Missing "+text);
    t.waitForIdleSync();
  }
  static void unlock(Instrumentation t)throws Exception {
    click(t,"QA Amber");Thread.sleep(250);
    for(int k:new int[]{KeyEvent.KEYCODE_1,KeyEvent.KEYCODE_2,KeyEvent.KEYCODE_3,KeyEvent.KEYCODE_4})t.sendKeyDownUpSync(k);
    click(t,"Unlock");
    CinemaApp a=(CinemaApp)t.getTargetContext().getApplicationContext();
    long end=System.currentTimeMillis()+20000;
    while((a.session==null||a.movies.isEmpty())&&System.currentTimeMillis()<end)Thread.sleep(100);
    if(a.session==null||a.movies.isEmpty())throw new AssertionError("PIN login did not complete");
    t.waitForIdleSync();
  }
}
