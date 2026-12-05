package tv.localcinema;

import android.app.*;
import android.content.*;
import android.graphics.Color;
import android.media.*;
import android.net.Uri;
import android.os.*;
import android.view.*;
import android.widget.*;
import java.util.*;
import org.json.*;

/** Native SurfaceView/MediaPlayer. All engine calls run on one playback looper. */
public final class PlayerActivity extends Activity implements SurfaceHolder.Callback {
  private CinemaApp app;
  private Api.Session owner;
  private int ownerEpoch;
  private Movie movie;
  private HandlerThread thread;
  private Handler engine;
  private final Handler ui = new Handler();
  private volatile MediaPlayer media;
  private volatile boolean ready, playing, ended, active, surfaceReady;
  private volatile int position, duration, videoWidth, videoHeight;
  private int resumePosition;
  private volatile boolean wantPlay = true, startedOnce;
  private boolean dragging, errorShowing, opening;
  private SurfaceView surface;
  private SurfaceHolder holder;
  private FrameLayout stage;
  private LinearLayout top, controls;
  private TextView title, clock, loading, subtitles;
  private Button play, gear;
  private SeekBar seek;
  private String mode;
  private float volume;
  private AudioManager audio;
  private boolean focusGranted, ducked;
  private int generation;
  private final SeekGesture seekGesture = new SeekGesture();
  private boolean personal;
  private PersonalQueue personalQueue;
  private int personalIndex;
  private boolean movingToNext;
  private FrameLayout nextPanel;
  private TextView nextCountdown;
  private long nextDeadline;
  private int indexedDuration;
  private double lastPersonalPosition = -1;
  private final Runnable nextTick = new Runnable() {
    public void run() {
      if (nextPanel == null || nextDeadline == 0 || !active || !app.owns(owner, ownerEpoch)) return;
      long remaining = nextDeadline - SystemClock.uptimeMillis();
      if (remaining <= 0) playNext();
      else {
        nextCountdown.setText("Playing in " + ((remaining + 999) / 1000) + " seconds");
        ui.postDelayed(this, Math.min(remaining, 1000));
      }
    }
  };
  private int revealKey = KeyEvent.KEYCODE_UNKNOWN;
  private volatile boolean partial, downloadReady, waitingForData;
  private volatile double playableSeconds;
  private double failedAvailable=-1;
  private final Runnable downloadPoll=new Runnable(){public void run(){
    if(!active||!partial)return;
    app.network.execute(new Runnable(){public void run(){
      try {final JSONObject status=Api.request(owner,"/api/download/"+movie.id,null).json;
        ui.post(new Runnable(){public void run(){
          if(!active||!app.owns(owner,ownerEpoch))return;
          partial=!status.optBoolean("complete",false);downloadReady=status.optBoolean("ready",false);
          playableSeconds=status.optDouble("playableSeconds",0);
          if(waitingForData){
            loading.setText(status.optString("message","Waiting for more video data…"));
            if((!partial||(downloadReady&&playableSeconds>position/1000.0+2&&playableSeconds>failedAvailable))&&wantPlay){
              waitingForData=false;startIfReady();
            }
          }
        }});
      } catch(Exception ignored){} finally {ui.post(new Runnable(){public void run(){if(active&&partial)ui.postDelayed(downloadPoll,5000);}});}
    }});
  }};
  private final Runnable hide =
      new Runnable() {
        public void run() {
          android.view.accessibility.AccessibilityManager accessibility =
              (android.view.accessibility.AccessibilityManager) getSystemService(ACCESSIBILITY_SERVICE);
          if (playing && !dragging && (accessibility == null || !accessibility.isTouchExplorationEnabled())) {
            controls.setVisibility(View.INVISIBLE);
            top.setVisibility(View.INVISIBLE);
            surface.setFocusable(true);
            surface.requestFocus();
          }
        }
      };
  private final Runnable ticker =
      new Runnable() {
        public void run() {
          if (!active) return;
          engine.post(
              new Runnable() {
                public void run() {
                  if (media != null && ready) {
                    try {
                      position = media.getCurrentPosition();
                      int measured = media.getDuration();
                      if (measured > 0) duration = measured;
                      playing = media.isPlaying();
                    } catch (IllegalStateException ignored) {
                    }
                  }
                }
              });
          if (!dragging && duration > 0) seek.setProgress((int) (10000L * position / duration));
          if (!dragging) clock.setText(clockValue());
          updatePlayButton();
          ui.postDelayed(this, 1000);
        }
      };
  private final Runnable saver =
      new Runnable() {
        public void run() {
          if (active && ready) save(false);
          if (active) ui.postDelayed(this, 12000);
        }
      };
  private final Runnable stalled =
      new Runnable() {
        public void run() {
          if (active) {
            if(partial){waitForDownload();return;}
            error(
                "Playback is taking too long. Check the network or try a compatible MP4 (H.264"
                    + " video, AAC audio).");
          }
        }
      };
  private final Runnable missingVideo =
      new Runnable() {
        public void run() {
          if (active && ready && startedOnce && (videoWidth <= 0 || videoHeight <= 0))
            error(
                "No supported video picture was found. Try an MP4 with H.264 video and AAC audio.");
        }
      };
  private final AudioManager.OnAudioFocusChangeListener focus =
      new AudioManager.OnAudioFocusChangeListener() {
        public void onAudioFocusChange(final int change) {
          ui.post(
              new Runnable() {
                public void run() {
                  if (change == AudioManager.AUDIOFOCUS_LOSS
                      || change == AudioManager.AUDIOFOCUS_LOSS_TRANSIENT) {
                    pausePlayback();
                  } else if (change == AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK) {
                    ducked = true;
                    setEngineVolume();
                  } else if (change == AudioManager.AUDIOFOCUS_GAIN) {
                    ducked = false;
                    setEngineVolume();
                  }
                }
              });
        }
      };

  @Override
  public void onCreate(Bundle state) {
    super.onCreate(state);
    app = (CinemaApp) getApplication();
    owner = app.session;
    ownerEpoch = app.epoch;
    String id = getIntent().getStringExtra("id");
    personal = getIntent().getBooleanExtra("personal", false);
    movie = personal && id != null && id.matches("[a-f0-9]{32}")
        ? new Movie(Api.object("id", id, "name", getIntent().getStringExtra("name"))) : app.movie(id);
    if (owner == null || movie == null) {
      finish();
      return;
    }
    mode = app.fit();
    JSONObject download=movie.raw.optJSONObject("download");
    partial=download!=null&&!download.optBoolean("complete",true);
    downloadReady=download==null||download.optBoolean("ready",false);
    playableSeconds=download==null?0:download.optDouble("playableSeconds",0);
    volume = app.volume();
    double indexedPosition = personal ? getIntent().getDoubleExtra("position", 0) : app.progress(movie.id);
    resumePosition = milliseconds(indexedPosition);
    if (personal) {
      PersonalQueue queue = app.personalQueue;
      personalIndex = getIntent().getIntExtra("queueIndex", -1);
      JSONObject entry = queue == null ? null : queue.at(personalIndex);
      if (entry != null && queue.epoch == ownerEpoch && app.owns(queue.owner, queue.epoch)
          && id.equals(entry.optString("id"))) personalQueue = queue;
      indexedDuration = milliseconds(getIntent().getDoubleExtra("duration", 0));
      duration = indexedDuration;
    }
    if (getIntent().getBooleanExtra("restart", false)) resumePosition = 0;
    if (state != null) resumePosition = state.getInt("position", resumePosition);
    position = resumePosition;
    thread = new HandlerThread("cinema-playback");
    thread.start();
    engine = new Handler(thread.getLooper());
    audio = (AudioManager) getSystemService(AUDIO_SERVICE);
    setVolumeControlStream(AudioManager.STREAM_MUSIC);
    Ui.full(this);
    stage = new FrameLayout(this);
    stage.setBackgroundColor(Color.BLACK);
    setContentView(stage);
    surface = new SurfaceView(this);
    surface.getHolder().addCallback(this);
    surface.setKeepScreenOn(true);
    stage.addView(surface, new FrameLayout.LayoutParams(-1, -1, Gravity.CENTER));
    surface.setOnClickListener(
        new View.OnClickListener() {
          public void onClick(View v) {
            stopNext(true);
            showControls();
          }
        });
    stage.addOnLayoutChangeListener(
        new View.OnLayoutChangeListener() {
          public void onLayoutChange(
              View v, int l, int t, int r, int b, int ol, int ot, int or, int ob) {
            if (r - l != or - ol || b - t != ob - ot) layoutVideo();
          }
        });
    top = Ui.row(this);
    top.setPadding(dp(28), dp(12), dp(28), dp(12));
    top.setBackgroundDrawable(
        new android.graphics.drawable.GradientDrawable(
            android.graphics.drawable.GradientDrawable.Orientation.TOP_BOTTOM,
            new int[] {0xe6000000, 0x00000000}));
    PlayerButton back = new PlayerButton(this, "‹", new Runnable() {
      public void run() { finish(); }
    });
    back.setId(R.id.player_back);
    back.setNextFocusDownId(R.id.player_timeline);
    Ui.addButton(top, back);
    title = Ui.label(this, movie.title, 25);
    title.setTypeface(android.graphics.Typeface.DEFAULT, android.graphics.Typeface.BOLD);
    title.setPadding(dp(12), 0, 0, 0);
    Ui.ellipsis(title, 1);
    top.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
    stage.addView(top, new FrameLayout.LayoutParams(-1, dp(68), Gravity.TOP));
    subtitles = Ui.label(this, "", 21);
    subtitles.setGravity(Gravity.CENTER);
    subtitles.setShadowLayer(3, 1, 1, Color.BLACK);
    FrameLayout.LayoutParams subtitlePosition =
        new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM);
    subtitlePosition.setMargins(dp(40), 0, dp(40), dp(155));
    stage.addView(subtitles, subtitlePosition);
    controls = Ui.column(this);
    controls.setPadding(dp(32), dp(26), dp(32), dp(20));
    controls.setBackgroundDrawable(
        new android.graphics.drawable.GradientDrawable(
            android.graphics.drawable.GradientDrawable.Orientation.TOP_BOTTOM,
            new int[] {0x00101114, 0xe6101114, 0xff101114}));
    seek = new CinemaSeekBar(this);
    seek.setId(R.id.player_timeline);
    seek.setFocusable(true);
    seek.setNextFocusUpId(R.id.player_back);
    seek.setNextFocusDownId(R.id.player_play);
    seek.setMax(10000);
    seek.setContentDescription("Playback position");
    seek.setOnSeekBarChangeListener(
        new SeekBar.OnSeekBarChangeListener() {
          public void onProgressChanged(SeekBar bar, int value, boolean user) {
            if (!user) return;
            int target = (int) (duration * (value / 10000.0));
            clock.setText(Movie.time(target / 1000.0) + " / " + Movie.time(duration / 1000.0));
            if (!dragging) seekTo(target);
          }

          public void onStartTrackingTouch(SeekBar bar) {
            dragging = true;
            ui.removeCallbacks(hide);
          }

          public void onStopTrackingTouch(SeekBar bar) {
            dragging = false;
            seekTo((int) (duration * (bar.getProgress() / 10000.0)));
            showControls();
          }
        });
    seek.setKeyProgressIncrement(100);
    seek.setOnKeyListener(
        new View.OnKeyListener() {
          public boolean onKey(View v, int key, KeyEvent event) {
            if (key == KeyEvent.KEYCODE_DPAD_LEFT || key == KeyEvent.KEYCODE_DPAD_RIGHT) {
              handleSeekKey(event);
              return true;
            }
            return false;
          }
        });
    controls.addView(seek, new LinearLayout.LayoutParams(-1, dp(36)));
    LinearLayout row = Ui.row(this);
    PlayerButton rewind = new PlayerButton(this, "−10s", new Runnable() {
      public void run() { seekBy(-10000); }
    });
    rewind.setId(R.id.player_rewind);
    play = new PlayerButton(this, "Play", new Runnable() {
      public void run() { toggle(); }
    });
    play.setId(R.id.player_play);
    Ui.primary(play);
    PlayerButton forward = new PlayerButton(this, "+10s", new Runnable() {
      public void run() { seekBy(10000); }
    });
    forward.setId(R.id.player_forward);
    Ui.addButton(row, rewind);
    Ui.addButton(row, play);
    Ui.addButton(row, forward);
    clock = Ui.label(this, clockValue(), 16);
    clock.setPadding(dp(12), 0, 0, 0);
    row.addView(clock, new LinearLayout.LayoutParams(0, -2, 1));
    gear =
        new PlayerButton(
            this,
            "Settings",
            new Runnable() {
              public void run() {
                settings();
              }
            });
    Ui.addButton(row, gear);
    android.app.UiModeManager modeManager=(android.app.UiModeManager)getSystemService(UI_MODE_SERVICE);
    if(modeManager==null || modeManager.getCurrentModeType()!=android.content.res.Configuration.UI_MODE_TYPE_TELEVISION){
      Ui.addButton(row,new PlayerButton(this,"Rotate",() -> {
        boolean portrait=getResources().getConfiguration().orientation==android.content.res.Configuration.ORIENTATION_PORTRAIT;
        setRequestedOrientation(portrait?android.content.pm.ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE:
            android.content.pm.ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT);
      }));
    }
    gear.setId(R.id.player_settings);
    for (View button : new View[] {rewind, play, forward, gear})
      button.setNextFocusUpId(R.id.player_timeline);
    controls.addView(row);
    stage.addView(controls, new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM));
    loading = Ui.label(this, "Opening movie…", 20);
    loading.setPadding(dp(20), dp(12), dp(20), dp(12));
    loading.setBackgroundColor(0xd0101114);
    stage.addView(loading, new FrameLayout.LayoutParams(-2, -2, Gravity.CENTER));
    play.requestFocus();
  }

  private int dp(float d) {
    return Ui.dp(this, d);
  }

  private static int milliseconds(double seconds) {
    return (int) Math.min(Integer.MAX_VALUE, Math.max(0, seconds) * 1000);
  }

  private String clockValue() {
    return Movie.time(position / 1000.0) + " / " + (duration > 0 ? Movie.time(duration / 1000.0) : "—");
  }

  @Override
  protected void onResume() {
    super.onResume();
    if (owner == null || engine == null) return;
    if (!app.owns(owner, ownerEpoch)) {
      finish();
      return;
    }
    active = true;
    ui.removeCallbacks(downloadPoll);if(partial)ui.post(downloadPoll);
    Ui.full(this);
    ui.removeCallbacks(ticker);
    ui.post(ticker);
    ui.removeCallbacks(saver);
    ui.postDelayed(saver, 12000);
    startIfReady();
  }

  @Override
  protected void onPause() {
    // Enqueue the observed position before the library's onResume refresh.
    save(ended);
    active = false;
    stopNext(true);
    ui.removeCallbacks(downloadPoll);
    seekGesture.release();
    revealKey = KeyEvent.KEYCODE_UNKNOWN;
    ui.removeCallbacks(ticker);
    ui.removeCallbacks(saver);
    ui.removeCallbacks(stalled);
    ui.removeCallbacks(missingVideo);
    ui.removeCallbacks(hide);
    release(false);
    super.onPause();
  }

  @Override
  protected void onDestroy() {
    ui.removeCallbacksAndMessages(null);
    if (!movingToNext && personalQueue != null && app.personalQueue == personalQueue) app.personalQueue = null;
    if (engine != null) {
      engine.post(
          new Runnable() {
            public void run() {
              releaseEngine();
              thread.quit();
            }
          });
    }
    super.onDestroy();
  }

  @Override
  protected void onSaveInstanceState(Bundle b) {
    b.putInt("position", position);
    super.onSaveInstanceState(b);
  }

  @Override
  public void onWindowFocusChanged(boolean has) {
    super.onWindowFocusChanged(has);
    RemoteDebug.focus(getWindow(),has);
    if (has) Ui.full(this);
  }

  public void surfaceCreated(SurfaceHolder h) {
    holder = h;
    surfaceReady = true;
    startIfReady();
  }

  public void surfaceChanged(SurfaceHolder h, int format, int width, int height) {
    holder = h;
    if (engine != null)
      engine.post(
          new Runnable() {
            public void run() {
              if (media != null && ready) setScale(media);
            }
          });
  }

  public void surfaceDestroyed(SurfaceHolder h) {
    surfaceReady = false;
    stopNext(true);
    release(false);
  }

  private void startIfReady() {
    if (!active || !surfaceReady || engine == null) return;
    if(partial&&(!downloadReady||playableSeconds<resumePosition/1000.0+2)){
      waitingForData=true;loading.setText("Waiting for more video data…");loading.setVisibility(View.VISIBLE);return;
    }
    if (opening) return;
    opening = true;
    final int id = ++generation;
    final SurfaceHolder output = holder;
    loading.setText("Opening movie…");
    loading.setVisibility(View.VISIBLE);
    ui.removeCallbacks(stalled);
    ui.postDelayed(stalled, 25000);
    engine.post(
        new Runnable() {
          public void run() {
            if (!active || !surfaceReady || media != null) return;
            try {
              final MediaPlayer p = new MediaPlayer();
              media = p;
              p.setAudioStreamType(AudioManager.STREAM_MUSIC);
              p.setDisplay(output);
              p.setScreenOnWhilePlaying(true);
              p.setOnPreparedListener(
                  new MediaPlayer.OnPreparedListener() {
                    public void onPrepared(MediaPlayer player) {
                      if (media != p || !active) return;
                      ready = true;
                      int measured = p.getDuration();
                      duration = measured > 0 ? measured : indexedDuration;
                      videoWidth = p.getVideoWidth();
                      videoHeight = p.getVideoHeight();
                      setScale(p);
                      p.setVolume(volume, volume);
                      final int target = Math.min(resumePosition, Math.max(0, duration - 1000));
                      if (target > 0) p.seekTo(target);
                      else begin(p);
                      ui.post(
                          new Runnable() {
                            public void run() {
                              layoutVideo();
                              if (!active || id != generation) return;
                              showControls();
                            }
                          });
                    }
                  });
              p.setOnSeekCompleteListener(
                  new MediaPlayer.OnSeekCompleteListener() {
                    public void onSeekComplete(MediaPlayer player) {
                      if (media == p && ready) {
                        position = p.getCurrentPosition();
                        if (wantPlay && active) begin(p);
                      }
                    }
                  });
              p.setOnVideoSizeChangedListener(
                  new MediaPlayer.OnVideoSizeChangedListener() {
                    public void onVideoSizeChanged(MediaPlayer player, int w, int h) {
                      if (media != p) return;
                      videoWidth = w;
                      videoHeight = h;
                      if (media == p && ready) setScale(p);
                      ui.post(
                          new Runnable() {
                            public void run() {
                              layoutVideo();
                            }
                          });
                    }
                  });
              p.setOnCompletionListener(
                  new MediaPlayer.OnCompletionListener() {
                    public void onCompletion(MediaPlayer player) {
                      if (media != p || ended) return;
                      if(partial){ui.post(new Runnable(){public void run(){waitForDownload();}});return;}
                      ended = true;
                      playing = false;
                      wantPlay = false;
                      position = 0;
                      resumePosition = 0;
                      save(true);
                      ui.post(
                          new Runnable() {
                            public void run() {
                              if (!active || id != generation) return;
                              showControls();
                              play.setText("Replay");
                              offerNext();
                            }
                          });
                    }
                  });
              p.setOnErrorListener(
                  new MediaPlayer.OnErrorListener() {
                    public boolean onError(MediaPlayer player, int what, int extra) {
                      if (media != p) return true;
                      ready = false;
                      playing = false;
                      ui.post(
                          new Runnable() {
                            public void run() {
                              if(partial){waitForDownload();return;}
                              error(
                                  "This TV could not play the file. Check the connection, or use"
                                      + " MP4 with H.264 video and AAC audio. Other codecs depend"
                                      + " on the TV's decoder.");
                            }
                          });
                      return true;
                    }
                  });
              p.setOnInfoListener(
                  new MediaPlayer.OnInfoListener() {
                    public boolean onInfo(MediaPlayer player, final int what, int extra) {
                      if (media != p || !active) return false;
                      ui.post(
                          new Runnable() {
                            public void run() {
                              if (!active || id != generation) return;
                              if (what == MediaPlayer.MEDIA_INFO_BUFFERING_START) {
                                loading.setText("Buffering…");
                                loading.setVisibility(View.VISIBLE);
                                ui.removeCallbacks(stalled);
                                ui.postDelayed(stalled, 25000);
                              } else if (what == MediaPlayer.MEDIA_INFO_BUFFERING_END
                                  || what == 3) {
                                loading.setVisibility(View.GONE);
                                ui.removeCallbacks(stalled);
                              } else if (what == MediaPlayer.MEDIA_INFO_VIDEO_TRACK_LAGGING) {
                                loading.setText("This file is too demanding for the TV's decoder.");
                                loading.setVisibility(View.VISIBLE);
                              }
                            }
                          });
                      return false;
                    }
                  });
              if (Build.VERSION.SDK_INT >= 16) Tracks.listen(p, subtitles, ui);
              HashMap<String, String> headers = new HashMap<String, String>();
              headers.put("Cookie", owner.cookie);
              headers.put("User-Agent", "LocalCinema-TV/1.1");
              p.setDataSource(
                  PlayerActivity.this, Uri.parse(owner.base + (personal ? "/personal-file/" : "/media/") + movie.id), headers);
              p.prepareAsync();
            } catch (final Exception e) {
              releaseEngine();
              ui.post(
                  new Runnable() {
                    public void run() {
                      error(
                          "Unable to open this movie. Reconnect to the server or try another"
                              + " file.");
                    }
                  });
            }
          }
        });
  }

  private void begin(MediaPlayer p) {
    if (!active || !wantPlay || media != p) return;
    try {
      int granted =
          audio.requestAudioFocus(focus, AudioManager.STREAM_MUSIC, AudioManager.AUDIOFOCUS_GAIN);
      focusGranted = granted == AudioManager.AUDIOFOCUS_REQUEST_GRANTED;
      if (!focusGranted) {
        ui.post(
            new Runnable() {
              public void run() {
                loading.setText("Another app is using audio. Press Play to retry.");
                loading.setVisibility(View.VISIBLE);
                showControls();
              }
            });
        return;
      }
      p.start();
      playing = true;
      ended = false;
      startedOnce = true;
      ui.post(
          new Runnable() {
            public void run() {
              loading.setVisibility(View.GONE);
              ui.removeCallbacks(stalled);
              ui.removeCallbacks(missingVideo);
              ui.postDelayed(missingVideo, 10000);
              updatePlayButton();
              showControls();
            }
          });
    } catch (IllegalStateException ignored) {
    }
  }

  private void release(boolean finished) {
    opening = false;
    generation++;
    if (engine == null) return;
    ui.removeCallbacks(stalled);
    ui.removeCallbacks(missingVideo);
    engine.post(
        new Runnable() {
          public void run() {
            if (media != null && ready) {
              try {
                position = media.getCurrentPosition();
                int measured = media.getDuration();
                if (measured > 0) duration = measured;
                resumePosition = ended ? 0 : position;
                if (startedOnce) save(ended);
              } catch (IllegalStateException ignored) {
              }
            }
            releaseEngine();
          }
        });
  }

  private void releaseEngine() {
    ready = false;
    playing = false;
    if (media != null) {
      try {
        media.setDisplay(null);
        media.release();
      } catch (RuntimeException ignored) {
      }
      media = null;
    }
    if (focusGranted) {
      audio.abandonAudioFocus(focus);
      focusGranted = false;
    }
  }

  private void save(boolean completed) {
    if (owner == null || !startedOnce || duration <= 0) return;
    if (personal) {
      final double seconds = completed ? 0 : position / 1000.0;
      synchronized (this) {
        if (seconds == lastPersonalPosition) return;
        lastPersonalPosition = seconds;
      }
      app.network.execute(() -> {
        if (!app.owns(owner, ownerEpoch)) return;
        try {
          Api.request(owner, "/api/personal/manage", Api.object("action", "progress", "id", movie.id, "seconds", seconds));
        } catch (java.io.IOException ignored) { /* Older servers and brief outages still allow playback. */ }
      });
      return;
    }
    JSONObject update =
        Api.object(
            "progressItem",
            Api.object(
                "id",
                movie.id,
                "seconds",
                completed ? 0 : position / 1000.0,
                "duration",
                duration / 1000.0),
            "currentId",
            movie.id);
    app.save(owner, update);
  }

  private void toggle() {
    stopNext(true);
    if (!ready) {if(waitingForData){wantPlay=true;startIfReady();}return;}
    if (playing) pausePlayback();
    else {
      wantPlay = true;
      engine.post(
          new Runnable() {
            public void run() {
              if (media != null && ready) {
                if (ended) {
                  ended = false;
                  media.seekTo(0);
                } else begin(media);
              }
            }
          });
      showControls();
    }
  }

  private void pausePlayback() {
    stopNext(true);
    wantPlay = false;
    engine.post(
        new Runnable() {
          public void run() {
            if (media != null && ready) {
              try {
                if (media.isPlaying()) media.pause();
                position = media.getCurrentPosition();
                playing = false;
                ui.post(new Runnable() {
                  public void run() { updatePlayButton(); }
                });
                save(false);
              } catch (IllegalStateException ignored) {
              }
            }
          }
        });
    showControls();
  }

  private void updatePlayButton() {
    String action = playing ? "Pause" : ended ? "Replay" : "Play";
    if (!action.contentEquals(play.getText())) play.setText(action);
  }

  private void handleSeekKey(KeyEvent event) {
    if(event.getAction()==KeyEvent.ACTION_UP){seekGesture.release();return;}
    if(event.getAction()!=KeyEvent.ACTION_DOWN)return;
    int step=seekGesture.step(event.getKeyCode()==KeyEvent.KEYCODE_DPAD_RIGHT?1:-1,
        event.getDownTime(),event.getEventTime(),event.getRepeatCount());
    if (step != 0) {
      if (event.getKeyCode() == revealKey) step = (step < 0 ? -1 : 1) * Math.max(10, Math.abs(step));
      seekBy(step * 1000);
    }
  }

  private void seekBy(int delta) {
    seekTo(Math.max(0, Math.min(duration - 500, position + delta)));
    showControls();
  }

  private void seekTo(final int target) {
    stopNext(true);
    if (!ready || duration <= 0) return;
    int limit=partial?Math.min(duration-500,(int)(playableSeconds*1000)):duration-500;
    position = Math.max(0, Math.min(limit, target));
    final int requested=position;
    engine.post(
        new Runnable() {
          public void run() {
            if (media != null && ready)
              try {
                media.seekTo(requested);
              } catch (IllegalStateException ignored) {
              }
          }
        });
  }

  private void showControls() {
    if (controls == null) return;
    boolean hidden = controls.getVisibility() != View.VISIBLE;
    controls.setVisibility(View.VISIBLE);
    top.setVisibility(View.VISIBLE);
    ui.removeCallbacks(hide);
    if (hidden) play.requestFocus();
    if (playing) ui.postDelayed(hide, 6000);
  }

  private void offerNext() {
    if (personalQueue == null || personalQueue.at(personalIndex + 1) == null) return;
    JSONObject next = personalQueue.at(personalIndex + 1);
    stopNext(true);
    nextPanel = new FrameLayout(this);
    nextPanel.setPadding(dp(16), dp(12), dp(16), dp(12));
    nextPanel.setBackgroundDrawable(Ui.shape(0xf4222027, 0));
    nextPanel.setClickable(true);
    LinearLayout card = Ui.column(this);
    LinearLayout summary = Ui.row(this);
    ImageView thumbnail = new ImageView(this);
    thumbnail.setScaleType(ImageView.ScaleType.CENTER_CROP);
    thumbnail.setBackgroundColor(0xff383340);
    summary.addView(thumbnail, new LinearLayout.LayoutParams(dp(106), dp(60)));
    app.images.load(thumbnail, owner, PersonalActivity.thumbnail(next), dp(106), dp(60));
    LinearLayout text = Ui.column(this);
    text.setPadding(dp(12), 0, 0, 0);
    nextCountdown = Ui.text(this, "Up next", 13, Ui.MUTED);
    text.addView(nextCountdown);
    TextView name = Ui.label(this, PersonalActivity.title(next), 18);
    Ui.ellipsis(name, 2);
    text.addView(name);
    summary.addView(text, new LinearLayout.LayoutParams(0, -2, 1));
    card.addView(summary);
    LinearLayout actions = Ui.row(this);
    actions.setGravity(Gravity.RIGHT);
    Button cancel = Ui.button(this, "Cancel", () -> stopNext(true));
    Ui.addButton(actions, cancel);
    Button playNow = Ui.primary(Ui.button(this, "Play now", () -> playNext()));
    Ui.addButton(actions, playNow);
    LinearLayout.LayoutParams row = new LinearLayout.LayoutParams(-1, -2);
    row.topMargin = dp(10);
    card.addView(actions, row);
    nextPanel.addView(card);
    FrameLayout.LayoutParams box = new FrameLayout.LayoutParams(
        Math.min(dp(360), getResources().getDisplayMetrics().widthPixels - dp(32)), -2, Gravity.RIGHT | Gravity.CENTER_VERTICAL);
    box.rightMargin = dp(24);
    stage.addView(nextPanel, box);
    playNow.requestFocus();
    if (personalQueue.autoplay) {
      nextDeadline = SystemClock.uptimeMillis() + 5000;
      nextTick.run();
    }
  }

  private void stopNext(boolean dismiss) {
    ui.removeCallbacks(nextTick);
    nextDeadline = 0;
    if (nextPanel == null) return;
    if (!dismiss) {
      nextCountdown.setText("Up next");
      return;
    }
    boolean restoreFocus = nextPanel.hasFocus();
    stage.removeView(nextPanel);
    nextPanel = null;
    nextCountdown = null;
    if (active && restoreFocus && play != null) play.requestFocus();
  }

  private void playNext() {
    if (nextPanel == null || !active || !app.owns(owner, ownerEpoch)) return;
    stopNext(true);
    movingToNext = true;
    startActivity(personalQueue.intent(this, personalIndex + 1));
    finish();
  }

  private void waitForDownload(){
    if(!active||waitingForData)return;
    waitingForData=true;failedAvailable=playableSeconds;resumePosition=position;
    release(false);loading.setText("Waiting for more video data…");loading.setVisibility(View.VISIBLE);showControls();
  }

  private void error(String message) {
    if (isFinishing() || !active || errorShowing) return;
    errorShowing = true;
    ui.removeCallbacks(stalled);
    loading.setVisibility(View.GONE);
    release(false);
    showControls();
    new CinemaDialog.Builder(this)
        .setTitle("Playback unavailable")
        .setCancelable(false)
        .setMessage(message)
        .setPositiveButton(
            "Retry",
            new DialogInterface.OnClickListener() {
              public void onClick(DialogInterface d, int which) {
                errorShowing = false;
                wantPlay = true;
                app.network.execute(
                    new Runnable() {
                      public void run() {
                        try {
                          List<Discovery.Server> servers =
                              Discovery.find(owner.base, owner.serverId);
                          if (servers.size() == 1 && servers.get(0).id.equals(owner.serverId)) {
                            final Api.Session updated = owner.at(servers.get(0).url);
                            Api.request(updated, "/api/preferences", null);
                            ui.post(
                                new Runnable() {
                                  public void run() {
                                    if (!active) return;
                                    owner = updated;
                                    if (app.owns(owner, ownerEpoch)) {
                                      app.session = updated;
                                      app.serverUrl = updated.base;
                                      app.store.edit().putString("lastUrl", updated.base).apply();
                                    }
                                    startIfReady();
                                  }
                                });
                          } else throw new Exception();
                        } catch (Exception e) {
                          ui.post(
                              new Runnable() {
                                public void run() {
                                  if (active)
                                    new CinemaDialog.Builder(PlayerActivity.this)
                                        .setTitle("Reconnect needed")
                                        .setMessage(
                                            "Return to the library and reconnect or unlock your"
                                                + " profile again.")
                                        .setPositiveButton(
                                            "Back to library",
                                            new DialogInterface.OnClickListener() {
                                              public void onClick(DialogInterface x, int y) {
                                                finish();
                                              }
                                            })
                                        .show();
                                }
                              });
                        }
                      }
                    });
              }
            })
        .setNegativeButton(
            "Back to library",
            new DialogInterface.OnClickListener() {
              public void onClick(DialogInterface d, int w) {
                finish();
              }
            })
        .show();
  }

  private void layoutVideo() {
    if (surface == null || stage.getWidth() == 0 || stage.getHeight() == 0) return;
    int[] bounds =
        VideoGeometry.bounds(
            stage.getWidth(),
            stage.getHeight(),
            videoWidth,
            videoHeight,
            mode,
            Build.VERSION.SDK_INT);
    int w = bounds[0], h = bounds[1];
    FrameLayout.LayoutParams lp = (FrameLayout.LayoutParams) surface.getLayoutParams();
    if (lp.width != w || lp.height != h) {
      lp.width = w;
      lp.height = h;
      lp.gravity = Gravity.CENTER;
      surface.setLayoutParams(lp);
    }
  }

  private void setScale(MediaPlayer p) {
    if (Build.VERSION.SDK_INT >= 16)
      try {
        // Geometry preserves aspect; the window clips the centered Crop surface.
        // Native SCALE_TO_FIT_WITH_CROPPING is ignored by some old renderers.
        Tracks.scale(p, false);
      } catch (RuntimeException ignored) {
      }
  }

  private void saveSettings(JSONObject changes) {
    if (app.owns(owner, ownerEpoch)) {
      try {
        JSONObject settings = Api.obj(app.preferences, "settings");
        Iterator<String> keys = changes.keys();
        while (keys.hasNext()) {
          String key = keys.next();
          settings.put(key, changes.get(key));
        }
        app.preferences.put("settings", settings);
      } catch (JSONException ignored) {
      }
    }
    app.save(owner, Api.object("settings", changes));
  }

  private void setEngineVolume() {
    engine.post(
        new Runnable() {
          public void run() {
            if (media != null && ready)
              media.setVolume(ducked ? volume * .2f : volume, ducked ? volume * .2f : volume);
          }
        });
  }

  private void settings() {
    ui.removeCallbacks(hide);
    final String[] options = {"Picture: " + mode, "Volume", "Audio tracks", "Subtitles"};
    new CinemaDialog.Builder(this)
        .setTitle("Playback settings")
        .setItems(
            options,
            new DialogInterface.OnClickListener() {
              public void onClick(DialogInterface d, int which) {
                if (which == 0) picture();
                else if (which == 1) volume();
                else tracks(which == 2);
              }
            })
        .setOnCancelListener(
            new DialogInterface.OnCancelListener() {
              public void onCancel(DialogInterface d) {
                showControls();
              }
            })
        .show();
  }

  private void picture() {
    final String[] labels = {
      "Auto · fill when cropping is minimal",
      "Fit · no cropping",
      "Fill / Crop · fill the screen",
      "Stretch · allow distortion"
    };
    new CinemaDialog.Builder(this)
        .setTitle("Picture mode")
        .setSingleChoiceItems(
            labels,
            Arrays.asList("auto", "fit", "crop", "stretch").indexOf(mode),
            new DialogInterface.OnClickListener() {
              public void onClick(DialogInterface dialog, int at) {
                mode = new String[] {"auto", "fit", "crop", "stretch"}[at];
                saveSettings(Api.object("fitMode", mode));
                layoutVideo();
                engine.post(
                    new Runnable() {
                      public void run() {
                        if (media != null && ready) setScale(media);
                      }
                    });
                dialog.dismiss();
                showControls();
              }
            })
        .setNegativeButton("Cancel", null)
        .show();
  }

  private void volume() {
    LinearLayout panel = Ui.column(this);
    panel.setPadding(dp(24), dp(12), dp(24), dp(12));
    final SeekBar bar = new CinemaSeekBar(this);
    bar.setMax(100);
    Ui.seekStyle(bar);
    bar.setProgress(Math.round(volume * 100));
    bar.setKeyProgressIncrement(5);
    panel.addView(Ui.label(this, "Player volume (TV volume buttons still work)", 16));
    panel.addView(bar);
    bar.setOnSeekBarChangeListener(
        new SeekBar.OnSeekBarChangeListener() {
          public void onProgressChanged(SeekBar b, int p, boolean user) {
            if (user) {
              volume = p / 100f;
              setEngineVolume();
            }
          }

          public void onStartTrackingTouch(SeekBar b) {}

          public void onStopTrackingTouch(SeekBar b) {}
        });
    new CinemaDialog.Builder(this)
        .setTitle("Volume")
        .setView(panel)
        .setPositiveButton(
            "Done",
            new DialogInterface.OnClickListener() {
              public void onClick(DialogInterface d, int w) {
                saveSettings(Api.object("volume", volume));
                showControls();
              }
            })
        .setOnCancelListener(
            new DialogInterface.OnCancelListener() {
              public void onCancel(DialogInterface d) {
                saveSettings(Api.object("volume", volume));
                showControls();
              }
            })
        .show();
    bar.requestFocus();
  }

  private void tracks(final boolean audioTracks) {
    if (Build.VERSION.SDK_INT < 16) {
      Toast.makeText(this, "Track selection needs Android 4.1 or newer.", Toast.LENGTH_LONG).show();
      return;
    }
    engine.post(
        new Runnable() {
          public void run() {
            if (media == null || !ready) return;
            final ArrayList<Integer> indexes = new ArrayList<Integer>();
            final ArrayList<String> names = new ArrayList<String>();
            try {
              Tracks.list(media, audioTracks, indexes, names);
            } catch (RuntimeException ignored) {
            }
            ui.post(
                new Runnable() {
                  public void run() {
                    if (!active) return;
                    if (names.isEmpty()) {
                      Toast.makeText(
                              PlayerActivity.this,
                              audioTracks
                                  ? "No selectable audio tracks."
                                  : "No supported text subtitles in this file.",
                              Toast.LENGTH_LONG)
                          .show();
                      return;
                    }
                    new CinemaDialog.Builder(PlayerActivity.this)
                        .setTitle(audioTracks ? "Audio" : "Subtitles")
                        .setItems(
                            names.toArray(new String[0]),
                            new DialogInterface.OnClickListener() {
                              public void onClick(DialogInterface d, final int i) {
                                engine.post(
                                    new Runnable() {
                                      public void run() {
                                        try {
                                          if (media != null && ready)
                                            Tracks.select(media, indexes.get(i), audioTracks);
                                        } catch (RuntimeException e) {
                                          ui.post(
                                              new Runnable() {
                                                public void run() {
                                                  Toast.makeText(
                                                          PlayerActivity.this,
                                                          "This track is not supported by the TV.",
                                                          Toast.LENGTH_LONG)
                                                      .show();
                                                }
                                              });
                                        }
                                      }
                                    });
                                showControls();
                              }
                            })
                        .show();
                  }
                });
          }
        });
  }

  private static class Tracks {
    static void scale(MediaPlayer p, boolean crop) {
      p.setVideoScalingMode(
          crop
              ? MediaPlayer.VIDEO_SCALING_MODE_SCALE_TO_FIT_WITH_CROPPING
              : MediaPlayer.VIDEO_SCALING_MODE_SCALE_TO_FIT);
    }

    static void listen(MediaPlayer p, final TextView text, final Handler ui) {
      p.setOnTimedTextListener(
          new MediaPlayer.OnTimedTextListener() {
            public void onTimedText(MediaPlayer player, final TimedText value) {
              ui.post(
                  new Runnable() {
                    public void run() {
                      text.setText(value == null ? "" : value.getText());
                    }
                  });
            }
          });
    }

    static void list(MediaPlayer p, boolean audio, List<Integer> indexes, List<String> names) {
      MediaPlayer.TrackInfo[] tracks = p.getTrackInfo();
      if (!audio) {
        indexes.add(-1);
        names.add("Off");
      }
      for (int i = 0; i < tracks.length; i++) {
        int type = tracks[i].getTrackType();
        if (audio ? type == 2 : type == 3) {
          indexes.add(i);
          String language = tracks[i].getLanguage();
          names.add(
              (audio ? "Audio " : "Subtitle ")
                  + (i + 1)
                  + " · "
                  + (language == null || language.equals("und") ? "Unknown language" : language));
        }
      }
    }

    static void select(MediaPlayer p, int index, boolean audio) {
      if (index >= 0) p.selectTrack(index);
      else if (!audio) {
        MediaPlayer.TrackInfo[] tracks = p.getTrackInfo();
        for (int i = 0; i < tracks.length; i++)
          if (tracks[i].getTrackType() == 3)
            try {
              p.deselectTrack(i);
            } catch (IllegalStateException ignored) {
            }
      }
    }
  }

  @Override public boolean dispatchKeyEvent(KeyEvent event) {
    if(RemoteDebug.handle(this,event))return true;
    int key = event.getKeyCode();
    boolean horizontal = key == KeyEvent.KEYCODE_DPAD_LEFT || key == KeyEvent.KEYCODE_DPAD_RIGHT;
    boolean navigation = key >= KeyEvent.KEYCODE_DPAD_UP && key <= KeyEvent.KEYCODE_DPAD_CENTER;
    boolean transport = key == KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE || key == KeyEvent.KEYCODE_SPACE;
    if (nextPanel != null && event.getAction() == KeyEvent.ACTION_DOWN) {
      if (key >= KeyEvent.KEYCODE_DPAD_UP && key <= KeyEvent.KEYCODE_DPAD_RIGHT) stopNext(false);
      if (navigation || key == KeyEvent.KEYCODE_ENTER) return super.dispatchKeyEvent(event);
      if (key != KeyEvent.KEYCODE_BACK) stopNext(true);
    }
    if (event.getAction() == KeyEvent.ACTION_UP) {
      if (horizontal) seekGesture.release();
      if (key == revealKey) {
        revealKey = KeyEvent.KEYCODE_UNKNOWN;
        return true;
      }
      if (transport) return true;
    }
    if (event.getAction() == KeyEvent.ACTION_DOWN) {
      if (key == KeyEvent.KEYCODE_MEDIA_STOP) {
        finish();
        return true;
      }
      if (transport) {
        if (event.getRepeatCount() == 0) toggle();
        return true;
      }
      if (key == KeyEvent.KEYCODE_MEDIA_PLAY) {
        wantPlay = true;
        engine.post(
            new Runnable() {
              public void run() {
                if (media != null && ready) begin(media);
              }
            });
        return true;
      }
      if (key == KeyEvent.KEYCODE_MEDIA_PAUSE) {
        pausePlayback();
        return true;
      }
      if (key == KeyEvent.KEYCODE_MEDIA_FAST_FORWARD) {
        seekBy(10000);
        return true;
      }
      if (key == KeyEvent.KEYCODE_MEDIA_REWIND) {
        seekBy(-10000);
        return true;
      }
      if ((navigation || key == KeyEvent.KEYCODE_ENTER)
          && controls != null && controls.getVisibility() != View.VISIBLE) revealKey = key;
      if (key == revealKey) {
        showControls();
        if (horizontal) {
          seek.requestFocus();
          handleSeekKey(event);
        } else if (event.getRepeatCount() == 0
            && (key == KeyEvent.KEYCODE_DPAD_CENTER || key == KeyEvent.KEYCODE_ENTER)) toggle();
        return true;
      }
      if (navigation || key == KeyEvent.KEYCODE_ENTER) showControls();
    }
    return super.dispatchKeyEvent(event);
  }

  @Override
  public void onBackPressed() {
    if (nextPanel != null) { stopNext(true); return; }
    finish();
  }
}
