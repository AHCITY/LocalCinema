package tv.localcinema;

import android.app.Application;
import android.content.SharedPreferences;
import android.os.Handler;
import java.util.*;
import java.util.concurrent.*;
import org.json.*;

public final class CinemaApp extends Application {
  public final ExecutorService network = Executors.newSingleThreadExecutor();
  public final Handler ui = new Handler();
  public volatile Api.Session session;
  public volatile int epoch;
  public Images images;
  PersonalQueue personalQueue;
  public SharedPreferences store;
  public volatile JSONObject preferences = new JSONObject();
  public final List<Movie> movies = new ArrayList<Movie>();
  private final Map<String, Movie> moviesById = new HashMap<String, Movie>();
  int catalogVersion;
  public String serverUrl = "", serverId = "";

  @Override
  public void onCreate() {
    super.onCreate();
    store = getSharedPreferences("localcinema", 0);
    images = new Images(this);
  }

  public void connect(Discovery.Server server) {
    epoch++;
    personalQueue = null;
    session = null;
    setCatalog(null);
    preferences = new JSONObject();
    serverUrl = server.url;
    serverId = server.id;
    store.edit().putString("lastUrl", server.url).putString("lastServer", server.id).apply();
    String savedId = store.getString("sessionServer", "");
    if (savedId.equals(server.id)) {
      String owner = store.getString("profile", "");
      String cookie = store.getString("cookie", "");
      if (!owner.isEmpty() && !cookie.isEmpty())
        session =
            new Api.Session(server.url, server.id, cookie, owner, store.getString("name", ""));
    }
  }

  public Api.Session guest() {
    return new Api.Session(serverUrl, serverId, "", "", "");
  }

  public void signIn(Api.Session value) {
    epoch++;
    personalQueue = null;
    session = value;
    preferences = new JSONObject();
    setCatalog(null);
    store
        .edit()
        .putString("sessionServer", value.serverId)
        .putString("profile", value.profileId)
        .putString("cookie", value.cookie)
        .putString("name", value.name)
        .apply();
  }

  public void forget() {
    epoch++;
    personalQueue = null;
    session = null;
    preferences = new JSONObject();
    setCatalog(null);
    store.edit().remove("cookie").remove("profile").remove("name").remove("sessionServer").apply();
    images.cancel();
  }

  public boolean owns(Api.Session s, int generation) {
    return epoch == generation
        && session != null
        && session.serverId.equals(s.serverId)
        && session.profileId.equals(s.profileId);
  }

  public Movie movie(String id) {
    return moviesById.get(id);
  }

  void setCatalog(JSONArray rows) {
    movies.clear();
    moviesById.clear();
    catalogVersion++;
    if (rows == null) return;
    for (int index = 0; index < rows.length(); index++) {
      JSONObject row = rows.optJSONObject(index);
      if (row == null || !row.optString("id").matches("[a-f0-9]{64}")) continue;
      Movie movie = new Movie(row);
      movies.add(movie);
      moviesById.put(movie.id, movie);
    }
  }

  public double progress(String id) {
    return Api.obj(preferences, "progress").optDouble(id, 0);
  }

  public double duration(String id) {
    return Api.obj(preferences, "durations").optDouble(id, 0);
  }

  public String fit() {
    String v = Api.obj(preferences, "settings").optString("fitMode", "auto");
    return Arrays.asList("auto", "fit", "crop", "stretch").contains(v) ? v : "auto";
  }

  public float volume() {
    double v = Api.obj(preferences, "settings").optDouble("volume", 1);
    return Double.isNaN(v) || v < 0 || v > 1 ? 1 : (float) v;
  }

  private String pendingKey(Api.Session s) {
    return "pending:" + s.serverId + ":" + s.profileId;
  }

  /**
   * Small coalesced outbox; never used as a second history database. Access on network executor
   * only.
   */
  private JSONObject pending(Api.Session s) {
    try {
      return new JSONObject(store.getString(pendingKey(s), "{}"));
    } catch (Exception e) {
      return new JSONObject();
    }
  }

  public void save(final Api.Session owner, final JSONObject update) {
    if (owner == null) return;
    network.execute(
        new Runnable() {
          public void run() {
            JSONObject queue = pending(owner);
            JSONObject item = update.optJSONObject("progressItem");
            try {
              if (item != null) queue.put("video:" + item.optString("id"), update);
              JSONObject settings = update.optJSONObject("settings");
              if (settings != null) {
                JSONObject merged = Api.obj(Api.obj(queue, "settings"), "settings");
                Iterator<String> keys = settings.keys();
                while (keys.hasNext()) {
                  String k = keys.next();
                  merged.put(k, settings.get(k));
                }
                queue.put("settings", Api.object("settings", merged));
              }
              while (queue.length() > 100) {
                Iterator<String> keys = queue.keys();
                if (keys.hasNext()) queue.remove(keys.next());
              }
              store.edit().putString(pendingKey(owner), queue.toString()).commit();
              flush(owner);
            } catch (Exception ignored) {
            }
          }
        });
  }

  public void flush(Api.Session owner) throws Exception {
    JSONObject queue = pending(owner);
    ArrayList<String> keys = new ArrayList<String>();
    Iterator<String> it = queue.keys();
    while (it.hasNext()) keys.add(it.next());
    for (String key : keys) {
      Api.request(owner, "/api/preferences", queue.getJSONObject(key));
      queue.remove(key);
      store.edit().putString(pendingKey(owner), queue.toString()).commit();
    }
  }

  @Override
  public void onLowMemory() {
    super.onLowMemory();
    images.clearMemory();
  }

  @Override
  public void onTrimMemory(int level) {
    super.onTrimMemory(level);
    if (level >= TRIM_MEMORY_RUNNING_LOW) images.clearMemory();
  }
}
