package tv.localcinema;

import android.content.ContentResolver;
import android.database.Cursor;
import android.net.Uri;
import android.provider.DocumentsContract;
import android.provider.DocumentsContract.Document;
import java.io.IOException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;

/** Only called after the SAF grants read access to the explicitly chosen tree. */
final class PersonalFolder {
  static final class File {
    final Uri uri;
    final String name, folder;
    final long bytes;

    File(Uri uri, String name, String folder, long bytes) {
      this.uri = uri;
      this.name = name;
      this.folder = folder;
      this.bytes = bytes;
    }
  }

  static String join(String parent, String child) {
    return parent.isEmpty() ? child : parent + "/" + child;
  }

  static String rootId(Uri tree) {
    return DocumentsContract.getTreeDocumentId(tree);
  }

  static List<File> collect(ContentResolver resolver, Uri tree, String parent) throws IOException {
    String id = rootId(tree);
    Uri root = DocumentsContract.buildDocumentUriUsingTree(tree, id);
    String name = "Imported folder";
    try (Cursor details = resolver.query(root, new String[] {Document.COLUMN_DISPLAY_NAME}, null, null, null)) {
      if (details != null && details.moveToFirst() && safe(details.getString(0))) name = details.getString(0);
    }
    ArrayList<File> files = new ArrayList<File>();
    walk(resolver, tree, id, join(parent, name), new HashSet<String>(), files, 0);
    Collections.sort(files, (a, b) -> natural(join(a.folder, a.name), join(b.folder, b.name)));
    return files;
  }

  private static void walk(ContentResolver resolver, Uri tree, String id, String path,
                           HashSet<String> seen, List<File> files, int depth) throws IOException {
    if (!seen.add(id)) return;
    if (depth > 24 || seen.size() > 20000 || files.size() > 10000)
      throw new IOException("This folder is too large to import at once. Select a smaller folder.");
    if (Thread.currentThread().isInterrupted()) throw new IOException("Import cancelled.");
    Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, id);
    String[] columns = {Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME,
        Document.COLUMN_MIME_TYPE, Document.COLUMN_SIZE};
    ArrayList<String[]> subfolders = new ArrayList<String[]>();
    try (Cursor cursor = resolver.query(children, columns, null, null, null)) {
      if (cursor == null) throw new IOException("Cannot read " + path + ". Check the storage connection.");
      while (cursor.moveToNext()) {
        if (Thread.currentThread().isInterrupted()) throw new IOException("Import cancelled.");
        String child = cursor.getString(0), name = cursor.getString(1), mime = cursor.getString(2);
        if (child == null || !safe(name)) continue;
        if (Document.MIME_TYPE_DIR.equals(mime)) subfolders.add(new String[] {child, name});
        else if (mime != null && (mime.startsWith("image/") || mime.startsWith("video/"))
            || name.matches("(?i).+\\.(jpe?g|png|gif|webp|heic|heif|avif|bmp|tiff?|svg|dng|mov|mp4|m4v|mkv|webm|avi|wmv|mpg|mpeg|3gp|ts|mts|m2ts|flv)$")) {
          if (files.size() >= 10000) throw new IOException("This folder has more than 10,000 media files. Select a smaller folder.");
          files.add(new File(DocumentsContract.buildDocumentUriUsingTree(tree, child), name, path,
              cursor.isNull(3) ? -1 : cursor.getLong(3)));
        }
      }
    }
    // Close the provider cursor before opening any child cursor.
    for (String[] child : subfolders) walk(resolver, tree, child[0], join(path, child[1]), seen, files, depth + 1);
  }

  private static boolean safe(String part) {
    return part != null && !part.trim().isEmpty() && !part.equals(".") && !part.equals("..")
        && part.indexOf('/') < 0 && part.indexOf('\\') < 0;
  }

  static int natural(String left, String right) {
    int a = 0, b = 0;
    while (a < left.length() && b < right.length()) {
      char x = Character.toLowerCase(left.charAt(a)), y = Character.toLowerCase(right.charAt(b));
      if (x >= '0' && x <= '9' && y >= '0' && y <= '9') {
        int endA = a, endB = b;
        while (endA < left.length() && left.charAt(endA) >= '0' && left.charAt(endA) <= '9') endA++;
        while (endB < right.length() && right.charAt(endB) >= '0' && right.charAt(endB) <= '9') endB++;
        int startA = a, startB = b;
        while (startA + 1 < endA && left.charAt(startA) == '0') startA++;
        while (startB + 1 < endB && right.charAt(startB) == '0') startB++;
        int length = (endA - startA) - (endB - startB);
        if (length != 0) return length;
        for (int offset = 0; offset < endA - startA; offset++) {
          int difference = left.charAt(startA + offset) - right.charAt(startB + offset);
          if (difference != 0) return difference;
        }
        a = endA;
        b = endB;
      } else {
        if (x != y) return x - y;
        a++;
        b++;
      }
    }
    int length = (left.length() - a) - (right.length() - b);
    return length == 0 ? left.compareTo(right) : length;
  }
}
