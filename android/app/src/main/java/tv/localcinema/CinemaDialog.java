package tv.localcinema;
import android.app.Dialog;
import android.content.*;
import android.graphics.Color;
import android.view.*;
import android.widget.*;

/** Small framework-only dark dialogs, with the same callbacks as the old menus. */
public final class CinemaDialog {
  public static final class Builder {
    private final Context c;private String title="",message;private View view;
    private String[] items;private int selected=-1;private boolean choice,cancelable=true,compact;
    private String positive,negative,neutral;private DialogInterface.OnClickListener action,yes,no,other;
    private DialogInterface.OnCancelListener cancel;
    public Builder(Context context){c=context;}
    public Builder setTitle(String s){title=s;return this;}
    public Builder setMessage(String s){message=s;return this;}
    public Builder setView(View v){view=v;return this;}
    public Builder setCancelable(boolean b){cancelable=b;return this;}
    public Builder setItems(String[] a,DialogInterface.OnClickListener l){items=a;action=l;return this;}
    public Builder focusItem(int position){selected=position;return this;}
    public Builder setSingleChoiceItems(String[] a,int checked,DialogInterface.OnClickListener l){items=a;selected=checked;choice=true;action=l;return this;}
    public Builder setPositiveButton(String s,DialogInterface.OnClickListener l){positive=s;yes=l;return this;}
    public Builder setNegativeButton(String s,DialogInterface.OnClickListener l){negative=s;no=l;return this;}
    public Builder setNeutralButton(String s,DialogInterface.OnClickListener l){neutral=s;other=l;return this;}
    public Builder setOnCancelListener(DialogInterface.OnCancelListener l){cancel=l;return this;}
    public Builder compact(){compact=true;return this;}
    public Dialog show(){
      final Dialog d=new RemoteDebug.PointerDialog(c);d.requestWindowFeature(Window.FEATURE_NO_TITLE);d.setCancelable(cancelable);
      d.setOnCancelListener(cancel);LinearLayout panel=Ui.column(c);panel.setPadding(Ui.dp(c,24),Ui.dp(c,12),Ui.dp(c,24),Ui.dp(c,18));
      TextView heading=Ui.heading(c,title);Ui.ellipsis(heading,2);panel.addView(heading);
      final int height=c.getResources().getDisplayMetrics().heightPixels;
      final int maxBodyHeight=Math.max(Ui.dp(c,48),Math.min(Ui.dp(c,360),height-Ui.dp(c,172)));
      ScrollView scroll=new ScrollView(c){
        @Override protected void onMeasure(int widthSpec,int heightSpec){
          int cap=MeasureSpec.getMode(heightSpec)==MeasureSpec.UNSPECIFIED?maxBodyHeight:
              Math.min(MeasureSpec.getSize(heightSpec),maxBodyHeight);
          super.onMeasure(widthSpec,MeasureSpec.makeMeasureSpec(cap,MeasureSpec.AT_MOST));
        }
      };
      LinearLayout body=Ui.column(c);scroll.addView(body);
      if(message!=null||view!=null||items!=null)panel.addView(scroll,new LinearLayout.LayoutParams(-1,-2));
      if(message!=null){TextView text=Ui.label(c,message,16);text.setPadding(0,0,0,Ui.dp(c,16));body.addView(text);}
      if(view!=null)body.addView(view);
      if(items!=null)for(int i=0;i<items.length;i++){final int at=i;
        Button b=Ui.button(c,(choice?(i==selected?"●  ":"○  "):"")+items[i],new Runnable(){public void run(){if(!choice)d.dismiss();if(action!=null)action.onClick(d,at);}});
        b.setGravity(Gravity.LEFT|Gravity.CENTER_VERTICAL);Ui.quiet(b,i==selected);
        body.addView(b,new LinearLayout.LayoutParams(-1,-2));
      }
      LinearLayout buttons=Ui.row(c);buttons.setGravity(Gravity.RIGHT);panel.addView(buttons);
      if(negative!=null)Ui.addButton(buttons,Ui.button(c,negative,new Runnable(){public void run(){d.dismiss();if(no!=null)no.onClick(d,DialogInterface.BUTTON_NEGATIVE);}}));
      if(neutral!=null)Ui.addButton(buttons,Ui.button(c,neutral,new Runnable(){public void run(){d.dismiss();if(other!=null)other.onClick(d,DialogInterface.BUTTON_NEUTRAL);}}));
      if(positive!=null)Ui.addButton(buttons,Ui.button(c,positive,new Runnable(){public void run(){d.dismiss();if(yes!=null)yes.onClick(d,DialogInterface.BUTTON_POSITIVE);}}));
      d.setContentView(panel);Window w=d.getWindow();w.setBackgroundDrawable(Ui.shape(Ui.BG,0xff41424a));w.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN|WindowManager.LayoutParams.SOFT_INPUT_ADJUST_NOTHING);
      d.show();int screen=c.getResources().getDisplayMetrics().widthPixels;
      w.setFlags(WindowManager.LayoutParams.FLAG_ALT_FOCUSABLE_IM,WindowManager.LayoutParams.FLAG_ALT_FOCUSABLE_IM);
      w.setLayout(Math.min(Ui.dp(c,compact?340:view==null?560:680),screen-Ui.dp(c,40)),-2);
      if(items!=null&&items.length>0){
        int focused=Math.max(0,Math.min(selected,items.length-1));
        body.getChildAt(body.getChildCount()-items.length+focused).requestFocus();
      }
      if(compact&&buttons.getChildCount()>0)buttons.getChildAt(0).requestFocus();
      if(c.getApplicationContext() instanceof CinemaApp &&
          ((CinemaApp)c.getApplicationContext()).store.getBoolean("advancedEffects",false)){
        panel.setAlpha(0.82f);
        panel.animate().alpha(1f).setDuration(140).start();
      }
      return d;
    }
  }
}
