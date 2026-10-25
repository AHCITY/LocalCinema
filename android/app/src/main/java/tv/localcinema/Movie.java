package tv.localcinema;

import java.util.*;
import org.json.*;

public final class Movie {
  public final JSONObject raw, meta;
  public final String id, title, path;

  public Movie(JSONObject j) {
    raw = j;
    meta = Api.obj(j, "movie");
    id = j.optString("id");
    title = meta.optString("title", j.optString("name", "Untitled"));
    path = j.optString("path");
  }

  public boolean series() {
    return "tv".equals(meta.optString("type"));
  }

  public String info() {
    ArrayList<String> bits = new ArrayList<String>();
    add(bits, meta.optString("year"));
    add(bits, meta.optString("certification"));
    if (meta.optInt("runtime") > 0) bits.add(meta.optInt("runtime") + " min");
    if (meta.optInt("seasons") > 0)
      bits.add(meta.optInt("seasons") + (meta.optInt("seasons") == 1 ? " season" : " seasons"));
    if (meta.optDouble("rating", 0) > 0)
      bits.add(String.format(Locale.US, "TMDB %.1f", meta.optDouble("rating")));
    return join(bits, "  ·  ");
  }

  public String artwork(boolean landscape) {
    if (landscape && raw.optBoolean("hasBackdrop"))
      return "/api/backdrop/" + id + "?v=" + raw.optString("backdropVersion", "0");
    if (landscape && raw.optBoolean("hasPreview"))
      return "/api/preview/" + id + "?v=" + raw.optString("thumbnailVersion", "0");
    if (raw.optBoolean("hasArtwork"))
      return "/api/artwork/" + id + "?v=" + raw.optString("thumbnailVersion", "0");
    return "";
  }

  public String genres() {
    JSONArray a = meta.optJSONArray("genres");
    ArrayList<String> values = new ArrayList<String>();
    if (a != null) for (int i = 0; i < a.length(); i++) add(values, a.optString(i));
    return join(values, "  ·  ");
  }

  public static void add(List<String> l, String v) {
    if (v != null && !v.isEmpty() && !v.equals("null")) l.add(v);
  }

  public static String join(List<String> l, String s) {
    StringBuilder b = new StringBuilder();
    for (String v : l) {
      if (b.length() > 0) b.append(s);
      b.append(v);
    }
    return b.toString();
  }

  public static String time(double seconds) {
    long s = (long) Math.max(0, seconds);
    return s >= 3600
        ? String.format(Locale.US, "%d:%02d:%02d", s / 3600, (s / 60) % 60, s % 60)
        : String.format(Locale.US, "%d:%02d", s / 60, s % 60);
  }
}
