package tv.localcinema;

import android.app.*;
import android.content.*;
import android.graphics.Color;
import android.net.Uri;
import android.os.*;
import android.text.InputType;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.util.*;
import org.json.*;

public final class MainActivity extends Activity {
  private CinemaApp app;
  private int screenToken;
  private boolean resumed, connected, loading;
  private LinearLayout root;
  private View browseView, browseFocus;
  private Movie selected;
  private String section = "Home", query = "", order = "Title", genre = "";
  private String featuredId;
  private int page;
  private LinearLayout continueSlot, recentSlot;
  private ScrollView homeScroll;
  private Movie posterTarget;
  private int retry = 0, artworkChecks;
  private boolean findingServer, choosingServer;
  private TextView discoveryStatus;
  private Dialog connectionDialog;
  private String dismissedServers = "";
  private AppUpdates updates;
  private Button updateButton;
  private void showUpdateOffer() {
    if (updateButton!=null && updateButton.getWindowToken()!=null) {
      updateButton.setVisibility(updates.available()?View.VISIBLE:View.GONE);
      if(resumed && app.session!=null && selected==null && updates.reminder())updates.show();
    }
  }

  @Override public boolean dispatchKeyEvent(KeyEvent event) {
    return RemoteDebug.handle(this,event) || super.dispatchKeyEvent(event);
  }
  private final Runnable artworkRefresh = new Runnable() { public void run() {
    if(!resumed || app.session==null)return;
    boolean pending=false;for(Movie m:app.movies)if(m.raw.optBoolean("thumbnailPending"))pending=true;
    if(!pending || artworkChecks++>=8)return;
    final Api.Session owner=app.session;final int epoch=app.epoch;
    task(new Work(){public Object run() throws Exception{return Api.request(owner,"/api/library?artwork=1",null).json;}},
      new Done(){public void run(Object value) throws Exception {
        if(!app.owns(owner,epoch))return;JSONArray rows=((JSONObject)value).optJSONArray("videos");
        if(rows!=null)app.setCatalog(rows);
        if(root!=null)root.invalidate();scheduleArtwork();
      }});
  }};
  private void scheduleArtwork(){handler.removeCallbacks(artworkRefresh);handler.postDelayed(artworkRefresh,Math.min(15000,2500+artworkChecks*1500));}

  private final Handler handler = new Handler();
  private final Runnable reconnect =
      new Runnable() {
        public void run() {
          if (resumed && hasWindowFocus()) {
            if (loading) scheduleDiscovery(1500);
            else findServer(false);
          }
        }
      };

  private interface Work {
    Object run() throws Exception;
  }

  private interface Done {
    void run(Object value) throws Exception;
  }

  @Override
  public void onCreate(Bundle state) {
    super.onCreate(state);
    app = (CinemaApp) getApplication();
    updates = new AppUpdates(this, this::showUpdateOffer);
    app.forget(); // A new app launch always starts at the PIN-protected picker.
    Ui.full(this);
    connectScreen("Finding your LocalCinema server…");
  }

  @Override
  protected void onNewIntent(Intent intent) {
    super.onNewIntent(intent);
    setIntent(intent);
    if (Intent.ACTION_MAIN.equals(intent.getAction())) {
      app.forget();
      browseView = null;
      browseFocus = null;
      selected = null;
      section = "Home";
      loading = false;
      if (connected) profiles();
      else findServer(false);
    }
  }

  @Override
  protected void onResume() {
    super.onResume();
    resumed = true;
    updates.resumed();
    handler.post(this::showUpdateOffer);
    Ui.full(this);
    if (connected && app.session != null && !loading) refresh(false);
    else if (!connected) scheduleDiscovery(0);
    scheduleArtwork();
  }

  @Override
  protected void onPause() {
    resumed = false;
    RemoteDebug.hidePointer();
    updates.paused();
    handler.removeCallbacks(reconnect);
    handler.removeCallbacks(artworkRefresh);
    super.onPause();
  }

  private void releaseArtwork(View view) {
    if (view instanceof ArtView) ((ArtView) view).releaseBitmap();
    if (view instanceof ViewGroup) {
      ViewGroup group = (ViewGroup) view;
      for (int i = 0; i < group.getChildCount(); i++) releaseArtwork(group.getChildAt(i));
    }
  }

  @Override
  protected void onStop() {
    super.onStop();
    app.images.cancel();
    if (root != null) releaseArtwork(root);
    if (browseView != null && browseView != root) releaseArtwork(browseView);
    app.images.clearMemory();
  }

  @Override
  protected void onDestroy() {
    updates.close();
    screenToken++;
    handler.removeCallbacksAndMessages(null);
    super.onDestroy();
  }

  @Override
  public void onWindowFocusChanged(boolean focus) {
    super.onWindowFocusChanged(focus);
    RemoteDebug.focus(getWindow(),focus);
    if (focus) {
      Ui.full(this);
      if (!connected && !findingServer) scheduleDiscovery(0);
    }
  }

  private void task(final Work work, final Done done) {
    final int token = screenToken, epoch = app.epoch;
    app.network.execute(
        new Runnable() {
          public void run() {
            try {
              final Object result = work.run();
              app.ui.post(
                  new Runnable() {
                    public void run() {
                      if (isFinishing() || token != screenToken || epoch != app.epoch) {
                        loading = false;
                        return;
                      }
                      try {
                        done.run(result);
                      } catch (Exception e) {
                        message("The server returned incomplete information. Please retry.");
                      }
                    }
                  });
            } catch (final Exception e) {
              app.ui.post(
                  new Runnable() {
                    public void run() {
                      if (isFinishing() || token != screenToken || epoch != app.epoch) {
                        loading = false;
                        return;
                      }
                      loading = false;
                      if (app.session != null
                          && e instanceof Api.Failure
                          && (((Api.Failure) e).status == 401 || ((Api.Failure) e).status == 409)) {
                        app.forget();
                        profiles();
                      } else {
                        message(Api.message(e));
                      }
                    }
                  });
            }
          }
        });
  }

  private LinearLayout newScreen() {
    screenToken++;
    root = Ui.column(this);
    root.setBackgroundColor(Ui.BG);
    root.setPadding(dp(28), dp(16), dp(28), dp(16));
    setContentView(root);
    return root;
  }

  private int dp(float d) {
    return Ui.dp(this, d);
  }

  private void message(String text) {
    new CinemaDialog.Builder(this)
        .setTitle("LocalCinema")
        .setMessage(text)
        .setPositiveButton("OK", null)
        .setNeutralButton(
            "Reconnect",
            new DialogInterface.OnClickListener() {
              public void onClick(DialogInterface d, int w) {
                connected = false;
                findServer(true);
              }
            })
        .show();
  }

  private void connectScreen(String status) {
    newScreen();
    root.setGravity(Gravity.CENTER);
    TextView brand = Ui.heading(this, "LOCALCINEMA");
    brand.setTextColor(Ui.RED);
    brand.setTextSize(30);
    root.addView(brand);
    discoveryStatus = Ui.label(this, status, 19);
    root.addView(discoveryStatus);
    LinearLayout buttons = Ui.row(this);
    buttons.setPadding(0, dp(24), 0, 0);
    root.addView(buttons);
    Ui.addButton(
        buttons,
        Ui.button(
            this,
            "Find server",
            new Runnable() {
              public void run() {
                findServer(true);
              }
            }));
    Ui.addButton(
        buttons,
        Ui.button(
            this,
            "Enter address",
            new Runnable() {
              public void run() {
                manual();
              }
            }));
    buttons.getChildAt(0).requestFocus();
  }

  private void scheduleDiscovery(long delay) {
    handler.removeCallbacks(reconnect);
    if (resumed && !connected && !isFinishing()) handler.postDelayed(reconnect, delay);
  }

  private void findServer(boolean reset) {
    if (connected || loading || findingServer || connectionDialog != null || isFinishing()) return;
    handler.removeCallbacks(reconnect);
    findingServer = true;
    if (reset) {
      retry = 0;
      dismissedServers = "";
    }
    if (discoveryStatus == null || discoveryStatus.getParent() != root)
      connectScreen("Looking for LocalCinema on your network…");
    else if (reset) discoveryStatus.setText("Looking for LocalCinema on your network…");
    final int token = screenToken;
    final String lastUrl = choosingServer ? "" : app.store.getString("lastUrl", "");
    final String lastId = choosingServer ? "" : app.store.getString("lastServer", "");
    app.network.execute(
        new Runnable() {
          public void run() {
            List<Discovery.Server> found;
            try {
              found = Discovery.find(lastUrl, lastId);
            } catch (Exception e) {
              found = Collections.emptyList();
            }
            final List<Discovery.Server> result = found;
            app.ui.post(
                new Runnable() {
                  public void run() {
                    findingServer = false;
                    if (isFinishing() || token != screenToken || connectionDialog != null || loading
                        || connected || !resumed || !hasWindowFocus()) return;
                    if (result.size() == 1 && !choosingServer) useServer(result.get(0));
                    else if (!result.isEmpty()) {
                      String[] labels = new String[result.size()];
                      List<String> identities = new ArrayList<>();
                      for (int i = 0; i < labels.length; i++) {
                        Discovery.Server server = result.get(i);
                        labels[i] = server.name + "  ·  " + server.url;
                        identities.add(server.id);
                      }
                      Collections.sort(identities);
                      String currentServers = android.text.TextUtils.join(",", identities);
                      if (currentServers.equals(dismissedServers)) {
                        scheduleDiscovery(20000);
                        return;
                      }
                      connectionDialog = new CinemaDialog.Builder(MainActivity.this)
                          .setTitle("Choose your server")
                          .setItems(
                              labels,
                              new DialogInterface.OnClickListener() {
                                public void onClick(DialogInterface d, int i) {
                                  useServer(result.get(i));
                                }
                              })
                          .show();
                      connectionDialog.setOnDismissListener(d -> {
                        connectionDialog = null;
                        dismissedServers = currentServers;
                        if (!connected) discoveryStatus.setText("Servers found. Select Find server to choose one.");
                        scheduleDiscovery(20000);
                      });
                    } else {
                      dismissedServers = "";
                      discoveryStatus.setText("Waiting for a server. Start LocalCinema Server on your PC.");
                      scheduleDiscovery(Math.min(30000, 3000L << Math.min(retry++, 4)));
                    }
                  }
                });
          }
        });
  }

  private View keyboardPanel(EditText editor) {
    LinearLayout panel = Ui.column(this);
    panel.setPadding(dp(16), dp(8), dp(16), dp(8));
    panel.addView(editor);
    TvKeyboard.add(panel, editor);
    return panel;
  }

  private void manual() {
    handler.removeCallbacks(reconnect);
    final EditText input = new EditText(this);
    input.setSingleLine(true);
    input.setText(app.store.getString("lastUrl", ""));
    input.setHint("192.168.1.10:8000");
    input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
    connectionDialog = new CinemaDialog.Builder(this)
        .setTitle("Server address")
        .setView(keyboardPanel(input))
        .setPositiveButton(
            "Connect",
            new DialogInterface.OnClickListener() {
              public void onClick(DialogInterface d, int w) {
                handler.removeCallbacks(reconnect);
                loading = true;
                task(
                    new Work() {
                      public Object run() throws Exception {
                        return Discovery.verify(input.getText().toString());
                      }
                    },
                    new Done() {
                      public void run(Object o) {
                        useServer((Discovery.Server) o);
                      }
                    });
              }
            })
        .setNegativeButton("Cancel", null)
        .show();
    connectionDialog.setOnDismissListener(d -> {
      connectionDialog = null;
      if (!loading) scheduleDiscovery(1500);
    });
  }

  private void useServer(Discovery.Server s) {
    handler.removeCallbacks(reconnect);
    loading = false;
    choosingServer = false;
    app.connect(s);
    connected = true;
    retry = 0;
    if (app.session == null) profiles();
    else refresh(true);
  }

  private void profiles() {
    newScreen();
    root.setGravity(Gravity.CENTER);
    root.addView(Ui.heading(this, "Who's watching?"));
    final LinearLayout list = Ui.row(this);
    list.setGravity(Gravity.CENTER);
    HorizontalScrollView profileScroll = new HorizontalScrollView(this);
    profileScroll.setFillViewport(true);
    profileScroll.addView(list);
    root.addView(profileScroll, new LinearLayout.LayoutParams(-1, dp(165)));
    final Api.Session guest = app.guest();
    task(
        new Work() {
          public Object run() throws Exception {
            return Api.request(guest, "/api/profiles", null).json;
          }
        },
        new Done() {
          public void run(Object o) {
            JSONArray profiles = ((JSONObject) o).optJSONArray("profiles");
            if (profiles != null)
              for (int i = 0; i < profiles.length(); i++) {
                final JSONObject p = profiles.optJSONObject(i);
                if (p == null) continue;
                LinearLayout card = Ui.column(MainActivity.this);
                card.setGravity(Gravity.CENTER);
                card.setPadding(dp(14), dp(14), dp(14), dp(14));
                Ui.focusable(card);
                int image =
                    getResources()
                        .getIdentifier(
                            "avatar_" + p.optString("avatar", "fox"), "drawable", getPackageName());
                ImageView avatar = new ImageView(MainActivity.this);
                if (image != 0) avatar.setImageResource(image);
                card.addView(avatar, new LinearLayout.LayoutParams(dp(80), dp(80)));
                card.addView(Ui.label(MainActivity.this, p.optString("name"), 18));
                card.setContentDescription(p.optString("name"));
                card.setOnClickListener(
                    new View.OnClickListener() {
                      public void onClick(View v) {
                        unlockProfile(p);
                      }
                    });
                LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(dp(132), dp(142));
                lp.setMargins(dp(5), 0, dp(5), 0);
                list.addView(card, lp);
              }
            if (profiles == null || profiles.length() == 0)
              root.addView(
                  Ui.button(
                      MainActivity.this,
                      "Create first profile",
                      new Runnable() {
                        public void run() {
                          profileForm(null, true, false);
                        }
                      }));
            else if (list.getChildCount() > 0) list.getChildAt(0).requestFocus();
            root.addView(
                Ui.button(
                    MainActivity.this,
                    "Change server",
                    new Runnable() {
                      public void run() {
                        connected = false;
                        choosingServer = true;
                        connectScreen("Connect to your LocalCinema server");
                        scheduleDiscovery(0);
                      }
                    }));
          }
        });
  }

  private void unlockProfile(final JSONObject profile) {
    new PinDialog(
            this,
            profile,
            new PinDialog.Listener() {
              public void unlock(final PinDialog dialog, final String pin) {
                final Api.Session guest = app.guest();
                final int token = screenToken, generation = app.epoch;
                app.network.execute(
                    new Runnable() {
                      public void run() {
                        try {
                          final Api.Result result =
                              Api.request(
                                  guest,
                                  "/api/profile/login",
                                  Api.object("id", profile.optString("id"), "pin", pin));
                          app.ui.post(
                              new Runnable() {
                                public void run() {
                                  if (!dialog.isShowing()
                                      || isFinishing()
                                      || token != screenToken
                                      || generation != app.epoch) return;
                                  if (result.cookie == null) {
                                    dialog.failed("Please try again.");
                                    return;
                                  }
                                  dialog.dismiss();
                                  app.signIn(
                                      new Api.Session(
                                          app.serverUrl,
                                          app.serverId,
                                          result.cookie,
                                          result.json.optString("id"),
                                          result.json.optString("name")));
                                  section = "Home";
                                  page = 0;
                                  query = "";
                                  genre = "";
                                  selected = null;
                                  browseView = null;
                                  refresh(true);
                                }
                              });
                        } catch (final Exception error) {
                          app.ui.post(
                              new Runnable() {
                                public void run() {
                                  if (dialog.isShowing()
                                      && token == screenToken
                                      && generation == app.epoch)
                                    dialog.failed(
                                        error instanceof Api.Failure
                                                && ((Api.Failure) error).status == 401
                                            ? "Incorrect PIN. Try again."
                                            : Api.message(error),
                                        error instanceof Api.Failure && ((Api.Failure)error).status==401);
                                }
                              });
                        }
                      }
                    });
              }
            })
        .show();
  }

  private void profileForm(final JSONObject profile, final boolean create, final boolean add) {
    final LinearLayout form = Ui.column(this);
    form.setPadding(dp(18), dp(8), dp(18), 0);
    final EditText name = new EditText(this);
    name.setSingleLine(true);
    name.setHint("Profile name");
    if (create) form.addView(name);
    final EditText pin = new EditText(this);
    pin.setHint("PIN (4–12 digits)");
    pin.setSingleLine(true);
    pin.setInputType(InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_VARIATION_PASSWORD);
    form.addView(pin);
    final String[] avatars = {"fox", "panda", "cat", "owl", "tiger", "frog", "bear", "rabbit"};
    final Spinner avatar = new Spinner(this);
    avatar.setAdapter(
        new ArrayAdapter<String>(this, android.R.layout.simple_spinner_dropdown_item, avatars));
    String existing = profile == null ? "fox" : profile.optString("avatar", "fox");
    for (int i = 0; i < avatars.length; i++)
      if (avatars[i].equals(existing)) avatar.setSelection(i);
    form.addView(Ui.text(this, "Profile avatar", 14, Ui.MUTED));
    form.addView(avatar);
    if (create) TvKeyboard.add(form, name, pin);
    else TvKeyboard.add(form, pin);
    new CinemaDialog.Builder(this)
        .setTitle(create ? "Create profile" : profile.optString("name"))
        .setView(form)
        .setPositiveButton(
            create ? "Create" : "Continue",
            new DialogInterface.OnClickListener() {
              public void onClick(DialogInterface d, int w) {
                final Api.Session owner = add && app.session != null ? app.session : app.guest();
                final JSONObject body =
                    Api.object(
                        "pin",
                        pin.getText().toString(),
                        "avatar",
                        avatars[avatar.getSelectedItemPosition()]);
                try {
                  if (create) body.put("name", name.getText().toString());
                  else body.put("id", profile.optString("id"));
                } catch (JSONException ignored) {
                }
                final String endpoint =
                    create
                        ? (add ? "/api/profile/create" : "/api/profile/setup")
                        : "/api/profile/login";
                task(
                    new Work() {
                      public Object run() throws Exception {
                        return Api.request(owner, endpoint, body);
                      }
                    },
                    new Done() {
                      public void run(Object value) {
                        Api.Result result = (Api.Result) value;
                        if (result.cookie == null) {
                          message("The server did not provide a session. Please retry.");
                          return;
                        }
                        app.signIn(
                            new Api.Session(
                                app.serverUrl,
                                app.serverId,
                                result.cookie,
                                result.json.optString("id"),
                                result.json.optString("name")));
                        section = "Home";
                        page = 0;
                        selected = null;
                        browseView = null;
                        refresh(true);
                      }
                    });
              }
            })
        .setNegativeButton("Cancel", null)
        .show();
  }

  private void refresh(final boolean library) {
    if (loading || app.session == null) return;
    loading = true;
    final Api.Session owner = app.session;
    final int epoch = app.epoch;
    task(
        new Work() {
          public Object run() throws Exception {
            app.flush(owner);
            JSONObject prefs = Api.request(owner, "/api/preferences", null).json;
            if (!owner.profileId.equals(prefs.optString("profileId")))
              throw new Api.Failure(409, "Profile changed.");
            JSONObject catalog =
                library || app.movies.isEmpty()
                    ? Api.request(owner, "/api/library", null).json
                    : null;
            return new Object[] {prefs, catalog};
          }
        },
        new Done() {
          public void run(Object result) {
            loading = false;
            if (!app.owns(owner, epoch)) return;
            Object[] values = (Object[]) result;
            app.preferences = (JSONObject) values[0];
            if (values[1] != null) {
              artworkChecks=0; scheduleArtwork();
              app.setCatalog(((JSONObject) values[1]).optJSONArray("videos"));
            }
            if (selected != null) {
              Movie item = app.movie(selected.id);
              if (item != null) {
                details(item, false);
                return;
              }
            }
            if (browseView != null && !library) {
              setContentView(browseView);
              root = (LinearLayout) browseView;
              updateProgress(root);
              if (section.equals("Home")) refreshHomeRows();
              if (browseFocus != null) browseFocus.requestFocus();
            } else browse();
          }
        });
  }

  private void nav() {
    LinearLayout bar = Ui.row(this);
    TextView brand = Ui.heading(this, "LOCALCINEMA");
    brand.setTextColor(Ui.RED);
    brand.setTextSize(20);
    Ui.ellipsis(brand, 1);
    bar.addView(brand, new LinearLayout.LayoutParams(0, dp(52), 1));
    for (final String tab : new String[] {"Home", "Movies", "Series", "Personal Media", "Search"})
      Ui.addButton(
          bar,
          Ui.button(
              this,
              tab,
              new Runnable() {
                public void run() {
                  if (tab.equals("Personal Media")) {
                    startActivity(new Intent(MainActivity.this, PersonalActivity.class));
                    return;
                  }
                  if (tab.equals("Search")) {
                    search();
                    return;
                  }
                  section = tab;
                  page = 0;
                  query = "";
                  genre = "";
                  selected = null;
                  browse();
                }
              }));
    Ui.addButton(
        bar,
        Ui.button(
            this,
            "Settings",
            new Runnable() {
              public void run() {
                settings();
              }
            }));
    for (int at = 1; at < bar.getChildCount(); at++) {
      View control = bar.getChildAt(at);
      Ui.quiet(
          control,
          control instanceof TextView && ((TextView) control).getText().toString().equals(section));
    }
    root.addView(bar);
    updateButton=Ui.button(this,"Update available",() -> updates.show());
    updateButton.setVisibility(updates.available()?View.VISIBLE:View.GONE);
    root.addView(updateButton,new LinearLayout.LayoutParams(-2,-2));
    handler.post(this::showUpdateOffer);
  }

  private List<Movie> list(String type) {
    ArrayList<Movie> items = new ArrayList<Movie>();
    String needle = query.toLowerCase(Locale.ROOT);
    for (Movie m : app.movies) {
      if (type.equals("Movies") && m.series()) continue;
      if (type.equals("Series") && !m.series()) continue;
      if (type.equals("Continue watching") && app.progress(m.id) <= 0) continue;
      if (type.equals("Recently watched") && !Api.obj(app.preferences, "recent").has(m.id))
        continue;
      if (!needle.isEmpty()
          && !((m.title + " " + m.path + " " + m.genres())
              .toLowerCase(Locale.ROOT)
              .contains(needle))) continue;
      if (!genre.isEmpty() && !m.genres().contains(genre)) continue;
      items.add(m);
    }
    final String sort =
        type.equals("Continue watching") || type.equals("Recently watched") ? "Recent" : order;
    Collections.sort(
        items,
        new Comparator<Movie>() {
          public int compare(Movie a, Movie b) {
            if (sort.equals("Recent"))
              return compareNumbers(
                  Api.obj(app.preferences, "recent").optDouble(b.id),
                  Api.obj(app.preferences, "recent").optDouble(a.id));
            if (sort.equals("Newest"))
              return compareNumbers(b.raw.optDouble("modified"), a.raw.optDouble("modified"));
            if (sort.equals("Top rated"))
              return compareNumbers(b.meta.optDouble("rating", 0), a.meta.optDouble("rating", 0));
            int rank = compareNumbers(a.raw.optDouble("sequence", Double.MAX_VALUE),
                b.raw.optDouble("sequence", Double.MAX_VALUE));
            if (rank != 0) return rank;
            return a.title.compareToIgnoreCase(b.title);
          }
        });
    return items;
  }

  private static int compareNumbers(double a, double b) {
    return a < b ? -1 : a > b ? 1 : 0;
  }

  private void browse() {
    if (app.session == null) {
      profiles();
      return;
    }
    selected = null;
    browseFocus = null;
    newScreen();
    root.setPadding(dp(32), dp(10), dp(32), dp(12));
    nav();
    browseView = root;
    if (section.equals("Home")) home();
    else catalog();
  }

  private void home() {
    ScrollView scroll = new ScrollView(this);
    homeScroll = scroll;
    scroll.setFillViewport(true);
    LinearLayout content = Ui.column(this);
    scroll.addView(content);
    root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
    if (app.movies.isEmpty()) {
      content.addView(Ui.heading(this, "Your library is empty"));
      content.addView(
          Ui.text(this, "Add videos to your PC's media folder, then refresh.", 18, Ui.MUTED));
      return;
    }
    ArrayList<Movie> featured = new ArrayList<Movie>();
    for (Movie m : app.movies) if (m.raw.optBoolean("hasBackdrop")) featured.add(m);
    if (featured.isEmpty()) featured.addAll(app.movies);
    Movie previous = app.movie(featuredId);
    final Movie m = previous != null ? previous : featured.get(new Random().nextInt(featured.size()));
    featuredId = m.id;
    FrameLayout hero = new FrameLayout(this);
    hero.setBackgroundDrawable(Ui.shape(Ui.PANEL, 0));
    ArtView backdrop = new ArtView(this, app, app.session, m.artwork(true), 960, 540);
    backdrop.forMovie(m,true);
    backdrop.setScaleType(ImageView.ScaleType.CENTER_CROP);
    final FrameLayout.LayoutParams art = new FrameLayout.LayoutParams(-1, -1);
    art.leftMargin = 0;
    hero.addView(backdrop, art);
    View shade = new View(this);
    shade.setBackgroundDrawable(new android.graphics.drawable.GradientDrawable(
        android.graphics.drawable.GradientDrawable.Orientation.LEFT_RIGHT,
        new int[] {0xff101114, 0xe6101114, 0x66101114, 0x00101114}));
    hero.addView(shade, new FrameLayout.LayoutParams(-1, -1));
    LinearLayout copy = Ui.column(this);
    copy.setPadding(dp(26), dp(12), dp(12), dp(12));
    copy.setGravity(Gravity.CENTER_VERTICAL);
    TextView title = Ui.heading(this, m.title);
    title.setTextSize(36);
    Ui.ellipsis(title, 2);
    copy.addView(title);
    copy.addView(Ui.text(this, m.info(), 14, Ui.MUTED));
    TextView synopsis = Ui.label(this, m.meta.optString("overview"), 16);
    Ui.ellipsis(synopsis, 3);
    if (synopsis.length() == 0) synopsis.setVisibility(View.GONE);
    synopsis.setPadding(0, dp(8), 0, dp(12));
    synopsis.setMaxWidth(dp(680));
    copy.addView(synopsis);
    LinearLayout actions = Ui.row(this);
    Ui.addButton(
        actions,
        Ui.primary(Ui.button(
            this,
            app.progress(m.id) > 0 ? "Resume" : "Play",
            new Runnable() {
              public void run() {
                play(m, false);
              }
            })));
    Ui.addButton(
        actions,
        Ui.button(
            this,
            "More info",
            new Runnable() {
              public void run() {
                details(m, true);
              }
            }));
    copy.addView(actions);
    final FrameLayout.LayoutParams cp = new FrameLayout.LayoutParams(dp(440), -1, Gravity.LEFT);
    hero.addView(copy, cp);
    content.addView(hero, new LinearLayout.LayoutParams(-1, dp(300)));
    hero.addOnLayoutChangeListener(
        new View.OnLayoutChangeListener() {
          public void onLayoutChange(
              View v, int l, int t, int r, int b, int ol, int ot, int or, int ob) {
            if (r - l == or - ol) return;
            int width = r - l, copyWidth = Math.min(width, Math.max(dp(310), (int) (width * .49)));
            cp.width = copyWidth;
            art.leftMargin = 0;
            art.width = width;
            copy.setLayoutParams(cp);
            backdrop.setLayoutParams(art);
            ViewGroup.LayoutParams bounds = hero.getLayoutParams();
            bounds.height = Math.min(Math.round(width * 9f / 16),
                Math.max(dp(230), Math.round(root.getHeight() * .62f)));
            hero.setLayoutParams(bounds);
          }
        });
    continueSlot = Ui.column(this);
    recentSlot = Ui.column(this);
    content.addView(continueSlot);
    content.addView(recentSlot);
    refreshHomeRows();
    contentRow(recentSlot, "All Movies", new ArrayList<Movie>(app.movies), false);
    if (app.movies.size() > 1) {
      ArrayList<Movie> rated = new ArrayList<Movie>();
      for (Movie item : app.movies) if (item.meta.optDouble("rating", 0) > 0) rated.add(item);
      Collections.sort(
          rated,
          new Comparator<Movie>() {
            public int compare(Movie a, Movie b) {
              return compareNumbers(b.meta.optDouble("rating", 0), a.meta.optDouble("rating", 0));
            }
          });
      contentRow(content, "Top rated", rated, false);
    }
    actions.getChildAt(0).requestFocus();
  }

  private void refreshHomeRows() {
    if (continueSlot == null || recentSlot == null) return;
    final int y = homeScroll == null ? 0 : homeScroll.getScrollY();
    View focused = browseFocus;
    boolean wasInContinue = focused != null && focused.getTag() instanceof String
        && continueSlot.findViewWithTag(focused.getTag()) == focused;
    View oldRow = continueSlot.getChildAt(1);
    int x = oldRow == null ? 0 : oldRow.getScrollX();
    continueSlot.removeAllViews();
    contentRow(continueSlot, "Continue watching", list("Continue watching"), true);
    if (wasInContinue) {
      browseFocus = continueSlot.findViewWithTag(focused.getTag());
      if (browseFocus == null)
        browseFocus = recentSlot.findViewWithTag(focused.getTag());
      if (browseFocus == null) {
        HorizontalScrollView titles = (HorizontalScrollView) recentSlot.getChildAt(1);
        if (titles != null) browseFocus = ((LinearLayout) titles.getChildAt(0)).getChildAt(0);
      }
    }
    View newRow = continueSlot.getChildAt(1);
    if (!wasInContinue && newRow != null && x > 0)
      newRow.post(new Runnable() {
        public void run() { newRow.scrollTo(x, 0); }
      });
    if (!wasInContinue && homeScroll != null)
      homeScroll.post(
          new Runnable() {
            public void run() {
              homeScroll.scrollTo(0, y);
            }
          });
  }

  private void contentRow(
      LinearLayout container, final String title, List<Movie> movies, boolean landscape) {
    if (movies.isEmpty()) return;
    container.addView(Ui.heading(this, title));
    HorizontalScrollView scroll = new HorizontalScrollView(this);
    scroll.setHorizontalScrollBarEnabled(false);
    LinearLayout row = Ui.row(this);
    row.setGravity(Gravity.TOP);
    scroll.addView(row);
    for (int i = 0; i < Math.min(8, movies.size()); i++) {
      LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(dp(landscape ? 218 : 140), -2);
      lp.setMargins(0, dp(3), dp(12), dp(12));
      row.addView(card(movies.get(i), landscape), lp);
    }
    if (movies.size() > 8)
      row.addView(
          Ui.button(
              this,
              "See all",
              new Runnable() {
                public void run() {
                  section = title;
                  page = 0;
                  if (title.equals("Top rated")) order = "Top rated";
                  browse();
                }
              }));
    container.addView(scroll);
  }

  private View card(final Movie movie, boolean landscape) {
    MovieCard card = new MovieCard(this, app, landscape);
    card.bind(movie);
    card.setTag(movie.id);
    card.setOnClickListener(new View.OnClickListener() {
      public void onClick(View view) { details(movie, true); }
    });
    return card;
  }

  private void updateProgress(View view) {
    if (view instanceof ProgressBar && view.getTag() instanceof String) {
      String id = (String) view.getTag();
      double duration = app.duration(id);
      ((ProgressBar) view)
          .setProgress(duration > 0 ? (int) Math.min(1000, app.progress(id) / duration * 1000) : 0);
    }
    if (view instanceof ViewGroup) {
      ViewGroup group = (ViewGroup) view;
      for (int i = 0; i < group.getChildCount(); i++) updateProgress(group.getChildAt(i));
    }
  }

  private void catalog() {
    LinearLayout tools = Ui.row(this);
    tools.addView(
        Ui.heading(this, section + (genre.isEmpty() ? "" : " · " + genre)),
        new LinearLayout.LayoutParams(0, -2, 1));
    Ui.addButton(
        tools,
        Ui.button(
            this,
            "Sort: " + order,
            new Runnable() {
              public void run() {
                final String[] sorts = {"Title", "Newest", "Top rated"};
                new CinemaDialog.Builder(MainActivity.this)
                    .setTitle("Sort titles")
                    .setItems(
                        sorts,
                        new DialogInterface.OnClickListener() {
                          public void onClick(DialogInterface d, int which) {
                            order = sorts[which];
                            page = 0;
                            browse();
                          }
                        })
                    .show();
              }
            }));
    Ui.addButton(
        tools,
        Ui.button(
            this,
            "Genres",
            new Runnable() {
              public void run() {
                TreeSet<String> genres = new TreeSet<String>();
                for (Movie m : app.movies) {
                  JSONArray a = m.meta.optJSONArray("genres");
                  if (a != null) for (int i = 0; i < a.length(); i++) genres.add(a.optString(i));
                }
                ArrayList<String> options = new ArrayList<String>();
                options.add("All genres");
                options.addAll(genres);
                final String[] names = options.toArray(new String[0]);
                new CinemaDialog.Builder(MainActivity.this)
                    .setTitle("Genres")
                    .setItems(
                        names,
                        new DialogInterface.OnClickListener() {
                          public void onClick(DialogInterface d, int index) {
                            genre = index == 0 ? "" : names[index];
                            page = 0;
                            browse();
                          }
                        })
                    .show();
              }
            }));
    root.addView(tools);
    final List<Movie> items = list(section);
    page = Math.min(page, Math.max(0, (items.size() - 1) / 48));
    final int start = page * 48;
    final int count = Math.min(48, items.size() - start);
    final boolean landscape =
        section.equals("Continue watching") || section.equals("Recently watched");
    GridView grid = new GridView(this);
    grid.setNumColumns(GridView.AUTO_FIT);
    grid.setColumnWidth(dp(landscape ? 224 : 146));
    grid.setHorizontalSpacing(dp(12));
    grid.setVerticalSpacing(dp(14));
    grid.setStretchMode(GridView.STRETCH_COLUMN_WIDTH);
    grid.setAdapter(
        new BaseAdapter() {
          public int getCount() {
            return count;
          }

          public Object getItem(int p) {
            return items.get(start + p);
          }

          public long getItemId(int p) {
            return p;
          }

          public View getView(int p, View old, ViewGroup parent) {
            MovieCard v =
                old instanceof MovieCard
                    ? (MovieCard) old
                    : new MovieCard(MainActivity.this, app, landscape);
            v.bind(items.get(start + p));
            v.setFocusable(false);
            v.setClickable(false);
            return v;
          }
        });
    grid.setOnItemClickListener(
        new AdapterView.OnItemClickListener() {
          public void onItemClick(AdapterView<?> p, View v, int at, long id) {
            details(items.get(start + at), true);
          }
        });
    grid.setSelector(Ui.shape(0x00ffffff, Ui.FOCUS));
    grid.setDrawSelectorOnTop(true);
    root.addView(grid, new LinearLayout.LayoutParams(-1, 0, 1));
    if (items.isEmpty()) {
      grid.setVisibility(View.GONE);
      root.addView(Ui.text(this, query.isEmpty() ? "No titles found." : "No matches for “" + query + "”.", 18, Ui.MUTED));
      tools.getChildAt(1).requestFocus();
      return;
    }
    LinearLayout pages = Ui.row(this);
    if (page > 0)
      Ui.addButton(
          pages,
          Ui.button(
              this,
              "Previous",
              new Runnable() {
                public void run() {
                  page--;
                  browse();
                }
              }));
    pages.addView(
        Ui.text(
            this,
            (items.isEmpty() ? 0 : start + 1) + "–" + (start + count) + " of " + items.size(),
            14,
            Ui.MUTED));
    if (start + count < items.size())
      Ui.addButton(
          pages,
          Ui.button(
              this,
              "Next",
              new Runnable() {
                public void run() {
                  page++;
                  browse();
                }
              }));
    root.addView(pages);
    grid.requestFocus();
  }

  private void search() {
    final EditText field = new EditText(this);
    field.setSingleLine(true);
    field.setText(query);
    field.setHint("Title, genre or folder");
    LinearLayout keyboardPanel = Ui.column(this);
    keyboardPanel.addView(field);
    TvKeyboard.add(keyboardPanel, field);
    new CinemaDialog.Builder(this)
        .setTitle("Search your library")
        .setView(keyboardPanel)
        .setPositiveButton(
            "Search",
            new DialogInterface.OnClickListener() {
              public void onClick(DialogInterface d, int w) {
                query = field.getText().toString().trim();
                section = "Search";
                genre = "";
                page = 0;
                browse();
              }
            })
        .setNegativeButton("Cancel", null)
        .show();
  }

  private void details(final Movie m, boolean remember) {
    if (remember) {
      browseFocus = getCurrentFocus();
      browseView = root;
    }
    selected = m;
    newScreen();
    LinearLayout top = Ui.row(this);
    Ui.addButton(
        top,
        Ui.button(
            this,
            "‹ Back",
            new Runnable() {
              public void run() {
                backToBrowse();
              }
            }));
    top.addView(Ui.text(this, "Movie details", 16, Ui.MUTED));
    root.addView(top);
    ScrollView scroll = new ScrollView(this);
    LinearLayout content = Ui.column(this);
    scroll.addView(content);
    root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
    LinearLayout header = Ui.row(this);
    header.setGravity(Gravity.TOP);
    ArtView art = new ArtView(this, app, app.session, m.artwork(false), 360, 540);
    art.forMovie(m,false);
    header.addView(art, new LinearLayout.LayoutParams(dp(200), dp(300)));
    LinearLayout copy = Ui.column(this);
    copy.setPadding(dp(24), 0, 0, 0);
    header.addView(copy, new LinearLayout.LayoutParams(0, -2, 1));
    TextView detailTitle = Ui.heading(this, m.title);
    detailTitle.setTextSize(32);
    copy.addView(detailTitle);
    copy.addView(Ui.text(this, m.info(), 16, Ui.MUTED));
    copy.addView(Ui.text(this, m.genres(), 15, Ui.MUTED));
    TextView synopsis =
        Ui.label(
            this, m.meta.optString("overview", "Movie information has not been matched yet."), 17);
    synopsis.setPadding(0, dp(12), 0, dp(16));
    synopsis.setMaxWidth(dp(680));
    copy.addView(synopsis);
    LinearLayout actions = Ui.row(this);
    Ui.addButton(
        actions,
        Ui.primary(Ui.button(
            this,
            app.progress(m.id) > 0 ? "Resume · " + Movie.time(app.progress(m.id)) : "Play",
            new Runnable() {
              public void run() {
                play(m, false);
              }
            })));
    if (app.progress(m.id) > 0)
      Ui.addButton(
          actions,
          Ui.button(
              this,
              "Start over",
              new Runnable() {
                public void run() {
                  play(m, true);
                }
              }));
    Ui.addButton(
        actions,
        Ui.button(
            this,
            "Options",
            new Runnable() {
              public void run() {
                movieOptions(m);
              }
            }));
    copy.addView(actions);
    content.addView(header);
    String director = m.meta.optString("director");
    if (!director.isEmpty())
      content.addView(Ui.text(this, "Director  ·  " + director, 16, Ui.MUTED));
    JSONArray cast = m.meta.optJSONArray("cast");
    if (cast != null && cast.length() > 0) {
      content.addView(Ui.heading(this, "Cast"));
      LinearLayout castRow = null;
      for (int i = 0; i < cast.length(); i++) {
        JSONObject person = cast.optJSONObject(i);
        if (person == null) continue;
        if (castRow == null || castRow.getChildCount() == 3) {
          castRow = Ui.row(this);
          castRow.setGravity(Gravity.TOP);
          content.addView(castRow);
        }
        LinearLayout cell = Ui.column(this);
        cell.setPadding(0, dp(7), dp(18), dp(14));
        cell.addView(Ui.label(this, person.optString("name"), 18));
        cell.addView(Ui.text(this, person.optString("character"), 14, Ui.MUTED));
        castRow.addView(cell, new LinearLayout.LayoutParams(0, -2, 1));
      }
    }
    LinearLayout links = Ui.row(this);
    final String trailer = Api.obj(m.meta, "trailer").optString("key");
    if (!trailer.isEmpty())
      Ui.addButton(
          links,
          Ui.button(
              this,
              "Watch trailer ↗",
              new Runnable() {
                public void run() {
                  external("https://www.youtube.com/watch?v=" + Uri.encode(trailer));
                }
              }));
    final String imdb = m.meta.optString("imdbId", "");
    if (imdb.matches("tt[0-9]+"))
      Ui.addButton(
          links,
          Ui.button(
              this,
              "IMDb ↗",
              new Runnable() {
                public void run() {
                  external("https://www.imdb.com/title/" + imdb + "/");
                }
              }));
    content.addView(links);
    actions.getChildAt(0).requestFocus();
  }

  private void external(String url) {
    try {
      startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
    } catch (ActivityNotFoundException e) {
      message(
          "No app is installed to open this link. Trailers need an internet connection and a"
              + " compatible video app.");
    }
  }

  private void play(Movie m, boolean restart) {
    if (app.session == null) return;
    if (selected == null) browseFocus = getCurrentFocus();
    Intent intent = new Intent(this, PlayerActivity.class);
    intent.putExtra("id", m.id);
    intent.putExtra("restart", restart);
    startActivity(intent);
  }

  private void backToBrowse() {
    selected = null;
    screenToken++;
    if (browseView != null) {
      setContentView(browseView);
      root = (LinearLayout) browseView;
      updateProgress(root);
      if (section.equals("Home")) refreshHomeRows();
      if (browseFocus != null) browseFocus.requestFocus();
    } else browse();
  }

  private void settings() {
    if(RemoteDebug.enabled()){
      new CinemaDialog.Builder(this).setTitle("LocalCinema Debug Mode")
          .setMessage(RemoteDebug.summary(this,app.session==null?"Server disconnected":"Server connected"))
          .setNeutralButton("Virtual pointer",(dialog,which)->RemoteDebug.togglePointer(this))
          .setNegativeButton("Close",null).setPositiveButton("Open settings",(dialog,which)->showSettings()).show();
      return;
    }
    showSettings();
  }

  private void showSettings() {
    showSettings(0);
  }

  private void showSettings(int focus) {
    final String[] options = {
      "Switch profile",
      "Add profile",
      "Change profile avatar",
      "Continue watching",
      "Recently watched",
      "Refresh library",
      "Playback preferences",
      "Server connection",
      "About LocalCinema",
      app.store.getBoolean("advancedEffects",false) ? "Advanced Effects · On" : "Advanced Effects · Off",
      "Check for updates"
    };
    new CinemaDialog.Builder(this)
        .setTitle("Settings · " + app.session.name)
        .focusItem(focus)
        .setItems(
            options,
            new DialogInterface.OnClickListener() {
              public void onClick(DialogInterface d, int i) {
                switch (i) {
                  case 10:
                    updates.checkManually();
                    break;
                  case 9:
                    boolean enabled=!app.store.getBoolean("advancedEffects",false);
                    app.store.edit().putBoolean("advancedEffects",enabled).apply();
                    showSettings(9);
                    break;
                  case 0:
                    final Api.Session old = app.session;
                    app.network.execute(
                        new Runnable() {
                          public void run() {
                            try {
                              Api.request(old, "/api/profile/logout", Api.object());
                            } catch (Exception ignored) {
                            }
                          }
                        });
                    app.forget();
                    browseView = null;
                    selected = null;
                    profiles();
                    break;
                  case 1:
                    profileForm(null, true, true);
                    break;
                  case 2:
                    final Api.Session profileOwner = app.session;
                    task(
                        new Work() {
                          public Object run() throws Exception {
                            return Api.request(profileOwner, "/api/profiles", null).json;
                          }
                        },
                        new Done() {
                          public void run(Object value) {
                            JSONArray rows = ((JSONObject) value).optJSONArray("profiles");
                            if (rows != null)
                              for (int at = 0; at < rows.length(); at++) {
                                JSONObject row = rows.optJSONObject(at);
                                if (row != null
                                    && profileOwner.profileId.equals(row.optString("id"))) {
                                  profileForm(row, false, false);
                                  return;
                                }
                              }
                            message("This profile is no longer available. Please switch profiles.");
                          }
                        });
                    break;
                  case 3:
                    section = "Continue watching";
                    browse();
                    break;
                  case 4:
                    section = "Recently watched";
                    browse();
                    break;
                  case 5:
                    refresh(true);
                    break;
                  case 6:
                    preferences();
                    break;
                  case 7:
                    connected = false;
                    choosingServer = true;
                    connectScreen("Current server: " + app.serverUrl);
                    scheduleDiscovery(0);
                    break;
                  case 8:
                    String title = "About LocalCinema";
                    try {
                      String version = getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
                      if (version != null && !version.isEmpty()) title += " " + version;
                    } catch (android.content.pm.PackageManager.NameNotFoundException ignored) {}
                    new CinemaDialog.Builder(MainActivity.this)
                        .setTitle(title)
                        .setMessage(
                            "Original-quality playback from your home server.\n\n"
                                + "Movie information uses TMDB. This product uses the TMDB API but"
                                + " is not endorsed or certified by TMDB.\n\n"
                                + "Avatars: Twemoji, CC BY 4.0.\n\n"
                                + "Trailers open in a compatible external app.")
                        .setPositiveButton("OK", null)
                        .show();
                    break;
                }
              }
            })
        .show();
  }

  private void preferences() {
    final String[] modes = {"Auto (preserve picture)", "Fit", "Fill / Crop", "Stretch"};
    new CinemaDialog.Builder(this)
        .setTitle("Default picture mode")
        .setSingleChoiceItems(
            modes,
            Arrays.asList("auto", "fit", "crop", "stretch").indexOf(app.fit()),
            new DialogInterface.OnClickListener() {
              public void onClick(DialogInterface d, int i) {
                String mode = new String[] {"auto", "fit", "crop", "stretch"}[i];
                app.save(app.session, Api.object("settings", Api.object("fitMode", mode)));
                try {
                  JSONObject s = Api.obj(app.preferences, "settings");
                  s.put("fitMode", mode);
                  app.preferences.put("settings", s);
                } catch (JSONException ignored) {
                }
                d.dismiss();
              }
            })
        .setNegativeButton("Cancel", null)
        .show();
  }

  private void movieOptions(final Movie m) {
    final String[] options = {
      "Mark finished / clear resume",
      "Edit movie information",
      "Choose poster image",
      "Reset poster",
      "File information"
    };
    new CinemaDialog.Builder(this)
        .setTitle(m.title)
        .setItems(
            options,
            new DialogInterface.OnClickListener() {
              public void onClick(DialogInterface d, int i) {
                if (i == 0) {
                  app.save(
                      app.session,
                      Api.object(
                          "progressItem", Api.object("id", m.id, "seconds", 0), "currentId", m.id));
                  refresh(false);
                } else if (i == 1) matchMovie(m);
                else if (i == 2) {
                  posterTarget = m;
                  Intent pick = new Intent(Intent.ACTION_GET_CONTENT);
                  pick.setType("image/*");
                  pick.addCategory(Intent.CATEGORY_OPENABLE);
                  try {
                    startActivityForResult(pick, 40);
                  } catch (ActivityNotFoundException e) {
                    message(
                        "Install a file picker to choose a poster, or change it from the website.");
                  }
                } else if (i == 3) {
                  final Api.Session owner = app.session;
                  task(
                      new Work() {
                        public Object run() throws Exception {
                          return Api.request(owner, "/api/poster-reset/" + m.id, Api.object());
                        }
                      },
                      new Done() {
                        public void run(Object o) {
                          refresh(true);
                        }
                      });
                } else
                  new CinemaDialog.Builder(MainActivity.this)
                      .setTitle("File information")
                      .setMessage(
                          m.path
                              + "\n"
                              + String.format(
                                  Locale.US, "%.1f MB", m.raw.optDouble("size") / 1048576))
                      .setPositiveButton("OK", null)
                      .show();
              }
            })
        .show();
  }

  private void matchMovie(final Movie movie) {
    final EditText query = new EditText(this);
    query.setSingleLine(true);
    query.setText(movie.title);
    new CinemaDialog.Builder(this)
        .setTitle("Find movie or series information")
        .setView(keyboardPanel(query))
        .setPositiveButton(
            "Search TMDB",
            new DialogInterface.OnClickListener() {
              public void onClick(DialogInterface d, int w) {
                final Api.Session owner = app.session;
                task(
                    new Work() {
                      public Object run() throws Exception {
                        return Api.request(
                                owner,
                                "/api/tmdb/search",
                                Api.object("id", movie.id, "query", query.getText().toString()))
                            .json;
                      }
                    },
                    new Done() {
                      public void run(Object o) {
                        final JSONArray results = ((JSONObject) o).optJSONArray("results");
                        if (results == null || results.length() == 0) {
                          message("No matching movies or series found.");
                          return;
                        }
                        String[] titles = new String[results.length()];
                        for (int i = 0; i < titles.length; i++) {
                          JSONObject item = results.optJSONObject(i);
                          titles[i] =
                              item.optString("title")
                                  + " · "
                                  + item.optString("year")
                                  + " · "
                                  + item.optString("type");
                        }
                        new CinemaDialog.Builder(MainActivity.this)
                            .setTitle("Choose the correct title")
                            .setItems(
                                titles,
                                new DialogInterface.OnClickListener() {
                                  public void onClick(DialogInterface dialog, int index) {
                                    final JSONObject item = results.optJSONObject(index);
                                    task(
                                        new Work() {
                                          public Object run() throws Exception {
                                            return Api.request(
                                                owner,
                                                "/api/tmdb/select",
                                                Api.object(
                                                    "id",
                                                    movie.id,
                                                    "movieId",
                                                    item.optInt("id"),
                                                    "type",
                                                    item.optString("type")));
                                          }
                                        },
                                        new Done() {
                                          public void run(Object result) {
                                            refresh(true);
                                          }
                                        });
                                  }
                                })
                            .show();
                      }
                    });
              }
            })
        .setNegativeButton("Cancel", null)
        .show();
  }

  @Override
  protected void onActivityResult(int request, int result, final Intent data) {
    super.onActivityResult(request, result, data);
    if(request==808){updates.installerReturned();return;}
    if (request == 40
        && result == RESULT_OK
        && data != null
        && posterTarget != null
        && app.session != null) {
      final Movie movie = posterTarget;
      final Api.Session owner = app.session;
      task(
          new Work() {
            public Object run() throws Exception {
              String mime = getContentResolver().getType(data.getData());
              if (!Arrays.asList("image/jpeg", "image/png", "image/webp").contains(mime))
                throw new Api.Failure(400, "Choose a JPG, PNG or WebP image.");
              InputStream in = getContentResolver().openInputStream(data.getData());
              return Api.request(
                  owner, "/api/thumbnail/" + movie.id, Api.read(in, 8 * 1024 * 1024), mime);
            }
          },
          new Done() {
            public void run(Object o) {
              refresh(true);
            }
          });
    }
  }

  @Override
  public void onBackPressed() {
    if (selected != null) {
      backToBrowse();
      return;
    }
    if (connected && app.session != null && !section.equals("Home")) {
      section = "Home";
      query = "";
      genre = "";
      page = 0;
      browse();
      return;
    }
    new CinemaDialog.Builder(this)
        .setTitle("Exit LocalCinema?")
        .compact()
        .setPositiveButton(
            "Exit",
            new DialogInterface.OnClickListener() {
              public void onClick(DialogInterface d, int w) {
                finish();
              }
            })
        .setNegativeButton("Cancel", null)
        .show();
  }
}
