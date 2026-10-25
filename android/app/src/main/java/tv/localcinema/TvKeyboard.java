package tv.localcinema;

import android.content.Context;
import android.text.InputType;
import android.view.*;
import android.view.inputmethod.InputMethodManager;
import android.widget.*;
import java.util.Locale;

/** A small D-pad keyboard, independent of the vendor's touchscreen IME. */
public final class TvKeyboard {
  public static void add(final LinearLayout parent, final EditText... editors) {
    final Context context = parent.getContext();
    final EditText[] active = {editors[0]};
    final boolean[] upper = {false};
    final GridView grid = new GridView(context);
    grid.setHorizontalSpacing(Ui.dp(context, 4));
    grid.setVerticalSpacing(Ui.dp(context, 3));
    grid.setStretchMode(GridView.STRETCH_COLUMN_WIDTH);
    final String[] letters =
        "a b c d e f g h i j k l m n o p q r s t u v w x y z 0 1 2 3 4 5 6 7 8 9 . : / - _ @ + ' ! ? ,"
            .split(" ");
    final String[] digits = "1 2 3 4 5 6 7 8 9 0".split(" ");
    final BaseAdapter adapter =
        new BaseAdapter() {
          private String[] keys() {
            return numeric(active[0]) ? digits : letters;
          }

          public int getCount() {
            return keys().length;
          }

          public Object getItem(int position) {
            String s = keys()[position];
            return upper[0] ? s.toUpperCase(Locale.US) : s;
          }

          public long getItemId(int position) {
            return position;
          }

          public View getView(int position, View recycled, ViewGroup group) {
            TextView text =
                recycled instanceof TextView ? (TextView) recycled : Ui.label(context, "", 17);
            text.setText((String) getItem(position));
            text.setGravity(Gravity.CENTER);
            text.setPadding(0, 0, 0, 0);
            text.setBackgroundColor(Ui.PANEL);
            text.setLayoutParams(new AbsListView.LayoutParams(-1, Ui.dp(context, 32)));
            return text;
          }
        };
    grid.setNumColumns(numeric(active[0]) ? 3 : 10);
    grid.setAdapter(adapter);
    grid.setSelector(Ui.shape(0x55ffffff, android.graphics.Color.WHITE));
    grid.setDrawSelectorOnTop(true);
    grid.setOnItemClickListener(
        new AdapterView.OnItemClickListener() {
          public void onItemClick(AdapterView<?> p, View v, int at, long id) {
            insert(active[0], (String) adapter.getItem(at));
          }
        });
    parent.addView(grid, new LinearLayout.LayoutParams(-1, Ui.dp(context, 140)));
    LinearLayout actions = Ui.row(context);
    Ui.addButton(
        actions,
        Ui.button(
            context,
            "Space",
            new Runnable() {
              public void run() {
                insert(active[0], " ");
              }
            }));
    Ui.addButton(
        actions,
        Ui.button(
            context,
            "Delete",
            new Runnable() {
              public void run() {
                EditText e = active[0];
                int start = Math.max(0, e.getSelectionStart()),
                    end = Math.max(start, e.getSelectionEnd());
                if (start == end && start > 0) start--;
                e.getText().delete(start, end);
              }
            }));
    Ui.addButton(
        actions,
        Ui.button(
            context,
            "Clear",
            new Runnable() {
              public void run() {
                active[0].setText("");
              }
            }));
    Ui.addButton(
        actions,
        Ui.button(
            context,
            "Shift",
            new Runnable() {
              public void run() {
                upper[0] = !upper[0];
                adapter.notifyDataSetChanged();
              }
            }));
    parent.addView(actions);
    for (final EditText editor : editors) {
      try {
        EditText.class.getMethod("setShowSoftInputOnFocus", boolean.class).invoke(editor, false);
      } catch (Exception ignored) {
      }
      editor.setOnFocusChangeListener(
          new View.OnFocusChangeListener() {
            public void onFocusChange(View v, boolean focus) {
              if (!focus) return;
              active[0] = editor;
              grid.setNumColumns(numeric(editor) ? 3 : 10);
              adapter.notifyDataSetChanged();
              InputMethodManager ime =
                  (InputMethodManager) context.getSystemService(Context.INPUT_METHOD_SERVICE);
              if (ime != null) ime.hideSoftInputFromWindow(editor.getWindowToken(), 0);
            }
          });
    }
  }

  private static boolean numeric(EditText e) {
    return (e.getInputType() & InputType.TYPE_MASK_CLASS) == InputType.TYPE_CLASS_NUMBER;
  }

  private static void insert(EditText editor, String text) {
    if (numeric(editor) && !text.matches("[0-9]+")) return;
    int start = Math.max(0, editor.getSelectionStart()),
        end = Math.max(start, editor.getSelectionEnd());
    editor.getText().replace(start, end, text);
  }
}
