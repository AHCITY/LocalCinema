package tv.localcinema;

/** One physical hold, limited to four updates/second. No runnable survives key-up. */
public final class SeekGesture {
  private long down=-1, last=-1; private int direction;
  public int step(int dir,long downTime,long now,int repeat) {
    if(down==downTime&&direction==dir&&now<=last)return 0;
    if(down!=downTime||direction!=dir||repeat==0){down=downTime;direction=dir;last=now;return dir;}
    if(now<=last||now-last<250)return 0;
    last=now;long held=Math.max(0,now-down);
    return dir*(held<1000?1:held<2000?2:held<3500?5:held<5000?10:held<7000?20:30);
  }
  public void release(){down=-1;last=-1;direction=0;}
}
