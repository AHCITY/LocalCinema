package tv.localcinema;

import android.content.Context;
import android.graphics.Typeface;
import android.widget.*;

/** GridView reuses these holders; home rows use the same dimensions and rendering. */
public final class MovieCard extends LinearLayout {
  private final CinemaApp app;
  private final boolean landscape;
  private final ArtView art;
  private final TextView title, meta;
  private final ProgressBar progress;

  public MovieCard(Context c, CinemaApp a, boolean wide) {
    super(c);
    app = a;
    landscape = wide;
    setOrientation(VERTICAL);
    setPadding(dp(5), dp(5), dp(5), dp(10));
    Ui.focusable(this);
    art = new ArtView(c, a, a.session, "", dp(wide ? 218 : 140), dp(wide ? 119 : 201));
    addView(art, new LayoutParams(-1, dp(wide ? 119 : 201)));
    progress = new ProgressBar(c, null, android.R.attr.progressBarStyleHorizontal);
    progress.setMax(1000);
    progress.setProgressDrawable(Ui.progressTrack(c));
    addView(progress, new LayoutParams(-1, dp(4)));
    title = Ui.label(c, "", 16);
    title.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
    Ui.ellipsis(title, 2);
    title.setPadding(dp(5), dp(7), dp(5), 0);
    addView(title);
    meta = Ui.text(c, "", 13, Ui.MUTED);
    Ui.ellipsis(meta, 1);
    meta.setPadding(dp(5), dp(4), dp(5), 0);
    addView(meta);
  }

  private int dp(float v) {
    return Ui.dp(getContext(), v);
  }

  public void bind(Movie m) {
    art.forMovie(m, landscape);
    title.setText(m.title);
    org.json.JSONObject download=m.raw.optJSONObject("download");
    if(download!=null&&!download.optBoolean("complete",true))meta.setText(download.has("progress")?"Downloading · "+download.optDouble("progress")+"%":download.optString("message","Not ready"));
    else meta.setText(
        landscape && app.progress(m.id) > 0
            ? "Resume at " + Movie.time(app.progress(m.id))
            : m.info());
    setContentDescription(meta.length() > 0 ? m.title + ", " + meta.getText() : m.title);
    progress.setTag(m.id);
    double d = app.duration(m.id);
    progress.setProgress(d > 0 ? (int) Math.min(1000, app.progress(m.id) / d * 1000) : 0);
  }
}
