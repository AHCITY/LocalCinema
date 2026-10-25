package tv.localcinema;

/** Surface bounds independent of controls, status bars or a browser viewport. */
public final class VideoGeometry {
  private VideoGeometry() {}

  public static int[] bounds(
      int width, int height, int videoWidth, int videoHeight, String mode, int api) {
    width = Math.max(1, width);
    height = Math.max(1, height);
    if ("auto".equals(mode) && videoWidth > 0 && videoHeight > 0) {
      double ratio=(videoWidth/(double)videoHeight)/(width/(double)height);
      // Maximum 6% total crop on either axis (3% per edge). Never distort.
      mode=Math.min(ratio,1/ratio)>=.94 ? "crop" : "fit";
    }
    boolean fit = "auto".equals(mode) || "fit".equals(mode);
    boolean crop = "crop".equals(mode);
    if ((fit || crop) && videoWidth > 0 && videoHeight > 0) {
      double sx = width / (double) videoWidth, sy = height / (double) videoHeight;
      double scale = crop ? Math.max(sx, sy) : Math.min(sx, sy);
      return new int[] {
        Math.max(1, (int) Math.round(videoWidth * scale)),
        Math.max(1, (int) Math.round(videoHeight * scale))
      };
    }
    return new int[] {width, height};
  }
}
