package tv.localcinema;

import android.app.Dialog;
import android.content.*;
import android.view.*;
import android.widget.*;
import org.json.JSONObject;

/** Profile unlock has only a PIN pad; profile editing is a separate action. */
public final class PinDialog extends RemoteDebug.PointerDialog {
  public interface Listener {
    void unlock(PinDialog dialog, String pin);
  }

  private final StringBuilder value = new StringBuilder();
  private final TextView dots, status;
  private final Listener listener;
  private boolean busy;
  private boolean autoAttempt;
  private Button first;

  public PinDialog(Context c, JSONObject profile, Listener callback) {
    super(c);
    listener = callback;
    requestWindowFeature(Window.FEATURE_NO_TITLE);
    LinearLayout panel = Ui.column(c);
    panel.setGravity(Gravity.CENTER_HORIZONTAL);
    panel.setPadding(Ui.dp(c, 24), Ui.dp(c, 24), Ui.dp(c, 24), Ui.dp(c, 16));
    ImageView avatar = new ImageView(c);
    int image =
        c.getResources()
            .getIdentifier(
                "avatar_" + profile.optString("avatar", "fox"), "drawable", c.getPackageName());
    if (image != 0) avatar.setImageResource(image);
    panel.addView(avatar, new LinearLayout.LayoutParams(Ui.dp(c, 52), Ui.dp(c, 52)));
    TextView name = Ui.heading(c, profile.optString("name"));
    panel.addView(name);
    panel.addView(Ui.text(c, "Enter your PIN", 15, Ui.MUTED));
    dots = Ui.label(c, "", 25);
    dots.setGravity(Gravity.CENTER);
    panel.addView(dots, new LinearLayout.LayoutParams(-1, Ui.dp(c, 50)));
    String[] keys = {"1", "2", "3", "4", "5", "6", "7", "8", "9", "Delete", "0", "Unlock"};
    for (int row = 0; row < 4; row++) {
      LinearLayout line = Ui.row(c);
      panel.addView(line, new LinearLayout.LayoutParams(-1, -2));
      for (int column = 0; column < 3; column++) {
        final String key = keys[row * 3 + column];
        Button b =
            Ui.button(
                c,
                key,
                new Runnable() {
                  public void run() {
                    press(key);
                  }
                });
        if (first == null) first = b;
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, Ui.dp(c, 46), 1);
        lp.setMargins(Ui.dp(c, 3), Ui.dp(c, 3), Ui.dp(c, 3), Ui.dp(c, 3));
        line.addView(b, lp);
      }
    }
    status = Ui.text(c, "", 14, Ui.MUTED);
    status.setGravity(Gravity.CENTER);
    status.setPadding(0, Ui.dp(c, 8), 0, 0);
    panel.addView(status, new LinearLayout.LayoutParams(-1, Ui.dp(c, 45)));
    setContentView(panel);
    getWindow().setBackgroundDrawable(Ui.shape(Ui.BG, 0xff3b3c43));
    getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN);
    setOnDismissListener(
        new DialogInterface.OnDismissListener() {
          public void onDismiss(DialogInterface d) {
            value.setLength(0);
          }
        });
    render();
  }

  @Override
  protected void onStart() {
    super.onStart();
    getWindow().setLayout(Ui.dp(getContext(), 360), WindowManager.LayoutParams.WRAP_CONTENT);
    first.requestFocus();
  }

  private void press(String key) {
    if (busy) return;
    if (key.equals("Delete")) {
      if (value.length() > 0) value.deleteCharAt(value.length() - 1);
    } else if (key.equals("Unlock")) {
      if (value.length() < 4) {
        status.setText("Enter at least 4 digits");
        return;
      }
      submit(false);
      return;
    } else if (value.length() < 12) {
      value.append(key);
      if (value.length() == 4) {
        render();
        submit(true);
        return;
      }
    }
    status.setText("");
    render();
  }

  private void submit(boolean automatic) {
    autoAttempt=automatic;
    busy=true;
    status.setTextColor(Ui.MUTED);
    status.setText("Unlocking…");
    listener.unlock(this,value.toString());
  }

  private void render() {
    StringBuilder mask = new StringBuilder();
    for (int i = 0; i < Math.max(4, value.length()); i++) {
      if (i > 0) mask.append(' ');
      mask.append(i < value.length() ? '●' : '○');
    }
    dots.setText(mask.toString());
  }

  public void failed(String message) {
    failed(message,false);
  }

  public void failed(String message, boolean incorrect) {
    busy = false;
    if (incorrect && autoAttempt)
      message = "Incorrect PIN. Delete digits to retry, or finish entering a longer PIN.";
    else value.setLength(0);
    autoAttempt=false;
    render();
    status.setTextColor(0xffff8a90);
    status.setText(message);
    first.requestFocus();
  }

  @Override
  public boolean dispatchKeyEvent(KeyEvent event) {
    if(RemoteDebug.handleWindow(getWindow(),event))return true;
    int key = event.getKeyCode();
    if (key >= KeyEvent.KEYCODE_0 && key <= KeyEvent.KEYCODE_9) {
      if (event.getAction() == KeyEvent.ACTION_DOWN && event.getRepeatCount()==0)
        press(Integer.toString(key - KeyEvent.KEYCODE_0));
      return true;
    }
    if (key == KeyEvent.KEYCODE_DEL) {
      if (event.getAction() == KeyEvent.ACTION_DOWN) press("Delete");
      return true;
    }
    return super.dispatchKeyEvent(event);
  }
}
