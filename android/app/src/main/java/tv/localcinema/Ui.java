package tv.localcinema;

import android.app.Activity;
import android.content.Context;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.*;
import android.os.Build;
import android.text.TextUtils;
import android.view.*;
import android.widget.*;

public final class Ui {
  public static final int BG = Color.rgb(16, 17, 20),
      PANEL = Color.rgb(29, 31, 36),
      MUTED = Color.rgb(177, 181, 191),
      RED = Color.rgb(229, 9, 20);

  public static int dp(Context c, float d) {
    return (int) (d * c.getResources().getDisplayMetrics().density + .5f);
  }

  public static TextView text(Context c, String value, int size, int color) {
    TextView t = label(c, value, size);
    t.setTextColor(color);
    return t;
  }

  public static TextView label(Context c, String value, int size) {
    TextView t = new TextView(c);
    t.setText(value);
    t.setTextSize(size);
    t.setTextColor(Color.WHITE);
    t.setIncludeFontPadding(false);
    return t;
  }

  public static GradientDrawable shape(int color, int border) {
    GradientDrawable d = new GradientDrawable();
    d.setColor(color);
    d.setCornerRadius(4);
    if (border != 0) d.setStroke(3, border);
    return d;
  }

  @SuppressWarnings("deprecation")
  public static void focusable(View v) {
    StateListDrawable states = new StateListDrawable();
    states.addState(new int[] {android.R.attr.state_focused}, shape(0xff383d48, Color.WHITE));
    states.addState(new int[] {android.R.attr.state_pressed}, shape(RED, Color.WHITE));
    states.addState(new int[] {}, shape(PANEL, 0));
    v.setBackgroundDrawable(states);
    v.setFocusable(true);
    v.setClickable(true);
  }

  public static Button button(Context c, String title, final Runnable action) {
    Button b = new Button(c);
    b.setText(title);
    b.setTextColor(Color.WHITE);
    b.setTextSize(15);
    b.setAllCaps(false);
    b.setMinHeight(dp(c, 44));
    b.setMinimumWidth(dp(c, 72));
    b.setPadding(dp(c, 14), dp(c, 4), dp(c, 14), dp(c, 4));
    focusable(b);
    b.setOnClickListener(
        new View.OnClickListener() {
          public void onClick(View v) {
            action.run();
          }
        });
    return b;
  }

  @SuppressWarnings("deprecation")
  public static void quiet(View view, boolean selected) {
    StateListDrawable states = new StateListDrawable();
    states.addState(new int[] {android.R.attr.state_focused}, shape(0x55494b52, Color.WHITE));
    states.addState(new int[] {android.R.attr.state_pressed}, shape(RED, 0));
    states.addState(new int[] {}, shape(selected ? 0xff303137 : Color.TRANSPARENT, 0));
    view.setBackgroundDrawable(states);
  }

  public static LayerDrawable progressTrack(Context c) {
    Drawable background = new ThinTrack(c, 0xff5c5d63);
    Drawable buffered = new ThinTrack(c, 0xff96979b);
    Drawable played = new ThinTrack(c, RED);
    LayerDrawable track =
        new LayerDrawable(
            new android.graphics.drawable.Drawable[] {
              background,
              new ClipDrawable(buffered, Gravity.LEFT, ClipDrawable.HORIZONTAL),
              new ClipDrawable(played, Gravity.LEFT, ClipDrawable.HORIZONTAL)
            });
    track.setId(0, android.R.id.background);
    track.setId(1, android.R.id.secondaryProgress);
    track.setId(2, android.R.id.progress);
    return track;
  }

  /** Holo may stretch progress drawables to the touch target's full height. */
  private static final class ThinTrack extends Drawable {
    private final android.graphics.Paint paint = new android.graphics.Paint();
    private final int thickness;

    ThinTrack(Context c, int color) {
      thickness = dp(c, 3);
      paint.setColor(color);
    }

    public void draw(android.graphics.Canvas canvas) {
      android.graphics.Rect b = getBounds();
      float y = b.exactCenterY();
      canvas.drawRect(b.left, y - thickness / 2f, b.right, y + thickness / 2f, paint);
    }

    public int getIntrinsicHeight() {
      return thickness;
    }

    public void setAlpha(int alpha) {
      paint.setAlpha(alpha);
    }

    public void setColorFilter(android.graphics.ColorFilter filter) {
      paint.setColorFilter(filter);
    }

    public int getOpacity() {
      return android.graphics.PixelFormat.TRANSLUCENT;
    }
  }

  public static void seekStyle(SeekBar bar) {
    bar.setProgressDrawable(progressTrack(bar.getContext()));
    GradientDrawable thumb = shape(Color.WHITE, 0);
    thumb.setShape(GradientDrawable.OVAL);
    thumb.setSize(dp(bar.getContext(), 12), dp(bar.getContext(), 12));
    GradientDrawable focused = shape(RED, Color.WHITE);
    focused.setShape(GradientDrawable.OVAL);
    focused.setSize(dp(bar.getContext(), 17), dp(bar.getContext(), 17));
    StateListDrawable states = new StateListDrawable();
    states.addState(new int[] {android.R.attr.state_focused}, focused);
    states.addState(new int[] {android.R.attr.state_pressed}, focused);
    states.addState(new int[] {}, thumb);
    bar.setThumb(states);
  }

  public static LinearLayout column(Context c) {
    LinearLayout v = new LinearLayout(c);
    v.setOrientation(LinearLayout.VERTICAL);
    return v;
  }

  public static LinearLayout row(Context c) {
    LinearLayout v = new LinearLayout(c);
    v.setOrientation(LinearLayout.HORIZONTAL);
    v.setGravity(Gravity.CENTER_VERTICAL);
    return v;
  }

  public static void addButton(LinearLayout row, Button b) {
    LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-2, -2);
    p.setMargins(0, 0, 8, 0);
    row.addView(b, p);
  }

  public static void full(Activity a) {
    a.getWindow()
        .setFlags(
            WindowManager.LayoutParams.FLAG_FULLSCREEN, WindowManager.LayoutParams.FLAG_FULLSCREEN);
    int flags = View.SYSTEM_UI_FLAG_LOW_PROFILE;
    if (Build.VERSION.SDK_INT >= 16)
      flags |= View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION;
    if (Build.VERSION.SDK_INT >= 19)
      flags |=
          4096
              | View.SYSTEM_UI_FLAG_LAYOUT_STABLE
              | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
              | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION;
    a.getWindow().getDecorView().setSystemUiVisibility(flags);
  }

  public static TextView heading(Context c, String title) {
    TextView t = label(c, title, 23);
    t.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
    t.setPadding(0, dp(c, 12), 0, dp(c, 12));
    return t;
  }

  public static void ellipsis(TextView t, int lines) {
    t.setMaxLines(lines);
    t.setEllipsize(TextUtils.TruncateAt.END);
  }
}
