package tv.localcinema.tests;

import android.app.Activity;
import android.app.Application;
import android.app.Dialog;
import android.app.Instrumentation;
import android.content.Intent;
import android.content.IntentFilter;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.View;
import android.view.ViewGroup;
import android.view.KeyEvent;
import android.widget.TextView;
import android.widget.GridView;
import android.widget.ImageView;
import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.lang.reflect.Field;
import java.net.HttpURLConnection;
import java.net.Proxy;
import java.net.URL;
import java.util.concurrent.atomic.AtomicReference;
import org.json.JSONArray;
import org.json.JSONObject;
import tv.localcinema.*;

public final class PersonalTests extends Instrumentation {
  private String address;
  private boolean playback;

  @Override public void onCreate(Bundle args) {
    address = args.getString("server");
    playback = "true".equals(args.getString("playback"));
    start();
  }

  @Override public void onStart() {
    Bundle output = new Bundle();
    try {
      if (address == null || !address.startsWith("http://10.0.2.2:")) throw new AssertionError("Expected the emulator QA server");
      final Discovery.Server server = Discovery.verify(address);
      if (!server.id.equals("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")) throw new AssertionError("Wrong QA identity");
      final String profile = "00000000000000000000000000000003";
      Api.Session guest = new Api.Session(server.url, server.id, "", "", "");
      Api.Result auth = Api.request(guest, "/api/profile/login", Api.object("id", profile, "pin", "1234"));
      final Api.Session owner = new Api.Session(server.url, server.id, auth.cookie, profile, "QA Coral");
      final CinemaApp app = (CinemaApp) getTargetContext().getApplicationContext();
      runOnMainSync(new Runnable() { public void run() { app.connect(server); app.signIn(owner); } });
      File image = File.createTempFile("android-personal-test-", ".png", getTargetContext().getCacheDir());
      Bitmap bitmap = Bitmap.createBitmap(32, 32, Bitmap.Config.ARGB_8888);
      bitmap.eraseColor(0xff304060);
      try (FileOutputStream stream = new FileOutputStream(image)) { bitmap.compress(Bitmap.CompressFormat.PNG, 100, stream); }
      bitmap.recycle();
      final Activity activity = startActivitySync(new Intent(getTargetContext(), PersonalActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
      IntentFilter picker = new IntentFilter(Intent.ACTION_OPEN_DOCUMENT);
      picker.addCategory(Intent.CATEGORY_OPENABLE);
      picker.addDataType("*/*");
      addMonitor(picker, new ActivityResult(Activity.RESULT_OK, new Intent().setData(Uri.fromFile(image))), true);
      final View root = activity.getWindow().getDecorView();
      final TextView upload = waitFor(root, "Import Media", true);
      waitFor(root, "Select Folder", true);
      runOnMainSync(new Runnable() { public void run() { upload.performClick(); } });
      String title = image.getName().substring(0, image.getName().lastIndexOf('.'));
      waitFor(root, title, false);
      JSONArray items = Api.request(owner, "/api/personal", null).json.getJSONArray("items");
      String uploaded = "";
      for (int i = 0; i < items.length(); i++) {
        JSONObject item = items.getJSONObject(i);
        if (item.optString("name").equals(image.getName()) && item.optLong("size") == image.length()) uploaded = item.getString("id");
      }
      if (uploaded.isEmpty()) throw new AssertionError("Original was not saved to the profile");
      checkPhotoControls(activity, title);
      Api.request(owner, "/api/personal/manage", Api.object("action", "rename", "id", uploaded, "title", "QA personal photo"));
      JSONArray renamed = Api.request(owner, "/api/personal", null).json.getJSONArray("items");
      boolean correctTitle = false;
      for (int i = 0; i < renamed.length(); i++) {
        JSONObject item = renamed.getJSONObject(i);
        if (item.optString("id").equals(uploaded) && item.optString("title").equals("QA personal photo")
            && item.optString("name").equals(image.getName())) correctTitle = true;
      }
      if (!correctTitle) throw new AssertionError("Renaming altered the original filename or failed");
      Api.request(owner, "/api/personal/manage", Api.object("action", "remove", "id", uploaded));
      image.delete();
      String report = "PASS Android picker result, streamed upload, exact file size, refreshed TV grid, and title kept separate from file name\n"
          + "PASS Native photo controls are reachable with the D-pad, fullscreen hides the toolbar, and Back restores it\n";
      if (playback) {
        checkPlayback(owner, activity);
        report += "PASS Shared player duration, five-second autoplay, folder boundary, and D-pad countdown cancellation\n";
      }
      output.putString("stream", report);
      finish(Activity.RESULT_OK, output);
    } catch (Throwable error) {
      output.putString("stream", android.util.Log.getStackTraceString(error));
      finish(Activity.RESULT_CANCELED, output);
    }
  }

  private void checkPhotoControls(Activity gallery, String title) throws Exception {
    clickGridTitle(gallery, title);
    Dialog viewer = (Dialog) field(gallery, "photoDialog");
    if (viewer == null || !viewer.isShowing()) throw new AssertionError("Photo viewer did not open");
    View controls = viewer.getWindow().getDecorView();
    TextView full = waitFor(controls, "Fullscreen", true);
    int[] screenLocation = new int[2];
    full.getLocationOnScreen(screenLocation);
    if (screenLocation[0] < 0 || screenLocation[0] + full.getWidth()
        > gallery.getResources().getDisplayMetrics().widthPixels)
      throw new AssertionError("Fullscreen control is clipped by the display edge");
    sendKeyDownUpSync(KeyEvent.KEYCODE_DPAD_CENTER);
    for (int direction = 0; direction < 3; direction++) sendKeyDownUpSync(KeyEvent.KEYCODE_DPAD_RIGHT);
    waitForIdleSync();
    if (!full.hasFocus()) throw new AssertionError("D-pad did not reach fullscreen");
    sendKeyDownUpSync(KeyEvent.KEYCODE_DPAD_CENTER);
    waitForIdleSync();
    if (full.isShown()) throw new AssertionError("Photo toolbar remained visible in fullscreen");
    sendKeyDownUpSync(KeyEvent.KEYCODE_BACK);
    waitForIdleSync();
    if (!full.isShown() || !viewer.isShowing()) throw new AssertionError("Back did not restore photo controls");
    ImageView photo = awaitPhoto(controls);
    sendKeyDownUpSync(KeyEvent.KEYCODE_DPAD_UP);
    waitForIdleSync();
    float zoom = photo.getScaleX();
    if (zoom <= 1f) throw new AssertionError("Up did not zoom at fit size");
    sendKeyDownUpSync(KeyEvent.KEYCODE_DPAD_UP);
    waitForIdleSync();
    float panned = photo.getTranslationY();
    if (panned <= 0f || photo.getScaleX() != zoom)
      throw new AssertionError("Up did not pan the zoomed photo at the same scale");
    sendKeyDownUpSync(KeyEvent.KEYCODE_DPAD_DOWN);
    waitForIdleSync();
    if (photo.getTranslationY() >= panned || photo.getScaleX() != zoom)
      throw new AssertionError("Down did not pan in the opposite direction");
    sendKeyDownUpSync(KeyEvent.KEYCODE_DPAD_CENTER);
    waitForIdleSync();
    if (!waitFor(controls, "Zoom in", true).hasFocus())
      throw new AssertionError("OK did not restore zoom control focus");
    sendKeyDownUpSync(KeyEvent.KEYCODE_DPAD_CENTER);
    waitForIdleSync();
    if (photo.getScaleX() <= zoom) throw new AssertionError("OK did not zoom from the toolbar");
    sendKeyDownUpSync(KeyEvent.KEYCODE_DPAD_DOWN);
    waitForIdleSync();
    if (!((View) photo.getParent()).hasFocus()) throw new AssertionError("Down did not resume photo navigation");
    sendKeyDownUpSync(KeyEvent.KEYCODE_BACK);
    waitForIdleSync();
    if (viewer.isShowing()) throw new AssertionError("Back did not return to the gallery");
  }

  private ImageView awaitPhoto(View root) throws Exception {
    ImageView[] photo = new ImageView[1];
    long deadline = SystemClock.uptimeMillis() + 12000;
    do {
      runOnMainSync(() -> photo[0] = loadedPhoto(root));
      if (photo[0] != null) return photo[0];
      Thread.sleep(150);
    } while (SystemClock.uptimeMillis() < deadline);
    throw new AssertionError("Photo never loaded");
  }

  private ImageView loadedPhoto(View view) {
    if (view instanceof ImageView && ((ImageView) view).getDrawable() != null) return (ImageView) view;
    if (view instanceof ViewGroup) {
      ViewGroup group = (ViewGroup) view;
      for (int i = 0; i < group.getChildCount(); i++) {
        ImageView image = loadedPhoto(group.getChildAt(i));
        if (image != null) return image;
      }
    }
    return null;
  }

  private void checkPlayback(Api.Session owner, Activity gallery) throws Exception {
    JSONArray fixtures = Api.request(owner, "/api/library", null).json.getJSONArray("videos");
    String[] fixtureIds = new String[3];
    for (int i = 0; i < fixtures.length(); i++) {
      JSONObject fixture = fixtures.getJSONObject(i);
      String name = fixture.optString("name");
      for (int number = 1; number <= fixtureIds.length; number++)
        if (name.equals("Personal QA " + number)) fixtureIds[number - 1] = fixture.getString("id");
    }
    String[] folders = {"Android playback test", "Android playback test", "Android other folder"};
    String[] ids = new String[3];
    try {
      for (int i = 0; i < ids.length; i++) {
        if (fixtureIds[i] == null) throw new AssertionError("Create tiny Personal QA 1–3 MP4 fixtures before testing playback");
        ids[i] = copyFixture(owner, fixtureIds[i], "QA Playback " + (i + 1) + ".mp4", folders[i]);
      }
      Api.request(owner, "/api/personal/manage", Api.object("action", "autoplay", "enabled", true));
      Api.request(owner, "/api/personal/manage", Api.object("action", "order", "folder", folders[0], "ids",
          new JSONArray().put(ids[1]).put(ids[0])));
      // Open a fresh gallery using the now-populated catalog.
      runOnMainSync(() -> gallery.finish());
      Activity current = startActivitySync(new Intent(getTargetContext(), PersonalActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
      clickGridTitle(current, "Android playback test");
      waitFor(current.getWindow().getDecorView(), "QA Playback 2", false);
      Thread.sleep(1800); // Allow the bounded thumbnail worker and image cache to deliver frames.
      capture("personal-grid");
      ActivityMonitor monitor = addMonitor(PlayerActivity.class.getName(), null, false);
      clickGridTitle(current, "QA Playback 2");
      Activity first = waitForMonitorWithTimeout(monitor, 15000);
      requireVideo(first, ids[1]);
      waitFor(first.getWindow().getDecorView(), "Play now", true);
      // Send a D-pad navigation event through the same activity callback as the remote.
      runOnMainSync(() -> first.dispatchKeyEvent(
          new android.view.KeyEvent(android.view.KeyEvent.ACTION_DOWN, android.view.KeyEvent.KEYCODE_DPAD_LEFT)));
      if ((Long) field(first, "nextDeadline") != 0) throw new AssertionError("The D-pad event left the countdown active");
      Thread.sleep(5500);
      if (first.isFinishing()) throw new AssertionError("D-pad navigation did not cancel autoplay");
      capture("personal-up-next");
      TextView now = waitFor(first.getWindow().getDecorView(), "Play now", true);
      monitor = addMonitor(PlayerActivity.class.getName(), null, false);
      runOnMainSync(() -> now.performClick());
      Activity second = waitForMonitorWithTimeout(monitor, 15000);
      requireVideo(second, ids[0]);
      waitFor(second.getWindow().getDecorView(), "Replay", true);
      Thread.sleep(5500);
      if (second.isFinishing() || find(second.getWindow().getDecorView(), "Play now") != null)
        throw new AssertionError("Autoplay crossed the folder boundary");
      runOnMainSync(() -> second.finish());
      monitor = addMonitor(PlayerActivity.class.getName(), null, false);
      clickGridTitle(current, "QA Playback 2");
      Activity repeat = waitForMonitorWithTimeout(monitor, 15000);
      requireVideo(repeat, ids[1]);
      AtomicReference<Activity> created = new AtomicReference<>();
      Application application = repeat.getApplication();
      Application.ActivityLifecycleCallbacks nextActivity = new Application.ActivityLifecycleCallbacks() {
        public void onActivityCreated(Activity activity, Bundle saved) {
          if (activity instanceof PlayerActivity && ids[0].equals(activity.getIntent().getStringExtra("id")))
            created.set(activity);
        }
        public void onActivityStarted(Activity activity) {}
        public void onActivityResumed(Activity activity) {}
        public void onActivityPaused(Activity activity) {}
        public void onActivityStopped(Activity activity) {}
        public void onActivitySaveInstanceState(Activity activity, Bundle state) {}
        public void onActivityDestroyed(Activity activity) {}
      };
      runOnMainSync(() -> application.registerActivityLifecycleCallbacks(nextActivity));
      try {
        waitFor(repeat.getWindow().getDecorView(), "Play now", true);
        long deadline = (Long) field(repeat, "nextDeadline");
        if (deadline - SystemClock.uptimeMillis() < 3500) throw new AssertionError("Expected a five-second countdown");
        Thread.sleep(Math.max(0, deadline - SystemClock.uptimeMillis() - 800));
        if (repeat.isFinishing()) throw new AssertionError("Autoplay advanced early");
        while (created.get() == null && SystemClock.uptimeMillis() < deadline + 12000)
          Thread.sleep(150);
        Activity completed = created.get();
        requireVideo(completed, ids[0]);
        runOnMainSync(() -> completed.finish());
      } finally {
        runOnMainSync(() -> application.unregisterActivityLifecycleCallbacks(nextActivity));
      }
    } finally {
      Api.request(owner, "/api/personal/manage", Api.object("action", "autoplay", "enabled", false));
      for (String id : ids)
        if (id != null) Api.request(owner, "/api/personal/manage", Api.object("action", "remove", "id", id));
    }
  }

  private void capture(String name) throws Exception {
    Bitmap image = getUiAutomation().takeScreenshot();
    if (image == null) return;
    try (FileOutputStream output = new FileOutputStream(new File(getTargetContext().getFilesDir(), name + ".png"))) {
      image.compress(Bitmap.CompressFormat.PNG, 100, output);
    } finally {
      image.recycle();
    }
  }

  private void clickGridTitle(Activity activity, String title) throws Exception {
    View root = activity.getWindow().getDecorView();
    TextView label = waitFor(root, title, false);
    runOnMainSync(() -> {
      View card = label;
      while (card.getParent() instanceof View && !(card.getParent() instanceof GridView))
        card = (View) card.getParent();
      GridView grid = (GridView) card.getParent();
      int position = grid.getPositionForView(card);
      grid.performItemClick(card, position, grid.getItemIdAtPosition(position));
    });
  }

  private void requireVideo(Activity player, String id) throws Exception {
    if (player == null || !id.equals(player.getIntent().getStringExtra("id")))
      throw new AssertionError("Player opened the wrong media");
    long deadline = SystemClock.uptimeMillis() + 25000;
    do {
      if ((Boolean) field(player, "ready") && ((Integer) field(player, "duration")) > 0) return;
      Thread.sleep(150);
    } while (SystemClock.uptimeMillis() < deadline);
    throw new AssertionError("The native player did not obtain a valid duration");
  }

  private Object field(Object owner, String name) throws Exception {
    Field field = owner.getClass().getDeclaredField(name);
    field.setAccessible(true);
    return field.get(owner);
  }

  private HttpURLConnection connect(Api.Session owner, String path) throws Exception {
    HttpURLConnection connection = (HttpURLConnection) new URL(owner.base + path).openConnection(Proxy.NO_PROXY);
    connection.setConnectTimeout(4000);
    connection.setReadTimeout(12000);
    connection.setRequestProperty("Cookie", owner.cookie);
    connection.setRequestProperty("X-Profile-ID", owner.profileId);
    return connection;
  }

  private String copyFixture(Api.Session owner, String fixture, String name, String folder) throws Exception {
    HttpURLConnection source = connect(owner, "/media/" + fixture);
    byte[] fixtureBytes;
    try {
      fixtureBytes = Api.read(source.getInputStream(), 1024 * 1024); // Synthetic fixtures only.
    } finally {
      source.disconnect();
    }
    HttpURLConnection upload = connect(owner, "/api/personal?name=" + Uri.encode(name) + "&folder=" + Uri.encode(folder));
    try {
      upload.setRequestMethod("POST");
      upload.setDoOutput(true);
      upload.setRequestProperty("Content-Type", "video/mp4");
      upload.setFixedLengthStreamingMode(fixtureBytes.length);
      try (OutputStream output = upload.getOutputStream()) {
        output.write(fixtureBytes);
      }
      String response = new String(Api.read(upload.getInputStream(), 1048576), "UTF-8");
      return new JSONObject(response).getString("id");
    } finally {
      upload.disconnect();
    }
  }

  private TextView waitFor(final View root, final String text, final boolean enabled) throws Exception {
    final TextView[] found = new TextView[1];
    long deadline = System.currentTimeMillis() + 30000;
    while (System.currentTimeMillis() < deadline) {
      runOnMainSync(new Runnable() { public void run() { found[0] = find(root, text); } });
      if (found[0] != null && (!enabled || found[0].isEnabled())) return found[0];
      Thread.sleep(150);
    }
    throw new AssertionError("Missing UI: " + text);
  }

  private TextView find(View view, String text) {
    CharSequence description = view.getContentDescription();
    if (view instanceof TextView && (text.contentEquals(((TextView) view).getText())
        || description != null && text.contentEquals(description))) return (TextView) view;
    if (view instanceof ViewGroup) {
      ViewGroup group = (ViewGroup) view;
      for (int i = 0; i < group.getChildCount(); i++) {
        TextView match = find(group.getChildAt(i), text);
        if (match != null) return match;
      }
    }
    return null;
  }
}
