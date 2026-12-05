package tv.localcinema;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.File;
import java.io.FileNotFoundException;

/** Read-only access to one installer, granted temporarily to Android's package installer. */
public final class UpdateFiles extends ContentProvider {
  static File directory(Context context) { return new File(context.getFilesDir(), "localcinema-updates"); }
  static File apk(Context context, String name) { return new File(directory(context), name); }
  static Uri uri(Context context, String name) {
    return new Uri.Builder().scheme("content").authority(context.getPackageName()+".updates").appendPath(name).build();
  }
  private File resolve(Uri uri) {
    String name = uri.getLastPathSegment();
    return uri.getPathSegments().size()==1 && name!=null && name.matches("update-[0-9]{1,10}\\.apk")
        ? apk(getContext(), name) : null;
  }
  @Override public boolean onCreate() { return true; }
  @Override public String getType(Uri uri) { return resolve(uri)==null ? null : "application/vnd.android.package-archive"; }
  @Override public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
    File file = resolve(uri);
    if (!"r".equals(mode) || file==null || !file.isFile()) throw new FileNotFoundException();
    return ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY);
  }
  @Override public Cursor query(Uri uri, String[] projection, String selection, String[] args, String sort) {
    File file=resolve(uri);
    if(file==null || !file.isFile()) return null;
    String[] columns=projection==null ? new String[]{OpenableColumns.DISPLAY_NAME,OpenableColumns.SIZE} : projection;
    Object[] row=new Object[columns.length];
    for(int i=0;i<columns.length;i++){
      if(OpenableColumns.DISPLAY_NAME.equals(columns[i]))row[i]=file.getName();
      if(OpenableColumns.SIZE.equals(columns[i]))row[i]=file.length();
    }
    MatrixCursor cursor=new MatrixCursor(columns,1);
    cursor.addRow(row);
    return cursor;
  }
  @Override public Uri insert(Uri uri, ContentValues values) { throw new UnsupportedOperationException(); }
  @Override public int update(Uri uri, ContentValues values,String where,String[] args) { throw new UnsupportedOperationException(); }
  @Override public int delete(Uri uri,String where,String[] args) { throw new UnsupportedOperationException(); }
}
