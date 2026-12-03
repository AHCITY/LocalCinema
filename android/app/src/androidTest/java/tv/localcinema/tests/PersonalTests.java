package tv.localcinema.tests;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Intent;
import android.content.IntentFilter;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;
import java.io.File;
import java.io.FileOutputStream;
import org.json.JSONArray;
import org.json.JSONObject;
import tv.localcinema.*;

public final class PersonalTests extends Instrumentation {
  private String address;

  @Override public void onCreate(Bundle args) { address = args.getString("server"); start(); }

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
      final TextView upload = waitFor(root, "Upload files", true);
      runOnMainSync(new Runnable() { public void run() { upload.performClick(); } });
      waitFor(root, "Photo   ·   " + image.getName(), false);
      JSONArray items = Api.request(owner, "/api/personal", null).json.getJSONArray("items");
      boolean found = false;
      for (int i = 0; i < items.length(); i++) {
        JSONObject item = items.getJSONObject(i);
        if (item.optString("name").equals(image.getName()) && item.optLong("size") == image.length()) found = true;
      }
      if (!found) throw new AssertionError("Original was not saved to the profile");
      image.delete();
      output.putString("stream", "PASS Android 5 picker result, streamed upload, exact file size and refreshed TV library\n");
      finish(Activity.RESULT_OK, output);
    } catch (Throwable error) {
      output.putString("stream", android.util.Log.getStackTraceString(error));
      finish(Activity.RESULT_CANCELED, output);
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
    if (view instanceof TextView && text.contentEquals(((TextView) view).getText())) return (TextView) view;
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
