package tv.localcinema;
import android.content.Context;
import android.graphics.*;
import android.widget.SeekBar;

/** Own the track and thumb geometry; keep framework touch, keys and accessibility. */
public final class CinemaSeekBar extends SeekBar {
  private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
  public CinemaSeekBar(Context c) { super(c); setPadding(Ui.dp(c,12),0,Ui.dp(c,12),0); }
  @Override protected synchronized void onDraw(Canvas canvas) {
    float left = getPaddingLeft(), right = getWidth() - getPaddingRight(), y = getHeight() / 2f;
    float x = left + (right - left) * getProgress() / Math.max(1f, getMax());
    paint.setStrokeWidth(Ui.dp(getContext(), 4));
    paint.setStrokeCap(Paint.Cap.ROUND);
    paint.setColor(isFocused() ? 0xff9b9ba3 : 0xff6d7080);
    canvas.drawLine(left, y, right, y, paint);
    paint.setColor(Ui.RED);
    canvas.drawLine(left, y, x, y, paint);
    if (isFocused()) canvas.drawCircle(x, y, Ui.dp(getContext(), 10), paint);
    paint.setColor(Color.WHITE);
    canvas.drawCircle(x, y, Ui.dp(getContext(), isFocused() ? 6 : 5), paint);
  }
}
