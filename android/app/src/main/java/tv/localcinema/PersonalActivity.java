package tv.localcinema;

import android.app.Activity;
import android.content.*;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.OpenableColumns;
import android.view.View;
import android.view.ViewGroup;
import android.widget.*;
import java.io.*;
import java.net.HttpURLConnection;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONArray;
import org.json.JSONObject;

/** Profile-owned photos and clips. Uploads stream on their own worker. */
public final class PersonalActivity extends Activity {
  private static final int PICK = 31;
  private final ExecutorService worker = Executors.newSingleThreadExecutor();
  private final List<JSONObject> entries = new ArrayList<JSONObject>();
  private CinemaApp app;
  private Api.Session owner;
  private int epoch;
  private long limit = 20L * 1024 * 1024 * 1024;
  private volatile boolean cancelled;
  private volatile boolean closed;
  private boolean busy;
  private LinearLayout root;
  private TextView status;
  private ProgressBar progress;
  private Button upload, refresh, cancel;
  private ListView list;
  private BaseAdapter adapter;

  @Override public void onCreate(Bundle state) {
    super.onCreate(state);
    app = (CinemaApp) getApplication();
    owner = app.session;
    epoch = app.epoch;
    if (owner == null) { finish(); return; }
    Ui.full(this);
    root = Ui.column(this);
    root.setBackgroundColor(Ui.BG);
    root.setPadding(dp(32), dp(14), dp(32), dp(16));
    setContentView(root);
    LinearLayout header = Ui.row(this);
    Ui.addButton(header, Ui.button(this, "‹ Library", new Runnable() {
      public void run() { finish(); }
    }));
    header.addView(Ui.heading(this, "Personal Media"), new LinearLayout.LayoutParams(0, -2, 1));
    refresh = Ui.button(this, "Refresh", new Runnable() { public void run() { load(); } });
    upload = Ui.primary(Ui.button(this, "Upload files", new Runnable() { public void run() { pick(); } }));
    Ui.addButton(header, refresh);
    Ui.addButton(header, upload);
    root.addView(header);
    status = Ui.text(this, "", 16, Ui.MUTED);
    status.setPadding(0, dp(14), 0, dp(12));
    if (Build.VERSION.SDK_INT >= 19) status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
    root.addView(status);
    LinearLayout transfer = Ui.row(this);
    progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
    progress.setMax(100);
    progress.setContentDescription("Upload progress");
    progress.setVisibility(View.GONE);
    transfer.addView(progress, new LinearLayout.LayoutParams(0, dp(8), 1));
    cancel = Ui.button(this, "Cancel upload", new Runnable() {
      public void run() { cancelled = true; cancel.setEnabled(false); setStatus("Cancelling upload…"); }
    });
    cancel.setVisibility(View.GONE);
    Ui.addButton(transfer, cancel);
    root.addView(transfer);
    list = new ListView(this);
    list.setSelector(Ui.shape(0x00ffffff, Ui.FOCUS));
    adapter = new BaseAdapter() {
      public int getCount() { return entries.size(); }
      public Object getItem(int position) { return entries.get(position); }
      public long getItemId(int position) { return position; }
      public View getView(int position, View recycled, ViewGroup parent) {
        TextView row = recycled instanceof TextView ? (TextView) recycled : Ui.text(PersonalActivity.this, "", 18, android.graphics.Color.WHITE);
        JSONObject item = entries.get(position);
        String kind = item.optString("kind");
        row.setText((kind.equals("photo") ? "Photo" : kind.equals("video") ? "Video" : "File") + "   ·   " + item.optString("name"));
        row.setMinHeight(dp(58));
        row.setGravity(android.view.Gravity.CENTER_VERTICAL);
        row.setPadding(dp(14), dp(8), dp(14), dp(8));
        return row;
      }
    };
    list.setAdapter(adapter);
    list.setOnItemClickListener(new AdapterView.OnItemClickListener() {
      public void onItemClick(AdapterView<?> parent, View view, int position, long id) {
        open(entries.get(position));
      }
    });
    root.addView(list, new LinearLayout.LayoutParams(-1, 0, 1));
    load();
  }

  private int dp(int value) { return Ui.dp(this, value); }

  private boolean current() { return !closed && app.owns(owner, epoch); }

  private void setStatus(String value) { status.setText(value); }

  private void load() {
    if (busy || !current()) return;
    refresh.setEnabled(false);
    upload.setEnabled(false);
    setStatus("Opening your media…");
    worker.execute(new Runnable() {
      public void run() {
        try {
          final JSONObject result = Api.request(owner, "/api/personal", null).json;
          if (!owner.profileId.equals(result.optString("profileId"))) throw new Api.Failure(409, "Choose your profile again.");
          runOnUiThread(new Runnable() {
            public void run() {
              if (!current()) return;
              limit = result.optLong("limit", limit);
              JSONArray rows = result.optJSONArray("items");
              entries.clear();
              if (rows != null) for (int i = 0; i < rows.length(); i++) {
                JSONObject item = rows.optJSONObject(i);
                if (item != null && item.optString("id").matches("[a-f0-9]{32}")) entries.add(item);
              }
              adapter.notifyDataSetChanged();
              setStatus(entries.isEmpty() ? "No personal files yet. Upload here or from another device using this profile." : entries.size() + " files in " + owner.name + "’s library");
              refresh.setEnabled(true);
              upload.setEnabled(true);
              if (entries.isEmpty()) upload.requestFocus(); else list.requestFocus();
            }
          });
        } catch (final IOException error) {
          runOnUiThread(new Runnable() {
            public void run() {
              if (!current()) return;
              refresh.setEnabled(true);
              setStatus(error instanceof Api.Failure && ((Api.Failure) error).status == 404
                  ? "Update LocalCinema Server to use Personal Media." : Api.message(error));
            }
          });
        }
      }
    });
  }

  private void pick() {
    if (busy) return;
    Intent intent = new Intent(Build.VERSION.SDK_INT >= 19 ? Intent.ACTION_OPEN_DOCUMENT : Intent.ACTION_GET_CONTENT);
    intent.setType("*/*");
    intent.addCategory(Intent.CATEGORY_OPENABLE);
    if (Build.VERSION.SDK_INT >= 18) intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
    try { startActivityForResult(intent, PICK); }
    catch (ActivityNotFoundException error) {
      setStatus("This TV has no file picker. Upload from a phone or computer using this profile, then Refresh.");
    }
  }

  @Override protected void onActivityResult(int request, int result, Intent data) {
    super.onActivityResult(request, result, data);
    if (request != PICK || result != RESULT_OK || data == null || !current()) return;
    final List<Uri> files = new ArrayList<Uri>();
    if (Build.VERSION.SDK_INT >= 16 && data.getClipData() != null) {
      ClipData clips = data.getClipData();
      for (int i = 0; i < clips.getItemCount(); i++) files.add(clips.getItemAt(i).getUri());
    } else if (data.getData() != null) files.add(data.getData());
    if (files.isEmpty()) return;
    busy = true;
    cancelled = false;
    upload.setEnabled(false);
    refresh.setEnabled(false);
    cancel.setEnabled(true);
    cancel.setVisibility(View.VISIBLE);
    cancel.requestFocus();
    progress.setVisibility(View.VISIBLE);
    worker.execute(new Runnable() {
      public void run() {
        int saved = 0;
        StringBuilder errors = new StringBuilder();
        for (int i = 0; i < files.size() && !cancelled && current(); i++) {
          try { send(files.get(i), i + 1, files.size()); saved++; }
          catch (Exception error) {
            if (!cancelled) {
              if (errors.length() > 0) errors.append('\n');
              errors.append("File ").append(i + 1).append(": ").append(error instanceof IOException ? error.getMessage() : "Could not read this file.");
            }
          }
        }
        final String summary = (cancelled ? "Upload cancelled. " : "") + saved + " of " + files.size() + " files saved." + (errors.length() == 0 ? "" : "\n" + errors);
        runOnUiThread(new Runnable() {
          public void run() {
            if (!current()) return;
            busy = false;
            cancel.setVisibility(View.GONE);
            progress.setVisibility(View.GONE);
            load();
            new CinemaDialog.Builder(PersonalActivity.this).setTitle("Upload results")
                .setMessage(summary).setPositiveButton("OK", null).show();
          }
        });
      }
    });
  }

  private void send(Uri uri, int number, int total) throws IOException {
    ContentResolver resolver = getContentResolver();
    String name = uri.getLastPathSegment();
    long bytes = -1;
    try (Cursor details = resolver.query(uri, new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE}, null, null, null)) {
      if (details != null && details.moveToFirst()) {
        int nameIndex = details.getColumnIndex(OpenableColumns.DISPLAY_NAME);
        int sizeIndex = details.getColumnIndex(OpenableColumns.SIZE);
        if (nameIndex >= 0 && !details.isNull(nameIndex)) name = details.getString(nameIndex);
        if (sizeIndex >= 0 && !details.isNull(sizeIndex)) bytes = details.getLong(sizeIndex);
      }
    }
    if (name == null || name.isEmpty()) name = "Uploaded file";
    final String label = "File " + number + " of " + total + " · " + name;
    File temporary = null;
    HttpURLConnection connection = null;
    try {
      if (bytes < 0) {
        showProgress(label + " · Preparing…", 0);
        temporary = File.createTempFile("personal-upload-", ".tmp", getCacheDir());
        try (InputStream in = readable(resolver, uri); OutputStream out = new FileOutputStream(temporary)) {
          bytes = copy(in, out, -1, label);
        }
      }
      if (bytes < 1 || bytes > limit) throw new IOException(bytes < 1 ? "The file is empty." : "This file exceeds the server’s 20 GB limit.");
      if (Build.VERSION.SDK_INT < 19 && bytes > Integer.MAX_VALUE) throw new IOException("Large uploads require Android 4.4 or later.");
      connection = Api.open(owner, "/api/personal?name=" + Uri.encode(name));
      connection.setRequestMethod("POST");
      connection.setDoOutput(true);
      connection.setReadTimeout(60000);
      String mime = resolver.getType(uri);
      connection.setRequestProperty("Content-Type", mime == null ? "application/octet-stream" : mime);
      if (Build.VERSION.SDK_INT >= 19) connection.setFixedLengthStreamingMode(bytes);
      else connection.setFixedLengthStreamingMode((int) bytes);
      try (InputStream in = temporary == null ? readable(resolver, uri) : new FileInputStream(temporary);
           OutputStream out = connection.getOutputStream()) {
        if (copy(in, out, bytes, label) != bytes) throw new IOException("The file changed while it was being uploaded.");
      }
      Api.response(connection);
      showProgress(label + " · Saved", 100);
    } finally {
      if (connection != null) connection.disconnect();
      if (temporary != null) temporary.delete();
    }
  }

  private InputStream readable(ContentResolver resolver, Uri uri) throws IOException {
    InputStream input = resolver.openInputStream(uri);
    if (input == null) throw new IOException("The file could not be opened.");
    return input;
  }

  private long copy(InputStream in, OutputStream out, long bytes, String label) throws IOException {
    byte[] buffer = new byte[128 * 1024];
    long sent = 0;
    int previous = -1, count;
    while ((count = in.read(buffer)) != -1) {
      if (cancelled || !current()) throw new IOException("Upload cancelled.");
      if (sent + count > limit || (bytes >= 0 && sent + count > bytes)) throw new IOException("The file exceeds its expected upload size.");
      out.write(buffer, 0, count);
      sent += count;
      if (bytes > 0) {
        int percent = (int) (100 * sent / bytes);
        if (percent != previous) showProgress(label + (percent < 100 ? " · " + percent + "%" : " · Saving…"), percent);
        previous = percent;
      }
    }
    return sent;
  }

  private void showProgress(final String text, final int percent) {
    runOnUiThread(new Runnable() { public void run() { if (current() && !cancelled) { setStatus(text); progress.setProgress(percent); } } });
  }

  private void open(JSONObject item) {
    if (busy) return;
    String id = item.optString("id"), kind = item.optString("kind"), name = item.optString("name");
    if (!item.optBoolean("preview")) { unsupported(); return; }
    if (kind.equals("video")) {
      startActivity(new Intent(this, PlayerActivity.class).putExtra("id", id).putExtra("name", name).putExtra("personal", true));
    } else if (kind.equals("photo")) showPhoto(id, name);
  }

  private void unsupported() {
    setStatus("This TV cannot preview that format. Save the original from Personal Media in a browser.");
  }

  private void showPhoto(final String id, final String name) {
    setStatus("Opening photo…");
    worker.execute(new Runnable() {
      public void run() {
        Bitmap photo = null;
        try {
          BitmapFactory.Options options = new BitmapFactory.Options();
          options.inJustDecodeBounds = true;
          decode(id, options);
          if (options.outWidth > 0 && options.outHeight > 0) {
            options.inSampleSize = 1;
            while (options.outWidth / options.inSampleSize > 1600 || options.outHeight / options.inSampleSize > 1000) options.inSampleSize *= 2;
            options.inJustDecodeBounds = false;
            options.inPreferredConfig = Bitmap.Config.RGB_565;
            photo = decode(id, options);
          }
        } catch (IOException ignored) { }
        final Bitmap bitmap = photo;
        runOnUiThread(new Runnable() {
          public void run() {
            if (!current()) return;
            if (bitmap == null) { unsupported(); return; }
            setStatus("");
            ImageView view = new ImageView(PersonalActivity.this);
            view.setContentDescription(name);
            view.setImageBitmap(bitmap);
            view.setScaleType(ImageView.ScaleType.FIT_CENTER);
            view.setAdjustViewBounds(true);
            view.setMaxHeight(getResources().getDisplayMetrics().heightPixels * 2 / 3);
            new CinemaDialog.Builder(PersonalActivity.this).setTitle(name).setView(view).setPositiveButton("Close", null).show();
          }
        });
      }
    });
  }

  private Bitmap decode(String id, BitmapFactory.Options options) throws IOException {
    HttpURLConnection connection = Api.open(owner, "/personal-file/" + id);
    try (InputStream in = connection.getInputStream()) {
      return BitmapFactory.decodeStream(in, null, options);
    } finally { connection.disconnect(); }
  }

  @Override protected void onDestroy() {
    closed = true;
    cancelled = true;
    worker.shutdownNow();
    super.onDestroy();
  }
}
