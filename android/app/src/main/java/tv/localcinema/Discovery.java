package tv.localcinema;

import java.net.*;
import java.util.*;
import org.json.*;

/** Three small broadcasts, unicast replies, no subnet or port scan. API 14+. */
public final class Discovery {
  public static final class Server {
    public final String url, id, name, device;

    Server(String u, String i) {
      this(u, i, "LocalCinema", "server");
    }

    Server(String u, String i, String n, String d) {
      url = u;
      id = i;
      name = n;
      device = d;
    }
  }

  public static Server verify(String url) throws Exception {
    String base = Api.address(url);
    JSONObject j = Api.request(new Api.Session(base, "", "", "", ""), "/api/health", null).json;
    if (!"localcinema".equals(j.optString("service"))
        || j.optInt("protocol") != 1
        || !"ready".equals(j.optString("status"))
        || !j.optString("serverId").matches("[a-f0-9]{32}"))
      throw new Exception("Not a compatible LocalCinema server.");
    String name = j.optString("name");
    if (!name.matches("[\\p{L}\\p{Nd} ]{1,32}")) name = "LocalCinema";
    String device = j.optString("device");
    if (!device.matches("computer|laptop|phone|tv")) device = "server";
    return new Server(base, j.getString("serverId"), name, device);
  }

  public static List<Server> find(String remembered, String wantedId) throws Exception {
    if (!remembered.isEmpty())
      try {
        Server s = verify(remembered);
        if (wantedId.isEmpty() || s.id.equals(wantedId)) return Collections.singletonList(s);
      } catch (Exception ignored) {
      }
    LinkedHashMap<String, Server> found = new LinkedHashMap<String, Server>();
    String nonce = UUID.randomUUID().toString().replace("-", "");
    byte[] query = ("LOCALCINEMA_DISCOVER_V1 " + nonce).getBytes("UTF-8");
    DatagramSocket socket = new DatagramSocket();
    socket.setBroadcast(true);
    socket.setSoTimeout(300);
    try {
      Set<InetAddress> targets = new HashSet<InetAddress>();
      targets.add(InetAddress.getByName("255.255.255.255"));
      Enumeration<NetworkInterface> nets = NetworkInterface.getNetworkInterfaces();
      while (nets != null && nets.hasMoreElements()) {
        NetworkInterface net = nets.nextElement();
        if (net.isUp() && !net.isLoopback())
          for (InterfaceAddress a : net.getInterfaceAddresses())
            if (a.getBroadcast() != null) targets.add(a.getBroadcast());
      }
      for (int attempt = 0; attempt < 3 && !Thread.currentThread().isInterrupted(); attempt++) {
        for (InetAddress target : targets)
          try {
            socket.send(new DatagramPacket(query, query.length, target, 8001));
          } catch (Exception ignored) {
          }
        long end = System.currentTimeMillis() + 1100;
        while (System.currentTimeMillis() < end) {
          try {
            DatagramPacket packet = new DatagramPacket(new byte[1024], 1024);
            socket.receive(packet);
            JSONObject j =
                new JSONObject(new String(packet.getData(), 0, packet.getLength(), "UTF-8"));
            if (!nonce.equals(j.optString("nonce"))
                || !"localcinema".equals(j.optString("service"))) continue;
            InetAddress a = packet.getAddress();
            if (!(a.isSiteLocalAddress() || a.isLoopbackAddress())) continue;
            int port = j.optInt("port");
            if (port < 1 || port > 65535) continue;
            String id = j.optString("serverId");
            if (!found.containsKey(id)) {
              Server s = verify("http://" + a.getHostAddress() + ":" + port);
              if (s.id.equals(id)) found.put(id, s);
            }
          } catch (SocketTimeoutException ignored) {
          } catch (Exception ignored) {
          }
        }
        if (!found.isEmpty()) break;
      }
    } finally {
      socket.close();
    }
    if (found.containsKey(wantedId)) return Collections.singletonList(found.get(wantedId));
    return new ArrayList<Server>(found.values());
  }
}
