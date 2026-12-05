package tv.localcinema;

import android.content.Context;
import android.content.Intent;
import java.util.List;
import org.json.JSONObject;

/** In-memory snapshot of the current folder's visible playback order. */
final class PersonalQueue {
  final Api.Session owner;
  final int epoch;
  final List<JSONObject> videos;
  final boolean autoplay;

  PersonalQueue(Api.Session owner, int epoch, List<JSONObject> videos, boolean autoplay) {
    this.owner = owner;
    this.epoch = epoch;
    this.videos = videos;
    this.autoplay = autoplay;
  }

  JSONObject at(int index) {
    if (index < 0 || index >= videos.size()) return null;
    return videos.get(index);
  }

  Intent intent(Context context, int index) {
    JSONObject item = videos.get(index);
    return new Intent(context, PlayerActivity.class)
        .putExtra("personal", true)
        .putExtra("queueIndex", index)
        .putExtra("id", item.optString("id"))
        .putExtra("name", PersonalActivity.title(item))
        .putExtra("position", item.optDouble("position", 0))
        .putExtra("duration", item.optDouble("duration", 0));
  }
}
