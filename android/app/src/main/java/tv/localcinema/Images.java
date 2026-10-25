package tv.localcinema;

import android.content.Context;
import android.graphics.*;
import android.os.Handler;
import android.util.LruCache;
import android.widget.ImageView;
import java.io.*;
import java.lang.ref.WeakReference;
import java.net.*;
import java.security.MessageDigest;
import java.util.*;
import java.util.concurrent.*;

/** Two workers, bounded queue, 2 MiB decoded cache, 24 MiB disk cache, sampled decoding. */
public final class Images {
  private interface Request extends Runnable {
    void discarded();
  }

  private final Handler main = new Handler();
  private final File directory;
  private final LruCache<String, Bitmap> cache =
      new LruCache<String, Bitmap>(2 * 1024 * 1024) {
        protected int sizeOf(String k, Bitmap b) {
          return b.getRowBytes() * b.getHeight();
        }
      };
  private final ThreadPoolExecutor workers =
      new ThreadPoolExecutor(
          2,
          2,
          15,
          TimeUnit.SECONDS,
          new LinkedBlockingQueue<Runnable>(48),
          new RejectedExecutionHandler() {
            public void rejectedExecution(Runnable incoming, ThreadPoolExecutor executor) {
              Runnable dropped = executor.getQueue().poll();
              if (dropped instanceof Request) ((Request) dropped).discarded();
              if (!executor.isShutdown()) executor.execute(incoming);
            }
          });
  private volatile int epoch;

  public Images(Context c) {
    directory = new File(c.getCacheDir(), "art");
    directory.mkdirs();
    workers.allowCoreThreadTimeOut(true);
  }

  public void clearMemory() {
    cache.evictAll();
  }

  public void cancel() {
    epoch++;
    workers.getQueue().clear();
  }

  public void load(
      final ImageView target,
      final Api.Session session,
      final String path,
      final int width,
      final int height) {
    if (path.isEmpty()) {
      target.setImageDrawable(null);
      target.setTag("");
      return;
    }
    final String key = session.serverId + path + ":" + width + ":" + height;
    target.setTag(key);
    Bitmap cached = cache.get(key);
    if (cached != null) {
      target.setImageBitmap(cached);
      return;
    }
    target.setImageDrawable(null);
    final int generation = epoch;
    final WeakReference<ImageView> weak = new WeakReference<ImageView>(target);
    workers.execute(
        new Request() {
          public void discarded() {
            main.post(
                new Runnable() {
                  public void run() {
                    ImageView v = weak.get();
                    if (generation == epoch && v instanceof ArtView && key.equals(v.getTag()))
                      ((ArtView) v).retryWhenVisible();
                  }
                });
          }

          public void run() {
            if (generation != epoch) return;
            boolean delivered=false;
            try {
              String diskKey =
                  hex(
                      MessageDigest.getInstance("SHA-256")
                          .digest((session.serverId + path).getBytes("UTF-8")));
              File file = new File(directory, diskKey);
              if (!file.exists()) {
                HttpURLConnection c =
                    (HttpURLConnection) new URL(session.base + path).openConnection();
                c.setConnectTimeout(3500);
                c.setReadTimeout(5000);
                c.setInstanceFollowRedirects(false);
                c.setRequestProperty("Cookie", session.cookie);
                File temp = File.createTempFile("art", ".tmp", directory);
                try {
                  if (c.getResponseCode() != 200) return;
                  InputStream in = c.getInputStream();
                  try {
                    OutputStream out = new FileOutputStream(temp);
                    try {
                      byte[] b = new byte[8192];
                      int n, total = 0;
                      while ((n = in.read(b)) != -1) {
                        if (generation != epoch) return;
                        total += n;
                        if (total > 8 * 1024 * 1024) return;
                        out.write(b, 0, n);
                      }
                    } finally {
                      out.close();
                    }
                  } finally {
                    in.close();
                  }
                  if (!temp.renameTo(file) && !file.exists()) return;
                } finally {
                  c.disconnect();
                  temp.delete();
                }
              }
              if (generation != epoch) return;
              BitmapFactory.Options options = new BitmapFactory.Options();
              options.inJustDecodeBounds = true;
              BitmapFactory.decodeFile(file.getPath(), options);
              if (options.outWidth < 1 || options.outHeight < 1) {
                file.delete();
                return;
              }
              options.inSampleSize = 1;
              while (options.outWidth / options.inSampleSize > Math.max(width, 64) * 1.5
                  || options.outHeight / options.inSampleSize > Math.max(height, 64) * 1.5)
                options.inSampleSize *= 2;
              options.inJustDecodeBounds = false;
              options.inPreferredConfig = Bitmap.Config.RGB_565;
              final Bitmap bitmap = BitmapFactory.decodeFile(file.getPath(), options);
              if (bitmap == null) return;
              file.setLastModified(System.currentTimeMillis());
              if (generation != epoch) return;
              cache.put(key, bitmap);
              main.post(
                  new Runnable() {
                    public void run() {
                      ImageView v = weak.get();
                      if (generation == epoch && v != null && key.equals(v.getTag()))
                        v.setImageBitmap(bitmap);
                    }
                  });
              delivered=true;
              trimDisk();
            } catch (OutOfMemoryError e) {
              cache.evictAll();
            } catch (Exception ignored) {
            } finally {
              if(!delivered)discarded();
            }
          }
        });
  }

  private synchronized void trimDisk() {
    File[] files = directory.listFiles();
    if (files == null) return;
    long total = 0;
    for (File f : files) total += f.length();
    if (total < 24 * 1024 * 1024) return;
    Arrays.sort(
        files,
        new Comparator<File>() {
          public int compare(File a, File b) {
            return a.lastModified() < b.lastModified()
                ? -1
                : a.lastModified() > b.lastModified() ? 1 : 0;
          }
        });
    for (File f : files) {
      if (total < 20 * 1024 * 1024) break;
      if (f.getName().endsWith(".tmp")) continue;
      long size = f.length();
      if (f.delete()) total -= size;
    }
  }

  private static String hex(byte[] b) {
    StringBuilder s = new StringBuilder();
    for (byte n : b) s.append(String.format(Locale.US, "%02x", n & 255));
    return s.toString();
  }
}
