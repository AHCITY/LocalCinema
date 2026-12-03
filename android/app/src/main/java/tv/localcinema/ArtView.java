package tv.localcinema;

import android.content.Context;
import android.graphics.Rect;
import android.widget.ImageView;

/** Load only when a card actually becomes visible inside its scroll containers. */
public final class ArtView extends ImageView implements android.view.ViewTreeObserver.OnPreDrawListener {
  private final CinemaApp app;
  private Api.Session owner;
  private String source;
  private final int w, h;
  private final Rect visibleBounds = new Rect();
  private boolean requested;
  private String movieId;
  private boolean landscape;
  private int catalogVersion;
  private int failures;
  private long retryAt;

  public ArtView(Context c, CinemaApp a, Api.Session s, String path, int width, int height) {
    super(c);
    app = a;
    owner = s;
    source = path;
    w = width;
    h = height;
    setScaleType(ScaleType.FIT_CENTER);
    setBackgroundColor(Ui.PANEL);
  }

  public void forMovie(Movie m, boolean wide) {
    movieId = m.id;
    landscape = wide;
    catalogVersion = app.catalogVersion;
    bind(app.session, m.artwork(wide));
  }

  @Override protected void onAttachedToWindow() {
    super.onAttachedToWindow();getViewTreeObserver().addOnPreDrawListener(this);
  }

  public boolean onPreDraw() {
    if (movieId != null && catalogVersion != app.catalogVersion) {
      catalogVersion = app.catalogVersion;
      Movie current = app.movie(movieId);
      if (current != null) bind(app.session, current.artwork(landscape));
    }
    if (!requested && !source.isEmpty() && android.os.SystemClock.uptimeMillis()>=retryAt && getLocalVisibleRect(visibleBounds)) {
      requested = true;
      app.images.load(this, owner, source, w, h);
    }
    return true;
  }

  @Override
  protected void onDetachedFromWindow() {
    if(getViewTreeObserver().isAlive())getViewTreeObserver().removeOnPreDrawListener(this);
    super.onDetachedFromWindow();
    releaseBitmap();
  }

  public void bind(Api.Session s, String path) {
    if (owner == s && source.equals(path)) return;
    owner = s;
    source = path;
    failures=0;retryAt=0;
    requested = false;
    setTag(null);
    setImageDrawable(null);
    invalidate();
  }

  public void releaseBitmap() {
    setTag(null);
    requested = false;
    setImageDrawable(null);
    invalidate();
  }

  public void retryWhenVisible() {
    if(++failures>3)return;
    requested = false;
    long delay=1000L<<failures;retryAt=android.os.SystemClock.uptimeMillis()+delay;
    postInvalidateDelayed(delay);
  }
}
