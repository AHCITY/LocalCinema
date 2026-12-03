package tv.localcinema;

import java.io.*;
import java.net.*;
import java.util.*;
import org.json.*;

/** Every request owns an immutable session. Cookies never cross profiles or servers. */
public final class Api {
  public static final class Session {
    public final String base, serverId, cookie, profileId, name;

    public Session(String b, String s, String c, String p, String n) {
      base = b;
      serverId = s;
      cookie = c;
      profileId = p;
      name = n;
    }

    public Session at(String b) {
      return new Session(b, serverId, cookie, profileId, name);
    }
  }

  public static final class Result {
    public final JSONObject json;
    public final String cookie;

    Result(JSONObject j, String c) {
      json = j;
      cookie = c;
    }
  }

  public static final class Failure extends IOException {
    public final int status;

    Failure(int s, String m) {
      super(m);
      status = s;
    }
  }

  public static String address(String input) throws IOException {
    String value = input.trim();
    if (!value.contains("://")) value = "http://" + value;
    URL u = new URL(value);
    if (!u.getProtocol().equals("http")
        || u.getUserInfo() != null
        || u.getQuery() != null
        || u.getRef() != null
        || (!u.getPath().equals("") && !u.getPath().equals("/")))
      throw new IOException("Enter a local IP or hostname, with an optional port.");
    InetAddress[] addresses = InetAddress.getAllByName(u.getHost());
    for (InetAddress a : addresses)
      if (!(a.isSiteLocalAddress() || a.isLoopbackAddress() || a.isLinkLocalAddress()))
        throw new IOException("Use the server's address on your home network.");
    int port = u.getPort() < 0 ? 8000 : u.getPort();
    if (port < 1 || port > 65535) throw new IOException("Invalid port.");
    return "http://" + u.getHost() + ":" + port;
  }

  public static Result request(Session s, String path, JSONObject body) throws IOException {
    return request(
        s, path, body == null ? null : body.toString().getBytes("UTF-8"), "application/json");
  }

  public static Result request(Session s, String path, byte[] body, String type)
      throws IOException {
    HttpURLConnection c = open(s, path);
    c.setRequestProperty("Accept", "application/json");
    try {
      if (body != null) {
        c.setRequestMethod("POST");
        c.setDoOutput(true);
        c.setRequestProperty("Content-Type", type);
        c.setFixedLengthStreamingMode(body.length);
        OutputStream out = c.getOutputStream();
        try {
          out.write(body);
        } finally {
          out.close();
        }
      }
      return response(c);
    } finally {
      c.disconnect();
    }
  }

  static HttpURLConnection open(Session s, String path) throws IOException {
    HttpURLConnection c = (HttpURLConnection) new URL(s.base + path).openConnection(Proxy.NO_PROXY);
    c.setConnectTimeout(4000);
    c.setReadTimeout(12000);
    c.setInstanceFollowRedirects(false);
    c.setRequestProperty("User-Agent", "LocalCinema-TV/1.0");
    if (!s.cookie.isEmpty()) c.setRequestProperty("Cookie", s.cookie);
    if (!s.profileId.isEmpty()) c.setRequestProperty("X-Profile-ID", s.profileId);
    return c;
  }

  static Result response(HttpURLConnection c) throws IOException {
      int status = c.getResponseCode();
      InputStream in = status >= 400 ? c.getErrorStream() : c.getInputStream();
      String raw = in == null ? "{}" : new String(read(in, 16 * 1024 * 1024), "UTF-8");
      JSONObject json;
      try {
        json = new JSONObject(raw);
      } catch (JSONException e) {
        throw new Failure(status, "The server returned an unreadable response.");
      }
      if (status < 200 || status >= 300)
        throw new Failure(
            status,
            json.optString(
                "error",
                status == 404
                    ? "This item is no longer available."
                    : "The server could not complete the request."));
      String cookie = c.getHeaderField("Set-Cookie");
      if (cookie != null) cookie = cookie.split(";", 2)[0];
      return new Result(json, cookie);
  }

  public static byte[] read(InputStream in, int max) throws IOException {
    try {
      ByteArrayOutputStream out = new ByteArrayOutputStream();
      byte[] b = new byte[8192];
      int n;
      while ((n = in.read(b)) != -1) {
        if (out.size() + n > max) throw new IOException("Response is too large.");
        out.write(b, 0, n);
      }
      return out.toByteArray();
    } finally {
      in.close();
    }
  }

  public static JSONObject object(Object... pairs) {
    JSONObject j = new JSONObject();
    try {
      for (int i = 0; i < pairs.length; i += 2) j.put((String) pairs[i], pairs[i + 1]);
    } catch (JSONException ignored) {
    }
    return j;
  }

  public static JSONObject obj(JSONObject j, String key) {
    JSONObject v = j == null ? null : j.optJSONObject(key);
    return v == null ? new JSONObject() : v;
  }

  public static String message(Exception e) {
    if (e instanceof Failure) return e.getMessage();
    if (e instanceof java.net.SocketTimeoutException)
      return "The server took too long to respond. Please retry.";
    return "Cannot reach LocalCinema. Check that the PC and TV are on the same network.";
  }
}
