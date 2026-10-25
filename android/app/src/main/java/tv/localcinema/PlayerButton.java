package tv.localcinema;

import android.content.Context;
import android.graphics.*;
import android.view.View;
import android.widget.Button;

/** Small vector controls drawn locally; no icon font or image decoding. */
public final class PlayerButton extends Button {
  private final Paint ink = new Paint(Paint.ANTI_ALIAS_FLAG);

  public PlayerButton(Context c, String label, final Runnable action) {
    super(c);
    setText(label);
    setContentDescription(description(label));
    setTextColor(Color.TRANSPARENT);
    setPadding(0, 0, 0, 0);
    setMinWidth(Ui.dp(c, 52));
    setMinimumWidth(Ui.dp(c, 52));
    setMinHeight(Ui.dp(c, 52));
    setMinimumHeight(Ui.dp(c, 52));
    Ui.focusable(this);
    Ui.quiet(this, false);
    setOnClickListener(
        new View.OnClickListener() {
          public void onClick(View v) {
            action.run();
          }
        });
  }

  private static String description(String s) {
    return s.equals("‹")
        ? "Back to library"
        : s.equals("−10s")
            ? "Rewind 10 seconds"
            : s.equals("+10s")
                ? "Forward 10 seconds"
                : s.equals("Settings") ? "Playback settings" : s;
  }

  @Override
  protected void onTextChanged(CharSequence text, int start, int before, int count) {
    super.onTextChanged(text, start, before, count);
    setContentDescription(description(text.toString()));
  }

  @Override
  protected void onDraw(Canvas c) {
    super.onDraw(c);
    float unit = Ui.dp(getContext(), 1), x = getWidth() / 2f, y = getHeight() / 2f;
    ink.setColor(Color.WHITE);
    ink.setStrokeWidth(2.2f * unit);
    ink.setStrokeCap(Paint.Cap.ROUND);
    ink.setStyle(Paint.Style.STROKE);
    String label = getText().toString();
    if (label.equals("Pause")) {
      ink.setStyle(Paint.Style.FILL);
      c.drawRect(x - 8 * unit, y - 10 * unit, x - 3 * unit, y + 10 * unit, ink);
      c.drawRect(x + 3 * unit, y - 10 * unit, x + 8 * unit, y + 10 * unit, ink);
    } else if (label.equals("Play") || label.equals("Replay")) {
      ink.setStyle(Paint.Style.FILL);
      Path p = new Path();
      p.moveTo(x - 6 * unit, y - 11 * unit);
      p.lineTo(x + 11 * unit, y);
      p.lineTo(x - 6 * unit, y + 11 * unit);
      p.close();
      c.drawPath(p, ink);
    } else if (label.equals("‹")) {
      c.drawLine(x + 9 * unit, y, x - 9 * unit, y, ink);
      c.drawLine(x - 9 * unit, y, x - 2 * unit, y - 7 * unit, ink);
      c.drawLine(x - 9 * unit, y, x - 2 * unit, y + 7 * unit, ink);
    } else if (label.equals("Settings")) {
      c.drawCircle(x, y, 7 * unit, ink);
      c.drawCircle(x, y, 2 * unit, ink);
      for (int i = 0; i < 8; i++) {
        double a = i * Math.PI / 4;
        c.drawLine(
            x + (float) Math.cos(a) * 9 * unit,
            y + (float) Math.sin(a) * 9 * unit,
            x + (float) Math.cos(a) * 12 * unit,
            y + (float) Math.sin(a) * 12 * unit,
            ink);
      }
    } else {
      boolean back = label.startsWith("−");
      c.drawArc(
          new RectF(x - 13 * unit, y - 13 * unit, x + 13 * unit, y + 13 * unit),
          back ? 215 : -35,
          290,
          false,
          ink);
      Path p = new Path();
      float ax = x + (back ? -11 : 11) * unit, ay = y - 9 * unit;
      p.moveTo(ax, ay);
      p.lineTo(ax + (back ? 6 : -6) * unit, ay - 3 * unit);
      p.lineTo(ax + (back ? 4 : -4) * unit, ay + 4 * unit);
      p.close();
      ink.setStyle(Paint.Style.FILL);
      c.drawPath(p, ink);
      ink.setTextSize(12 * unit);
      ink.setTextAlign(Paint.Align.CENTER);
      ink.setTypeface(Typeface.DEFAULT_BOLD);
      c.drawText("10", x, y + 4 * unit, ink);
    }
  }
}
