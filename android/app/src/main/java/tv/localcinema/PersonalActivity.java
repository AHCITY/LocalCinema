package tv.localcinema;

import android.app.Activity;
import android.app.Dialog;
import android.content.*;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.drawable.Drawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.provider.OpenableColumns;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowManager;
import android.widget.*;
import java.io.*;
import java.net.HttpURLConnection;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.TreeSet;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONArray;
import org.json.JSONObject;

/** Profile-owned photos and clips. Uploads stream on their own worker. */
public final class PersonalActivity extends Activity {
  private static final int PICK = 31, PICK_FOLDER = 32, SAVE_FILE = 33;
  private final ExecutorService worker = Executors.newSingleThreadExecutor();
  private final Handler ui = new Handler();
  private final List<JSONObject> catalog = new ArrayList<JSONObject>();
  private final List<JSONObject> entries = new ArrayList<JSONObject>();
  private final List<String> folders = new ArrayList<String>();
  private final List<String> shownFolders = new ArrayList<String>();
  private CinemaApp app;
  private Api.Session owner;
  private int epoch;
  private long limit = 20L * 1024 * 1024 * 1024;
  private volatile boolean cancelled;
  private volatile boolean closed;
  private volatile Thread transferThread;
  private boolean busy;
  private boolean loading, autoplay, managementAvailable;
  private String folder = "", search = "";
  private int order;
  private boolean allMedia;
  private String mediaType;
  private int listPosition;
  private JSONObject download;
  private LinearLayout root;
  private TextView status, breadcrumb;
  private ProgressBar progress;
  private Button upload, selectFolder, options, cancel;
  private GridView list;
  private BaseAdapter adapter;
  private volatile int photoVersion;
  private Dialog photoDialog;
  private boolean indexPending, artworkPending, folderOffline, visible;
  private int refreshTries;
  private final Runnable pendingRefresh = () -> load();

  @Override public void onCreate(Bundle state) {
    super.onCreate(state);
    app = (CinemaApp) getApplication();
    owner = app.session;
    epoch = app.epoch;
    if (owner == null) { finish(); return; }
    order = app.store.getInt("personal:sort:" + owner.serverId + ":" + owner.profileId, 0);
    allMedia = app.store.getBoolean(viewKey("all"), false);
    mediaType = app.store.getString(viewKey("type"), "");
    if (state != null) {
      folder = state.getString("folder", "");
      search = state.getString("search", "");
      order = state.getInt("order");
      listPosition = state.getInt("selection");
    }
    Ui.full(this);
    root = Ui.column(this);
    root.setBackgroundColor(Ui.BG);
    root.setPadding(dp(32), dp(14), dp(32), dp(16));
    setContentView(root);
    LinearLayout header = Ui.row(this);
    Ui.addButton(header, Ui.button(this, "‹ Library", new Runnable() {
      public void run() { finish(); }
    }));
    TextView heading = Ui.heading(this, "Personal Media");
    Ui.ellipsis(heading, 1);
    header.addView(heading, new LinearLayout.LayoutParams(0, -2, 1));
    upload = Ui.primary(Ui.button(this, "Import Media", () -> pick()));
    selectFolder = Ui.button(this, "Select Folder", () -> folderChoice());
    options = Ui.button(this, "Options", () -> options());
    Ui.addButton(header, options);
    boolean compact = getResources().getConfiguration().screenWidthDp < 620;
    if (!compact) {
      Ui.addButton(header, selectFolder);
      Ui.addButton(header, upload);
    }
    root.addView(header);
    if (compact) {
      LinearLayout importActions = Ui.row(this);
      importActions.setGravity(Gravity.RIGHT);
      Ui.addButton(importActions, selectFolder);
      Ui.addButton(importActions, upload);
      root.addView(importActions);
    }
    breadcrumb = Ui.text(this, "", 14, Ui.MUTED);
    breadcrumb.setPadding(0, dp(12), 0, dp(2));
    root.addView(breadcrumb);
    status = Ui.text(this, "", 16, Ui.MUTED);
    status.setPadding(0, dp(4), 0, dp(8));
    if (Build.VERSION.SDK_INT >= 19) status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
    root.addView(status);
    LinearLayout transfer = Ui.row(this);
    progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
    progress.setMax(100);
    progress.setContentDescription("Upload progress");
    progress.setVisibility(View.GONE);
    transfer.addView(progress, new LinearLayout.LayoutParams(0, dp(8), 1));
    cancel = Ui.button(this, "Cancel transfer", new Runnable() {
      public void run() {
        cancelled = true;
        Thread running = transferThread;
        if (running != null) running.interrupt();
        cancel.setEnabled(false);
        setStatus("Cancelling…");
      }
    });
    cancel.setVisibility(View.GONE);
    Ui.addButton(transfer, cancel);
    root.addView(transfer);
    list = new GridView(this);
    list.setNumColumns(GridView.AUTO_FIT);
    list.setColumnWidth(dp(188));
    list.setStretchMode(GridView.STRETCH_COLUMN_WIDTH);
    list.setHorizontalSpacing(dp(10));
    list.setVerticalSpacing(dp(10));
    list.setSelector(Ui.shape(0x1fffffff, Ui.FOCUS));
    list.setDrawSelectorOnTop(true);
    adapter = new BaseAdapter() {
      public int getCount() { return shownFolders.size() + entries.size(); }
      public Object getItem(int position) {
        return position < shownFolders.size() ? shownFolders.get(position) : entries.get(position - shownFolders.size());
      }
      public long getItemId(int position) { return position; }
      public View getView(int position, View recycled, ViewGroup parent) {
        Card card = recycled instanceof Card ? (Card) recycled : new Card();
        card.bind(getItem(position));
        return card;
      }
    };
    list.setAdapter(adapter);
    list.setOnItemClickListener((parent, view, position, id) -> {
      Object item = adapter.getItem(position);
      if (item instanceof String) showFolder((String) item);
      else open((JSONObject) item);
    });
    list.setOnItemLongClickListener((parent, view, position, itemId) -> {
      Object item = adapter.getItem(position);
      if (!(item instanceof JSONObject) || busy) return false;
      itemOptions((JSONObject) item);
      return true;
    });
    root.addView(list, new LinearLayout.LayoutParams(-1, 0, 1));
    load();
  }

  private final class Card extends LinearLayout {
    final ImageView picture;
    final TextView mediaLabel, title, duration;

    Card() {
      super(PersonalActivity.this);
      setOrientation(VERTICAL);
      setPadding(dp(4), dp(4), dp(4), dp(4));
      setBackgroundDrawable(Ui.shape(Ui.PANEL, 0));
      FrameLayout frame = new FrameLayout(PersonalActivity.this);
      frame.setBackgroundColor(0xff26242b);
      addView(frame, new LinearLayout.LayoutParams(-1, dp(104)));
      mediaLabel = Ui.text(PersonalActivity.this, "", 18, Ui.MUTED);
      mediaLabel.setGravity(Gravity.CENTER);
      frame.addView(mediaLabel, new FrameLayout.LayoutParams(-1, -1));
      picture = new ImageView(PersonalActivity.this);
      picture.setScaleType(ImageView.ScaleType.FIT_CENTER);
      frame.addView(picture, new FrameLayout.LayoutParams(-1, -1));
      duration = Ui.label(PersonalActivity.this, "", 12);
      duration.setPadding(dp(6), dp(3), dp(6), dp(3));
      duration.setBackgroundDrawable(Ui.shape(0xe6111114, 0));
      FrameLayout.LayoutParams badge = new FrameLayout.LayoutParams(-2, -2, Gravity.BOTTOM | Gravity.RIGHT);
      badge.setMargins(dp(5), dp(5), dp(5), dp(5));
      frame.addView(duration, badge);
      title = Ui.label(PersonalActivity.this, "", 16);
      title.setPadding(dp(7), dp(8), dp(7), dp(7));
      Ui.ellipsis(title, 1);
      addView(title, new LinearLayout.LayoutParams(-1, -2));
      if (Build.VERSION.SDK_INT >= 19) frame.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
    }

    void bind(Object value) {
      if (value instanceof String) {
        String path = (String) value;
        title.setText(path.equals("..") ? "‹ Back to parent" : leaf(path));
        mediaLabel.setText(path.equals("..") ? "Parent folder" : "Folder");
        duration.setVisibility(View.GONE);
        app.images.load(picture, owner, "", 0, 0);
        return;
      }
      JSONObject item = (JSONObject) value;
      String kind = item.optString("kind");
      title.setText(title(item));
      mediaLabel.setText(kind.equals("photo") ? "Photo" : kind.equals("video") ? "Video" : "File");
      double seconds = item.optDouble("duration", 0);
      duration.setText(Movie.time(seconds));
      duration.setVisibility(seconds > 0 ? View.VISIBLE : View.GONE);
      app.images.load(picture, owner, thumbnail(item), dp(188), dp(104));
    }
  }

  private int dp(int value) { return Ui.dp(this, value); }

  private boolean current() { return !closed && app.owns(owner, epoch); }

  private void setStatus(String value) { status.setText(value); }

  private String viewKey(String setting){return "personal:"+setting+":"+owner.serverId+":"+owner.profileId;}

  static String title(JSONObject item) {
    return item.optString("title", item.optString("name", "Untitled"));
  }

  static String thumbnail(JSONObject item) {
    String path = item.optString("thumbnail", "");
    return path.matches("/personal-(thumb|file)/[a-f0-9]{32}(\\?v=[a-f0-9]{1,32}(-[a-f0-9]{1,32})?)?") ? path : "";
  }

  private static String leaf(String path) {
    return path.substring(path.lastIndexOf('/') + 1);
  }

  private void showFolder(String path) {
    folder = path.equals("..") ? folder.substring(0, Math.max(0, folder.lastIndexOf('/'))) : path;
    search = "";
    renderCatalog(true);
  }

  private void renderCatalog(boolean reset) {
    int selected = reset ? 0 : Math.max(listPosition, list.getSelectedItemPosition());
    listPosition = 0;
    entries.clear();
    shownFolders.clear();
    if (!allMedia && !folder.isEmpty()) shownFolders.add("..");
    TreeSet<String> children = new TreeSet<String>((a, b) -> PersonalFolder.natural(a, b));
    String prefix = folder.isEmpty() ? "" : folder + "/";
    java.util.Collection<String> relevant = folders;
    if (!allMedia && !mediaType.isEmpty()) {
      relevant = new java.util.HashSet<>();
      for (JSONObject item : catalog) {
        if (!mediaType.equals(item.optString("kind"))) continue;
        String path = item.optString("folder");
        while (!path.isEmpty() && relevant.add(path))
          path = path.substring(0, Math.max(0, path.lastIndexOf('/')));
      }
    }
    if (!allMedia) for (String path : relevant) {
      if (!path.startsWith(prefix) || path.length() <= prefix.length()) continue;
      int separator = path.indexOf('/', prefix.length());
      String child = separator < 0 ? path : path.substring(0, separator);
      if (search.isEmpty() || leaf(child).toLowerCase(Locale.ROOT).contains(search)) children.add(child);
    }
    shownFolders.addAll(children);
    for (JSONObject item : catalog) {
      if (!allMedia && !folder.equals(item.optString("folder"))) continue;
      if (!mediaType.isEmpty() && !mediaType.equals(item.optString("kind"))) continue;
      if (search.isEmpty() || title(item).toLowerCase(Locale.ROOT).contains(search)
          || item.optString("name").toLowerCase(Locale.ROOT).contains(search)) entries.add(item);
    }
    if (order == 1) Collections.sort(entries, (a, b) -> PersonalFolder.natural(title(a), title(b)));
    if (order == 2) Collections.sort(entries, (a, b) -> Double.compare(b.optDouble("added", 0), a.optDouble("added", 0)));
    adapter.notifyDataSetChanged();
    if (adapter.getCount() > 0) list.setSelection(Math.min(selected, adapter.getCount() - 1));
    breadcrumb.setText(allMedia ? "All media" : folder.isEmpty() ? "Your collection" : folder.replace("/", " / "));
    setStatus(indexPending ? "Indexing your media…" : folderOffline ? "The server folder is unavailable."
        : entries.isEmpty() && children.isEmpty()
        ? search.isEmpty() && mediaType.isEmpty() ? "No media here yet. Import a file or select a folder." : "No matching media."
        : search.isEmpty() ? "" : "Search · " + search);
  }

  private void options() {
    if (busy) return;
    new CinemaDialog.Builder(this).setTitle("Personal Media options")
        .setItems(new String[] {"Refresh", allMedia ? "Search all media" : "Search this folder", "Sort",
            autoplay ? "Autoplay · On" : "Autoplay · Off", allMedia ? "View · All Media" : "View · Browse",
            "Media type · " + (mediaType.equals("photo") ? "Photos" : mediaType.equals("video") ? "Videos" : "All Types")},
            (dialog, position) -> {
              if (position == 0) { refreshTries = 0; load(); }
              else if (position == 1) editText(allMedia?"Search all media":"Search this folder", search, value -> { search = value.toLowerCase(Locale.ROOT); renderCatalog(true); });
              else if (position == 2) new CinemaDialog.Builder(this).setTitle("Sort media")
                  .setItems(new String[] {"Library order", "Title", "Newest first"},
                      (sort, item) -> {
                        order = item;
                        app.store.edit().putInt("personal:sort:" + owner.serverId + ":" + owner.profileId, order).apply();
                        renderCatalog(true);
                      }).show();
              else if (position == 4) new CinemaDialog.Builder(this).setTitle("View")
                  .setItems(new String[]{"Browse","All Media"},(choice,item)->{
                    allMedia=item==1;search="";
                    app.store.edit().putBoolean(viewKey("all"),allMedia).apply();renderCatalog(true);
                  }).show();
              else if (position == 5) new CinemaDialog.Builder(this).setTitle("Media type")
                  .setItems(new String[]{"All Types","Photos","Videos"},(choice,item)->{
                    mediaType=new String[]{"","photo","video"}[item];
                    app.store.edit().putString(viewKey("type"),mediaType).apply();renderCatalog(true);
                  }).show();
              else if (managementAvailable) manage(Api.object("action", "autoplay", "enabled", !autoplay));
              else setStatus("Update LocalCinema Server to save autoplay preferences.");
            }).show();
  }

  private interface TextAction { void apply(String value); }

  private void editText(String heading, String initial, TextAction action) {
    EditText field = new EditText(this);
    field.setSingleLine(true);
    field.setTextColor(android.graphics.Color.WHITE);
    field.setText(initial);
    field.setSelection(initial.length());
    Dialog dialog = new CinemaDialog.Builder(this).setTitle(heading).setView(field)
        .setNegativeButton("Cancel", null)
        .setPositiveButton("Apply", (prompt, which) -> action.apply(field.getText().toString().trim())).show();
    dialog.getWindow().clearFlags(WindowManager.LayoutParams.FLAG_ALT_FOCUSABLE_IM);
    field.requestFocus();
  }

  private void itemOptions(JSONObject item) {
    ArrayList<String> choices = new ArrayList<String>();
    choices.add("Open");
    if (Build.VERSION.SDK_INT >= 19) choices.add("Save original");
    if (managementAvailable) {
      choices.add("Rename");
      choices.add("Remove");
      if (order == 0 && search.isEmpty()) {
        int position = entries.indexOf(item);
        if (position > 0) choices.add("Move earlier");
        if (position >= 0 && position + 1 < entries.size()) choices.add("Move later");
      }
    }
    new CinemaDialog.Builder(this).setTitle(title(item))
        .setItems(choices.toArray(new String[choices.size()]), (dialog, index) -> {
          String action = choices.get(index);
          String id = item.optString("id");
          if (action.equals("Open")) open(item);
          else if (action.equals("Save original")) savePicker(item);
          else if (action.equals("Rename")) editText("Rename media", title(item),
              value -> manage(Api.object("action", "rename", "id", id, "title", value)));
          else if (action.equals("Remove")) new CinemaDialog.Builder(this).setTitle("Remove media?")
              .setMessage(item.optString("source").equals("master")
                  ? "This hides the item from LocalCinema. The folder's original file stays in place."
                  : "This removes the imported copy from this profile's library.")
              .setNegativeButton("Cancel", null)
              .setPositiveButton("Remove", (prompt, which) -> manage(Api.object("action", "remove", "id", id))).show();
          else {
            ArrayList<JSONObject> reordered = new ArrayList<JSONObject>(entries);
            int indexOf = reordered.indexOf(item);
            Collections.swap(reordered, indexOf, indexOf + (action.equals("Move earlier") ? -1 : 1));
            JSONArray ids = new JSONArray();
            for (JSONObject row : reordered) ids.put(row.optString("id"));
            manage(Api.object("action", "order", "folder", folder, "ids", ids));
          }
        }).show();
  }

  private void manage(JSONObject request) {
    if (busy || !current()) return;
    busy = true;
    worker.execute(() -> {
      String error = "";
      try {
        if (current()) Api.request(owner, "/api/personal/manage", request);
      } catch (IOException failure) { error = Api.message(failure); }
      final String message = error;
      runOnUiThread(() -> {
        if (!current()) return;
        busy = false;
        if (message.isEmpty()) load();
        else setStatus(message);
      });
    });
  }

  private void load() {
    if (busy || loading || !current()) return;
    loading = true;
    ui.removeCallbacks(pendingRefresh);
    if (catalog.isEmpty()) setStatus("Opening your media…");
    worker.execute(new Runnable() {
      public void run() {
        try {
          final JSONObject result = Api.request(owner, "/api/personal", null).json;
          if (!owner.profileId.equals(result.optString("profileId"))) throw new Api.Failure(409, "Choose your profile again.");
          List<JSONObject> updated = new ArrayList<>();
          JSONArray rows = result.optJSONArray("items");
          if (rows != null) for (int i=0;i<rows.length();i++) {
            JSONObject item=rows.optJSONObject(i);
            if(item!=null && item.optString("id").length()==32)updated.add(item);
          }
          runOnUiThread(new Runnable() {
            public void run() {
              if (!current()) return;
              loading = false;
              limit = result.optLong("limit", limit);
              managementAvailable = result.has("folders");
              autoplay = result.optBoolean("autoplay", false);
              indexPending = result.optBoolean("indexing");
              artworkPending = result.optBoolean("processing");
              JSONObject master = result.optJSONObject("master");
              folderOffline = master != null && "offline".equals(master.optString("state"));
              catalog.clear();
              folders.clear();
              catalog.addAll(updated);
              JSONArray paths = result.optJSONArray("folders");
              if (paths != null) for (int i = 0; i < paths.length(); i++) {
                String path = paths.optString(i, "");
                if (!path.isEmpty()) folders.add(path);
              }
              if (!folder.isEmpty() && !folders.contains(folder)) folder = "";
              renderCatalog(false);
              if ((indexPending || artworkPending) && visible && refreshTries++ < 6)
                ui.postDelayed(pendingRefresh, refreshTries <= 2 ? 1600 : 4000);
              if (getCurrentFocus() == null) {
                if (adapter.getCount() == 0) upload.requestFocus(); else list.requestFocus();
              }
            }
          });
        } catch (final IOException error) {
          runOnUiThread(new Runnable() {
            public void run() {
              if (!current()) return;
              loading = false;
              setStatus(error instanceof Api.Failure && ((Api.Failure) error).status == 404
                  ? "Update LocalCinema Server to use Personal Media." : Api.message(error) + " Select Options to refresh.");
            }
          });
        }
      }
    });
  }

  private void pick() {
    if (busy) return;
    if (Build.VERSION.SDK_INT >= 19 && launchFilePicker(Intent.ACTION_OPEN_DOCUMENT)) return;
    if (launchFilePicker(Intent.ACTION_GET_CONTENT)) return;
    setStatus("This TV has no file picker. Import from a phone or browser using this profile.");
  }

  private boolean launchFilePicker(String action) {
    Intent intent = new Intent(action);
    intent.setType("*/*");
    intent.addCategory(Intent.CATEGORY_OPENABLE);
    if (Build.VERSION.SDK_INT >= 18) intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
    if (Build.VERSION.SDK_INT >= 19) intent.putExtra(Intent.EXTRA_MIME_TYPES, new String[] {"image/*", "video/*"});
    try { startActivityForResult(intent, PICK); return true; }
    catch (ActivityNotFoundException error) { return false; }
  }

  private String grantKey() { return "personal:folder:" + owner.serverId + ":" + owner.profileId; }

  private void folderChoice() {
    if (busy) return;
    if (!managementAvailable) {
      setStatus("Update LocalCinema Server to import folders. You can still import files.");
      return;
    }
    if (Build.VERSION.SDK_INT < 21) {
      setStatus("This device only supports individual selections. Choose Import Media.");
      return;
    }
    final String saved = app.store.getString(grantKey(), "");
    if (saved.isEmpty()) new CinemaDialog.Builder(this).setTitle("Folder on this device")
        .setMessage("Select a folder to copy its photos, videos and subfolders to the server. Manage folders already on the server in LocalCinema Server.")
        .setNegativeButton("Cancel", null)
        .setPositiveButton("Choose folder", (dialog, item) -> pickFolder()).show();
    else new CinemaDialog.Builder(this).setTitle("Folder on this device")
        .setMessage("Folder imports copy media to the server. Choose server folders in LocalCinema Server.")
        .setItems(new String[] {"Import saved folder again", "Choose a different folder", "Forget saved folder"},
            (dialog, item) -> {
              if (item == 0) importFolder(Uri.parse(saved));
              else if (item == 1) pickFolder();
              else {
                releaseFolder(Uri.parse(saved));
                app.store.edit().remove(grantKey()).apply();
                setStatus("Saved folder forgotten. Previously imported media stays in your library.");
              }
            }).show();
  }

  private void pickFolder() {
    try {
      Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
      intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
      startActivityForResult(intent, PICK_FOLDER);
    } catch (ActivityNotFoundException failure) {
      setStatus("This device has no folder picker. Choose Import Media or import the folder from a browser.");
    }
  }

  private void releaseFolder(Uri uri) {
    // Another profile can have chosen the same tree on this device.
    for (java.util.Map.Entry<String, ?> entry : app.store.getAll().entrySet())
      if (!entry.getKey().equals(grantKey()) && entry.getKey().startsWith("personal:folder:")
          && uri.toString().equals(entry.getValue())) return;
    try { getContentResolver().releasePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION); }
    catch (SecurityException ignored) { }
  }

  private void importFolder(Uri tree) {
    prepareTransfer("Reading selected folder…");
    worker.execute(() -> {
      transferThread = Thread.currentThread();
      try {
        if (cancelled || !current()) { finishTransfer("Import cancelled.", false); return; }
        List<PersonalFolder.File> files = PersonalFolder.collect(getContentResolver(), tree, "");
        if (files.isEmpty()) { finishTransfer("No supported photos or videos found.", false); return; }
        transfer(files);
      } catch (Exception failure) {
        finishTransfer(cancelled ? "Import cancelled." : "Could not read this folder. Check that the storage is still connected.", false);
      } finally { transferThread = null; }
    });
  }

  private void savePicker(JSONObject item) {
    try {
      Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT);
      intent.setType(item.optString("mime", "application/octet-stream"));
      intent.addCategory(Intent.CATEGORY_OPENABLE);
      intent.putExtra(Intent.EXTRA_TITLE, item.optString("name", "Personal media"));
      download = item;
      startActivityForResult(intent, SAVE_FILE);
    } catch (ActivityNotFoundException failure) {
      download = null;
      setStatus("This device has no save picker. Download the original from a browser.");
    }
  }

  @Override protected void onActivityResult(int request, int result, Intent data) {
    super.onActivityResult(request, result, data);
    if (result != RESULT_OK || data == null || !current()) return;
    Uri uri = data.getData();
    if (request == PICK_FOLDER && Build.VERSION.SDK_INT >= 21 && uri != null) {
      try {
        getContentResolver().takePersistableUriPermission(uri, data.getFlags() & Intent.FLAG_GRANT_READ_URI_PERMISSION);
        String old = app.store.getString(grantKey(), "");
        if (!old.isEmpty() && !old.equals(uri.toString())) releaseFolder(Uri.parse(old));
        app.store.edit().putString(grantKey(), uri.toString()).apply();
      } catch (SecurityException ignored) { /* Some providers give read access for this import only. */ }
      importFolder(uri);
      return;
    }
    if (request == SAVE_FILE && download != null && uri != null) {
      JSONObject item = download;
      download = null;
      downloadOriginal(item, uri);
      return;
    }
    if (request != PICK) return;
    final List<PersonalFolder.File> files = new ArrayList<PersonalFolder.File>();
    if (Build.VERSION.SDK_INT >= 16 && data.getClipData() != null) {
      ClipData clips = data.getClipData();
      for (int i = 0; i < clips.getItemCount(); i++) {
        Uri selected = clips.getItemAt(i).getUri();
        if (selected != null) files.add(new PersonalFolder.File(selected, null, folder, -1));
      }
    } else if (uri != null) files.add(new PersonalFolder.File(uri, null, folder, -1));
    if (files.isEmpty()) return;
    prepareTransfer("Preparing import…");
    worker.execute(() -> transfer(files));
  }

  private void prepareTransfer(String title) {
    setStatus(title);
    busy = true;
    cancelled = false;
    upload.setEnabled(false);
    selectFolder.setEnabled(false);
    options.setEnabled(false);
    cancel.setEnabled(true);
    cancel.setVisibility(View.VISIBLE);
    cancel.requestFocus();
    progress.setProgress(0);
    progress.setVisibility(View.VISIBLE);
  }

  private void transfer(List<PersonalFolder.File> files) {
    transferThread = Thread.currentThread();
    int saved = 0, duplicate = 0, failed = 0;
    StringBuilder errors = new StringBuilder();
    for (int i = 0; i < files.size() && !cancelled && current(); i++) {
      try {
        if (send(files.get(i), i + 1, files.size())) saved++;
        else duplicate++;
      } catch (Exception error) {
        if (cancelled) break;
        if (++failed <= 4) errors.append("\nFile ").append(i + 1).append(": ")
            .append(error instanceof IOException && error.getMessage() != null
                ? error.getMessage() : "Could not read this file.");
      }
    }
    transferThread = null;
    String summary = (cancelled ? "Import cancelled. " : "") + saved + " imported"
        + (duplicate > 0 ? " · " + duplicate + " already present" : "")
        + (failed > 0 ? " · " + failed + " failed" : "") + "." + errors;
    finishTransfer(summary, true);
  }

  private void finishTransfer(String message, boolean refresh) {
    runOnUiThread(() -> {
      if (!current()) return;
      busy = false;
      cancel.setVisibility(View.GONE);
      progress.setVisibility(View.GONE);
      upload.setEnabled(true);
      selectFolder.setEnabled(true);
      options.setEnabled(true);
      if (refresh) { refreshTries = 0; load(); }
      new CinemaDialog.Builder(this).setTitle("Transfer results")
          .setMessage(message).setPositiveButton("OK", null).show();
    });
  }

  private boolean send(PersonalFolder.File file, int number, int total) throws IOException {
    Uri uri = file.uri;
    ContentResolver resolver = getContentResolver();
    String name = file.name == null ? uri.getLastPathSegment() : file.name;
    long bytes = file.bytes;
    try (Cursor details = file.name == null ? resolver.query(uri, new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE}, null, null, null) : null) {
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
      connection = Api.open(owner, "/api/personal?name=" + Uri.encode(name)
          + (file.folder.isEmpty() ? "" : "&folder=" + Uri.encode(file.folder)));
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
      boolean added = !Api.response(connection).json.optBoolean("duplicate");
      showProgress(label + (added ? " · Saved" : " · Already imported"), 100);
      return added;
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

  private void downloadOriginal(JSONObject item, Uri destination) {
    prepareTransfer("Saving the original…");
    worker.execute(() -> {
      transferThread = Thread.currentThread();
      HttpURLConnection connection = null;
      String message = "Original saved.";
      boolean complete = false;
      try {
        if (cancelled || !current()) throw new IOException("Download cancelled.");
        connection = Api.open(owner, "/personal-file/" + item.optString("id"));
        try (InputStream input = connection.getInputStream();
             OutputStream output = getContentResolver().openOutputStream(destination, "w")) {
          if (output == null) throw new IOException("Cannot write to the selected destination.");
          long expected = item.optLong("size", -1);
          byte[] buffer = new byte[64 * 1024];
          int count, previous = -1;
          long copied = 0;
          while ((count = input.read(buffer)) != -1) {
            if (cancelled || !current()) throw new IOException("Download cancelled.");
            output.write(buffer, 0, count);
            copied += count;
            if (expected > 0) {
              int percentage = (int) Math.min(100, 100.0 * copied / expected);
              if (percentage != previous) showProgress("Saving the original…", percentage);
              previous = percentage;
            }
          }
          if (expected >= 0 && expected != copied) throw new IOException("The download ended before the complete file arrived.");
        }
        complete = true;
      } catch (Exception failure) {
        message = cancelled ? "Download cancelled." : "Could not save the original to the selected destination.";
      } finally {
        transferThread = null;
        if (connection != null) connection.disconnect();
        if (!complete && Build.VERSION.SDK_INT >= 19) {
          try { android.provider.DocumentsContract.deleteDocument(getContentResolver(), destination); }
          catch (Exception ignored) { /* Some providers do not support deletion. */ }
        }
      }
      finishTransfer(message, false);
    });
  }

  private void showProgress(final String text, final int percent) {
    runOnUiThread(new Runnable() { public void run() { if (current() && !cancelled) { setStatus(text); progress.setProgress(percent); } } });
  }

  private void open(JSONObject item) {
    if (busy) return;
    String kind = item.optString("kind");
    if (kind.equals("video") && item.optBoolean("preview")) {
      ArrayList<JSONObject> videos = new ArrayList<JSONObject>();
      for (JSONObject row : entries)
        if (row.optString("kind").equals("video") && row.optBoolean("preview")) videos.add(row);
      app.personalQueue = new PersonalQueue(owner, epoch, videos, autoplay);
      startActivity(app.personalQueue.intent(this, videos.indexOf(item)));
    } else if (kind.equals("photo") && (item.optBoolean("preview") || !thumbnail(item).isEmpty())) {
      ArrayList<JSONObject> photos = new ArrayList<JSONObject>();
      for (JSONObject row : entries)
        if (row.optString("kind").equals("photo") && (row.optBoolean("preview") || !thumbnail(row).isEmpty())) photos.add(row);
      showPhoto(photos, photos.indexOf(item));
    } else unsupported();
  }

  private void unsupported() {
    setStatus("This TV cannot preview that format. Save the original from Personal Media in a browser.");
  }

  private void showPhoto(List<JSONObject> photos, int start) {
    Dialog dialog = new RemoteDebug.PointerDialog(this, android.R.style.Theme_Black_NoTitleBar_Fullscreen);
    photoDialog = dialog;
    LinearLayout panel = Ui.column(this);
    boolean narrow = getResources().getDisplayMetrics().widthPixels < dp(510);
    int sides = dp(narrow ? 12 : 24);
    panel.setPadding(sides, dp(12), sides, dp(12));
    panel.setBackgroundColor(0xff09090c);
    LinearLayout toolbar = Ui.column(this);
    LinearLayout header = Ui.row(this);
    TextView caption = Ui.heading(this, "");
    Ui.ellipsis(caption, 1);
    if (narrow) toolbar.addView(caption);
    else header.addView(caption, new LinearLayout.LayoutParams(0, -2, 1));
    Button close = Ui.button(this, narrow ? "×" : "Close", () -> dialog.dismiss());
    close.setContentDescription("Close photo");
    Ui.addButton(header, close);
    toolbar.addView(header);
    panel.addView(toolbar);
    ImageView view = new ImageView(this);
    view.setScaleType(ImageView.ScaleType.FIT_CENTER);
    FrameLayout photoArea = new FrameLayout(this);
    photoArea.setId(R.id.photo_area);
    photoArea.setFocusable(true);
    photoArea.addView(view,new FrameLayout.LayoutParams(-1,-1));
    panel.addView(photoArea, new LinearLayout.LayoutParams(-1, 0, 1));
    LinearLayout controls = Ui.row(this);
    controls.setGravity(Gravity.CENTER);
    int[] index = {start};
    Button previous = Ui.button(this, "‹ Previous", () -> {});
    Button next = Ui.button(this, "Next ›", () -> {});
    TextView note = Ui.text(this, "", 14, Ui.MUTED);
    TextView photoHint = Ui.text(this, "", 14, Ui.MUTED);
    note.setGravity(Gravity.CENTER);
    note.setPadding(dp(8), 0, dp(8), 0);
    Ui.ellipsis(note, 2);
    Ui.addButton(controls, previous);
    controls.addView(note, new LinearLayout.LayoutParams(0, -2, 1));
    Ui.addButton(controls, next);
    panel.addView(controls, new LinearLayout.LayoutParams(Math.min(dp(420),
        getResources().getDisplayMetrics().widthPixels - 2 * sides), -2));
    ((LinearLayout.LayoutParams) controls.getLayoutParams()).gravity = Gravity.CENTER_HORIZONTAL;
    photoHint.setGravity(Gravity.CENTER);
    photoHint.setPadding(0, dp(5), 0, 0);
    photoHint.setVisibility(View.GONE);
    panel.addView(photoHint);
    boolean motion=app.store.getBoolean("advancedEffects",false);
    PhotoTransform transform = new PhotoTransform(view);
    boolean[] fullscreen={false};
    Runnable updateHint = () -> {
      boolean show = transform.zoomed() && !fullscreen[0];
      photoHint.setVisibility(show ? View.VISIBLE : View.GONE);
      photoHint.setText(show ? Math.round(transform.scale * 100) + "%  ·  Arrows to pan  ·  OK for controls" : "");
    };
    Runnable zoomIn = () -> { transform.zoom(1.25f, motion); updateHint.run(); };
    Runnable zoomOut = () -> { transform.zoom(1f / 1.25f, motion); updateHint.run(); };
    Button smaller = Ui.button(this, narrow ? "−" : "Zoom −", zoomOut);
    smaller.setContentDescription("Zoom out");
    Ui.addButton(header, smaller);
    Button larger = Ui.button(this, narrow ? "+" : "Zoom +", zoomIn);
    larger.setContentDescription("Zoom in");
    Ui.addButton(header, larger);
    Window photoWindow = dialog.getWindow();
    int normalSystemUi = photoWindow.getDecorView().getSystemUiVisibility();
    Runnable toggleFullscreen=()->{
      fullscreen[0]=!fullscreen[0];
      int visibility=fullscreen[0]?View.GONE:View.VISIBLE;
      toolbar.setVisibility(visibility);
      controls.setVisibility(visibility);
      panel.setPadding(fullscreen[0]?0:sides,fullscreen[0]?0:dp(12),
          fullscreen[0]?0:sides,fullscreen[0]?0:dp(12));
      if (fullscreen[0]) Ui.full(photoWindow);
      else photoWindow.getDecorView().setSystemUiVisibility(normalSystemUi);
      updateHint.run();
      photoArea.requestFocus();
    };
    Button full = Ui.button(this, narrow ? "⛶" : "Fullscreen", toggleFullscreen);
    full.setContentDescription("Fullscreen");
    Ui.addButton(header, full);
    for (Button control : new Button[] {close, smaller, larger, full}) control.setNextFocusDownId(R.id.photo_area);
    previous.setNextFocusUpId(R.id.photo_area);
    next.setNextFocusUpId(R.id.photo_area);
    photoArea.setOnClickListener(tap -> { if (fullscreen[0]) toggleFullscreen.run(); });
    photoArea.addOnLayoutChangeListener((area, left, top, right, bottom, oldLeft, oldTop, oldRight, oldBottom) -> {
      if (transform.zoomed()) transform.apply(false);
    });
    if (narrow) {
      for (int i=0; i<header.getChildCount(); i++) {
        View button=header.getChildAt(i);
        LinearLayout.LayoutParams params=(LinearLayout.LayoutParams) button.getLayoutParams();
        params.width=0;
        params.weight=1;
        if (i==header.getChildCount()-1) params.rightMargin=0;
        button.setMinimumWidth(0);
      }
    }
    Runnable[] pending = {null};
    long[] lastMove = {0};
    Runnable render = () -> {
      JSONObject item = photos.get(index[0]);
      transform.reset();
      updateHint.run();
      caption.setText(title(item));
      previous.setEnabled(index[0] > 0);
      next.setEnabled(index[0] + 1 < photos.size());
      String preview=thumbnail(item);
      app.images.load(view, owner, preview, dp(640), dp(360));
      photoArea.setContentDescription(title(item));
      int number = index[0] + 1, version = ++photoVersion;
      note.setText("Opening photo…");
      if(pending[0]!=null)ui.removeCallbacks(pending[0]);
      pending[0]=() -> worker.execute(() -> {
        if (version != photoVersion || !current()) return;
        final Bitmap bitmap = item.optBoolean("preview") ? decodePhoto(item.optString("id"),version) : null;
        runOnUiThread(() -> {
          if (!current() || !dialog.isShowing() || version != photoVersion) {
            if(bitmap!=null)bitmap.recycle();
            return;
          }
          if(bitmap!=null){
            view.setTag("");view.setImageBitmap(bitmap);
            if(transform.zoomed())transform.apply(false);
            if(motion){view.setAlpha(.85f);view.animate().alpha(1f).setDuration(130).start();}
          }
          note.setText(bitmap == null && preview.isEmpty()
              ? "This device cannot preview this photo." : number + " / " + photos.size());
        });
      });
      if (lastMove[0] == 0) pending[0].run();
      else ui.postDelayed(pending[0], 145);
    };
    previous.setOnClickListener(viewClicked -> { if (index[0] > 0) { index[0]--; render.run(); } });
    next.setOnClickListener(viewClicked -> { if (index[0] + 1 < photos.size()) { index[0]++; render.run(); } });
    dialog.setOnKeyListener((window, key, event) -> {
      if(key==KeyEvent.KEYCODE_F || (fullscreen[0] && (key==KeyEvent.KEYCODE_BACK || key==KeyEvent.KEYCODE_ESCAPE))){
        if(event.getAction()==KeyEvent.ACTION_UP)toggleFullscreen.run();
        return true;
      }
      if (!photoArea.hasFocus() && !fullscreen[0]) return false;
      if (key == KeyEvent.KEYCODE_DPAD_CENTER || key == KeyEvent.KEYCODE_ENTER) {
        if (event.getAction() == KeyEvent.ACTION_UP) {
          if (fullscreen[0]) toggleFullscreen.run();
          if (transform.zoomed()) larger.requestFocus();
          else if (!fullscreen[0]) close.requestFocus();
        }
        return true;
      }
      if (transform.zoomed() && key >= KeyEvent.KEYCODE_DPAD_UP && key <= KeyEvent.KEYCODE_DPAD_RIGHT) {
        if (event.getAction() == KeyEvent.ACTION_DOWN) {
          float step = dp(event.getRepeatCount() >= 5 ? 52 : 28);
          switch (key) {
            case KeyEvent.KEYCODE_DPAD_LEFT: transform.pan(step, 0); break;
            case KeyEvent.KEYCODE_DPAD_RIGHT: transform.pan(-step, 0); break;
            case KeyEvent.KEYCODE_DPAD_UP: transform.pan(0, step); break;
            case KeyEvent.KEYCODE_DPAD_DOWN: transform.pan(0, -step); break;
          }
        }
        return true;
      }
      if(key==KeyEvent.KEYCODE_DPAD_UP || key==KeyEvent.KEYCODE_DPAD_DOWN){
        if(event.getAction()==KeyEvent.ACTION_DOWN){
          if(key==KeyEvent.KEYCODE_DPAD_UP)zoomIn.run();else zoomOut.run();
        }
        return true;
      }
      if (key != KeyEvent.KEYCODE_DPAD_LEFT && key != KeyEvent.KEYCODE_DPAD_RIGHT) return false;
      if (event.getAction() == KeyEvent.ACTION_DOWN) {
        long now=android.os.SystemClock.uptimeMillis();
        int repeat=event.getRepeatCount();
        if(repeat==0 || now-lastMove[0]>=135){
          lastMove[0]=now;
          int[] steps={1,2,4,7,10};
          int delta=steps[Math.min(steps.length-1,repeat/4)];
          int target=Math.max(0,Math.min(photos.size()-1,index[0]+(key==KeyEvent.KEYCODE_DPAD_LEFT?-delta:delta)));
          if(target!=index[0]){index[0]=target;render.run();}
        }
      }
      return true;
    });
    dialog.setOnDismissListener(value -> {
      photoVersion++;
      if(pending[0]!=null)ui.removeCallbacks(pending[0]);
      view.setTag("");view.setImageDrawable(null);photoDialog=null;
    });
    dialog.setContentView(panel);
    dialog.show();
    photoWindow.setLayout(-1, -1);
    photoArea.requestFocus();
    render.run();
  }

  private static final class PhotoTransform {
    private final ImageView image;
    private float scale = 1f, x, y;

    PhotoTransform(ImageView image) { this.image = image; }

    boolean zoomed() { return scale > 1f; }

    void reset() {
      scale = 1f;
      x = y = 0f;
      apply(false);
    }

    void zoom(float factor, boolean motion) {
      float next = Math.max(1f, Math.min(5f, scale * factor));
      if (next < 1.01f) next = 1f;
      x *= next / scale;
      y *= next / scale;
      scale = next;
      apply(motion);
    }

    void pan(float dx, float dy) {
      x += dx;
      y += dy;
      apply(false);
    }

    void apply(boolean motion) {
      Drawable drawable = image.getDrawable();
      int width = image.getWidth(), height = image.getHeight();
      float boundX = 0f, boundY = 0f;
      if (zoomed() && drawable != null && width > 0 && height > 0
          && drawable.getIntrinsicWidth() > 0 && drawable.getIntrinsicHeight() > 0) {
        float fit = Math.min((float) width / drawable.getIntrinsicWidth(), (float) height / drawable.getIntrinsicHeight());
        boundX = Math.max(0f, (drawable.getIntrinsicWidth() * fit * scale - width) / 2f);
        boundY = Math.max(0f, (drawable.getIntrinsicHeight() * fit * scale - height) / 2f);
      }
      x = Math.max(-boundX, Math.min(boundX, x));
      y = Math.max(-boundY, Math.min(boundY, y));
      image.animate().cancel();
      image.setAlpha(1f);
      if (motion) {
        image.animate().scaleX(scale).scaleY(scale).translationX(x).translationY(y).setDuration(110).start();
      } else {
        image.setScaleX(scale);
        image.setScaleY(scale);
        image.setTranslationX(x);
        image.setTranslationY(y);
      }
    }
  }

  private Bitmap decodePhoto(String id, int version) {
    java.io.File temporary=null;
    try {
      temporary=java.io.File.createTempFile("photo-", ".tmp", getCacheDir());
      HttpURLConnection connection=Api.open(owner,"/personal-file/"+id+"?view=1");
      try(InputStream input=connection.getInputStream(); java.io.FileOutputStream output=new java.io.FileOutputStream(temporary)){
        byte[] buffer=new byte[32768];
        long bytes=0;
        for(int read;(read=input.read(buffer))>=0;){
          if(version!=photoVersion || (bytes+=read)>96L*1024*1024)return null;
          output.write(buffer,0,read);
        }
      }finally{connection.disconnect();}
      if(version!=photoVersion)return null;
      BitmapFactory.Options options = new BitmapFactory.Options();
      options.inJustDecodeBounds = true;
      BitmapFactory.decodeFile(temporary.getPath(), options);
      if (options.outWidth <= 0 || options.outHeight <= 0) return null;
      options.inSampleSize = 1;
      int screenWidth=getResources().getDisplayMetrics().widthPixels;
      int screenHeight=getResources().getDisplayMetrics().heightPixels;
      double fit=Math.min(1.0, Math.min((double)screenWidth/options.outWidth,(double)screenHeight/options.outHeight));
      while (options.outWidth/options.inSampleSize/2 >= options.outWidth*fit &&
             (long)(options.outWidth/options.inSampleSize)*(options.outHeight/options.inSampleSize)>2_000_000)
        options.inSampleSize *= 2;
      options.inJustDecodeBounds = false;
      options.inPreferredConfig = Bitmap.Config.RGB_565;
      return BitmapFactory.decodeFile(temporary.getPath(),options);
    } catch (IOException | OutOfMemoryError ignored) { return null; }
    finally {if(temporary!=null)temporary.delete();}
  }

  @Override protected void onDestroy() {
    closed = true;
    cancelled = true;
    ui.removeCallbacks(pendingRefresh);
    if (photoDialog != null) photoDialog.dismiss();
    worker.shutdownNow();
    super.onDestroy();
  }

  @Override protected void onResume() {
    super.onResume();
    if (owner == null) return;
    if (!current()) finish();
    else {
      visible = true;
      refreshTries = 0;
      load();
    }
  }

  @Override protected void onPause() {
    visible = false;
    ui.removeCallbacks(pendingRefresh);
    super.onPause();
  }

  @Override public void onWindowFocusChanged(boolean focused){
    super.onWindowFocusChanged(focused);
    RemoteDebug.focus(getWindow(),focused);
  }

  @Override public boolean dispatchKeyEvent(KeyEvent event){
    return RemoteDebug.handle(this,event) || super.dispatchKeyEvent(event);
  }

  @Override public boolean onKeyDown(int key, KeyEvent event) {
    if (key == KeyEvent.KEYCODE_MENU && !busy) {
      int selected = list.getSelectedItemPosition();
      if (selected >= shownFolders.size() && selected < adapter.getCount()) itemOptions((JSONObject) adapter.getItem(selected));
      else options();
      return true;
    }
    return super.onKeyDown(key, event);
  }

  @Override public void onBackPressed() {
    if (busy && cancel.isShown()) { cancel.performClick(); return; }
    if (!folder.isEmpty()) { showFolder(".."); return; }
    super.onBackPressed();
  }

  @Override protected void onSaveInstanceState(Bundle state) {
    state.putString("folder", folder);
    state.putString("search", search);
    state.putInt("order", order);
    state.putInt("selection", list == null ? 0 : list.getSelectedItemPosition());
    super.onSaveInstanceState(state);
  }
}
